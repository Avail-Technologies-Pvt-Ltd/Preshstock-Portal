# syntax=docker/dockerfile:1.4
# Dockerfile — freshstock-portal
# Company-scoped multi-branch cloud portal for FreshStock

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq5 \
    libpq-dev \
    curl \
    netcat-traditional \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

COPY requirements-docker.txt requirements.txt /app/
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --upgrade pip && \
    pip install --timeout=120 --retries=5 -r requirements-docker.txt

COPY . /app/

RUN mkdir -p /app/logs /app/media /app/staticfiles /app/tmp /app/data

ARG BUILD_HASH=unknown
ENV APP_BUILD_HASH=${BUILD_HASH}

ENV DJANGO_SETTINGS_MODULE=freshstock_hub.settings_prod
ENV DEBUG=False

RUN sed -i 's/\r$//' /app/entrypoint.sh && chmod +x /app/entrypoint.sh

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
  CMD curl -f http://localhost:8000/health/ || exit 1

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--timeout", "120", "freshstock_hub.wsgi:application"]
