"""Конфигурация проекта. Все секреты берутся из переменных окружения / .env."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Минимальный загрузчик .env без внешних зависимостей."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


_load_dotenv(ROOT / ".env")

# --- S3 / MinIO (локальный аналог Yandex Object Storage) ---
S3_ENDPOINT = os.getenv("S3_ENDPOINT", "http://localhost:9000")
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY", "")
S3_SECRET_KEY = os.getenv("S3_SECRET_KEY", "")

BUCKET_RAW = "raw"
BUCKET_LAKE = "lake"
BUCKET_MODELS = "models"
BUCKET_REPORTS = "reports"
BUCKETS = [BUCKET_RAW, BUCKET_LAKE, BUCKET_MODELS, BUCKET_REPORTS]

# --- Данные ---
DATA_YEAR = int(os.getenv("DATA_YEAR", "2024"))
TLC_BASE_URL = "https://d37ci6vzurychx.cloudfront.net"
ZONE_LOOKUP_URL = f"{TLC_BASE_URL}/misc/taxi_zone_lookup.csv"
# Зеркало официальных parquet-файлов TLC (то же содержимое) на HuggingFace:
# используется как основной источник, т.к. CloudFront TLC нестабильно отдаёт
# крупные файлы в этой сети. При недоступности — fallback на официальный URL.
HF_MIRROR_BASE = ("https://huggingface.co/datasets/dknoxon/nyc-tlc-yellow-2024-25/"
                  "resolve/main/year={year}/month={month:02d}")

# --- Spark (локальный одноузловой кластер) ---
SPARK_LOCAL_CORES = int(os.getenv("SPARK_LOCAL_CORES", "4"))
SPARK_DRIVER_MEMORY = os.getenv("SPARK_DRIVER_MEMORY", "4g")

# --- Локальные пути ---
DATA_DIR = ROOT / "data" / "raw"
ARTIFACTS_DIR = ROOT / "artifacts"
FIGURES_DIR = ROOT / "report" / "figures"
REPORT_DIR = ROOT / "report"


def s3a_uri(bucket: str, key: str = "") -> str:
    key = key.lstrip("/")
    return f"s3a://{bucket}/{key}" if key else f"s3a://{bucket}"
