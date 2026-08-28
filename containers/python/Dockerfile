FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev \
    postgresql-client && \
    rm -rf /var/lib/apt/lists/*
COPY pyproject.toml /build/pyproject.toml
COPY applied_erp /build/applied_erp
WORKDIR /build
RUN pip install --no-cache-dir -e .
WORKDIR /app
