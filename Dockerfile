# --- Builder Stage ---
FROM python:3.11-slim AS builder

ENV POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_CREATE=false \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

# Install git and build tools needed for tree-sitter git dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Install Poetry into the system Python before creating the target virtualenv
RUN pip install --no-cache-dir poetry

# Create the target virtualenv
RUN python -m venv $VIRTUAL_ENV

WORKDIR /app

# Copy requirements first for layer caching
COPY pyproject.toml poetry.lock* README.md /app/

# Install dependencies
RUN poetry install --no-root --only main

# Copy project source and install the package
COPY pyttern/ /app/pyttern/
RUN poetry install --only main


# --- Final Stage ---
FROM python:3.11-slim

LABEL org.opencontainers.image.source=https://github.com/JulienLie/Pyttern

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# Copy installed virtualenv and package source from builder
COPY --from=builder /opt/venv /opt/venv
COPY --from=builder /app/pyttern/ /app/pyttern/

EXPOSE 5000

ENTRYPOINT ["pyttern"]
