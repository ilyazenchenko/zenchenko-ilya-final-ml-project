"""Этап 3: обучение модели прогнозирования длительности поездки (Spark ML).

Данные: silver-слой (ORC, s3://lake/trips_orc).
Разбиение по времени: train — январь–сентябрь, validation — октябрь–ноябрь,
test — декабрь (без утечки из будущего).

Модели:
  * baseline — LinearRegression (на подвыборке);
  * основная — GBTRegressor (градиентный бустинг над деревьями) в Spark ML Pipeline.

Артефакты: модель -> s3://models/gbt_duration_regressor, метрики -> s3://reports/metrics/,
локальные копии метрик и предсказаний -> artifacts/.
"""
from __future__ import annotations

import json
import sys
import time

from pyspark.ml import Pipeline
from pyspark.ml.evaluation import RegressionEvaluator
from pyspark.ml.feature import OneHotEncoder, StringIndexer, VectorAssembler
from pyspark.ml.regression import GBTRegressor, LinearRegression
from pyspark.sql import DataFrame, functions as F

from config import ARTIFACTS_DIR, BUCKET_MODELS, BUCKET_REPORTS, s3a_uri
from spark_utils import build_spark
from storage import upload_json

SILVER_PATH = s3a_uri("lake", "trips_orc")
MODEL_PATH = s3a_uri(BUCKET_MODELS, "gbt_duration_regressor")

NUMERIC_COLS = ["trip_distance", "passenger_count", "pickup_hour", "pickup_dow", "is_weekend_num"]
CAT_COLS = ["VendorID", "RatecodeID", "PULocationID", "DOLocationID", "PU_Borough", "DO_Borough"]
LABEL = "duration_min"

# Параметры подбора под 8 ГБ RAM: обучаем на репрезентативной подвыборке
TRAIN_SAMPLE_FRACTION = 0.08   # ~8% от 9 месяцев (~1.7 млн поездок)
EVAL_SAMPLE_FRACTION = 0.10    # ~10% от тестового месяца (~0.3 млн поездок)
LR_TRAIN_FRACTION = 0.015      # линейная регрессия — на ~0.3 млн
SEED = 42

GBT_PARAMS = {"maxIter": 30, "maxDepth": 5, "stepSize": 0.15, "minInstancesPerNode": 20}
LR_PARAMS = {"maxIter": 30, "regParam": 0.1, "elasticNetParam": 0.0}


def build_preprocess() -> list:
    indexers = [
        StringIndexer(inputCol=f"{c}_str", outputCol=f"{c}_idx", handleInvalid="keep")
        for c in CAT_COLS
    ]
    ohe = OneHotEncoder(
        inputCols=[f"{c}_idx" for c in CAT_COLS],
        outputCols=[f"{c}_ohe" for c in CAT_COLS],
        handleInvalid="keep",
    )
    assembler = VectorAssembler(
        inputCols=NUMERIC_COLS + [f"{c}_ohe" for c in CAT_COLS],
        outputCol="features",
        handleInvalid="skip",
    )
    return indexers + [ohe, assembler]


def evaluate(preds: DataFrame) -> dict:
    out = {}
    for metric in ("rmse", "mae", "r2"):
        ev = RegressionEvaluator(
            metricName=metric, labelCol=LABEL, predictionCol="prediction", throughOrigin=False
        )
        out[metric] = round(float(ev.evaluate(preds)), 4)
    return out


def feature_importance_by_column(model_pipeline, num_cols: list[str], cat_cols: list[str]) -> dict:
    """Суммирует важность one-hot признаков по исходным колонкам."""
    gbt = model_pipeline.stages[-1]
    assembler = model_pipeline.stages[-2]
    ohe = model_pipeline.stages[-3]  # OneHotEncoderModel
    importances = gbt.featureImportances.toArray()

    result: dict[str, float] = {}
    pos = 0
    assert assembler.getInputCols()[:len(num_cols)] == num_cols
    for col in num_cols:
        result[col] = float(importances[pos])
        pos += 1
    try:
        sizes = ohe.categorySizes
    except Exception:  # noqa: BLE001
        sizes = None
    for j, col in enumerate(cat_cols):
        if sizes is not None:
            size = int(sizes[j])
        else:
            size = 1
        result[col] = float(importances[pos:pos + size].sum()) if sizes is not None else 0.0
        pos += size
    total = sum(result.values()) or 1.0
    return {k: round(v / total, 5) for k, v in sorted(result.items(), key=lambda kv: -kv[1])}


