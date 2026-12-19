-include .env
export

PY := .venv/bin/python
export PYTHONPATH := src

.PHONY: setup env up down download etl train eda dashboard all report clean

setup:            ## Создать venv и установить зависимости
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

env:              ## Создать .env из примера
	@test -f .env || cp .env.example .env

up: env           ## Поднять MinIO (Docker) и создать бакеты
	docker compose up -d

down:             ## Остановить и удалить контейнеры MinIO
	docker compose down

download: env     ## Скачать 12 файлов NYC Yellow Taxi 2023 и загрузить в s3://raw
	$(PY) src/download.py

etl: env          ## PySpark ETL: Parquet -> ORC+Zstd, партиции, кеш, агрегаты
	$(PY) src/etl.py

train: env        ## Обучение GBTRegressor + baseline LinearRegression, сохранение модели
	$(PY) src/train.py

eda:              ## Графики, архитектура и DAG для отчёта
	$(PY) src/dag.py
	$(PY) src/eda.py

dashboard:        ## Streamlit-дашборд (http://localhost:8501)
	$(PY) -m streamlit run src/dashboard.py

all: up download etl train eda   ## Полный пайплайн

export: env       ## Экспортировать модель и листинг бакетов из MinIO в artifacts/
	$(PY) src/export_artifacts.py

report:           ## Сгенерировать отчёт Word и презентацию
	$(PY) report/build_report.py
	$(PY) report/build_presentation.py

clean:            ## Удалить локальные артефакты и скачанные данные
	rm -rf data artifacts report/figures/*.png
