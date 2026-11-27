#!/usr/bin/env bash
# Installe les addons du cluster : ingress-nginx, cert-manager, monitoring (Prometheus, Grafana, Loki).
# Prérequis : kubectl pointe sur le bon cluster, helm >= 3.14.
set -euo pipefail
cd "$(dirname "$0")/.."

helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx
helm repo add jetstack https://charts.jetstack.io
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo add grafana https://grafana.github.io/helm-charts
helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/
helm repo update

# Requis par l'HPA (absent d'EKS par défaut).
helm upgrade --install metrics-server metrics-server/metrics-server -n kube-system

helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx -n ingress-nginx --create-namespace \
  --set controller.resources.requests.cpu=50m --set controller.resources.requests.memory=96Mi

helm upgrade --install cert-manager jetstack/cert-manager -n cert-manager --create-namespace \
  --set crds.enabled=true
kubectl rollout status deployment/cert-manager-webhook -n cert-manager --timeout=180s
kubectl apply -f kubernetes/monitoring/clusterissuer.yaml

kubectl create namespace monitoring --dry-run=client -o yaml | kubectl apply -f -
# Mot de passe Grafana : généré ici, jamais écrit dans Git.
GRAFANA_PASSWORD="${GRAFANA_PASSWORD:-$(openssl rand -hex 16)}"
kubectl -n monitoring create secret generic grafana-admin \
  --from-literal=admin-user=admin --from-literal=admin-password="$GRAFANA_PASSWORD" \
  --dry-run=client -o yaml | kubectl apply -f -
echo "Mot de passe Grafana (admin) : $GRAFANA_PASSWORD"

helm upgrade --install kube-prometheus-stack prometheus-community/kube-prometheus-stack -n monitoring \
  -f kubernetes/monitoring/values-kube-prometheus-stack.yaml
helm upgrade --install loki grafana/loki-stack -n monitoring -f kubernetes/monitoring/values-loki-stack.yaml

kubectl apply -k kubernetes/monitoring
echo "Addons installés. Grafana : kubectl -n monitoring port-forward svc/kube-prometheus-stack-grafana 3000:80"
