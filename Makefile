# Retail Sales DWH on Hive 3.1.3. Works from PowerShell (GNU make) and from Linux/macOS shells.
#   make up && make load      start local HiveServer2, prepare data, build staging -> star schema
#   make benchmark queries    flat vs optimized benchmark, analytics exports to outputs/
#   make test                 full test suite with a summary table
#   make dashboard            Streamlit dashboard on http://localhost:8501
ifeq ($(OS),Windows_NT)
PY      := .venv\Scripts\python.exe
BOOT_PY ?= py -3.11
else
PY      := .venv/bin/python
BOOT_PY ?= python3.11
endif

HQL := hive/01_staging.hql hive/02_dimensions.hql hive/03_fact.hql hive/04_mart.hql hive/05_dq.hql

.PHONY: setup up down status data load benchmark queries test dashboard all

$(PY):
	$(BOOT_PY) -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements-dev.txt

setup: $(PY)

up: $(PY)
	$(PY) scripts/hive_local.py start

down:
	$(PY) scripts/hive_local.py stop

status:
	$(PY) scripts/hive_local.py status

data: $(PY)
	$(PY) scripts/prepare_data.py

load: data
	$(PY) scripts/run_hql.py $(HQL)

benchmark:
	$(PY) scripts/benchmark.py

queries:
	$(PY) scripts/run_queries.py

test:
	$(PY) tests/run_tests.py

dashboard:
	$(PY) -m streamlit run app/dashboard.py

all: up load benchmark queries test
