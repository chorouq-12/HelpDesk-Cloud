#!/usr/bin/env bash
# Tests de résilience Kubernetes — à lancer, puis capturer la sortie pour le rapport (docs/preuves/).
#   ./scripts/resilience-tests.sh helpdesk-prod | tee docs/preuves/resilience-$(date +%F).log
set -uo pipefail
NS="${1:-helpdesk-dev}"
BASE_URL="${BASE_URL:-http://helpdesk.local}"
step() { printf '\n===== %s =====\n' "$*"; date -u +%FT%TZ; }

step "0. État initial"
kubectl -n "$NS" get pods,hpa

step "1. Suppression d'un pod backend : le service doit rester disponible"
( for i in $(seq 1 40); do curl -s -o /dev/null -w "%{http_code} " "$BASE_URL/api/health"; sleep 0.5; done; echo ) &
PROBE=$!
VICTIM=$(kubectl -n "$NS" get pod -l app=backend -o jsonpath='{.items[0].metadata.name}')
kubectl -n "$NS" delete pod "$VICTIM" --wait=false
wait $PROBE
kubectl -n "$NS" rollout status deployment/backend --timeout=120s
kubectl -n "$NS" get pods -l app=backend

step "2. Suppression du pod PostgreSQL : les données doivent survivre (PVC)"
kubectl -n "$NS" delete pod postgres-0
kubectl -n "$NS" wait --for=condition=Ready pod/postgres-0 --timeout=180s
kubectl -n "$NS" exec postgres-0 -- psql -U helpdesk_user -d helpdesk_db -c "SELECT count(*) AS tickets FROM tickets;"

step "3. Rolling update sans interruption"
( for i in $(seq 1 60); do curl -s -o /dev/null -w "%{http_code} " "$BASE_URL/api/health"; sleep 0.5; done; echo ) &
PROBE=$!
kubectl -n "$NS" rollout restart deployment/backend
kubectl -n "$NS" rollout status deployment/backend --timeout=180s
wait $PROBE

step "4. Autoscaling : charge sur l'API (nécessite 'hey' : go install github.com/rakyll/hey@latest)"
if command -v hey >/dev/null; then
  hey -z 90s -c 80 "$BASE_URL/api/" >/dev/null &
  for i in $(seq 1 9); do sleep 10; kubectl -n "$NS" get hpa backend --no-headers; done
  wait
  echo "Retour au calme (la décroissance prend ~2 à 5 minutes) :"; kubectl -n "$NS" get hpa backend --no-headers
else
  echo "hey absent : installer l'outil puis relancer l'étape."
fi

step "5. Panne de RabbitMQ : le worker doit se reconnecter seul"
kubectl -n "$NS" delete pod rabbitmq-0
kubectl -n "$NS" wait --for=condition=Ready pod/rabbitmq-0 --timeout=180s
sleep 20
kubectl -n "$NS" logs deployment/worker --tail=5
kubectl -n "$NS" get pods