def main() -> None:
    spark = build_spark("nyc-taxi-train", ui_enabled=False)
    metrics: dict = {
        "silver_path": SILVER_PATH,
        "split": {"train_months": [1, 9], "val_months": [10, 11], "test_months": [12]},
        "sampling": {
            "train_fraction": TRAIN_SAMPLE_FRACTION,
            "eval_fraction": EVAL_SAMPLE_FRACTION,
            "lr_train_fraction": LR_TRAIN_FRACTION,
            "seed": SEED,
        },
        "gbt_params": GBT_PARAMS,
        "linear_regression_params": LR_PARAMS,
        "libraries": "PySpark ML (pyspark.ml), Python 3.12, Spark 3.5.5",
    }

    df = spark.read.orc(SILVER_PATH).select(
        LABEL, "pu_month", *NUMERIC_COLS[:-1],
        "VendorID", "RatecodeID", "PULocationID", "DOLocationID", "PU_Borough", "DO_Borough",
        "is_weekend",
    )
    df = df.withColumn("is_weekend_num", F.col("is_weekend").cast("int"))
    for c in CAT_COLS:
        df = df.withColumn(f"{c}_str", F.col(c).cast("string"))
    df = df.select(LABEL, "pu_month", *NUMERIC_COLS, *[f"{c}_str" for c in CAT_COLS]).cache()

    train = (
        df.filter(F.col("pu_month").between(1, 9))
        .sample(withReplacement=False, fraction=TRAIN_SAMPLE_FRACTION, seed=SEED)
        .drop("pu_month")
        .cache()
    )
    test = (
        df.filter(F.col("pu_month") == 12)
        .sample(withReplacement=False, fraction=EVAL_SAMPLE_FRACTION, seed=SEED)
        .drop("pu_month")
        .cache()
    )
    lr_train = (
        df.filter(F.col("pu_month").between(1, 9))
        .sample(withReplacement=False, fraction=LR_TRAIN_FRACTION, seed=SEED + 1)
        .drop("pu_month")
        .cache()
    )
    n_train, n_test, n_lr = train.count(), test.count(), lr_train.count()
    print(f"[train] train={n_train:,} test={n_test:,} lr_train={n_lr:,}")
    metrics["dataset_sizes"] = {"train_rows": n_train, "test_rows": n_test, "lr_train_rows": n_lr}

    # ---------- Baseline: LinearRegression ----------
    lr_pipe = Pipeline(stages=build_preprocess() + [LinearRegression(
        featuresCol="features", labelCol=LABEL, maxIter=LR_PARAMS["maxIter"],
        regParam=LR_PARAMS["regParam"], elasticNetParam=LR_PARAMS["elasticNetParam"],
    )])
    t0 = time.perf_counter()
    lr_model = lr_pipe.fit(lr_train)
    lr_fit_sec = time.perf_counter() - t0
    t0 = time.perf_counter()
    lr_preds = lr_model.transform(test)
    lr_metrics = evaluate(lr_preds)
    lr_infer_sec = time.perf_counter() - t0
    lr_preds.unpersist()
    metrics["linear_regression"] = {
        "metrics": lr_metrics, "train_time_sec": round(lr_fit_sec, 2),
        "inference_time_sec": round(lr_infer_sec, 2),
    }
    print(f"[train] LinearRegression: {lr_metrics}, fit {lr_fit_sec:.1f}s")

    # ---------- Основная модель: GBTRegressor ----------
    gbt = GBTRegressor(
        featuresCol="features", labelCol=LABEL, seed=SEED,
        maxIter=GBT_PARAMS["maxIter"], maxDepth=GBT_PARAMS["maxDepth"],
        stepSize=GBT_PARAMS["stepSize"], minInstancesPerNode=GBT_PARAMS["minInstancesPerNode"],
    )
    gbt_pipe = Pipeline(stages=build_preprocess() + [gbt])
    t0 = time.perf_counter()
    gbt_model = gbt_pipe.fit(train)
    gbt_fit_sec = time.perf_counter() - t0
    print(f"[train] GBT fitted in {gbt_fit_sec:.1f}s")

    t0 = time.perf_counter()
    gbt_preds = gbt_model.transform(test).cache()
    gbt_metrics = evaluate(gbt_preds)  # материализует предсказания
    gbt_infer_sec = time.perf_counter() - t0
    print(f"[train] GBTRegressor: {gbt_metrics}")

    # Сохранение модели в MinIO
    t0 = time.perf_counter()
    gbt_model.write().overwrite().save(MODEL_PATH)
    save_sec = time.perf_counter() - t0
    print(f"[train] model saved to {MODEL_PATH} in {save_sec:.1f}s")

    metrics["gbt"] = {
        "metrics": gbt_metrics,
        "train_time_sec": round(gbt_fit_sec, 2),
        "inference_time_sec": round(gbt_infer_sec, 2),
        "save_time_sec": round(save_sec, 2),
        "model_path": MODEL_PATH,
        "n_features": int(gbt_model.stages[-1].numFeatures),
    }
    metrics["feature_importance"] = feature_importance_by_column(gbt_model, NUMERIC_COLS, CAT_COLS)
    metrics["improvement_vs_baseline"] = {
        "rmse_reduction_pct": round(
            (1 - gbt_metrics["rmse"] / lr_metrics["rmse"]) * 100, 2
        ) if lr_metrics["rmse"] else None,
        "mae_reduction_pct": round(
            (1 - gbt_metrics["mae"] / lr_metrics["mae"]) * 100, 2
        ) if lr_metrics["mae"] else None,
    }

    # Пример предсказаний для визуализации (actual vs predicted, остатки)
    pred_sample = (
        gbt_preds.withColumnRenamed("PU_Borough_str", "PU_Borough")
        .select(LABEL, "prediction", "trip_distance", "pickup_hour", "PU_Borough")
        .sample(withReplacement=False, fraction=min(1.0, 3000 / max(n_test, 1)), seed=7)
        .limit(3000)
        .toPandas()
    )
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    pred_sample.to_csv(ARTIFACTS_DIR / "predictions_sample.csv", index=False)

    # 5 примеров работоспособности модели (инференс на конкретных поездках)
    examples = (
        test.limit(5)
        .pipe(lambda d: gbt_model.transform(d))
        .withColumnRenamed("PU_Borough_str", "PU_Borough")
        .withColumnRenamed("DO_Borough_str", "DO_Borough")
        .select(LABEL, "prediction", "trip_distance", "pickup_hour", "PU_Borough", "DO_Borough")
        .toPandas()
    )
    examples["prediction"] = examples["prediction"].round(2)
    examples["duration_min"] = examples["duration_min"].round(2)
    metrics["inference_examples"] = examples.to_dict(orient="records")

    upload_json(metrics, BUCKET_REPORTS, "metrics/metrics_train.json", ARTIFACTS_DIR / "metrics_train.json")
    spark.stop()


if __name__ == "__main__":
    sys.exit(main())
