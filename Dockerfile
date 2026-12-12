# One image for the hosted demo: web UI, REST API and MCP endpoint on one port,
# SQLite inside the container. (docker-compose.yml runs them as separate services
# on Postgres instead.)
#
#   docker build -t agent-eval-crm . && docker run -p 8000:8000 -e DEMO_MODE=1 agent-eval-crm

FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npm run build

FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    STATIC_DIR=/srv/static \
    MCP_ALLOWED_HOSTS=localhost,localhost:*,127.0.0.1,127.0.0.1:*
WORKDIR /srv

COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api/app ./app
COPY --from=web /web/dist ./static

# SQLite writes ./sandbox.db, so the app user owns the workdir.
RUN useradd --create-home --uid 10001 app && chown app /srv
USER app

EXPOSE 8000
# Render (and most hosts) pass the port in $PORT.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
