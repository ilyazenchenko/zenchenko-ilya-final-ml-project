"""Генерация презентации 5–7 слайдов (report/presentation_Zenchenko_Ilya.pptx)."""
from __future__ import annotations

import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "artifacts"
FIG = ROOT / "report" / "figures"
OUT = ROOT / "report" / "presentation_Zenchenko_Ilya.pptx"

NAVY = RGBColor(0x0F, 0x17, 0x2A)
BLUE = RGBColor(0x25, 0x63, 0xEB)
GRAY = RGBColor(0x47, 0x55, 0x69)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
LIGHT = RGBColor(0xEF, 0xF6, 0xFF)
GREEN = RGBColor(0x10, 0xB9, 0x81)


def load(name: str) -> dict:
    return json.loads((ART / name).read_text(encoding="utf-8"))


def header(slide, title: str, num: str) -> None:
    bar = slide.shapes.add_shape(1, 0, 0, Inches(13.333), Inches(0.95))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()
    tb = slide.shapes.add_textbox(Inches(0.45), Inches(0.16), Inches(11.6), Inches(0.65))
    p = tb.text_frame.paragraphs[0]
    p.text = title
    p.font.size = Pt(26)
    p.font.bold = True
    p.font.color.rgb = WHITE
    nb = slide.shapes.add_textbox(Inches(12.2), Inches(0.25), Inches(0.9), Inches(0.45))
    np_ = nb.text_frame.paragraphs[0]
    np_.text = num
    np_.font.size = Pt(14)
    np_.font.color.rgb = RGBColor(0x94, 0xA3, 0xB8)
    np_.alignment = PP_ALIGN.RIGHT


def bullets(slide, items: list[str], left: float, top: float, width: float, height: float, size: int = 16) -> None:
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    first = True
    for item in items:
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        first = False
        bold = item.startswith("**")
        text = item.replace("**", "")
        p.text = "• " + text
        p.font.size = Pt(size)
        p.font.color.rgb = NAVY if bold else GRAY
        p.font.bold = bold
        p.space_after = Pt(7)


def add_img(slide, name: str, left: float, top: float, width: float | None = None, height: float | None = None) -> None:
    path = FIG / name
    if path.exists():
        kwargs = {}
        if width:
            kwargs["width"] = Inches(width)
        if height:
            kwargs["height"] = Inches(height)
        slide.shapes.add_picture(str(path), Inches(left), Inches(top), **kwargs)


