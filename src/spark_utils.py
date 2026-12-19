"""Создание локальной Spark-сессии с доступом к MinIO через S3A."""
from __future__ import annotations

import os

from pyspark.sql import SparkSession

from config import (
    S3_ACCESS_KEY,
    S3_ENDPOINT,
    S3_SECRET_KEY,
    SPARK_DRIVER_MEMORY,
    SPARK_LOCAL_CORES,
)

# hadoop-aws 3.3.4 совместим с Hadoop-клиентом, который поставляется с PySpark 3.5.x
S3_PACKAGES = "org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.12.262"


def build_spark(app_name: str, ui_enabled: bool = False) -> SparkSession:
    builder = (
        SparkSession.builder.appName(app_name)
        .master(f"local[{SPARK_LOCAL_CORES}]")
        .config("spark.driver.memory", SPARK_DRIVER_MEMORY)
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.sql.adaptive.enabled", "true")
        .config("spark.sql.adaptive.coalescePartitions.enabled", "true")
        .config("spark.serializer", "org.apache.spark.serializer.KryoSerializer")
        .config("spark.jars.packages", S3_PACKAGES)
        .config("spark.jars.ivy", os.path.expanduser("~/.ivy2"))
        # --- S3A -> MinIO ---
        .config("spark.hadoop.fs.s3a.endpoint", S3_ENDPOINT)
        .config("spark.hadoop.fs.s3a.access.key", S3_ACCESS_KEY)
        .config("spark.hadoop.fs.s3a.secret.key", S3_SECRET_KEY)
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
        .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
        .config("spark.hadoop.fs.s3a.aws.credentials.provider",
                "org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider")
        .config("spark.ui.enabled", "true" if ui_enabled else "false")
    )
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark
