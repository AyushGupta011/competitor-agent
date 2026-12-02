FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir -e . && playwright install --with-deps chromium

COPY alembic.ini ./
COPY migrations ./migrations
COPY config ./config

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn signal_stack.interface.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
