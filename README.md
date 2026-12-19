# Зенченко Илья — Итоговый проект по дисциплине «Автоматизация машинного обучения», 3 семестр

**Тема:** прогнозирование длительности поездки по данным NYC Yellow Taxi Trip Records (2024)
с использованием PySpark и локального S3-совместимого объектного хранилища MinIO.

> Проект выполнен **индивидуально**, **без использования Yandex Cloud**: весь стек развёрнут
> на локальной машине (один узел вычислений — MacBook, 8 ГБ RAM, 4 ядра, Docker).
> Роль Yandex Object Storage / DataSphere выполняют локальный MinIO и PySpark `local[4]`.

## 1. Задача

- **Бизнес-задача:** предсказывать длительность поездки такси (ETA) по признакам поездки —
  расстояние, зоны посадки/высадки, час и день недели, число пассажиров, вендор, тариф.
  Применение: корректировка ETA в приложении, тарифное планирование, распределение парка.
- **ML-задача:** регрессия `duration_min` (минуты). Разбиение по времени: train — январь–сентябрь,
  test — декабрь 2024 (без утечки из будущего).
- **Модели:** baseline `LinearRegression` и основная `GBTRegressor` (Spark ML Pipeline).

## 2. Данные

| Параметр | Значение |
|---|---|
| Источник | NYC TLC Trip Record Data — Yellow Taxi, 2024 (официальные `yellow_tripdata_2024-MM.parquet`) |
| Зеркало загрузки | HuggingFace `dknoxon/nyc-tlc-yellow-2024-25` (оригинальные файлы TLC; CloudFront TLC нестабильно отдаёт крупные файлы в этой сети) |
| Справочник | `taxi_zone_lookup.csv` (265 зон, official TLC) |
| Объём | 12 месячных Parquet-файлов, ~690 МБ, ~40 млн поездок, 19 колонок |
| Признаки | расстояние, зоны PU/DO, Borough, час, день недели, выходной, пассажиры, VendorID, RatecodeID |

## 3. Архитектура (локальный одноузловой кластер)

![Архитектура](report/figures/fig_architecture.png)

```
NYC TLC Parquet ──► MinIO s3://raw (bronze) ──► PySpark local[4] ETL
      ──► MinIO s3://lake/trips_orc (silver: ORC+Zstd, партиции pu_year/pu_month)
      ──► Spark ML Pipeline (GBTRegressor) ──► MinIO s3://models/gbt_duration_regressor
      ──► MinIO s3://reports + artifacts/ ──► графики / Streamlit / отчёт Word
```

### DAG пайплайна

![DAG](report/figures/fig_dag.png)

```mermaid
flowchart LR
    A[download: 12 Parquet + CSV] --> B[MinIO raw]
    B --> C[read_raw: явная схема StructType]
    C --> D[clean: фильтры выбросов + признаки времени]
    D --> E[enrich: broadcast-join справочник зон]
    E --> F[cache + 6 агрегатов]
    F --> G[write: ORC+Zstd, партиции year/month]
    G --> H[s3://lake/trips_orc]
    H --> I[train: Pipeline + GBTRegressor, месяцы 1–9]
    I --> J[evaluate: RMSE/MAE/R², декабрь + save model]
```

## 4. Хранение данных (MinIO)

- **Почему MinIO:** S3-совместимое объектное хранилище, полностью воспроизводит облачную
  архитектуру (бакеты, префиксы, S3A-коннектор Spark) локально, без затрат на облако.
- **Бакеты:** `raw` (bronze), `lake` (silver ORC), `models`, `reports`.
- **Оптимизация хранения:** колоночный ORC, сжатие Zstandard, партиционирование
  `pu_year/pu_month` (12 партиций), column pruning и predicate pushdown при чтении,
  broadcast-join с маленьким справочником зон, репартиционирование под размер файла.

## 5. Обработка данных (PySpark)

Все обязательные преобразования реализованы в `src/etl.py`:

1. **Изменение типа файлов** — исходный Parquet (bronze) → ORC (silver);
2. **Определение схемы** — явная `StructType` для поездок и справочника зон;
3. **Сжатие** — ORC + Zstandard (`spark.sql.orc.compression.codec=zstd`);
4. **Партиционирование** — `partitionBy("pu_year", "pu_month")`;
5. **Кеширование** — `cache()` очищенного DataFrame для 6 агрегатов + бенчмарк cache vs no-cache;
6. **DAG** — диаграмма пайплайна, `explain`-план Spark в `artifacts/spark_plan_etl.txt`, Spark UI.

Очистка: поездки за отчётный год, длительность 1 мин–3 ч, дистанция 0.1–100 миль,
`fare_amount > 0`, `total_amount > 0`, `passenger_count` 0–6, непустые зоны.

## 6. Обучение модели

