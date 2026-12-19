"""Этап 1: скачивание сырых данных NYC TLC и загрузка их в MinIO (бакет raw).

Источник: NYC Taxi & Limousine Commission Trip Record Data.
TLC с 2022 года публикует данные только в Parquet (CSV-ссылки отдают 403),
поэтому сырой слой (bronze) хранится в исходном Parquet, а смена типа файлов
выполняется на этапе ETL: Parquet -> ORC (см. etl.py).
"""
from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from config import (
    BUCKET_RAW,
    DATA_DIR,
    DATA_YEAR,
    HF_MIRROR_BASE,
    TLC_BASE_URL,
    ZONE_LOOKUP_URL,
)
from storage import ensure_buckets, upload_file

TRIP_URL = TLC_BASE_URL + "/trip-data/yellow_tripdata_{year}-{month:02d}.parquet"
HF_URL = HF_MIRROR_BASE + "/yellow_tripdata_{year}-{month:02d}.parquet"


def _is_valid_parquet(path: Path) -> bool:
    if not path.exists() or path.stat().st_size < 1_000_000:
        return False
    with open(path, "rb") as f:
        return f.read(4) == b"PAR1"


def _download(urls: list[str], dest: Path, validate=None, min_bytes: int = 1000) -> Path:
    if dest.exists() and dest.stat().st_size >= min_bytes and (validate is None or validate(dest)):
        print(f"[download] skip existing {dest.name} ({dest.stat().st_size/1e6:.1f} MB)")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    last_exc: Exception | None = None
    for attempt in range(1, 4):
        for url in urls:
            try:
                with requests.get(url, stream=True, timeout=(15, 60)) as r:
                    if r.status_code != 200:
                        raise RuntimeError(f"HTTP {r.status_code} for {url}")
                    expected = int(r.headers.get("content-length", 0))
                    written = 0
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1 << 20):
                            if chunk:
                                f.write(chunk)
                                written += len(chunk)
                    if expected and written < expected:
                        raise RuntimeError(f"incomplete download {written}/{expected}")
                tmp.replace(dest)
                if validate is not None and not validate(dest):
                    raise RuntimeError("validation failed (bad parquet)")
                print(f"[download] {dest.name} ({dest.stat().st_size/1e6:.1f} MB) <- {url.split('/')[2]}")
                return dest
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                print(f"[download] attempt {attempt} failed ({dest.name}): {exc}")
                tmp.unlink(missing_ok=True)
        time.sleep(2 * attempt)
    raise RuntimeError(f"Не удалось скачать {dest.name}: {last_exc}")


def main() -> None:
    ensure_buckets()
    data_dir: Path = DATA_DIR
    files: list[Path] = []

    jobs = []
    for m in range(1, 13):
        urls = [
            HF_URL.format(year=DATA_YEAR, month=m),
            TRIP_URL.format(year=DATA_YEAR, month=m),
        ]
        jobs.append((urls, data_dir / f"yellow_tripdata_{DATA_YEAR}-{m:02d}.parquet", _is_valid_parquet))
    jobs.append(([ZONE_LOOKUP_URL], data_dir / "taxi_zone_lookup.csv", None))

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=3) as pool:
        files = list(pool.map(lambda job: _download(*job), jobs))
    print(f"[download] all files downloaded in {time.perf_counter() - t0:.1f}s")

    trips = [f for f in files if f.name.startswith("yellow_tripdata_")]
    total_mb = sum(f.stat().st_size for f in trips) / 1e6
    print(f"[download] trips: {len(trips)} files, {total_mb:.1f} MB total")

    for f in trips:
        upload_file(f, BUCKET_RAW, f"trips/{f.name}")
    upload_file(data_dir / "taxi_zone_lookup.csv", BUCKET_RAW, "lookup/taxi_zone_lookup.csv")


if __name__ == "__main__":
    sys.exit(main())