def main() -> None:
    etl = load("metrics_etl.json")
    train = load("metrics_train.json")
    gbt = train["gbt"]["metrics"]
    lr = train["linear_regression"]["metrics"]
    cb = etl["cache_benchmark"]

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # 1. Титул
    s = prs.slides.add_slide(blank)
    bg = s.shapes.add_shape(1, 0, 0, prs.slide_width, prs.slide_height)
    bg.fill.solid(); bg.fill.fore_color.rgb = NAVY; bg.line.fill.background()
    tb = s.shapes.add_textbox(Inches(0.9), Inches(1.9), Inches(11.5), Inches(1.2))
    p = tb.text_frame.paragraphs[0]; p.text = "Прогнозирование длительности поездок NYC Yellow Taxi"
    p.font.size = Pt(40); p.font.bold = True; p.font.color.rgb = WHITE
    tb = s.shapes.add_textbox(Inches(0.9), Inches(3.1), Inches(11.5), Inches(0.8))
    p = tb.text_frame.paragraphs[0]; p.text = "Автоматизация машинного обучения, 3 семестр · PySpark + MinIO + Spark ML"
    p.font.size = Pt(24); p.font.color.rgb = RGBColor(0x93, 0xC5, 0xFD)
    tb = s.shapes.add_textbox(Inches(0.9), Inches(4.5), Inches(11.5), Inches(2.0))
    tf = tb.text_frame
    for i, line in enumerate([
        "Зенченко Илья — итоговый проект по дисциплине «Автоматизация машинного обучения», 3 семестр",
        "Индивидуальная работа · локальный одноузловой кластер (без Yandex Cloud)",
        "PySpark 3.5 · MinIO (S3 API) · Spark ML GBTRegressor · Streamlit",
        "github.com/ilyazenchenko/zenchenko-ilya-final-ml-project",
    ]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = line
        p.font.size = Pt(17 if i < 3 else 14)
        p.font.color.rgb = WHITE if i == 0 else RGBColor(0xCB, 0xD5, 0xE1)

    # 2. Задача и данные
    s = prs.slides.add_slide(blank)
    header(s, "Задача и данные", "02")
    bullets(s, [
        "**Бизнес-задача: прогноз ETA (длительности поездки) до её начала — для приложения такси, тарифов и планирования парка.",
        "**ML-задача: регрессия duration_min = (dropoff − pickup) / 60.",
        "Данные: NYC TLC Yellow Taxi Trip Records, 12 месячных Parquet за 2024 год.",
        f"Объём: {etl['raw']['rows']:,} поездок, {etl['raw']['size_mb']} МБ Parquet, 19 колонок + справочник 265 зон такси.",
        f"После очистки: {etl['silver']['rows']:,} поездок ({etl['share_kept']*100:.0f}%).",
        "Признаки: дистанция, зоны посадки/высадки и боро, час, день недели, пассажиры, вендор, тариф.",
        "Разбиение по времени: jan–sep → train, декабрь → test (без утечки).",
    ], 0.6, 1.25, 6.4, 5.8, 15)
    add_img(s, "fig_hourly.png", 7.2, 1.3, width=5.7)
    add_img(s, "fig_duration_hist.png", 7.2, 4.35, width=5.7)

    # 3. Архитектура и сервисы
    s = prs.slides.add_slide(blank)
    header(s, "Архитектура и сервисы", "03")
    add_img(s, "fig_architecture.png", 0.45, 1.15, width=12.4)
    bullets(s, [
        "**Один узел вычислений: MacBook, 8 ГБ RAM, 4 ядра, Docker — PySpark local[4].",
        "**MinIO (Docker, S3 API) заменяет Yandex Object Storage: бакеты raw / lake / models / reports.",
        "Spark S3A-коннектор (hadoop-aws) читает и пишет объекты MinIO; оркестрация стадий — Makefile.",
    ], 0.6, 6.05, 12.2, 1.4, 13)

    # 4. Хранение и обработка
    s = prs.slides.add_slide(blank)
    header(s, "Хранение и обработка данных (PySpark ETL)", "04")
    bullets(s, [
        "**Изменение типа файлов: Parquet (bronze, raw) → ORC (silver, lake).",
        "**Схема: явная StructType для 19 полей + справочник зон.",
        "**Сжатие: ORC + Zstandard — " + f"{etl['raw']['bytes_per_row']} → {etl['silver']['bytes_per_row']} байт/строка.",
        "**Партиционирование: pu_year / pu_month — 12 партиций 2024 года.",
        f"**Кеширование: cache() очищенного DataFrame, ускорение 3 агрегаций ×{cb['speedup_ratio']}.",
        "**DAG: стадии download → read → clean → broadcast-join → cache/agg → write → train → evaluate; план Spark сохранён.",
        "Broadcast-join справочника зон (265 строк), очистка выбросов (1 мин–3 ч, 0.1–100 миль, fare>0).",
    ], 0.6, 1.2, 6.3, 5.9, 14)
    add_img(s, "fig_dag.png", 6.9, 1.25, width=6.1)
    add_img(s, "fig_compression.png", 6.9, 4.25, width=6.1)

    # 5. Модель и результаты обучения
    s = prs.slides.add_slide(blank)
    header(s, "Модель и результаты обучения", "05")
    bullets(s, [
        "**Spark ML Pipeline: StringIndexer → OneHotEncoder → VectorAssembler → GBTRegressor.",
        f"GBT: maxIter={train['gbt_params']['maxIter']}, maxDepth={train['gbt_params']['maxDepth']}, stepSize={train['gbt_params']['stepSize']}; baseline — LinearRegression.",
        f"Обучение: {train['dataset_sizes']['train_rows']:,} поездок (8% янв–сен), тест — {train['dataset_sizes']['test_rows']:,} (10% дек).",
        f"**GBTRegressor: RMSE = {gbt['rmse']} мин · MAE = {gbt['mae']} мин · R² = {gbt['r2']}.",
        f"Baseline LR: RMSE = {lr['rmse']} · MAE = {lr['mae']} · R² = {lr['r2']}.",
        f"Снижение RMSE на {train['improvement_vs_baseline']['rmse_reduction_pct']}%, MAE на {train['improvement_vs_baseline']['mae_reduction_pct']}%.",
        f"Время обучения GBT — {train['gbt']['train_time_sec']} с, инференс теста — {train['gbt']['inference_time_sec']} с.",
        "Модель сохранена: s3://models/gbt_duration_regressor.",
    ], 0.6, 1.2, 6.4, 5.9, 14)
    add_img(s, "fig_model_metrics.png", 7.1, 1.25, width=5.8)
    add_img(s, "fig_feature_importance.png", 7.3, 3.95, width=5.5)
    add_img(s, "fig_predictions.png", 0.6, 5.55, width=6.4)

    # 6. Выводы
    s = prs.slides.add_slide(blank)
    header(s, "Ключевые выводы", "06")
    top_feat = list(train["feature_importance"].items())[:3]
    top_txt = ", ".join(f"{k} ({v*100:.0f}%)" for k, v in top_feat)
    bullets(s, [
        "**Бизнесу: модель даёт ETA с ошибкой ≈" + f"{gbt['mae']:.1f} мин" + " — пригодно для подсказок времени прибытия и тарифного планирования.",
        "**Главные факторы: " + top_txt + " — нелинейная зависимость, которую GBT улавливает лучше линейной модели.",
        "**Инженерия больших данных: локальный одноузловой стек PySpark + MinIO обрабатывает ~40 млн поездок на 8 ГБ RAM.",
        "**Оптимизации: ORC+Zstd и партиционирование сократили размер данных на строку; cache() ускорил 3 агрегации ×" + f"{cb['speedup_ratio']}" + " (на локальном SSD выигрыш умеренный), но исключает повторное чтение и broadcast-join.",
        "**Ограничения: подвыборка для обучения из-за 8 ГБ RAM; длинные поездки (аэропорты) прогнозируются хуже; Yandex Cloud не использовался — локальный MinIO и PySpark.",
        "**Воспроизводимость: GitHub-репозиторий, README, Makefile (make all), отчёт Word, дашборд Streamlit.",
    ], 0.7, 1.3, 12.0, 5.0, 17)
    tb = s.shapes.add_textbox(Inches(0.7), Inches(6.6), Inches(12), Inches(0.5))
    p = tb.text_frame.paragraphs[0]
    p.text = "github.com/ilyazenchenko/zenchenko-ilya-final-ml-project"
    p.font.size = Pt(14); p.font.color.rgb = BLUE

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(OUT)
    print(f"[presentation] saved {OUT}")


if __name__ == "__main__":
    main()
