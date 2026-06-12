FROM python:3.14-slim AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential && \
    rm -rf /var/lib/apt/lists/*

RUN pip install uv==0.5.10

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages/core/ packages/core/
COPY packages/api/ packages/api/
COPY packages/agents/ packages/agents/
COPY packages/router/ packages/router/
COPY packages/aco/ packages/aco/
COPY packages/feature_store/ packages/feature_store/
COPY packages/forecasting/ packages/forecasting/
COPY packages/recsys/ packages/recsys/
COPY packages/knowledge_graph/ packages/knowledge_graph/
COPY packages/monitoring/ packages/monitoring/

RUN uv sync --package api --frozen

FROM python:3.14-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /app /app
ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
