INPUT ?= data/raw/test.csv
OUTPUT ?= predictions/predictions.csv
GIT_SHA := $(shell git rev-parse --short HEAD 2>/dev/null || echo unknown)
export GIT_SHA

.PHONY: setup db db-reset synthetic load blocking-report train predict evaluate plans test lint serve all

setup:            ## install pinned dependencies + the package
	pip install -r requirements.txt
	pip install -e .

db:               ## start PostgreSQL (schema + indexes load on first start)
	docker compose up -d --wait db

db-reset:         ## wipe the database volume and start fresh
	docker compose down -v
	docker compose up -d --wait db

DATA ?= data/raw

synthetic:        ## generate ~175k synthetic records (4 sources + labels) into data/raw/synthetic
	python scripts/make_synthetic.py --people 50000 --out data/raw/synthetic

load:             ## read + normalise + load into Postgres (DATA=folder or file)
	python -m pm.pipeline load --input $(DATA)

blocking-report:  ## SQL blocking over everything loaded; recall vs labels -> reports/blocking.json
	python -m pm.blocking.report

train:
	python -m pm.pipeline train

predict:
	python -m pm.pipeline predict --input $(INPUT) --output $(OUTPUT)

evaluate:
	python -m pm.pipeline evaluate

plans:            ## EXPLAIN ANALYZE before/after every index + partition pruning -> docs/query_plans/
	python scripts/capture_plans.py --partitioning

test:
	pytest -q

lint:
	ruff check src tests scripts

serve:
	uvicorn pm.api.app:app --host 0.0.0.0 --port 8000

all: db load train predict evaluate
