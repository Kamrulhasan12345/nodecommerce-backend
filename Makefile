.PHONY: help install up down migrate daily-features weekly-recsys daily-infer weekly-macro weekly-local api logs test lint aco-trigger

help:
	@echo ""
	@echo "  install          install all workspace deps with uv"
	@echo "  up               start all docker services"
	@echo "  down             stop all docker services"
	@echo "  migrate          run alembic migrations"
	@echo "  daily-features   run daily feature refresh pipeline"
	@echo "  weekly-recsys    retrain LightFM model"
	@echo "  weekly-macro     retrain macro XGBoost model"
	@echo "  weekly-local     retrain all local models (parallel)"
	@echo "  daily-infer      run daily inference pipeline"
	@echo "  api              start FastAPI dev server (hot reload)"
	@echo "  logs             tail all docker service logs"
	@echo "  test             run pytest suite"
	@echo "  aco-trigger      trigger ACO matchmaking run"
	@echo "  lint             ruff check + mypy"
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

daily-features:
	uv run daily-features

weekly-recsys:
	uv run weekly-recsys

weekly-macro:
	uv run weekly-macro

weekly-local:
	uv run weekly-local

daily-infer:
	uv run daily-infer

daily-central-agent:
	uv run daily-central-agent

on-spike-retrigger:
	uv run on-spike-retrigger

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
