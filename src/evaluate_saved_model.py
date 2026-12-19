"""Оценка уже сохранённой модели из MinIO (s3://models/gbt_duration_regressor)
и сборка artifacts/metrics_train.json (используется, если обучение уже выполнено).
"""
from __future__ import annotations

import sys
import time

from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.regression import LinearRegression
from pyspark.sql import functions as F

from config import ARTIFACTS_DIR, BUCKET_MODELS, BUCKET_REPORTS, s3a_uri
from spark_utils import build_spark
from storage import upload_json
from train import (
    CAT_COLS, EVAL_SAMPLE_FRACTION, GBT_PARAMS, LABEL, LR_PARAMS, LR_TRAIN_FRACTION,
    MODEL_PATH, NUMERIC_COLS, SEED, SILVER_PATH, TRAIN_SAMPLE_FRACTION,
    build_preprocess, evaluate, feature_importance_by_column,
)

# Значения, зафиксированные в логе обучения (artifacts_train.log)
GBT_FIT_SEC = 472.4
GBT_SAVE_SEC = 7.2


def main() -> None:
    spark = build_spark("nyc-taxi-eval-saved", ui_enabled=False)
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

    train_cnt = df.filter(F.col("pu_month").between(1, 9)).sample(
        False, TRAIN_SAMPLE_FRACTION, seed=SEED).count()
    test = df.filter(F.col("pu_month") == 12).sample(
        False, EVAL_SAMPLE_FRACTION, seed=SEED).drop("pu_month").cache()
    n_test = test.count()
    metrics["dataset_sizes"] = {
        "train_rows": train_cnt, "test_rows": n_test,
        "lr_train_rows": df.filter(F.col("pu_month").between(1, 9)).sample(
            False, LR_TRAIN_FRACTION, seed=SEED + 1).count(),
    }

    # Baseline LR (быстрое повторное обучение для метрик)
    lr_train = df.filter(F.col("pu_month").between(1, 9)).sample(
        False, LR_TRAIN_FRACTION, seed=SEED + 1).drop("pu_month").cache()
    lr_pipe = Pipeline(stages=build_preprocess() + [LinearRegression(
        featuresCol="features", labelCol=LABEL, maxIter=LR_PARAMS["maxIter"],
        regParam=LR_PARAMS["regParam"], elasticNetParam=LR_PARAMS["elasticNetParam"],
    )])
    t0 = time.perf_counter()
    lr_model = lr_pipe.fit(lr_train)
    lr_fit = time.perf_counter() - t0
    t0 = time.perf_counter()
    lr_metrics = evaluate(lr_model.transform(test))
    lr_infer = time.perf_counter() - t0
    metrics["linear_regression"] = {
        "metrics": lr_metrics, "train_time_sec": round(lr_fit, 2),
        "inference_time_sec": round(lr_infer, 2),
    }
    print(f"[eval] LR: {lr_metrics}, fit {lr_fit:.1f}s")

    # GBT из сохранённой модели в MinIO
    gbt_model = PipelineModel.load(MODEL_PATH)
    t0 = time.perf_counter()
    gbt_preds = gbt_model.transform(test).cache()
    gbt_metrics = evaluate(gbt_preds)  # материализует предсказания
    gbt_infer = time.perf_counter() - t0
    print(f"[eval] GBT (saved model): {gbt_metrics}, inference {gbt_infer:.1f}s")

    metrics["gbt"] = {
        "metrics": gbt_metrics,
        "train_time_sec": GBT_FIT_SEC,
        "inference_time_sec": round(gbt_infer, 2),
        "save_time_sec": GBT_SAVE_SEC,
        "model_path": MODEL_PATH,
        "n_features": int(gbt_model.stages[-1].numFeatures),
    }
    metrics["feature_importance"] = feature_importance_by_column(gbt_model, NUMERIC_COLS, CAT_COLS)
    metrics["improvement_vs_baseline"] = {
        "rmse_reduction_pct": round((1 - gbt_metrics["rmse"] / lr_metrics["rmse"]) * 100, 2),
        "mae_reduction_pct": round((1 - gbt_metrics["mae"] / lr_metrics["mae"]) * 100, 2),
    }

    pred_sample = (
        gbt_preds.withColumnRenamed("PU_Borough_str", "PU_Borough")
        .select(LABEL, "prediction", "trip_distance", "pickup_hour", "PU_Borough")
        .sample(withReplacement=False, fraction=min(1.0, 3000 / max(n_test, 1)), seed=7)
        .limit(3000)
        .toPandas()
    )
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    pred_sample.to_csv(ARTIFACTS_DIR / "predictions_sample.csv", index=False)

    examples = (
        gbt_model.transform(test.limit(5))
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
