# syntax=docker/dockerfile:1.7
#
# Run:
#   docker build -t sdk-sql-sample:latest .
#   docker run --rm sdk-sql-sample:latest python -u mock/main.py

FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --upgrade pip \
    && python -m pip wheel --wheel-dir /wheels \
        "neoedgex-v4-app-sdk-python @ git+https://github.com/eCloudEdge-Digital/neoedgex-v4-app-sdk-python.git@v1.0.0" \
        psycopg2-binary

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/opt/sdk-sql-sample

WORKDIR /opt/sdk-sql-sample

COPY --from=builder /wheels /wheels

COPY pyproject.toml /opt/sdk-sql-sample/
COPY src /opt/sdk-sql-sample/src
COPY general /opt/sdk-sql-sample/general
COPY db_schema.json /db_schema.json

# Install from local wheels only.
RUN python -m pip install --no-index --find-links=/wheels neoedgex-v4-app-sdk-python psycopg2-binary \
    && rm -rf /wheels

ENTRYPOINT ["python", "/opt/sdk-sql-sample/general/main.py"]

