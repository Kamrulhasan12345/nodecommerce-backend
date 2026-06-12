.PHONY: help install up down migrate daily-features weekly-recsys weekly-train daily-infer api logs test lint aco-trigger monitor hourly-graphrag seed-data daily-central-agent daily-event-features daily-agent-features daily-all migrate-history migrate-downgrade dry-run

help:
	@echo ""
	@echo "  install            install all workspace deps with uv"
	@echo "  up                 start all docker services"
	@echo "  down               stop all docker services"
	@echo "  migrate            run alembic migrations (upgrade head)"
	@echo "  migrate-history    show alembic migration history"
	@echo "  migrate-downgrade  rollback last alembic migration"
	@echo "  daily-features     run EM imputation + feature engineering"
	@echo "  weekly-recsys      retrain LightFM affinity model"
	@echo "  weekly-train       retrain global LightGBM forecast model"
	@echo "  daily-infer        run daily inference (predict + blend)"
	@echo "  hourly-graphrag    materialize Neo4j KG + recompute cache"
	@echo "  monitor            run data quality + staleness checks"
	@echo "  daily-central-agent  run central research agent + event features"
	@echo "  daily-event-features  compute holiday event features"
	@echo "  daily-agent-features  aggregate agent signals"
	@echo "  daily-all          run all daily jobs in sequence"
	@echo "  seed-data          seed 2y of Bangladesh demand data"
	@echo "  seed-data-small    seed 6mo of data (fast)"
	@echo "  seed-dashboard     seed only dashboard tables from existing data"
	@echo "  dry-run            run v3 architecture dry-run simulation"
	@echo "  api                start FastAPI dev server (hot reload)"
	@echo "  logs               tail all docker service logs"
	@echo "  test               run pytest suite"
	@echo "  lint               ruff check + mypy"
	@echo ""

install:
	uv sync --all-packages

up:
	docker compose up -d
	@echo "Postgres  → localhost:5432"
	@echo "Neo4j     → localhost:7474 (browser), 7687 (bolt)"
	@echo "Redis     → localhost:6379"
	@echo "API       → localhost:8000"

down:
	docker compose down

migrate:
	uv run --package migrations alembic upgrade head

migrate-history:
	uv run --package migrations alembic history

migrate-downgrade:
	uv run --package migrations alembic downgrade -1

daily-features:
	uv run daily-features

weekly-recsys:
	uv run weekly-recsys

weekly-train:
	uv run weekly-train

daily-infer:
	uv run daily-infer

daily-central-agent:
	uv run daily-central-agent

daily-event-features:
	uv run daily-event-features

daily-agent-features:
	uv run daily-agent-features

daily-all:
	uv run daily-features && uv run daily-central-agent && uv run daily-agent-features

hourly-graphrag:
	uv run hourly-graphrag

monitor:
	uv run monitor

seed-data:
	uv run seed-data --drop

seed-data-small:
	uv run seed-data --drop --small

seed-dashboard:
	uv run python packages/pipeline/src/pipeline/jobs/seed.py --dashboard

dry-run:
	uv run python scripts/v3_dry_run.py

api:
	uv run --package api uvicorn api.main:app --reload --port 8000

aco-trigger:
	uv run --package aco python -c "import asyncio; from aco.coordinator import ACOCoordinator; asyncio.run(ACOCoordinator().trigger())"

logs:
	docker compose logs -f

test:
	uv run pytest tests/ -v --cov=packages --cov-report=term-missing

lint:
	uv run ruff check packages/ tests/
	uv run mypy packages/
