# Guide de déploiement et d'exploitation

## 1. En local avec Docker Compose

```bash
cp .env.example .env
# Remplir .env : openssl rand -hex 24 pour chaque mot de passe, openssl rand -hex 32 pour JWT_SECRET_KEY
docker compose up --build
```
- Application : http://localhost:8080 (créer un compte ; l'adresse listée dans `ADMIN_EMAILS` devient administrateur)
- API (Swagger) : http://localhost:8000/docs · MinIO : http://localhost:9001 · RabbitMQ : http://localhost:15672
- Tests : `cd backend && pip install -r requirements-dev.txt && pytest`

## 2. Kubernetes local (minikube)

Prérequis : minikube, kubectl, kustomize, Docker.
```bash
./scripts/dev-minikube.sh          # build, secrets, déploiement dans helpdesk-dev
# ajouter "<minikube ip> helpdesk.local" à /etc/hosts, puis http://helpdesk.local
./scripts/resilience-tests.sh helpdesk-dev | tee docs/preuves/resilience-dev.log
```

## 3. Production sur AWS (EKS)

1. **Bootstrap** et **infrastructure** : voir `infra/README.md`.
2. **Addons** (ingress, cert-manager, monitoring) : `./scripts/install-addons.sh` ; éditer au préalable le domaine dans `kubernetes/overlays/prod/ingress.yaml` et l'e-mail dans `kubernetes/monitoring/clusterissuer.yaml`.
3. **Reporter** dans `kubernetes/overlays/prod/configmap-patch.yaml` les noms de buckets issus de `terraform output`.
4. **GitHub** (Settings) :
   - *Secrets* : `POSTGRES_PASSWORD`, `RABBITMQ_PASSWORD`, `JWT_SECRET_KEY` (hexadécimaux)
   - *Variables* : `AWS_REGION`, `EKS_CLUSTER_NAME`, `AWS_DEPLOY_ROLE_ARN`, `AWS_TERRAFORM_ROLE_ARN`, `APP_ROLE_ARN`, `TF_STATE_BUCKET`, `ADMIN_EMAILS`, puis `DEPLOY_ENABLED=true`
   - *Environments* : créer `production` (approbation manuelle recommandée)
   - *Branches* : protéger `main` (CI obligatoire, revue)
   - *Packages* : rendre les images GHCR publiques, ou créer un `imagePullSecret`
5. Un `git push` sur `main` lance : lint → tests → build → scan → push → déploiement avec attente de la bonne santé et **retour arrière automatique** (`kubectl rollout undo`).
6. DNS : pointer le domaine vers le Load Balancer de `ingress-nginx` (`kubectl -n ingress-nginx get svc`).

## 4. Stratégie de déploiement

- **En place : rolling update** (`maxUnavailable: 0`, `maxSurge: 1`). Un pod neuf doit être *ready* avant qu'un ancien soit retiré ; `PodDisruptionBudget` pour les maintenances de nœuds.
- **Évolution canary** (non implémentée) : un second Deployment `backend-canary` + Ingress avec `nginx.ingress.kubernetes.io/canary: "true"` et `canary-weight: "10"`, promu si le taux d'erreurs reste sous le SLO.

## 5. Restauration d'une sauvegarde

```bash
aws s3 ls s3://<backups_bucket>/backups/postgres/
aws s3 cp s3://<backups_bucket>/backups/postgres/helpdesk-<date>.sql.gz - | gunzip \
  | kubectl -n helpdesk-prod exec -i postgres-0 -- psql -U helpdesk_user -d helpdesk_db
```
Test à réaliser une fois et à capturer dans `docs/preuves/` (une sauvegarde non testée n'est pas une sauvegarde).

## 6. Dépannage rapide

| Symptôme | Piste |
|---|---|
| Pod backend `CrashLoopBackOff` avec « Variable d'environnement obligatoire manquante » | Le Secret `helpdesk-secrets` est absent ou incomplet |
| Pièce jointe reste `pending` | Voir les logs du worker et la file `attachment_processing.dlq` dans RabbitMQ |
| PVC en `Pending` sur EKS | Pilote EBS CSI absent : `kubectl -n kube-system get pods -l app.kubernetes.io/name=aws-ebs-csi-driver` |
| HPA affiche `<unknown>` | metrics-server absent (`minikube addons enable metrics-server`) |
