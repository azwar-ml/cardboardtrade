# Frontend image (website + console). Build context is the REPO ROOT, because
# lib/trade/db.ts reads backend/agents/supplier_discovery/schema.sql on a fresh DB.
#   docker build -f frontend/Dockerfile .
# Not yet tested with Docker (2026-11-29). See deploy/README.md.
FROM node:24-bookworm-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends python3 make g++ && rm -rf /var/lib/apt/lists/*
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
COPY backend/agents/supplier_discovery/schema.sql /app/backend/agents/supplier_discovery/schema.sql
COPY backend/core/console.sql /app/backend/core/console.sql
RUN npm run build

FROM node:24-bookworm-slim
ENV NODE_ENV=production PORT=3000
WORKDIR /app/frontend
COPY --from=build /app /app
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app
EXPOSE 3000
CMD ["npm", "start"]
