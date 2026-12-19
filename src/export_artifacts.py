"""Экспорт артефактов модели и листинга бакетов из MinIO в локальный artifacts/.

Выполняется перед остановкой и удалением контейнеров MinIO: модель и метаданные
остаются в репозитории/на Яндекс.Диске как артефакты проекта.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from config import ARTIFACTS_DIR, BUCKET_MODELS, BUCKET_LAKE, BUCKET_RAW, BUCKET_REPORTS, BUCKETS, s3a_uri
from storage import bucket_object_count, bucket_size_bytes, download_file, get_client


def main() -> None:
    client = get_client()
    export_dir = ARTIFACTS_DIR / "model_export"
    export_dir.mkdir(parents=True, exist_ok=True)

    listing: dict[str, dict] = {}
    for bucket in BUCKETS:
        paginator = client.get_paginator("list_objects_v2")
        objs = []
        for page in paginator.paginate(Bucket=bucket):
            for o in page.get("Contents", []):
                objs.append({"key": o["Key"], "size": o["Size"]})
        listing[bucket] = {
            "objects": len(objs),
            "size_mb": round(bucket_size_bytes(bucket) / 1e6, 2),
            "sample_keys": [o["key"] for o in objs[:20]],
        }
        print(f"[export] s3://{bucket}: {listing[bucket]['objects']} объектов, {listing[bucket]['size_mb']} МБ")

    # Скачиваем файлы модели (Spark ML model = directory с metadata/ и data/)
    paginator = client.get_paginator("list_objects_v2")
    n = 0
    for page in paginator.paginate(Bucket=BUCKET_MODELS):
        for o in page.get("Contents", []):
            if o["Key"].endswith("/"):
                continue
            dest = export_dir / o["Key"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            download_file(BUCKET_MODELS, o["Key"], dest)
            n += 1
    print(f"[export] model files downloaded: {n} -> {export_dir}")

    (ARTIFACTS_DIR / "bucket_listing.json").write_text(
        json.dumps(listing, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[export] listing saved -> {ARTIFACTS_DIR / 'bucket_listing.json'}")


if __name__ == "__main__":
    sys.exit(main())
