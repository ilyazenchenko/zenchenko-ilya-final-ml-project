"""Streamlit-дашборд проекта. Запуск: streamlit run src/dashboard.py"""
from __future__ import annotations

import json

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from config import ARTIFACTS_DIR

st.set_page_config(page_title="NYC Yellow Taxi — ML-проект", layout="wide")


@st.cache_data
def load_agg() -> dict:
    return json.loads((ARTIFACTS_DIR / "aggregates" / "aggregates.json").read_text(encoding="utf-8"))


@st.cache_data
def load_metrics(name: str) -> dict:
    return json.loads((ARTIFACTS_DIR / name).read_text(encoding="utf-8"))


st.title("🚕 NYC Yellow Taxi 2024 — анализ и прогноз длительности поездок")
st.caption("Локальный одноузловой кластер: PySpark + MinIO (S3) + Spark ML (GBTRegressor)")

etl = load_metrics("metrics_etl.json")
train = load_metrics("metrics_train.json")
agg = load_agg()

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Сырых поездок", f"{etl['raw']['rows']:,}")
c2.metric("После очистки", f"{etl['silver']['rows']:,}", f"{(etl['share_kept']-1)*100:.1f}%")
c3.metric("Silver ORC, МБ", f"{etl['silver']['size_mb']:.0f}", f"raw {etl['raw']['size_mb']:.0f} МБ")
c4.metric("RMSE (GBT), мин", f"{train['gbt']['metrics']['rmse']:.2f}",
          f"LR {train['linear_regression']['metrics']['rmse']:.2f}")
c5.metric("R² (GBT)", f"{train['gbt']['metrics']['r2']:.3f}",
          f"LR {train['linear_regression']['metrics']['r2']:.3f}")

tab1, tab2, tab3, tab4 = st.tabs(["Обзор данных", "Зоны и боро", "Модель", "Хранилище и кеш"])

with tab1:
    left, right = st.columns(2)
    m = pd.DataFrame(agg["monthly"])
    with left:
        st.subheader("Поездки и средний тариф по месяцам")
        st.bar_chart(m.set_index("pu_month")[["trips"]])
    with right:
        st.subheader("Средняя длительность по часам, мин")
        h = pd.DataFrame(agg["hourly"])
        st.line_chart(h.set_index("pickup_hour")[["avg_duration_min"]])
    left, right = st.columns(2)
    with left:
        st.subheader("Поездки по дням недели")
        d = pd.DataFrame(agg["daily"])
        st.bar_chart(d.set_index("pickup_dow")[["trips"]])
    with right:
        st.subheader("Средний тариф по часам, $")
        st.bar_chart(h.set_index("pickup_hour")[["avg_fare"]])
    st.subheader("Распределение длительности, мин")
    hist = pd.DataFrame(agg["duration_hist"]).query("bucket <= 60")
    st.bar_chart(hist.set_index("bucket")[["trips"]])

with tab2:
    z = pd.DataFrame(agg["zones"]).head(15)
    st.subheader("Топ-15 зон посадки")
    st.dataframe(z, use_container_width=True)
    b = pd.DataFrame(agg["boroughs"])
    st.subheader("Поездки по боро")
    st.bar_chart(b.set_index("PU_Borough")[["trips"]])
    p = pd.DataFrame(agg["payment"])
    st.subheader("Типы оплаты")
    st.dataframe(p, use_container_width=True)

with tab3:
    st.subheader("Сравнение моделей (тест — декабрь 2024)")
    rows = []
    for name, key in [("LinearRegression", "linear_regression"), ("GBTRegressor", "gbt")]:
        r = {"model": name, **train[key]["metrics"], "train_time_sec": train[key]["train_time_sec"],
             "inference_time_sec": train[key]["inference_time_sec"]}
        rows.append(r)
    st.dataframe(pd.DataFrame(rows), use_container_width=True)

    left, right = st.columns(2)
    with left:
        st.subheader("Важность признаков")
        fi = pd.Series(train["feature_importance"]).sort_values()
        st.bar_chart(fi)
    with right:
        st.subheader("Предсказание vs факт (выборка теста)")
        pred_path = ARTIFACTS_DIR / "predictions_sample.csv"
        if pred_path.exists():
            df = pd.read_csv(pred_path)
            df = df[(df["duration_min"] <= 60) & (df["prediction"] <= 60)]
            fig, ax = plt.subplots(figsize=(6, 4.2))
            ax.hexbin(df["duration_min"], df["prediction"], gridsize=40, cmap="Blues", mincnt=1, bins="log")
            ax.plot([0, 60], [0, 60], "r--", lw=1.2)
            ax.set_xlabel("Факт, мин")
            ax.set_ylabel("Прогноз, мин")
            st.pyplot(fig)
    st.subheader("Примеры инференса")
    st.dataframe(pd.DataFrame(train["inference_examples"]), use_container_width=True)

with tab4:
    left, right = st.columns(2)
    with left:
        st.subheader("Размер данных: raw vs silver")
        st.json({"raw": etl["raw"], "silver": etl["silver"], "transformation": etl["transformation"]})
    with right:
        st.subheader("Кеширование DataFrame")
        st.json(etl["cache_benchmark"])
        st.subheader("Время этапов, с")
        st.json(etl["timings_sec"])
