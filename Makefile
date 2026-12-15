INPUT ?= data/splits/test
OUTPUT ?= predictions/predictions.csv
GIT_SHA := $(shell git rev-parse --short HEAD 2>/dev/null || echo unknown)
export GIT_SHA

.PHONY: setup db db-reset migrate data data-verify load load-late blocking-report train predict evaluate evaluate-test evaluate-late plans test lint serve all

setup:            ## install pinned dependencies + the package
	pip install -r requirements.txt
	pip install -e .

db:               ## start PostgreSQL (schema + indexes load on first start)
	docker compose up -d --wait db

db-reset:         ## wipe the database volume and start fresh
	docker compose down -v
	docker compose up -d --wait db

migrate:          ## apply sql/0*.sql to an existing database (idempotent; e.g. 005_email.sql)
	python -m pm.db migrate

data:             ## generate ~200k records (5 sources + late batch) and split dev / sealed test / history
	python scripts/make_synthetic.py
	python scripts/split_data.py

data-verify:      ## regenerate the split and check every file against data/splits/manifest.json
	python scripts/split_data.py --verify

load:             ## load history + dev sources (~157k rows, no labels); `make predict` adds the 40k test records
	python -m pm.pipeline load --input data/splits/history
	python -m pm.pipeline load --input data/splits/dev

blocking-report:  ## SQL blocking over everything loaded; recall on history + dev truth -> reports/blocking.json
	python -m pm.blocking.report

train:            ## train and tune on dev ONLY (never the sealed test split)
	python -m pm.pipeline train --input data/splits/dev --truth data/truth/dev_truth.csv

predict:
	python -m pm.pipeline predict --input $(INPUT) --output $(OUTPUT)

evaluate:
	python -m pm.pipeline evaluate

evaluate-test:    ## score committed predictions against sealed test truth vs rules baseline
	python -m pm.pipeline evaluate-test --predictions $(OUTPUT) --truth data/truth/test_truth.csv --input $(INPUT)

evaluate-late:    ## link late_test incrementally and score test + late_test
	python -m pm.pipeline evaluate-late

plans:            ## EXPLAIN ANALYZE before/after every index + partition pruning -> docs/query_plans/
	python scripts/capture_plans.py --partitioning

test:
	pytest -q

lint:
	ruff check src tests scripts

serve:
	uvicorn pm.api.app:app --host 0.0.0.0 --port 8000

all:
	$(MAKE) migrate data data-verify load train predict evaluate-test
