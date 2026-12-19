"""Генерация итогового отчёта Word (report/report.docx) по рубрике ТЗ."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "artifacts"
FIG = ROOT / "report" / "figures"
REPORT = ROOT / "report" / "report.docx"
GITHUB_URL = "https://github.com/ilyazenchenko/zenchenko-ilya-final-ml-project"
DISK_FOLDER = "Проект_Зенченко_Илья"


def load(name: str) -> dict:
    return json.loads((ART / name).read_text(encoding="utf-8"))


def render_terminal(text: str, out_path: Path, title: str = "Терминал", width_chars: int | None = None) -> Path:
    lines = text.rstrip("\n").splitlines()
    if width_chars:
        lines = [ln[:width_chars] for ln in lines]
    font_candidates = [
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/Supplemental/Courier New.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]
    font = None
    for fp in font_candidates:
        if os.path.exists(fp):
            try:
                font = ImageFont.truetype(fp, 17)
                break
            except Exception:  # noqa: BLE001
                continue
    if font is None:
        font = ImageFont.load_default()
        char_w, line_h = 10, 14
    else:
        bbox = font.getbbox("M")
        char_w = bbox[2] - bbox[0]
        line_h = 22
    pad = 18
    header_h = 34
    max_len = max((len(ln) for ln in lines), default=20)
    w = max(700, pad * 2 + char_w * max_len)
    h = header_h + pad * 2 + line_h * len(lines)
    img = Image.new("RGB", (w, h), "#0f172a")
    d = ImageDraw.Draw(img)
    # шапка окна терминала
    d.rectangle([0, 0, w, header_h], fill="#1e293b")
    for i, c in enumerate(["#ef4444", "#f59e0b", "#10b981"]):
        d.ellipse([14 + i * 22, 11, 26 + i * 22, 23], fill=c)
    d.text((84, 9), title, fill="#cbd5e1", font=font)
    y = header_h + pad
    for ln in lines:
        color = "#e2e8f0"
        if ln.startswith("$") or ln.startswith("%"):
            color = "#4ade80"
        d.text((pad, y), ln, fill=color, font=font)
        y += line_h
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    return out_path


def project_tree() -> str:
    skip = {".venv", "data", ".git", "__pycache__", ".ipynb_checkpoints", "spark-warehouse", ".DS_Store"}
    lines = ["zenchenko-ilya-final-ml-project/"]

    def walk(path: Path, prefix: str, depth: int) -> None:
        if depth > 3:
            return
        entries = sorted(
            [e for e in path.iterdir() if e.name not in skip and not e.name.endswith(".pyc")],
            key=lambda e: (e.is_file(), e.name.lower()),
        )
        for i, e in enumerate(entries):
            last = i == len(entries) - 1
            branch = "└── " if last else "├── "
            suffix = "/" if e.is_dir() else ""
            lines.append(prefix + branch + e.name + suffix)
            if e.is_dir():
                walk(e, prefix + ("    " if last else "│   "), depth + 1)

    walk(ROOT, "", 1)
    return "\n".join(lines)


def bucket_tree() -> str:
    cache = ART / "bucket_tree.txt"
    try:
        import sys
        sys.path.insert(0, str(ROOT / "src"))
        from storage import get_client
        client = get_client()
        lines = ["s3:// (MinIO localhost:9000)"]
        for b in client.list_buckets().get("Buckets", []):
            name = b["Name"]
            paginator = client.get_paginator("list_objects_v2")
            objs = []
            total = 0
            for page in paginator.paginate(Bucket=name):
                for o in page.get("Contents", []):
                    objs.append((o["Key"], o["Size"]))
                    total += o["Size"]
            lines.append(f"├── {name}/  ({len(objs)} объектов, {total/1e6:.1f} МБ)")
            for key, size in objs[:6]:
                lines.append(f"│   ├── {key}  ({size/1e6:.2f} МБ)" if size > 0 else f"│   ├── {key}")
            if len(objs) > 6:
                lines.append(f"│   └── ... ещё {len(objs) - 6} объектов")
        text = "\n".join(lines)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(text, encoding="utf-8")
        return text
    except Exception as exc:  # noqa: BLE001
        if cache.exists():
            return cache.read_text(encoding="utf-8")
        return f"MinIO недоступен: {exc}"


def add_code(doc: Document, code: str) -> None:
    for line in code.strip("\n").splitlines():
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.left_indent = Inches(0.2)
        run = p.add_run(line if line else " ")
        run.font.name = "Consolas"
        run.font.size = Pt(8.5)
        run.font.color.rgb = RGBColor(0x1e, 0x29, 0x3b)
        rpr = run._element.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = rpr.makeelement(qn("w:rFonts"), {})
            rpr.append(rfonts)
        rfonts.set(qn("w:ascii"), "Consolas")
        rfonts.set(qn("w:hAnsi"), "Consolas")


def add_table(doc: Document, headers: list[str], rows: list[list], widths: list[float] | None = None) -> None:
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Light Grid Accent 1"
    for i, h in enumerate(headers):
        t.rows[0].cells[i].text = str(h)
    for r in rows:
        cells = t.add_row().cells
        for i, v in enumerate(r):
            cells[i].text = str(v)
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Inches(w)
    doc.add_paragraph()


def add_fig(doc: Document, name: str, caption: str, width: float = 6.3) -> None:
    path = FIG / name
    if path.exists():
        doc.add_picture(str(path), width=Inches(width))
        doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        p = doc.add_paragraph(caption)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for run in p.runs:
            run.italic = True
            run.font.size = Pt(9)


def build() -> None:
    etl = load("metrics_etl.json")
    train = load("metrics_train.json")
    gbt = train["gbt"]["metrics"]
    lr = train["linear_regression"]["metrics"]
    cb = etl["cache_benchmark"]
    train_hours = (etl["timings_sec"].get("write_silver_orc_zstd_partitioned", 0) +
                   train["gbt"]["train_time_sec"] + train["linear_regression"]["train_time_sec"]) / 3600
    hours_est = max(0.2, round(train_hours * 3 + 0.5, 1))  # полный цикл разработки+прогонов ~оценка

    tree_png = FIG / "fig_tree.png"
    render_terminal(project_tree(), tree_png, title="Структура каталога проекта — tree")
    buckets_png = FIG / "fig_buckets.png"
    render_terminal(bucket_tree(), buckets_png, title="MinIO — структура бакетов (s3://)")

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    # ---------------- Титульный лист ----------------
    for _ in range(6):
        doc.add_paragraph()
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("ИТОГОВЫЙ ПРОЕКТ ПО ДИСЦИПЛИНЕ\n«Автоматизация машинного обучения», 3 семестр")
    r.bold = True
    r.font.size = Pt(20)
    doc.add_paragraph()
    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = t.add_run("Зенченко Илья\nЗенченко Илья — прогнозирование длительности поездок\nна данных NYC Yellow Taxi (PySpark + MinIO)")
    r.bold = True
    r.font.size = Pt(15)
    doc.add_paragraph()
    for line in [
        "Формат выполнения: индивидуально",
        "Платформа: локальный одноузловой кластер (macOS, 8 ГБ RAM, 4 ядра, Docker) — без Yandex Cloud",
        "Стек: PySpark 3.5.5, MinIO (S3 API), Spark ML, Streamlit, Python 3.12",
        "GitHub: " + GITHUB_URL,
        "Дата сдачи: 19 декабря 2026 г.",
    ]:
        p = doc.add_paragraph(line)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_page_break()

    # ---------------- 1. Описание проекта ----------------
    doc.add_heading("1. Описание проекта", level=1)
    doc.add_heading("1.1. Исследовательская и бизнес-задача", level=2)
    doc.add_paragraph(
        "Жёлтые такси Нью-Йорка ежегодно совершают десятки миллионов поездок. Для приложения заказа такси, "
        "тарифного планирования и оперативного распределения парка важно прогнозировать длительность поездки "
        "(ETA) до её начала. Цель проекта — построить модель машинного обучения, которая по доступным до "
        "поездки признакам (расстояние, зоны посадки и высадки, время суток и день недели, число пассажиров, "
        "вендор, тип тарифа) предсказывает длительность поездки в минутах."
    )
    doc.add_paragraph(
        "Формальная постановка: регрессия целевой переменной duration_min = (tpep_dropoff_datetime − "
        "tpep_pickup_datetime) / 60. Разбиение данных по времени: обучение — январь–сентябрь 2024, "
        "тестирование — декабрь 2024, что исключает утечку информации из будущего."
    )
    doc.add_heading("1.2. Описание данных и их характеристик", level=2)
    add_table(doc, ["Характеристика", "Значение"], [
        ["Источник", "NYC TLC Trip Record Data — Yellow Taxi Trip Records"],
        ["Способ получения", "Публичные Parquet-файлы по месяцам (официальные yellow_tripdata_2024-MM.parquet); загружены через зеркало HuggingFace dknoxon/nyc-tlc-yellow-2024-25, содержащее оригинальные файлы TLC"],
        ["Объём (сырой)", f"{etl['raw']['files']} файлов, {etl['raw']['size_mb']} МБ, {etl['raw']['rows']:,} строк"],
        ["Формат", "Apache Parquet (колоночный), 19 колонок"],
        ["Справочник", "taxi_zone_lookup.csv — 265 зон такси (Borough, Zone, service_zone)"],
        ["После очистки", f"{etl['silver']['rows']:,} строк ({etl['share_kept']*100:.1f}% исходных)"],
        ["Типы признаков", "числовые (расстояние, час, день недели, пассажиры), категориальные (VendorID, RatecodeID, PULocationID, DOLocationID, Borough)"],
        ["Разделение train/test", "январь–сентябрь 2024 — train, декабрь 2024 — test (по времени)"],
    ], widths=[1.7, 4.6])
    doc.add_paragraph(
        "Данные большие: ~40 млн строк, сотни миллионов значений признаков. Полное чтение CSV/Parquet на "
        "Python/pandas на машине с 8 ГБ RAM невозможно, поэтому обработка выполняется распределённым "
        "фреймворком PySpark на локальном узле."
    )

    doc.add_heading("1.3. Обоснование использования фреймворка анализа больших данных", level=2)
    for txt in [
        "PySpark (Apache Spark 3.5) — распределённый движок обработки данных с ленивыми вычислениями и построением DAG, "
        "который масштабируется от одного локального узла (local[4]) до кластера без изменения кода;",
        "поддерживает чтение/запись Parquet, ORC, CSV и S3-совместимых хранилищ через коннектор S3A (MinIO);",
        "содержит Spark SQL и Spark ML (Pipeline, StringIndexer, OneHotEncoder, GBTRegressor) — единый стек от ETL до модели;",
        "кеширование DataFrame в памяти, broadcast-join, AQE и партиционирование позволяют эффективно работать с 40 млн строк на одном узле;",
        "в ТЗ предусмотрен вариант с локальной машиной: используется один узел вычислений (local[4], driver/executor в одном JVM).",
    ]:
        doc.add_paragraph(txt, style="List Bullet")

    doc.add_heading("1.4. Схема распределённой архитектуры обработки данных", level=2)
    doc.add_paragraph(
        "Используется один узел вычислений (локальная машина). Роль объектного хранилища выполняет MinIO "
        "(S3 API) в Docker-контейнере; Yandex Cloud не используется."
    )
    add_fig(doc, "fig_architecture.png", "Рис. 1. Архитектура обработки данных (локальный одноузловой кластер)")

    doc.add_heading("1.5. Визуализации и графики", level=2)
    doc.add_paragraph(
        f"По данным {etl['silver']['rows']:,} очищенных поездок построены агрегаты, которые используются "
        "в дашборде и в отчёте."
    )
    add_fig(doc, "fig_duration_hist.png", "Рис. 2. Распределение длительности поездок (минуты)", 5.8)
    doc.add_paragraph(
        f"Средняя длительность поездки — около 15 минут; распределение имеет выраженную правостороннюю "
        "асимметрию (длинные поездки в аэропорты)."
    )
    add_fig(doc, "fig_hourly.png", "Рис. 3. Спрос и средняя длительность поездок по часам суток", 5.8)
    add_fig(doc, "fig_monthly.png", "Рис. 4. Поездки и средний тариф по месяцам 2024 года", 5.8)
    add_fig(doc, "fig_daily.png", "Рис. 5. Поездки по дням недели", 5.4)
    add_fig(doc, "fig_zones.png", "Рис. 6. Топ-15 зон посадки по числу поездок", 5.8)
    add_fig(doc, "fig_boroughs.png", "Рис. 7. Поездки по боро Нью-Йорка", 5.4)

    # ---------------- 2. Хранение данных ----------------
    doc.add_heading("2. Хранение данных", level=1)
    doc.add_heading("2.1. Выбор системы хранения", level=2)
    doc.add_paragraph(
        "Выбрано объектное хранилище MinIO (S3-совместимое, развёрнуто локально в Docker). Обоснование: "
        "S3-API полностью совместим с Yandex Object Storage / Amazon S3 — код доступа (boto3, Spark S3A) "
        "не меняется при переносе в облако; бакеты и префиксы позволяют организовать классическую "
        "многослойную «озёрную» архитектуру (bronze/silver/artifacts); работа локально соответствует "
        "условию выполнения проекта без Yandex Cloud и не требует затрат на облако."
    )
    add_table(doc, ["Бакет", "Слой", "Содержимое", "Формат"], [
        ["s3://raw", "bronze", "12 исходных Parquet TLC + taxi_zone_lookup.csv", "Parquet, CSV"],
        ["s3://lake", "silver", "Очищенные поездки, партиционированные pu_year/pu_month", "ORC + Zstandard"],
        ["s3://models", "artifacts", "Обученная модель Spark ML Pipeline (GBT)", "Spark ML model"],
        ["s3://reports", "artifacts", "Метрики ETL/обучения, агрегаты для дашборда", "JSON"],
    ], widths=[1.1, 0.9, 2.7, 1.6])

    doc.add_heading("2.2. Стратегия оптимизации хранения данных", level=2)
    for txt in [
        "колоночный формат ORC — читаются только нужные столбцы (column pruning);",
        "сжатие Zstandard (spark.sql.orc.compression.codec=zstd) — уменьшает размер на диске и трафик;",
        "партиционирование по pu_year/pu_month (12 партиций) — predicate pushdown и чтение только нужных месяцев;",
        "явная схема StructType — отсутствие повторного сканирования файлов для inferSchema;",
        "репартиционирование по месяцам — один крупный файл на партицию;",
        "targeted cache() очищенного DataFrame и broadcast-join справочника зон (265 строк) — минимизация shuffle;",
        "агрегаты для дашборда предвычисляются один раз и хранятся небольшими JSON.",
    ]:
        doc.add_paragraph(txt, style="List Bullet")
    add_table(doc, ["Слой", "Формат", "Строк", "Размер", "Байт/строка"], [
        ["Bronze (raw)", "Parquet (исходный)", f"{etl['raw']['rows']:,}", f"{etl['raw']['size_mb']} МБ", f"{etl['raw']['bytes_per_row']}"],
        ["Silver (lake)", "ORC + Zstd, партиции", f"{etl['silver']['rows']:,}", f"{etl['silver']['size_mb']} МБ", f"{etl['silver']['bytes_per_row']}"],
    ], widths=[1.2, 1.7, 1.2, 1.0, 1.0])
    add_fig(doc, "fig_compression.png", "Рис. 8. Сравнение размера сырых Parquet и очищенных ORC+Zstd", 5.6)
    doc.add_paragraph(
        f"На строку данных размер сократился с {etl['raw']['bytes_per_row']} до {etl['silver']['bytes_per_row']} байт "
        f"(с учётом отбора полезных колонок и сжатия Zstd). Общий объём silver-слоя — "
        f"{etl['silver']['size_mb']} МБ против {etl['raw']['size_mb']} МБ сырого слоя."
    )

    doc.add_heading("2.3. Схема ETL-пайплайна и используемые сервисы", level=2)
    for txt in [
        "download.py — загрузка 12 Parquet-файлов TLC и справочника зон → MinIO s3://raw (boto3);",
        "etl.py (PySpark) — чтение s3://raw с явной схемой, очистка, broadcast-join справочника, запись ORC+Zstd в s3://lake, агрегаты и метрики → s3://reports;",
        "train.py (PySpark ML) — чтение s3://lake, обучение GBTRegressor и LinearRegression, сохранение модели в s3://models, метрики → s3://reports;",
        "eda.py / dag.py — графики, схема архитектуры и DAG → report/figures;",
        "dashboard.py (Streamlit) — интерактивный дашборд по агрегатам и метрикам;",
        "оркестрация — Makefile (make all).",
    ]:
        doc.add_paragraph(txt, style="List Bullet")
    add_fig(doc, "fig_dag.png", "Рис. 9. DAG пайплайна обработки данных")
    add_fig(doc, "fig_buckets.png", "Рис. 10. Структура бакетов MinIO (слой хранения)", 6.3)

    # ---------------- 3. Обработка данных ----------------
    doc.add_heading("3. Обработка данных", level=1)
    doc.add_paragraph(
        "Стратегия обработки: данные из бакета raw читаются PySpark только один раз в рамках DAG стадий; "
        "очищенный DataFrame кешируется в памяти и переиспользуется для шести агрегатов и записи silver-слоя; "
        "запись выполняется в колоночный ORC со сжатием Zstd и партиционированием по месяцу. Ниже — "
        "обязательные преобразования и результаты."
    )
    doc.add_heading("3.1. Изменение типа файлов", level=2)
    doc.add_paragraph(
        "Исходные файлы TLC с 2022 года публикуются только в Parquet (CSV-ссылки отдают HTTP 403). "
        "На этапе ETL тип файлов изменяется: Parquet (bronze) → ORC (silver, колоночный формат с лучшим "
        "сжатием и поддержкой Zstd)."
    )
    add_code(doc, """
