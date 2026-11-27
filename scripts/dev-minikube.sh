#!/usr/bin/env bash
# Environnement de dev Kubernetes local (minikube) : build des images, secrets, déploiement.
set -euo pipefail
cd "$(dirname "$0")/.."
NS=helpdesk-dev

minikube start --cpus=4 --memory=6g
minikube addons enable ingress
minikube addons enable metrics-server   # nécessaire au HPA

# Les images sont construites directement dans le démon Docker de minikube.
eval "$(minikube docker-env)"
docker build -t helpdesk-backend:dev backend
docker build -t helpdesk-frontend:dev frontend
docker build -t helpdesk-backup:dev backup

kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" get secret helpdesk-secrets >/dev/null 2>&1 || kubectl -n "$NS" create secret generic helpdesk-secrets \
  --from-literal=POSTGRES_PASSWORD="$(openssl rand -hex 24)" \
  --from-literal=RABBITMQ_USER=helpdesk_user \
  --from-literal=RABBITMQ_PASSWORD="$(openssl rand -hex 24)" \
  --from-literal=JWT_SECRET_KEY="$(openssl rand -hex 32)" \
  --from-literal=ADMIN_EMAILS="${ADMIN_EMAILS:-}" \
  --from-literal=MINIO_ROOT_USER=helpdesk_admin \
  --from-literal=MINIO_ROOT_PASSWORD="$(openssl rand -hex 24)"

# Images locales (tag :dev, donc imagePullPolicy IfNotPresent par défaut : pas de pull du registre).
TMP="$(mktemp -d)"
cp -r kubernetes "$TMP/"
(cd "$TMP/kubernetes/overlays/dev" && kustomize edit set image \
  helpdesk-backend=helpdesk-backend:dev \
  helpdesk-frontend=helpdesk-frontend:dev \
  helpdesk-backup=helpdesk-backup:dev)
kubectl kustomize "$TMP/kubernetes/overlays/dev" | kubectl apply -f -
kubectl -n "$NS" rollout status deployment/backend --timeout=300s

echo "Ajoutez à /etc/hosts :  $(minikube ip)  helpdesk.local   puis ouvrez http://helpdesk.local"
