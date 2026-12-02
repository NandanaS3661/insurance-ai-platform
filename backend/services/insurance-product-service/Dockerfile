# Insurance Product Service. Build context: backend/ (so the shared package can be installed).
#   docker build -f services/insurance-product-service/Dockerfile backend/
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN useradd --create-home --uid 10001 app
WORKDIR /srv

COPY shared /srv/shared
RUN pip install /srv/shared
COPY services/insurance-product-service/requirements.txt /srv/service/requirements.txt
RUN pip install -r /srv/service/requirements.txt
COPY services/insurance-product-service /srv/service

WORKDIR /srv/service
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2)"
# Migrations run with the migrator role, then the API starts with the app role.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers"]