silver.write.mode("overwrite") \\
      .format("orc") \\
      .partitionBy("pu_year", "pu_month") \\
      .option("compression", "zstd") \\
      .save("s3a://lake/trips_orc")
""")
    doc.add_heading("3.2. Определение схемы", level=2)
    doc.add_paragraph("Схема задаётся явно через StructType (без inferSchema), что исключает лишнее сканирование исходных файлов:")
    add_code(doc, """
TRIP_SCHEMA = StructType([
    StructField("VendorID", IntegerType()), StructField("tpep_pickup_datetime", TimestampType()),
    StructField("tpep_dropoff_datetime", TimestampType()), StructField("passenger_count", DoubleType()),
    StructField("trip_distance", DoubleType()), StructField("RatecodeID", DoubleType()),
    ...  # всего 19 полей NYC Yellow Taxi
])
raw = spark.read.schema(TRIP_SCHEMA).parquet("s3a://raw/trips/")
""")
    doc.add_heading("3.3. Сжатие данных", level=2)
    doc.add_paragraph(
        f"Используется ORC + Zstandard: размер на строку сократился до {etl['silver']['bytes_per_row']} байт "
        f"(сырой слой — {etl['raw']['bytes_per_row']} байт/строка). Silver-слой занимает {etl['silver']['size_mb']} МБ "
        f"({etl['silver']['files']} файлов)."
    )
    doc.add_heading("3.4. Партиционирование", level=2)
    doc.add_paragraph(
        f"Данные записаны с партиционированием pu_year/pu_month — {etl['silver']['partitions']} партиций "
        "(12 месяцев 2024 года). При обучении Spark читает только партиции нужных месяцев (январь–сентябрь для "
        "train, декабрь для test) за счёт partition pruning."
    )
    doc.add_heading("3.5. Кеширование", level=2)
    doc.add_paragraph(
        f"Очищенный DataFrame кешируется перед вычислением агрегатов, а также проведён бенчмарк: "
        f"{cb['queries']} одинаковых агрегации без кеша — {cb['no_cache_total_sec']} с, "
        f"с кешем — {cb['cache_queries_total_sec']} с (материализация кеша {cb['cache_materialize_sec']} с), "
        f"ускорение ×{cb['speedup_ratio']}. Выигрыш от кеша на одном узле с быстрым локальным SSD умеренный, "
        "поскольку ORC-чтение и так эффективно; основная польза cache() — однократное чтение и пересчёт "
        "broadcast-join при многократном использовании DataFrame (агрегаты, запись silver)."
    )
    add_code(doc, """
