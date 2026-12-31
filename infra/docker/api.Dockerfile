FROM ghcr.io/astral-sh/uv:0.12.5 AS tools
FROM python:3.12-slim
WORKDIR /srv
COPY --from=tools /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY app app
COPY simulation simulation
COPY migrations migrations
COPY alembic.ini ./
RUN mkdir /artifacts && chown 10001 /artifacts
USER 10001
CMD [".venv/bin/uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "8000"]
