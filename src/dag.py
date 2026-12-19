"""Схема архитектуры и DAG пайплайна проекта (для README и отчёта).

Генерирует report/figures/fig_architecture.png и fig_dag.png.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

from eda import save, COLORS


def box(ax, x, y, w, h, text, color=COLORS["primary"], fc="#eff6ff", fs=8.5):
    patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.15",
                           linewidth=1.6, edgecolor=color, facecolor=fc)
    ax.add_patch(patch)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs)


def arrow(ax, xy_from, xy_to, color="#334155", style="-|>"):
    ax.add_patch(FancyArrowPatch(xy_from, xy_to, arrowstyle=style, mutation_scale=13,
                                 linewidth=1.4, color=color, shrinkA=2, shrinkB=2))


def draw_architecture() -> None:
    fig, ax = plt.subplots(figsize=(12, 6.2))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 6.4)
    ax.axis("off")

    # Рамка локальной машины
    ax.add_patch(FancyBboxPatch((0.15, 0.25), 11.7, 5.95, boxstyle="round,pad=0.02,rounding_size=0.2",
                                linewidth=2, edgecolor="#94a3b8", facecolor="#f8fafc", linestyle="--"))
    ax.text(0.35, 6.0, "Локальная машина — один узел вычислений (macOS, 8 ГБ RAM, 4 ядра)",
            fontsize=10.5, fontweight="bold", color="#0f172a")

    box(ax, 4.6, 5.25, 2.8, 0.55, "NYC TLC\n(cloudfront.net, Parquet)", color="#64748b", fc="#f1f5f9")
    box(ax, 4.6, 4.2, 2.8, 0.65, "MinIO — объектное хранилище\n(S3 API, Docker)\ns3://raw (bronze)", color="#0ea5e9", fc="#e0f2fe")
    box(ax, 0.45, 4.15, 3.4, 1.25,
        "MinIO бакеты:\ns3://raw — сырой Parquet, справочник зон\ns3://lake — ORC+Zstd, партиции year/month\ns3://models — модель Spark ML\ns3://reports — метрики и агрегаты",
        color="#0ea5e9", fc="#f0f9ff", fs=7.6)
    box(ax, 4.4, 2.75, 3.2, 0.95, "PySpark (local[4])\nETL: схема → очистка → broadcast join\nParquet → ORC, Zstd, партиционирование\ncache() + агрегаты", color="#2563eb", fs=7.8)
    box(ax, 8.3, 2.75, 3.25, 0.95, "Spark ML Pipeline\nStringIndexer → OneHotEncoder →\nVectorAssembler → GBTRegressor\n(+ baseline LinearRegression)", color="#7c3aed", fc="#f5f3ff", fs=7.8)
    box(ax, 8.3, 4.2, 3.25, 0.65, "MinIO s3://models\ngbt_duration_regressor", color="#7c3aed", fc="#f5f3ff", fs=7.8)
    box(ax, 4.4, 1.15, 3.2, 0.8, "Spark UI / логический план (DAG)\nметрики ETL и обучения → artifacts/", color="#64748b", fc="#f1f5f9", fs=7.8)
    box(ax, 8.3, 1.15, 3.25, 0.8, "Streamlit-дашборд + matplotlib\nPNG-графики → report/figures/", color="#10b981", fc="#ecfdf5", fs=7.8)
    box(ax, 0.45, 1.15, 3.4, 0.8, "Итоговые материалы:\nотчёт Word, презентация 5–7 слайдов, дашборд", color="#10b981", fc="#ecfdf5", fs=7.8)

    arrow(ax, (6.0, 5.25), (6.0, 4.85))
    arrow(ax, (4.6, 4.45), (3.85, 4.45))
    arrow(ax, (5.2, 4.2), (5.2, 3.7))
    arrow(ax, (3.85, 4.3), (4.4, 3.4), color="#0ea5e9")
    arrow(ax, (7.6, 3.22), (8.3, 3.22))
    arrow(ax, (9.9, 3.7), (9.9, 4.2), color="#7c3aed")
    arrow(ax, (5.6, 2.75), (5.6, 1.95))
    arrow(ax, (6.3, 3.7), (4.6, 4.15), color="#2563eb")
    arrow(ax, (9.9, 2.75), (9.9, 1.95), color="#10b981")
    arrow(ax, (8.3, 1.55), (3.85, 1.55), color="#10b981")
    arrow(ax, (6.3, 1.15), (6.3, 1.95), color="#64748b", style="<|-|>")

    save(fig, "fig_architecture.png")


def draw_dag() -> None:
    fig, ax = plt.subplots(figsize=(12, 5.6))
    ax.set_xlim(0, 12)
    ax.set_ylim(0, 6)
    ax.axis("off")
    ax.text(6, 5.7, "DAG пайплайна обработки данных (стадии × данные)", ha="center", fontsize=11.5, fontweight="bold")

    stages = [
        (0.2, "1. download\n12 Parquet + CSV\n→ MinIO raw"),
        (2.2, "2. read_raw\nявная схема\nStructType"),
        (4.2, "3. clean\nфильтры выбросов\nпризнаки времени"),
        (6.2, "4. enrich\nbroadcast-join\nсправочник зон"),
        (8.2, "5. cache +\nагрегаты\n(6 agg-запросов)"),
        (10.2, "6. write\nORC+Zstd\nпартиции"),
    ]
    for x, text in stages:
        box(ax, x, 3.6, 1.7, 1.15, text, color=COLORS["primary"], fs=8)
    for i in range(len(stages) - 1):
        x1 = stages[i][0] + 1.7
        arrow(ax, (x1, 4.17), (stages[i + 1][0], 4.17))

    # Ветка ML
    box(ax, 8.2, 1.4, 1.7, 1.15, "7. train\nPipeline + GBT\n(месяцы 1–9)", color="#7c3aed", fc="#f5f3ff", fs=8)
    box(ax, 10.2, 1.4, 1.7, 1.15, "8. evaluate\nRMSE/MAE/R²\n(декабрь) + save", color="#7c3aed", fc="#f5f3ff", fs=8)
    box(ax, 6.0, 1.4, 1.7, 1.15, "6b. сильвер\nORC в s3://lake", color="#0ea5e9", fc="#e0f2fe", fs=8)
    arrow(ax, (9.4, 3.6), (9.05, 2.55), color="#7c3aed")
    arrow(ax, (8.2, 1.97), (7.7, 1.97), color="#0ea5e9")
    arrow(ax, (9.9, 1.97), (10.2, 1.97), color="#7c3aed")
    arrow(ax, (6.2, 3.6), (6.55, 2.55), color="#0ea5e9")

    ax.text(0.2, 0.7, "Планировщик Spark сам строит физический DAG стадий (Stage/Task) — сохраняется в artifacts/spark_plan_etl.txt;\n"
                       "оркестрация стадий — src/*.py через Makefile (download → etl → train → eda).",
            fontsize=8.2, color="#475569")
    save(fig, "fig_dag.png")


if __name__ == "__main__":
    draw_architecture()
    draw_dag()