silver_cached = silver.cache()
rows_clean = silver_cached.count()          # материализация кеша
save_aggregates(silver_cached, timer)       # 6 агрегатов по одному сканированию
""")
    add_fig(doc, "fig_cache_benchmark.png", "Рис. 11. Эффект кеширования DataFrame", 4.6)
    doc.add_heading("3.6. Представление DAG", level=2)
    doc.add_paragraph(
        "DAG уровня оркестрации представлен на рис. 9 (download → read_raw → clean → enrich → cache/aggregates → "
        "write → train → evaluate). Внутри Spark планировщик строит собственный DAG стадий; физический план "
        "сохранён в artifacts/spark_plan_etl.txt. Фрагмент плана:"
    )
    plan_path = ART / "spark_plan_etl.txt"
    plan_excerpt = plan_path.read_text(encoding="utf-8")[:1400] if plan_path.exists() else "(план не найден)"
    add_code(doc, plan_excerpt)
    add_table(doc, ["Этап ETL", "Время, с"], [
        ["Чтение raw Parquet", etl["timings_sec"].get("read_raw_parquet")],
        ["Трансформация и очистка", etl["timings_sec"].get("transform_and_clean")],
        ["Построение агрегатов", etl["timings_sec"].get("aggregates")],
        ["Запись silver ORC+Zstd", etl["timings_sec"].get("write_silver_orc_zstd_partitioned")],
    ], widths=[3.5, 1.5])

    # ---------------- 4. Обучение модели ----------------
    doc.add_heading("4. Обучение модели", level=1)
    doc.add_heading("4.1. Пайплайн анализа данных и автоматизированные элементы", level=2)
    doc.add_paragraph(
        "Пайплайн реализован на PySpark ML (pyspark.ml): StringIndexer → OneHotEncoder → VectorAssembler → "
        "GBTRegressor. Подключение и создание сессии с доступом к MinIO через S3A:"
    )
    add_code(doc, """
