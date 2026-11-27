# HelpDesk Cloud — du code à la supervision

Application de gestion de tickets (front Vue.js, API FastAPI, PostgreSQL, stockage objet, file RabbitMQ + worker) livrée et exploitée sur Kubernetes avec CI/CD, Terraform, observabilité, sécurité (ISO 27001) et FinOps.
Projet BC3 — CHAIBOUB Chorouq.

| Besoin | Où |
|---|---|
| Lancer en local | `docs/DEPLOIEMENT.md` §1 |
| Rapport | `docs/RAPPORT.docx` (source : `docs/RAPPORT.md`) |
| Architecture | `docs/architecture.png` |
| Code applicatif | `backend/`, `frontend/` |
| Kubernetes | `kubernetes/` (base + overlays dev/prod + monitoring) |
| Terraform | `infra/` |
| Pipeline | `.github/workflows/` |
| Contrôles ISO 27001 | `docs/SOA.md` |
| Coûts | `docs/FINOPS.md`, `finops/` |
| Tests de résilience | `scripts/resilience-tests.sh`, preuves dans `docs/preuves/` |

```bash
cp .env.example .env   # puis remplir les secrets
docker compose up --build   # http://localhost:8080
```
