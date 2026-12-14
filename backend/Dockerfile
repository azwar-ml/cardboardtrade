# Backend image: one image, many roles. The role is chosen at run time with
# CARDBOARD_SERVICES / CARDBOARD_WORKERS / CARDBOARD_RUN_MIGRATIONS / CARDBOARD_RUN_RECOVERY.
# See backend/core/README.md and deploy/README.md. Not yet built in CI (2026-11-29).
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    STOCK_EMAIL_MODE=mock

WORKDIR /app/backend
COPY requirements-lock.txt ./
RUN pip install --no-cache-dir --require-hashes -r requirements-lock.txt

COPY . ./
RUN useradd --create-home --uid 10001 app && install -d -m 0700 -o app -g app /data && chown -R app /app
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/readyz' % os.environ.get('PORT','8000'), timeout=4)"
CMD ["python", "run.py"]
