FROM python:3.14-slim AS builder

RUN pip install uv==0.5.0

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages/core/ packages/core/
COPY packages/knowledge_graph/ packages/knowledge_graph/

# Agents package not added yet — once created, uncomment:
# COPY packages/agents/ packages/agents/

RUN uv sync --frozen

FROM python:3.14-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /app /app
ENV PATH="/app/.venv/bin:$PATH"

CMD ["uv", "run", "--package", "agents", "python", "-m", "agents.main"]
