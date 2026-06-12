FROM python:3.14-slim AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential && \
    rm -rf /var/lib/apt/lists/*

RUN pip install uv==0.5.10

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages/core/ packages/core/
COPY packages/agents/ packages/agents/
COPY packages/knowledge_graph/ packages/knowledge_graph/
COPY packages/feature_store/ packages/feature_store/
COPY packages/recsys/ packages/recsys/
COPY packages/forecasting/ packages/forecasting/
COPY packages/pipeline/ packages/pipeline/
COPY packages/monitoring/ packages/monitoring/

RUN uv sync --package pipeline --frozen

FROM python:3.14-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /app /app
ENV PATH="/app/.venv/bin:$PATH"

# Keep container alive — agents are triggered by POST /signal (via API) or cron.
# To manually run the central agent: docker exec <container> uv run --package agents daily-central-agent
ENTRYPOINT ["tail", "-f", "/dev/null"]
