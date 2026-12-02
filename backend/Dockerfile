# Backend image: one image, many roles. The role is chosen at run time with
# CARDBOARD_SERVICES / CARDBOARD_WORKERS / CARDBOARD_RUN_MIGRATIONS / CARDBOARD_RUN_RECOVERY.
# See backend/core/README.md and deploy/README.md. Not yet built in CI (2026-11-29).
FROM python:3.9-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000 \
    STOCK_EMAIL_MODE=mock

WORKDIR /app/backend
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . ./
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/livez' % os.environ.get('PORT','8000'), timeout=4)"
CMD ["python", "run.py"]
