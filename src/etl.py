"""Этап 2: обработка больших данных на PySpark (raw Parquet -> lake ORC).

Выполняет преобразования:
  1) смена типа файлов: исходный Parquet (bronze) -> ORC (silver, columnar);
  2) явное определение схемы (StructType) при чтении сырых данных;
  3) сжатие: ORC + Zstandard;
  4) партиционирование: year / month по времени посадки;
  5) кеширование и замер эффекта (cache vs recompute);
  6) логический/физический план Spark (DAG) сохраняется для отчёта.

Дополнительно: broadcast-join с таблицей зон такси, очистка выбросов,
расчёт агрегатов для дашборда и метрик ETL.
"""
from __future__ import annotations

import json
import sys
import time
from contextlib import contextmanager

from pyspark.sql import DataFrame, SparkSession, functions as F
from pyspark.sql.types import (
    DoubleType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

from config import (
    ARTIFACTS_DIR,
    BUCKET_LAKE,
    BUCKET_RAW,
    BUCKET_REPORTS,
    DATA_DIR,
    DATA_YEAR,
    s3a_uri,
)
from spark_utils import build_spark
from storage import bucket_object_count, bucket_size_bytes, upload_json

# Явная схема NYC Yellow Taxi Trip Records (формат 2023 года)
TRIP_SCHEMA = StructType([
    StructField("VendorID", IntegerType(), True),
    StructField("tpep_pickup_datetime", TimestampType(), True),
    StructField("tpep_dropoff_datetime", TimestampType(), True),
    StructField("passenger_count", LongType(), True),
    StructField("trip_distance", DoubleType(), True),
    StructField("RatecodeID", LongType(), True),
    StructField("store_and_fwd_flag", StringType(), True),
    StructField("PULocationID", IntegerType(), True),
    StructField("DOLocationID", IntegerType(), True),
    StructField("payment_type", LongType(), True),
    StructField("fare_amount", DoubleType(), True),
    StructField("extra", DoubleType(), True),
    StructField("mta_tax", DoubleType(), True),
    StructField("tip_amount", DoubleType(), True),
    StructField("tolls_amount", DoubleType(), True),
    StructField("improvement_surcharge", DoubleType(), True),
    StructField("total_amount", DoubleType(), True),
    StructField("congestion_surcharge", DoubleType(), True),
    StructField("Airport_fee", DoubleType(), True),
])

ZONE_SCHEMA = StructType([
    StructField("LocationID", IntegerType(), True),
    StructField("Borough", StringType(), True),
    StructField("Zone", StringType(), True),
    StructField("service_zone", StringType(), True),
])

SILVER_PATH = s3a_uri(BUCKET_LAKE, "trips_orc")
RAW_TRIPS_PATH = s3a_uri(BUCKET_RAW, "trips")
RAW_ZONES_PATH = s3a_uri(BUCKET_RAW, "lookup/taxi_zone_lookup.csv")


class Timer:
    def __init__(self) -> None:
        self.timings: dict[str, float] = {}

    @contextmanager
    def measure(self, name: str):
        t0 = time.perf_counter()
        yield
        dt = time.perf_counter() - t0
        self.timings[name] = round(dt, 3)
        print(f"[etl] {name}: {dt:.1f}s")


def build_silver(spark: SparkSession, timer: Timer) -> DataFrame:
    with timer.measure("read_raw_parquet"):
        raw = spark.read.schema(TRIP_SCHEMA).parquet(RAW_TRIPS_PATH)
        zones = spark.read.schema(ZONE_SCHEMA).option("header", "true").csv(RAW_ZONES_PATH)

    with timer.measure("transform_and_clean"):
        df = (
            raw.withColumn("duration_sec",
                           F.unix_timestamp("tpep_dropoff_datetime") - F.unix_timestamp("tpep_pickup_datetime"))
            .withColumn("pu_year", F.year("tpep_pickup_datetime"))
            .withColumn("pu_month", F.month("tpep_pickup_datetime"))
            .withColumn("pickup_hour", F.hour("tpep_pickup_datetime"))
            .withColumn("pickup_dow", F.dayofweek("tpep_pickup_datetime"))
            .withColumn("is_weekend", F.dayofweek("tpep_pickup_datetime").isin(1, 7))
            .withColumn("duration_min", F.col("duration_sec") / 60.0)
        )

        # Очистка: только поездки за отчётный год, без выбросов и некорректных значений
        df = df.filter(
            (F.col("pu_year") == DATA_YEAR)
            & F.col("tpep_pickup_datetime").isNotNull()
            & F.col("tpep_dropoff_datetime").isNotNull()
            & F.col("PULocationID").isNotNull()
            & F.col("DOLocationID").isNotNull()
            & F.col("duration_sec").between(60, 3 * 3600)       # 1 мин .. 3 ч
            & F.col("trip_distance").between(0.1, 100.0)         # мили
            & (F.col("fare_amount") > 0)
            & (F.col("total_amount") > 0)
            & F.col("passenger_count").between(0, 6)
        )

        # Broadcast-join со справочником зон (маленькая таблица, 265 строк)
        pu = zones.select(
            F.col("LocationID").alias("PULocationID"),
            F.coalesce("Borough", F.lit("Unknown")).alias("PU_Borough"),
            F.coalesce("Zone", F.lit("Unknown")).alias("PU_Zone"),
        )
        do = zones.select(
            F.col("LocationID").alias("DOLocationID"),
            F.coalesce("Borough", F.lit("Unknown")).alias("DO_Borough"),
            F.coalesce("Zone", F.lit("Unknown")).alias("DO_Zone"),
        )
        df = (
            df.join(F.broadcast(pu), on="PULocationID", how="left")
            .join(F.broadcast(do), on="DOLocationID", how="left")
            .withColumn("PU_Borough", F.coalesce("PU_Borough", F.lit("Unknown")))
            .withColumn("PU_Zone", F.coalesce("PU_Zone", F.lit("Unknown")))
            .withColumn("DO_Borough", F.coalesce("DO_Borough", F.lit("Unknown")))
            .withColumn("DO_Zone", F.coalesce("DO_Zone", F.lit("Unknown")))
        )

        keep = [
            "VendorID", "passenger_count", "trip_distance", "RatecodeID",
            "PULocationID", "DOLocationID", "payment_type", "fare_amount",
            "tip_amount", "tolls_amount", "total_amount", "congestion_surcharge",
            "Airport_fee", "store_and_fwd_flag", "pickup_hour", "pickup_dow",
            "is_weekend", "duration_min", "pu_year", "pu_month",
            "PU_Borough", "PU_Zone", "DO_Borough", "DO_Zone",
        ]
        return df.select(*keep)


def save_aggregates(silver: DataFrame, timer: Timer) -> None:
    """Небольшие агрегаты для дашборда/отчёта -> локально (JSON) и в MinIO."""
    agg_dir = ARTIFACTS_DIR / "aggregates"
    agg_dir.mkdir(parents=True, exist_ok=True)

    specs = {
        "monthly": (
            silver.groupBy("pu_month")
            .agg(
                F.count("*").alias("trips"),
                F.round(F.avg("duration_min"), 2).alias("avg_duration_min"),
                F.round(F.avg("trip_distance"), 2).alias("avg_distance_mi"),
                F.round(F.avg("fare_amount"), 2).alias("avg_fare"),
                F.round(F.avg("total_amount"), 2).alias("avg_total"),
                F.round(F.sum("total_amount") / 1e6, 2).alias("total_revenue_mln"),
            )
            .orderBy("pu_month")
        ),
        "hourly": (
            silver.groupBy("pickup_hour")
            .agg(
                F.count("*").alias("trips"),
                F.round(F.avg("duration_min"), 2).alias("avg_duration_min"),
                F.round(F.avg("trip_distance"), 2).alias("avg_distance_mi"),
                F.round(F.avg("fare_amount"), 2).alias("avg_fare"),
            )
            .orderBy("pickup_hour")
        ),
        "daily": (
            silver.groupBy("pickup_dow", "is_weekend")
            .agg(
                F.count("*").alias("trips"),
                F.round(F.avg("duration_min"), 2).alias("avg_duration_min"),
                F.round(F.avg("fare_amount"), 2).alias("avg_fare"),
            )
            .orderBy("pickup_dow")
        ),
        "zones": (
            silver.groupBy("PULocationID", "PU_Borough", "PU_Zone")
            .agg(
                F.count("*").alias("trips"),
                F.round(F.avg("duration_min"), 2).alias("avg_duration_min"),
                F.round(F.avg("fare_amount"), 2).alias("avg_fare"),
            )
            .orderBy(F.desc("trips"))
            .limit(25)
        ),
        "duration_hist": (
            silver.withColumn("bucket", F.floor("duration_min"))
            .filter(F.col("bucket").between(1, 120))
            .groupBy("bucket").agg(F.count("*").alias("trips"))
            .orderBy("bucket")
        ),
        "boroughs": (
            silver.groupBy("PU_Borough")
            .agg(
                F.count("*").alias("trips"),
                F.round(F.avg("duration_min"), 2).alias("avg_duration_min"),
                F.round(F.avg("fare_amount"), 2).alias("avg_fare"),
            )
            .orderBy(F.desc("trips"))
        ),
        "payment": (
            silver.groupBy("payment_type")
            .agg(
                F.count("*").alias("trips"),
                F.round(F.avg("tip_amount"), 2).alias("avg_tip"),
                F.round(F.avg("total_amount"), 2).alias("avg_total"),
            )
            .orderBy(F.desc("trips"))
        ),
    }

    payload: dict[str, list[dict]] = {}
    with timer.measure("aggregates"):
        for name, df in specs.items():
            rows = [r.asDict() for r in df.collect()]
            payload[name] = rows
            (agg_dir / f"{name}.json").write_text(
                json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8"
            )
    upload_json(payload, BUCKET_REPORTS, "aggregates/aggregates.json", agg_dir / "aggregates.json")


def cache_benchmark(spark: SparkSession, timer: Timer) -> dict:
    """Сравнение времени повторных агрегаций без кеша и с кешем."""
    queries = [
        lambda d: d.groupBy("pu_month").count().collect(),
        lambda d: d.groupBy("pickup_hour").agg(F.avg("duration_min")).collect(),
        lambda d: d.groupBy("PU_Borough").agg(F.avg("fare_amount")).collect(),
    ]

    # Без кеша: каждый запрос заново читает ORC и пересчитывает план
    t_nocache = 0.0
    for q in queries:
        t0 = time.perf_counter()
        q(spark.read.orc(SILVER_PATH))
        t_nocache += time.perf_counter() - t0

    # С кешем: один раз материализуем DataFrame в памяти, далее читаем из кеша
    cached = spark.read.orc(SILVER_PATH).cache()
    t0 = time.perf_counter()
    cached.count()  # материализация кеша
    t_materialize = time.perf_counter() - t0
    t_cache = 0.0
    for q in queries:
        t0 = time.perf_counter()
        q(cached)
        t_cache += time.perf_counter() - t0
    cached.unpersist()

    result = {
        "queries": len(queries),
        "no_cache_total_sec": round(t_nocache, 3),
        "cache_materialize_sec": round(t_materialize, 3),
        "cache_queries_total_sec": round(t_cache, 3),
        "speedup_ratio": round(t_nocache / max(t_cache, 1e-6), 2),
    }
    print(f"[etl] cache benchmark: {result}")
    return result


def main() -> None:
    spark = build_spark("nyc-taxi-etl", ui_enabled=False)
    spark.conf.set("spark.sql.orc.compression.codec", "zstd")
    timer = Timer()

    raw_rows = spark.read.schema(TRIP_SCHEMA).parquet(RAW_TRIPS_PATH).count()
    raw_bytes = bucket_size_bytes(BUCKET_RAW, "trips/")
    raw_files = bucket_object_count(BUCKET_RAW, "trips/")

    silver = build_silver(spark, timer)
    # Агрегаты строятся по кешированному DataFrame (одно сканирование вместо шести)
    silver_cached = silver.cache()
    rows_clean = silver_cached.count()
    print(f"[etl] raw rows: {raw_rows:,}, clean rows: {rows_clean:,}")

    save_aggregates(silver_cached, timer)

    # Сохраняем план Spark (DAG) для отчёта
    plan_text = silver_cached._jdf.queryExecution().executedPlan().toString()
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    (ARTIFACTS_DIR / "spark_plan_etl.txt").write_text(plan_text, encoding="utf-8")

    with timer.measure("write_silver_orc_zstd_partitioned"):
        (
            silver_cached.repartition("pu_year", "pu_month")
            .write.mode("overwrite")
            .format("orc")
            .partitionBy("pu_year", "pu_month")
            .option("compression", "zstd")
            .save(SILVER_PATH)
        )
    silver_cached.unpersist()

    silver_bytes = bucket_size_bytes(BUCKET_LAKE, "trips_orc/")
    silver_files = bucket_object_count(BUCKET_LAKE, "trips_orc/")

    benchmark = cache_benchmark(spark, timer)

    metrics = {
        "source": "NYC TLC Yellow Taxi Trip Records (Parquet)",
        "data_year": DATA_YEAR,
        "raw": {
            "files": raw_files,
            "rows": raw_rows,
            "size_bytes": raw_bytes,
            "size_mb": round(raw_bytes / 1e6, 1),
            "bytes_per_row": round(raw_bytes / raw_rows, 2),
            "format": "Parquet (исходный)",
        },
        "silver": {
            "rows": rows_clean,
            "size_mb": round(silver_bytes / 1e6, 1),
            "bytes_per_row": round(silver_bytes / rows_clean, 2),
            "format": "ORC + Zstandard, партиционирование pu_year/pu_month",
            "partitions": 12,
            "files": silver_files,
        },
        "transformation": "Parquet -> ORC (изменение типа файлов), очистка, партиционирование, сжатие Zstd",
        "rows_filtered_out": raw_rows - rows_clean,
        "share_kept": round(rows_clean / raw_rows, 4),
        "cache_benchmark": benchmark,
        "timings_sec": timer.timings,
    }
    upload_json(metrics, BUCKET_REPORTS, "metrics/metrics_etl.json", ARTIFACTS_DIR / "metrics_etl.json")
    spark.stop()


if __name__ == "__main__":
    sys.exit(main())
