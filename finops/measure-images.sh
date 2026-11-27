#!/usr/bin/env bash
# Mesure la taille des images : AVANT (Dockerfile d'origine, mono-étape) vs APRÈS (multi-stage, non-root).
# Usage : ./finops/measure-images.sh   (depuis la racine du dépôt, Docker requis)
set -euo pipefail
cd "$(dirname "$0")/.."

TMP="$(mktemp -d)"
# Reconstitue l'ancien Dockerfile backend (celui du dépôt d'origine).
cat > "$TMP/Dockerfile.backend.before" <<'DOCKER'
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
DOCKER
cat > "$TMP/Dockerfile.frontend.before" <<'DOCKER'
FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY . .
RUN npm run build
FROM nginx:alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
DOCKER

docker build -q -f "$TMP/Dockerfile.backend.before" -t measure/backend:before backend >/dev/null
docker build -q -t measure/backend:after backend >/dev/null
docker build -q -f "$TMP/Dockerfile.frontend.before" -t measure/frontend:before frontend >/dev/null
docker build -q -t measure/frontend:after frontend >/dev/null

printf '| Image | Avant | Après |\n|---|---|---|\n'
for svc in backend frontend; do
  b=$(docker image inspect measure/$svc:before --format '{{.Size}}')
  a=$(docker image inspect measure/$svc:after --format '{{.Size}}')
  printf '| %s | %d Mo | %d Mo |\n' "$svc" $((b/1024/1024)) $((a/1024/1024))
done