- **Пайплайн (Spark ML):** `StringIndexer` → `OneHotEncoder` → `VectorAssembler` → `GBTRegressor`
  (30 итераций, глубина 5, шаг 0.15); baseline — `LinearRegression`.
- **Автоматизация:** стадии оркестрируются `Makefile` (`make all`), артефакты и метрики
  сохраняются автоматически.
- **Метрики и время обучения** — см. `artifacts/metrics_train.json`, раздел 7 ниже.

<!-- METRICS_TABLE_START -->
### Результаты (фактические, 2024)

| Этап / модель | Значение |
|---|---|
| Сырые данные (bronze) | 12 файлов, 693.0 МБ, 41,169,720 строк, 16.83 Б/строка |
| После очистки (silver) | 35,824,172 строк (87.0% исходных), 568.9 МБ, 15.88 Б/строка |
| Партиционирование | 12 партиций `pu_year/pu_month` |
| Время ETL | чтение 0.078 с · очистка 0.399 с · агрегаты 25.062 с · запись 116.196 с |
| Кеширование | без кеша 7.12 с · с кешем 5.948 с (×1.2, материализация 55.979 с) |
| LinearRegression (baseline) | RMSE 9.3147 мин · MAE 5.939 мин · R² 0.6267 · обучение 10.63 с |
| **GBTRegressor** | **RMSE 8.0877 мин · MAE 4.9574 мин · R² 0.7186** · обучение 472.4 с · инференс 6.08 с |
| Улучшение vs baseline | RMSE −13.17% · MAE −16.53% |
| Топ-признаки | trip_distance 64.4%, pickup_hour 13.7%, DOLocationID 5.8%, PU_Borough 3.4% |
| Обучающая / тестовая выборка | 2,092,030 / 320,891 поездок |

Артефакты: `artifacts/metrics_etl.json`, `artifacts/metrics_train.json`, `artifacts/aggregates/`, `artifacts/model_export/`, `report/Отчет Зенченко ИВ.docx`, `report/presentation_Zenchenko_Ilya.pptx`.
<!-- METRICS_TABLE_END -->

## 7. Воспроизведение

Требования: macOS/Linux, Python 3.12, Docker, JDK 17, ~5 ГБ свободного диска, интернет
(первый запуск Spark скачает hadoop-aws jar из Maven Central).

```bash
# 1. Окружение
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# 2. Запуск MinIO (Docker) и создание .env
cp .env.example .env        # при необходимости поменяйте пароли/пути
docker compose up -d

# 3. Полный пайплайн
make all                    # up → download → etl → train → eda
#    или по шагам: make download && make etl && make train && make eda

# 4. Дашборд
make dashboard              # http://localhost:8501

# 5. Экспорт артефактов модели из MinIO в artifacts/
make export
```

## 8. Структура проекта

```
.
├── README.md
├── requirements.txt
├── docker-compose.yml         # MinIO (S3-совместимое объектное хранилище)
├── Makefile                   # оркестрация DAG стадий
├── .env.example               # шаблон переменных окружения (секреты не в коде)
├── src/
│   ├── config.py              # конфигурация из .env
│   ├── storage.py             # boto3-клиент MinIO
│   ├── spark_utils.py         # SparkSession + S3A (MinIO)
│   ├── download.py            # загрузка данных TLC → s3://raw
│   ├── etl.py                 # PySpark ETL: схема, очистка, Parquet→ORC, партиции, кеш
│   ├── train.py               # Spark ML Pipeline: GBT + baseline, метрики
│   ├── eda.py                 # графики для отчёта/дашборда
│   ├── dag.py                 # схема архитектуры и DAG
│   ├── export_artifacts.py    # экспорт модели и листинга бакетов из MinIO
│   ├── evaluate_saved_model.py# оценка сохранённой модели, сбор метрик
│   └── dashboard.py           # Streamlit-дашборд
├── artifacts/                 # метрики, агрегаты, примеры предсказаний, модель
├── data/                      # скачанные сырые данные (генерируется, в .gitignore)
└── report/
    ├── Отчет Зенченко ИВ.docx # итоговый отчёт Word
    ├── presentation_Zenchenko_Ilya.pptx  # презентация 5–7 слайдов
    └── figures/               # графики PNG
```

## 9. Ограничения и соответствие ТЗ

- Использован **локальный одноузловой кластер** (`local[4]`) — в ТЗ предусмотрено
  «в случае использования локальной машины укажите использование одного узла вычислений».
- Ссылки на Yandex DataSphere и бакет Yandex Object Storage не приводятся, т.к. Yandex Cloud
  не использовался. Их заменяют: локальный MinIO (S3 API, консоль http://localhost:9001),
  PySpark UI и скриншоты структуры бакетов/каталогов в отчёте.
- Анализ затрат — локальная машина (электроэнергия/амортизация), облачные ресурсы не создавались.
