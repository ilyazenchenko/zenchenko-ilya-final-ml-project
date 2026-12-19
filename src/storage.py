"""Работа с S3-совместимым объектным хранилищем MinIO через boto3."""
from __future__ import annotations

import json
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from config import (
    BUCKET_MODELS,
    BUCKET_RAW,
    BUCKET_REPORTS,
    BUCKET_LAKE,
    BUCKETS,
    S3_ACCESS_KEY,
    S3_ENDPOINT,
    S3_SECRET_KEY,
)


def get_client():
    if not S3_ACCESS_KEY or not S3_SECRET_KEY:
        raise RuntimeError(
            "S3_ACCESS_KEY / S3_SECRET_KEY не заданы. Скопируйте .env.example в .env"
        )
    return boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=S3_ACCESS_KEY,
        aws_secret_access_key=S3_SECRET_KEY,
        region_name="us-east-1",
    )


def ensure_buckets() -> None:
    client = get_client()
    existing = {b["Name"] for b in client.list_buckets().get("Buckets", [])}
    for bucket in BUCKETS:
        if bucket not in existing:
            client.create_bucket(Bucket=bucket)
            print(f"[storage] created bucket s3://{bucket}")


def upload_file(local_path: Path, bucket: str, key: str) -> None:
    client = get_client()
    size_mb = local_path.stat().st_size / 1024 / 1024
    client.upload_file(str(local_path), bucket, key)
    print(f"[storage] uploaded {local_path.name} -> s3://{bucket}/{key} ({size_mb:.1f} MB)")


def upload_json(obj: dict, bucket: str, key: str, local_path: Path | None = None) -> None:
    payload = json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode("utf-8")
    get_client().put_object(Bucket=bucket, Key=key, Body=payload)
    if local_path is not None:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_text(payload.decode("utf-8"), encoding="utf-8")
    print(f"[storage] uploaded json -> s3://{bucket}/{key}")


def download_file(bucket: str, key: str, local_path: Path) -> None:
    local_path.parent.mkdir(parents=True, exist_ok=True)
    get_client().download_file(bucket, key, str(local_path))


def bucket_size_bytes(bucket: str, prefix: str = "") -> int:
    client = get_client()
    total = 0
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            total += obj["Size"]
    return total


def bucket_object_count(bucket: str, prefix: str = "") -> int:
    client = get_client()
    count = 0
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        count += len(page.get("Contents", []))
    return count


def object_exists(bucket: str, key: str) -> bool:
    try:
        get_client().head_object(Bucket=bucket, Key=key)
        return True
    except ClientError:
        return False
