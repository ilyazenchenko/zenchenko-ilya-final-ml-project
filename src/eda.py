"""Построение графиков и визуализаций для отчёта и дашборда.

Читает небольшие агрегаты из artifacts/ и сохраняет PNG в report/figures/.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from config import ARTIFACTS_DIR, FIGURES_DIR

plt.rcParams.update({
    "figure.dpi": 130,
    "font.size": 10,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "axes.spines.top": False,
    "axes.spines.right": False,
})
COLORS = {"primary": "#2563eb", "secondary": "#f59e0b", "green": "#10b981", "red": "#ef4444", "gray": "#6b7280"}
DOW_RU = {1: "Вс", 2: "Пн", 3: "Вт", 4: "Ср", 5: "Чт", 6: "Пт", 7: "Сб"}
MONTH_RU = ["Янв", "Фев", "Мар", "Апр", "Май", "Июн", "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"]


def load_agg() -> dict:
    p = ARTIFACTS_DIR / "aggregates" / "aggregates.json"
    return json.loads(p.read_text(encoding="utf-8"))


def load_json(name: str) -> dict:
    return json.loads((ARTIFACTS_DIR / name).read_text(encoding="utf-8"))


def save(fig, name: str) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    path = FIGURES_DIR / name
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    print(f"[eda] saved {path.relative_to(FIGURES_DIR.parent.parent)}")


def plot_duration_hist(agg: dict) -> None:
    df = pd.DataFrame(agg["duration_hist"])
    df = df[df["bucket"] <= 60]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.bar(df["bucket"], df["trips"] / 1000, color=COLORS["primary"], width=0.85)
    mean_b = (df["bucket"] * df["trips"]).sum() / df["trips"].sum()
    ax.axvline(mean_b, color=COLORS["red"], ls="--", lw=1.5, label=f"Среднее ≈ {mean_b:.1f} мин")
    ax.set_xlabel("Длительность поездки, мин")
    ax.set_ylabel("Количество поездок, тыс.")
    ax.set_title("Распределение длительности поездок (2024)")
    ax.legend()
    save(fig, "fig_duration_hist.png")


def plot_hourly(agg: dict) -> None:
    df = pd.DataFrame(agg["hourly"])
    fig, ax1 = plt.subplots(figsize=(8, 4.2))
    ax1.bar(df["pickup_hour"], df["trips"] / 1000, color=COLORS["primary"], alpha=0.85, label="Поездки, тыс.")
    ax1.set_xlabel("Час посадки")
    ax1.set_ylabel("Поездки, тыс.", color=COLORS["primary"])
    ax1.set_xticks(range(0, 24, 2))
    ax2 = ax1.twinx()
    ax2.grid(False)
    ax2.plot(df["pickup_hour"], df["avg_duration_min"], color=COLORS["secondary"], marker="o", ms=3.5, lw=2,
             label="Средняя длительность, мин")
    ax2.set_ylabel("Средняя длительность, мин", color=COLORS["secondary"])
    ax1.set_title("Спрос и средняя длительность поездки по часам суток")
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8)
    save(fig, "fig_hourly.png")


def plot_daily(agg: dict) -> None:
    df = pd.DataFrame(agg["daily"]).sort_values("pickup_dow")
    labels = [DOW_RU[int(d)] for d in df["pickup_dow"]]
    colors = [COLORS["secondary"] if bool(w) else COLORS["primary"] for w in df["is_weekend"]]
    fig, ax = plt.subplots(figsize=(7, 4))
    bars = ax.bar(labels, df["trips"] / 1000, color=colors)
    ax.set_ylabel("Поездки, тыс.")
    ax.set_title("Поездки по дням недели (оранжевый — выходные)")
    for b, v in zip(bars, df["trips"] / 1000):
        ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.0f}", ha="center", va="bottom", fontsize=8)
    save(fig, "fig_daily.png")


def plot_monthly(agg: dict) -> None:
    df = pd.DataFrame(agg["monthly"]).sort_values("pu_month")
    labels = [MONTH_RU[int(m) - 1] for m in df["pu_month"]]
    fig, ax1 = plt.subplots(figsize=(8, 4.2))
    ax1.bar(labels, df["trips"] / 1e6, color=COLORS["primary"], alpha=0.85, label="Поездки, млн")
    ax1.set_ylabel("Поездки, млн", color=COLORS["primary"])
    ax2 = ax1.twinx()
    ax2.grid(False)
    ax2.plot(labels, df["avg_fare"], color=COLORS["secondary"], marker="o", lw=2, label="Средний тариф, $")
    ax2.set_ylabel("Средний тариф, $", color=COLORS["secondary"])
    ax1.set_title("Поездки и средний тариф по месяцам 2024")
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=8)
    save(fig, "fig_monthly.png")


def plot_zones(agg: dict) -> None:
    df = pd.DataFrame(agg["zones"]).head(15).iloc[::-1]
    labels = [f"{z} ({b})" for z, b in zip(df["PU_Zone"], df["PU_Borough"])]
    fig, ax = plt.subplots(figsize=(8, 5.5))
    ax.barh(labels, df["trips"] / 1e3, color=COLORS["primary"])
    ax.set_xlabel("Поездки, тыс.")
    ax.set_title("Топ-15 зон посадки по количеству поездок")
    save(fig, "fig_zones.png")


def plot_boroughs(agg: dict) -> None:
    df = pd.DataFrame(agg["boroughs"]).head(8)
    fig, ax = plt.subplots(figsize=(7, 4))
    bars = ax.bar(df["PU_Borough"], df["trips"] / 1e6, color=COLORS["green"])
    ax.set_ylabel("Поездки, млн")
    ax.set_title("Распределение поездок по боро (зона посадки)")
    ax.tick_params(axis="x", rotation=20)
    for b, v in zip(bars, df["trips"] / 1e6):
        ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.1f}", ha="center", va="bottom", fontsize=8)
    save(fig, "fig_boroughs.png")


def plot_compression(etl: dict, train: dict) -> None:
    raw_mb = etl["raw"]["size_mb"]
    silver_mb = etl["silver"]["size_mb"]
    raw_bpr = etl["raw"]["bytes_per_row"]
    silver_bpr = etl["silver"]["bytes_per_row"]
    ratio = raw_bpr / silver_bpr if silver_bpr else float("nan")

    fig, axes = plt.subplots(1, 2, figsize=(9, 4))
    axes[0].bar(["Parquet\n(сырой, bronze)", "ORC+Zstd\n(очищенный, silver)"], [raw_mb, silver_mb],
                color=[COLORS["gray"], COLORS["green"]])
    for i, v in enumerate([raw_mb, silver_mb]):
        axes[0].text(i, v, f"{v:.0f} МБ", ha="center", va="bottom", fontsize=9)
    axes[0].set_ylabel("Размер на диске, МБ")
    axes[0].set_title("Общий размер данных")

    axes[1].bar(["Parquet\n(сырой)", "ORC+Zstd\n(очищенный)"], [raw_bpr, silver_bpr],
                color=[COLORS["gray"], COLORS["green"]])
    for i, v in enumerate([raw_bpr, silver_bpr]):
        axes[1].text(i, v, f"{v:.1f} Б", ha="center", va="bottom", fontsize=9)
    axes[1].set_ylabel("Байт на строку")
    axes[1].set_title(f"Размер на строку (×{ratio:.1f} сжатие)")
    save(fig, "fig_compression.png")


def plot_model_metrics(train: dict) -> None:
    lr = train["linear_regression"]["metrics"]
    gbt = train["gbt"]["metrics"]
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.8))
    for ax, metric, title in zip(axes, ["rmse", "mae", "r2"], ["RMSE, мин (↓ лучше)", "MAE, мин (↓ лучше)", "R² (↑ лучше)"]):
        vals = [lr[metric], gbt[metric]]
        bars = ax.bar(["Linear\nRegression", "GBT\nRegressor"], vals, color=[COLORS["gray"], COLORS["primary"]])
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.3f}", ha="center", va="bottom", fontsize=9)
        ax.set_title(title)
    fig.suptitle("Сравнение моделей на тестовом месяце (декабрь 2024)", y=1.02)
    save(fig, "fig_model_metrics.png")


def plot_predictions() -> None:
    p = ARTIFACTS_DIR / "predictions_sample.csv"
    if not p.exists():
        return
    df = pd.read_csv(p)
    df = df[(df["duration_min"] <= 60) & (df["prediction"] <= 60) & (df["prediction"] > 0)]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    hb = axes[0].hexbin(df["duration_min"], df["prediction"], gridsize=45, cmap="Blues", mincnt=1, bins="log")
    lim = [0, 60]
    axes[0].plot(lim, lim, color=COLORS["red"], ls="--", lw=1.5, label="y = x")
    axes[0].set_xlim(lim)
    axes[0].set_ylim(lim)
    axes[0].set_xlabel("Фактическая длительность, мин")
    axes[0].set_ylabel("Предсказанная длительность, мин")
    axes[0].set_title("Предсказание vs факт (тест, GBT)")
    axes[0].legend()
    fig.colorbar(hb, ax=axes[0], label="log(число точек)")

    resid = df["prediction"] - df["duration_min"]
    axes[1].hist(resid, bins=60, range=(-30, 30), color=COLORS["primary"], alpha=0.85)
    axes[1].axvline(0, color=COLORS["red"], ls="--", lw=1.5)
    axes[1].set_xlabel("Остаток (prediction − факт), мин")
    axes[1].set_ylabel("Частота")
    axes[1].set_title(f"Распределение остатков (mean={resid.mean():.2f}, std={resid.std():.2f})")
    save(fig, "fig_predictions.png")


def plot_feature_importance(train: dict) -> None:
    fi = train.get("feature_importance", {})
    if not fi:
        return
    s = pd.Series(fi).sort_values().tail(12)
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.barh(s.index, s.values, color=COLORS["primary"])
    ax.set_xlabel("Доля важности")
    ax.set_title("Важность признаков GBT-модели")
    save(fig, "fig_feature_importance.png")


def plot_timings(etl: dict, train: dict) -> None:
    labels = ["Чтение\nraw", "Трансформация\nи очистка", "Запись\nsilver ORC", "Обучение\nGBT", "Обучение\nLinReg"]
    vals = [
        etl["timings_sec"].get("read_raw_parquet", 0),
        etl["timings_sec"].get("transform_and_clean", 0),
        etl["timings_sec"].get("write_silver_orc_zstd_partitioned", 0),
        train["gbt"]["train_time_sec"],
        train["linear_regression"]["train_time_sec"],
    ]
    fig, ax = plt.subplots(figsize=(8, 4))
    bars = ax.bar(labels, vals, color=[COLORS["primary"]] * 3 + [COLORS["green"], COLORS["gray"]])
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.1f} с", ha="center", va="bottom", fontsize=9)
    ax.set_ylabel("Время, с")
    ax.set_title("Время выполнения ключевых этапов (локальная машина, 4 ядра)")
    save(fig, "fig_timings.png")


def plot_cache_benchmark(etl: dict) -> None:
    cb = etl.get("cache_benchmark")
    if not cb:
        return
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    labels = ["Без кеша", "С кешем"]
    vals = [cb["no_cache_total_sec"], cb["cache_queries_total_sec"]]
    bars = ax.bar(labels, vals, color=[COLORS["red"], COLORS["green"]])
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v, f"{v:.2f} с", ha="center", va="bottom", fontsize=9)
    ax.set_ylabel("Суммарное время 3 агрегаций, с")
    ax.set_title(f"Эффект кеширования DataFrame: ускорение ×{cb['speedup_ratio']}")
    save(fig, "fig_cache_benchmark.png")


def main() -> None:
    agg = load_agg()
    etl = load_json("metrics_etl.json")
    train = load_json("metrics_train.json")
    plot_duration_hist(agg)
    plot_hourly(agg)
    plot_daily(agg)
    plot_monthly(agg)
    plot_zones(agg)
    plot_boroughs(agg)
    plot_compression(etl, train)
    plot_model_metrics(train)
    plot_predictions()
    plot_feature_importance(train)
    plot_timings(etl, train)
    plot_cache_benchmark(etl)


if __name__ == "__main__":
    main()
