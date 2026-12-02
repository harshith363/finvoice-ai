FROM node:22-slim AS frontend
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY index.html vite.config.js ./
COPY web ./web
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt requirements-gcp.txt ./
RUN pip install --no-cache-dir -r requirements-gcp.txt
COPY finvoice ./finvoice
COPY --from=frontend /app/dist ./dist
ENV FINVOICE_MODE=gcp PYTHONUNBUFFERED=1
CMD ["sh", "-c", "exec uvicorn finvoice.api:app --host 0.0.0.0 --port ${PORT:-8080}"]
