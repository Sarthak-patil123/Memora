ARG UV_SHA
ARG PYTHON_SHA
FROM ghcr.io/astral-sh/uv@sha256:${UV_SHA} AS tools
FROM python@sha256:${PYTHON_SHA} AS build
WORKDIR /srv
COPY --from=tools /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-python-downloads
FROM python@sha256:${PYTHON_SHA}
WORKDIR /srv
COPY --from=build /srv/.venv .venv
COPY app app
COPY simulation simulation
COPY migrations migrations
COPY alembic.ini ./
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["uvicorn","app.server:app","--host","0.0.0.0","--port","8000","--no-access-log"]