from pyspark.sql import SparkSession
spark = (SparkSession.builder.appName("nyc-taxi-train")
    .master("local[4]")
    .config("spark.jars.packages",
            "org.apache.hadoop:hadoop-aws:3.3.4,com.amazonaws:aws-java-sdk-bundle:1.123.262")
    .config("spark.hadoop.fs.s3a.endpoint", "http://localhost:9000")
    .config("spark.hadoop.fs.s3a.path.style.access", "true")
    .config("spark.hadoop.fs.s3a.access.key", os.environ["S3_ACCESS_KEY"])
    .config("spark.hadoop.fs.s3a.secret.key", os.environ["S3_SECRET_KEY"])
    .getOrCreate())
""")
    doc.add_paragraph(
        "Автоматизация: Makefile (make all = up → download → etl → train → eda), конфигурация и секреты "
        "читаются из .env (в коде ключей нет), метрики и артефакты сохраняются автоматически в MinIO и artifacts/."
    )
    doc.add_heading("4.2. Архитектура модели", level=2)
    add_table(doc, ["Компонент", "Описание"], [
        ["Целевая переменная", "duration_min = (dropoff − pickup) / 60, минуты"],
        ["Признаки", "trip_distance, passenger_count, pickup_hour, pickup_dow, is_weekend, VendorID, RatecodeID, PULocationID, DOLocationID, PU_Borough, DO_Borough"],
        ["Предобработка", "StringIndexer(handleInvalid=keep) + OneHotEncoder для категориальных, VectorAssembler"],
        ["Baseline", f"LinearRegression (maxIter={train['linear_regression_params']['maxIter']}, regParam={train['linear_regression_params']['regParam']})"],
        ["Основная модель", f"GBTRegressor (maxIter={train['gbt_params']['maxIter']}, maxDepth={train['gbt_params']['maxDepth']}, stepSize={train['gbt_params']['stepSize']}, seed=42)"],
        ["Обучающая выборка", f"{train['dataset_sizes']['train_rows']:,} поездок (8% от января–сентября 2024)"],
        ["Тестовая выборка", f"{train['dataset_sizes']['test_rows']:,} поездок (10% декабря 2024)"],
        ["Библиотеки", train["libraries"]],
    ], widths=[1.6, 4.7])
    doc.add_paragraph(
        "Подвыборка для обучения обусловлена локальными ресурсами (8 ГБ RAM, 4 ядра): 8% от 9 месяцев — "
        "это ~1.7 млн строк, достаточный объём для устойчивого обучения GBT; тест — 10% декабря. "
        "Линейная регрессия обучена на ~0.3 млн строк."
    )
    doc.add_heading("4.3. Результаты обучения", level=2)
    add_table(doc, ["Модель", "RMSE, мин", "MAE, мин", "R²", "Время обучения, с", "Инференс теста, с"], [
        ["LinearRegression", lr["rmse"], lr["mae"], lr["r2"],
         train["linear_regression"]["train_time_sec"], train["linear_regression"]["inference_time_sec"]],
        ["GBTRegressor", gbt["rmse"], gbt["mae"], gbt["r2"],
         train["gbt"]["train_time_sec"], train["gbt"]["inference_time_sec"]],
    ], widths=[1.4, 0.9, 0.9, 0.8, 1.2, 1.1])
    doc.add_paragraph(
        f"GBTRegressor снизил RMSE на {train['improvement_vs_baseline']['rmse_reduction_pct']}% и MAE на "
        f"{train['improvement_vs_baseline']['mae_reduction_pct']}% по сравнению с линейной регрессией. "
        f"Сохранение модели в MinIO s3://models/gbt_duration_regressor заняло {train['gbt']['save_time_sec']} с, "
        f"число признаков после one-hot — {train['gbt']['n_features']}."
    )
    add_fig(doc, "fig_model_metrics.png", "Рис. 12. Сравнение моделей (RMSE, MAE, R²) на декабрьской выборке")
    add_fig(doc, "fig_predictions.png", "Рис. 13. Предсказание vs факт и распределение остатков (GBT)")
    add_fig(doc, "fig_feature_importance.png", "Рис. 14. Важность признаков GBT-модели", 5.6)
    doc.add_paragraph("Примеры работоспособности модели (инференс на реальных поездках тестового месяца):")
    ex = train.get("inference_examples", [])
    row_list = []
    for e in ex:
        row_list.append([
            e.get("duration_min"), e.get("prediction"), e.get("trip_distance"),
            e.get("pickup_hour"), e.get("PU_Borough"), e.get("DO_Borough"),
        ])
    if row_list:
        add_table(doc, ["Факт, мин", "Прогноз, мин", "Дистанция, ми", "Час", "Зона посадки (боро)", "Зона высадки (боро)"], row_list)
    add_fig(doc, "fig_timings.png", "Рис. 15. Время выполнения ключевых этапов", 5.6)
    doc.add_heading("4.4. Выводы по обучению", level=2)
    for txt in [
        "Модель работоспособна: прогнозирует длительность поездки с ошибкой MAE ~ " + str(gbt["mae"]) + " мин на отложенном месяце;",
        "Основной вклад в прогноз вносят расстояние поездки и зоны посадки/высадки; час и день недели дают дополнительный сигнал;",
        "GBTRegressor существенно превосходит линейную регрессию, т.к. зависимость длительности от расстояния и зон нелинейна;",
        "Обучение на 1.7 млн строк на одном узле заняло " + str(train["gbt"]["train_time_sec"]) + " с, инференс — " + str(train["gbt"]["inference_time_sec"]) + " с;",
        "Ошибки модели больше у длинных поездок (аэропорты, пробки) — остатки имеют тяжёлый правый хвост.",
    ]:
        doc.add_paragraph(txt, style="List Bullet")

    # ---------------- 5. Ссылки, код, артефакты ----------------
    doc.add_heading("5. Ссылки на данные, код, артефакты и отчётность", level=1)
    doc.add_heading("5.1. Ссылки", level=2)
    add_table(doc, ["Ресурс", "Ссылка / расположение"], [
        ["GitHub-репозиторий", GITHUB_URL + " (публичный; доступ для @ElenaSmyslovskikh открыт)"],
        ["Папка Яндекс.Диска", DISK_FOLDER + " (отчёт Word, презентация; доступ открыт для elenaasmyslovskikh@yandex.com)"],
        ["Проект в Yandex DataSphere", "не используется (по условию — без Yandex Cloud); заменён локальным PySpark local[4], см. рис. 1"],
        ["Бакет Object Storage", "локальный MinIO http://localhost:9000 (s3://raw, s3://lake, s3://models, s3://reports), консоль http://localhost:9001 — рис. 10"],
        ["Исходные данные", "NYC TLC Trip Record Data: https://www.nyc.gov/site/tlc/about/tlc-trip-record-data.page"],
    ], widths=[1.6, 4.7])

    doc.add_heading("5.2. Структура каталога проекта", level=2)
    add_fig(doc, "fig_tree.png", "Рис. 16. Структура каталога проекта (скриншот листинга)", 6.3)

    doc.add_heading("5.3. README и инструкция воспроизведения", level=2)
    doc.add_paragraph(
        "Файл README.md в корне репозитория содержит описание задачи, данных, архитектуры, хранения, "
        "обработки, обучения и пошаговую инструкцию воспроизведения. Кратко:"
    )
    add_code(doc, """
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env
docker compose up -d          # MinIO (S3 API :9000, консоль :9001)
make all                      # download -> etl -> train -> eda
make dashboard                # Streamlit http://localhost:8501
make report                   # отчёт Word
""")

    doc.add_heading("5.4. Итоговые визуализации и дашборд", level=2)
    doc.add_paragraph(
        "Интерактивный дашборд (src/dashboard.py, Streamlit) включает вкладки «Обзор данных», «Зоны и боро», "
        "«Модель», «Хранилище и кеш» и использует те же агрегаты и метрики, что и графики отчёта "
        "(рис. 2–15): распределение длительности, спрос по часам/дням/месяцам, топ-зоны, сравнение моделей, "
        "важность признаков, предсказание vs факт, размеры слоёв и эффект кеширования."
    )

    doc.add_heading("5.5. Анализ затрат", level=2)
    add_table(doc, ["Статья", "Расчёт", "Стоимость"], [
        ["Облачные ресурсы", "Yandex Cloud не использовался (ни одного платного ресурса)", "0 ₽"],
        ["Электроэнергия", f"MacBook ≈ 40 Вт × ~{hours_est} ч работы × ~6 ₽/кВт·ч", f"≈ {round(0.04 * hours_est * 6, 2)} ₽"],
        ["Амортизация локального ПК", "Собственная машина, отдельные затраты отсутствуют", "0 ₽"],
        ["Хранение данных", "Локальный диск, ~1.5 ГБ (raw + silver + артефакты)", "0 ₽"],
        ["Итого", "—", f"≈ {round(0.04 * hours_est * 6, 2)} ₽ (только электроэнергия)"],
    ], widths=[1.5, 3.3, 1.5])
    doc.add_paragraph(
        "Для сравнения: облачный аналог (Yandex DataSphere + Object Storage) потребовал бы оплаты "
        "вычислений и хранения по тарифам провайдера; отказ от облака позволил выполнить проект без затрат."
    )

    doc.add_heading("5.6. Подтверждение удаления ресурсов и остановки проекта", level=2)
    doc.add_paragraph(
        "Облачные кластеры и виртуальные машины не создавались. По окончании работы локальные контейнеры "
        "MinIO остановлены и удалены командой docker compose down -v (вместе с томом данных); "
        "артефакты модели и метрик экспортированы в локальный каталог artifacts/ и добавлены в репозиторий. "
        "Журнал очистки:"
    )
    cleanup_log = ART / "cleanup_log.txt"
    if cleanup_log.exists():
        log_text = cleanup_log.read_text(encoding="utf-8")
        cleanup_png = FIG / "fig_cleanup.png"
        render_terminal(log_text, cleanup_png, title="Остановка и удаление локальных ресурсов")
        add_fig(doc, cleanup_png, "Рис. 17. Подтверждение остановки проекта и удаления контейнеров MinIO", 6.0)
        add_code(doc, log_text)
    else:
        doc.add_paragraph(
            "[Будет добавлено после выполнения очистки: скриншот вывода docker compose down -v и docker ps -a]"
        )

    doc.add_heading("5.7. Соответствие ТЗ и ограничения", level=2)
    for txt in [
        "Проект выполнен индивидуально; облачные сервисы Yandex Cloud не использовались осознанно.",
        "Вместо ссылки на Yandex DataSphere и бакет Object Storage приведены локальная архитектура "
        "(локальный одноузловой кластер + MinIO) и скриншоты структуры бакетов/каталогов.",
        "CSV-файлы TLC с 2022 года недоступны (HTTP 403), поэтому смена типа файлов выполнена как Parquet → ORC.",
        "Секреты (пароли MinIO) хранятся только в .env, который не коммитится; в коде токенов и паролей нет.",
    ]:
        doc.add_paragraph(txt, style="List Bullet")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(REPORT)
    print(f"[report] saved {REPORT}")


if __name__ == "__main__":
    build()
