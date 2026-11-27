"""Métriques Prometheus (SLI : disponibilité et latence de l'API)."""

from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter("http_requests_total", "Requêtes HTTP traitées", ["method", "path", "status"])
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "Latence des requêtes HTTP",
    ["method", "path"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
LOGIN_FAILURES = Counter("login_failures_total", "Échecs d'authentification")
ATTACHMENTS_UPLOADED = Counter("attachments_uploaded_total", "Pièces jointes reçues")
