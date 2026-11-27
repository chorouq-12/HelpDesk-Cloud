---
title: "HelpDesk Cloud — Du code à la supervision"
subtitle: "Déploiement et exploitation d'une application web cloud-native"
author: "CHAIBOUB Chorouq"
date: "Novembre 2026"
lang: fr-FR
---

**Bloc visé :** BC3 — Implémenter et automatiser le déploiement des solutions de données sur le cloud et on-premise (compétences C6.1 à C8.2).
**Dépôt :** HelpDesk-Cloud (code du front, du back et du worker, Dockerfiles, manifests Kubernetes, Terraform, pipeline CI/CD).

> **Note pour la relecture** — Les passages marqués ⚠️ sont des mesures ou des captures d'écran que seul un déploiement réel peut produire (tests de résilience, tableaux de bord, tailles d'images, facture). Elles sont listées en fin de document.

# 1. Contexte et objectifs

L'énoncé demande de concevoir, déployer puis exploiter une application trois tiers sur Kubernetes, livrée en continu, provisionnée par du code, supervisée, sécurisée et optimisée. Il précise que l'effort porte sur la chaîne d'ingénierie et d'exploitation plutôt que sur la richesse fonctionnelle : « une chaîne d'exploitation solide sur une application simple vaut mieux que l'inverse ».

J'ai retenu un domaine volontairement modeste, la **gestion de tickets de support (helpdesk)**, avec trois entités métier (utilisateurs, tickets, pièces jointes). Il couvre les deux contraintes de cadrage : un téléversement de fichier (donc du stockage objet) et une tâche de fond (le contrôle des pièces jointes, donc une file de messages et un worker).

| Domaine de l'énoncé | Ce qui a été réalisé | Section |
|---|---|---|
| Conteneurisation et traitements (C6.2, C7.1) | 3 images multi-stage non-root, `docker compose` complet | 3 |
| Orchestration (C7.1, C8.1, C6.1) | Kubernetes : Deployments, StatefulSets, Ingress, HPA, PVC, probes, requests/limits | 4 |
| CI/CD et IaC (C7.2, C7.3, C8.2) | GitHub Actions, Terraform (VPC, EKS, S3, IAM) | 5, 6 |
| Observabilité, sécurité, FinOps (C8.1, C6.3, C6.4) | Prometheus, Grafana, Loki, SLO ; contrôles ISO 27001 ; coûts chiffrés | 7, 8, 9 |

# 2. Architecture

![Architecture de la plateforme](architecture.png){width=100%}

## 2.1 Composants

| Composant | Technologie | Rôle |
|---|---|---|
| Front-end | Vue 3 + Vite, servi par nginx | SPA de connexion, gestion des tickets, dépôt et téléchargement de pièces jointes |
| Back-end | FastAPI (Python 3.12), stateless | API REST, authentification JWT, logique métier, métriques |
| Base de données | PostgreSQL 16 | Utilisateurs, tickets, métadonnées des pièces jointes |
| Stockage objet | Amazon S3 (MinIO en local) | Fichiers téléversés et sauvegardes de la base |
| File de messages | RabbitMQ | Publication d'une tâche à chaque pièce jointe reçue |
| Worker | Même image que l'API, autre commande | Calcule l'empreinte SHA-256, contrôle le type réel du fichier, met à jour le statut |

## 2.2 Flux d'une pièce jointe

1. L'utilisateur envoie un fichier au back (`POST /tickets/{id}/attachments`) : contrôle de taille et de propriété du ticket.
2. Le back dépose l'objet dans S3 (chiffré côté serveur), enregistre une ligne `attachment` au statut `pending` et publie `{attachment_id}` dans la file.
3. Le worker récupère le message, lit le fichier, calcule son SHA-256, vérifie que la signature du contenu correspond au type déclaré et que l'extension n'est pas exécutable, puis passe le statut à `clean` ou `rejected`.
4. Un message en échec n'est pas perdu : il part dans la file `attachment_processing.dlq` (dead-letter).

Ce découplage est le cœur de l'exercice d'orchestration : le worker est un service à part entière, avec son propre cycle de vie, sa supervision et son autonomie de reconnexion.

## 2.3 Choix techniques et justifications

- **FastAPI** : API légère, typée, documentation OpenAPI native ; stateless, donc compatible avec l'autoscaling horizontal.
- **Même image pour l'API et le worker** : un seul artefact à construire, scanner et publier ; seule la commande diffère.
- **Front servi par nginx qui relaie `/api` vers le back** : le navigateur parle à une seule origine, ce qui supprime le CORS et évite de figer une URL d'API dans le build. La même image fonctionne en `docker compose` et sur Kubernetes.
- **PostgreSQL et RabbitMQ dans le cluster (StatefulSets avec volumes)** plutôt que des services managés : choix pédagogique qui démontre le stockage persistant exigé par l'énoncé et limite le coût. En production réelle, RDS et Amazon MQ seraient préférables (voir section 10).
- **S3 plutôt que MinIO en production** : un service managé durable et chiffré, accessible sans clé statique grâce à IRSA. Le code accepte les deux (`S3_ENDPOINT` vide pour AWS, renseigné pour MinIO), ce qui garde l'environnement local et de test à l'identique.
- **Kubernetes managé (EKS)** : plan de contrôle géré, intégration native avec IAM (IRSA) et EBS.

# 3. Conteneurisation et architecture applicative

## 3.1 Dockerfiles

| Image | Construction | Exécution |
|---|---|---|
| `backend` | Étape 1 : création d'un environnement virtuel et installation des dépendances. Étape 2 : copie du seul venv et du code dans `python:3.12-slim` | Utilisateur non-root (UID 10001), `HEALTHCHECK` intégré |
| `frontend` | Étape 1 : `npm ci` et build Vite. Étape 2 : fichiers statiques dans `nginx-unprivileged` | Non-root, écoute sur 8080, `HEALTHCHECK` |
| `backup` | `postgres:16-alpine` + AWS CLI | Non-root (UID 70), script de sauvegarde (`pg_dump`, compression, envoi vers S3) |

Points d'attention : `.dockerignore` pour chaque contexte, dépendances Python épinglées, `npm ci` à la place de `npm install` pour un build reproductible, aucun secret dans les images ni dans les `ENV`. Les tests, la configuration de lint et le fichier `requirements-dev.txt` sont exclus de l'image de production.

## 3.2 Docker Compose

Le fichier `docker-compose.yml` lance toute la stack (front, back, worker, base, MinIO, RabbitMQ) avec :

- des **healthchecks** et des `depends_on` conditionnés (le back attend la base, la file et le stockage) ;
- des **secrets lus dans `.env`** (ignoré par Git) : une variable manquante fait échouer `docker compose up` avec un message explicite ;
- deux **réseaux** : seuls le front et le back communiquent ; les services de données ne sont pas joignables depuis l'extérieur. Les consoles d'administration (MinIO, RabbitMQ) sont publiées uniquement sur `127.0.0.1`.

## 3.3 Corrections apportées à la première version

L'analyse de la première version du dépôt a révélé des défauts que j'ai corrigés avant d'aller plus loin :

| Défaut initial | Correction |
|---|---|
| URL de l'API figée à `localhost:8001` dans le front (le back écoutait sur 8000) | URL relative `/api`, relayée par nginx |
| Front exposé sur un mauvais port dans le compose | nginx sur 8080, publié en 8080 |
| Routes `/tickets` sans authentification | JWT obligatoire, propriété des tickets, rôle administrateur |
| Mots de passe en clair dans le compose, les manifests et les valeurs par défaut du code | Variables obligatoires sans défaut, Secrets Kubernetes créés hors Git |
| Worker qui se contentait d'afficher des messages, sans reconnexion | Traitement réel, reconnexion avec attente croissante, arrêt propre sur SIGTERM, dead-letter |
| Sonde de liveness du worker toujours vraie (`os.kill(1, 0)`) | Fichier de pulsation rafraîchi par la boucle de consommation ; la sonde vérifie son âge |
| `create_all()` exécuté par chaque réplica au démarrage | Verrou consultatif PostgreSQL et attente de la base |
| Erreurs internes renvoyées au client (`str(e)`) | Messages génériques, détails dans les logs |

# 4. Orchestration Kubernetes

## 4.1 Organisation des manifests

Les manifests sont organisés avec **Kustomize** : une `base/` commune, un composant `minio/` (développement uniquement), et deux **overlays** `dev` et `prod`. Chaque overlay impose son namespace (`helpdesk-dev`, `helpdesk-prod`) et ses valeurs propres : la production utilise S3 et un `StorageClass` chiffré, le développement utilise MinIO.

## 4.2 Ressources déployées

| Ressource | Détail |
|---|---|
| Deployments | `backend` (2 à 5 réplicas), `worker`, `frontend` (2 réplicas) |
| StatefulSets | `postgres` (5 Gio) et `rabbitmq` (1 Gio) avec `volumeClaimTemplates` : les données survivent à la perte d'un pod |
| Services | `ClusterIP` pour tous ; **aucun port d'administration exposé** |
| Ingress | NGINX, TLS via cert-manager ; une seule entrée publique vers le front |
| ConfigMap / Secret | Configuration non sensible dans `helpdesk-config` ; secrets dans `helpdesk-secrets`, créé par la CI ou par le script, jamais dans Git |
| HPA | Backend entre 2 et 5 réplicas à 70 % de CPU moyen, fenêtre de stabilisation de 2 minutes à la baisse |
| PodDisruptionBudget | Au moins 1 pod backend disponible pendant les maintenances |
| CronJob | Sauvegarde quotidienne de PostgreSQL vers S3 |
| NetworkPolicies | Refus par défaut en entrée, puis autorisations explicites (front→back, back et worker→base et file, supervision→métriques) |

## 4.3 Requests, limits et sondes

Chaque conteneur déclare des `requests` (base du placement et du calcul de l'HPA) et des `limits`. Le back utilise 100 m de CPU et 128 Mio de mémoire en demande, 500 m et 384 Mio en plafond. Trois sondes distinctes :

- **startup** : laisse au back le temps d'attendre la base sans être tué ;
- **liveness** sur `/health` : le processus répond ;
- **readiness** sur `/ready` : la base répond. Un pod dont la base est injoignable est retiré du Service sans être redémarré inutilement.

Le contexte de sécurité est durci : non-root, `readOnlyRootFilesystem` pour le back, le worker et le front, capacités Linux supprimées, profil seccomp `RuntimeDefault`.

## 4.4 Tests de résilience

Le script `scripts/resilience-tests.sh` exécute cinq scénarios et trace chaque étape :

| # | Scénario | Résultat attendu | Résultat observé |
|---|---|---|---|
| 1 | Suppression d'un pod backend pendant une sonde continue sur `/api/health` | Aucune réponse en erreur : l'autre réplica prend le relais, le pod est recréé | ⚠️ à compléter (capture) |
| 2 | Suppression du pod `postgres-0` | Le pod revient et les tickets sont toujours présents (volume persistant) | ⚠️ à compléter |
| 3 | `rollout restart` du backend sous sonde | Zéro requête en échec (`maxUnavailable: 0`) | ⚠️ à compléter |
| 4 | Charge avec `hey` (80 connexions, 90 s) | Le HPA passe de 2 à plusieurs réplicas, puis redescend | ⚠️ à compléter (capture de `kubectl get hpa`) |
| 5 | Suppression du pod RabbitMQ | Le worker se reconnecte seul, les messages durables sont conservés | ⚠️ à compléter |

# 5. CI/CD

## 5.1 Pipeline

Le pipeline GitHub Actions (`.github/workflows/ci.yml`) s'exécute à chaque *push* et *pull request* :

| Étape | Contenu | Bloquant |
|---|---|---|
| `backend` | `ruff check`, `ruff format --check` (règles de sécurité « S »), `pytest` (19 tests : authentification, isolation entre utilisateurs, validation, pièces jointes, worker) | Oui |
| `frontend` | `npm ci`, `npm audit` (niveau *high*), `npm run build` | Oui |
| `iac` | `terraform fmt` et `validate`, `kustomize build` + `kubeconform` sur les overlays | Oui |
| `security` | Trivy : secrets et vulnérabilités des dépendances (bloquant) ; configurations Docker / Kubernetes / Terraform (informatif) | Oui / Non |
| `images` | Build, **scan Trivy de l'image**, puis push vers GHCR avec les tags `sha-<commit>`, `latest` et le tag de version | Oui |
| `deploy` | Déploiement en production, voir 5.2 | — |

Le scan précède le push : une image avec une vulnérabilité HIGH ou CRITICAL corrigeable n'est jamais publiée. Le cache de build (GitHub Actions cache) accélère les exécutions.

## 5.2 Stratégie de déploiement

- **Authentification sans secret AWS stocké** : GitHub s'authentifie auprès d'AWS par **OIDC**. La relation de confiance n'accepte que ce dépôt, la branche `main` pour le déploiement, et l'environnement `production` pour Terraform.
- **Rolling update** : `maxUnavailable: 0`, `maxSurge: 1`. Un nouveau pod doit être prêt avant le retrait d'un ancien.
- **Retour arrière automatique** : la CI attend `kubectl rollout status` ; en cas d'échec ou de dépassement du délai, elle exécute `kubectl rollout undo` et échoue.
- **Secret applicatif** : créé depuis les *secrets GitHub* au moment du déploiement.
- **Évolutions documentées** : canary via les annotations de l'Ingress NGINX, ou blue/green avec deux Deployments (non implémentés : voir section 10).

# 6. Infrastructure as Code (Terraform)

L'infrastructure se reconstruit depuis zéro avec deux racines :

| Racine | Contenu |
|---|---|
| `infra/bootstrap` | Bucket d'état (versionné, chiffré, accès public bloqué), fournisseur OIDC GitHub, rôles `deploy` et `terraform` |
| `infra/terraform` | VPC sur 2 zones, cluster EKS et groupe de nœuds, pilote EBS CSI, deux buckets S3, clé KMS, rôle IAM applicatif (IRSA) |

Points notables :

- **État distant** dans S3 avec verrouillage natif (`use_lockfile`), pour un travail reproductible et sans conflit.
- **Modules communautaires** (`terraform-aws-modules/vpc`, `eks`, `iam`) en versions contraintes : on ne réécrit pas ce qui est éprouvé.
- **Variables et validation** : capacité des nœuds (`ON_DEMAND` ou `SPOT`), taille du groupe, CIDR autorisés à joindre l'API du cluster.
- **Sorties** : noms des buckets, ARN du rôle IRSA, commande de configuration de `kubectl`.
- Une **dépendance circulaire** classique (le rôle du pilote EBS a besoin de l'OIDC du cluster, que le cluster ne peut fournir qu'une fois créé) est évitée en déclarant le pilote hors du module EKS.

Le déroulé complet (`bootstrap` → `terraform apply` → addons → déploiement) est décrit dans `infra/README.md` et `docs/DEPLOIEMENT.md`. Un workflow manuel `terraform.yml` permet `plan`, `apply` ou `destroy` depuis l'environnement `production`.

# 7. Observabilité

## 7.1 Instrumentation

- **Métriques** (`/metrics`, format Prometheus) : `http_requests_total{method,path,status}` et `http_request_duration_seconds` (histogramme) par route *template* (pour éviter l'explosion de cardinalité), `login_failures_total`, `attachments_uploaded_total` côté API ; `worker_attachments_processed_total{result}` et durée de traitement côté worker, exposées sur le port 9100.
- **Logs** : JSON structuré sur la sortie standard (horodatage, niveau, route, statut, durée), collectés par Promtail dans Loki, consultables dans Grafana. Un logger `security` trace les événements sensibles. Les mots de passe et jetons ne sont jamais écrits.
- Le point `/metrics` n'est pas accessible depuis Internet : nginx le bloque, il n'est joignable que dans le cluster par Prometheus.

## 7.2 Pile de supervision

`kube-prometheus-stack` (Prometheus, Alertmanager, Grafana, kube-state-metrics) et `loki-stack`, installés par `scripts/install-addons.sh`. Deux `ServiceMonitor` désignent le back et le worker. Le mot de passe Grafana est généré à l'installation, jamais écrit dans Git.

## 7.3 SLI / SLO

| SLO | Indicateur (SLI) | Objectif | Fenêtre |
|---|---|---|---|
| Disponibilité de l'API | Part des requêtes sans erreur 5xx | **99 %** | 30 jours |
| Latence de l'API | Part des requêtes servies en moins de 500 ms | **95 %** | 5 min glissantes |

Les SLI sont calculés par des *recording rules* (`helpdesk:availability:ratio_rate30d`, `helpdesk:latency:under500ms_ratio_rate5m`). Le budget d'erreur de 1 % représente environ 7 heures par mois.

## 7.4 Tableau de bord et alertes

Le tableau de bord « HelpDesk Cloud — SLO & exploitation » (chargé automatiquement par Grafana) présente : les deux SLI, le nombre de pods disponibles, les alertes actives, le débit par route, le taux d'erreurs, les latences p50/p95/p99, le CPU des pods (lecture de l'autoscaling), les pièces jointes reçues et traitées, et les échecs de connexion.

| Alerte | Condition | Gravité |
|---|---|---|
| `HelpDeskHighErrorRate` | Plus de 5 % d'erreurs 5xx pendant 5 min | Critique |
| `HelpDeskBackendDown` | Aucun pod backend ne répond pendant 2 min | Critique |
| `HelpDeskHighLatencyP95` | p95 > 1 s pendant 10 min | Avertissement |
| `HelpDeskWorkerStalled` | Des fichiers arrivent mais aucun n'est traité depuis 15 min | Avertissement |
| `HelpDeskLoginFailuresBurst` | Plus de 20 échecs de connexion en 5 min | Avertissement |
| `HelpDeskPodRestarting` | Plus de 3 redémarrages en 15 min | Avertissement |

⚠️ Captures à joindre : tableau de bord Grafana sous charge, une alerte déclenchée (par exemple en arrêtant le back).

# 8. Sécurité et conformité ISO/IEC 27001:2022

Chaque mesure est rattachée à un contrôle de l'Annexe A, avec le fichier où la vérifier et les limites connues dans la déclaration d'applicabilité (annexe A). Synthèse :

| Thème | Mise en œuvre | Contrôles |
|---|---|---|
| Chiffrement | TLS à l'Ingress ; S3 en TLS uniquement et chiffré par clé KMS à rotation ; EBS, disques de nœuds et Secrets Kubernetes chiffrés ; Argon2 pour les mots de passe | A.8.24 |
| Moindre privilège | Rôle IAM limité aux deux buckets et à la clé ; sauvegardes en écriture seule ; utilisateurs cloisonnés ; pods non-root | A.5.15, A.8.2, A.8.3 |
| Authentification | JWT à expiration courte, Argon2, comptes désactivables, échecs comptés | A.8.5 |
| Secrets | Aucun secret dans Git ni dans les images ; démarrage refusé si absent ; pas de clé AWS statique (OIDC et IRSA) ; scan de secrets en CI | A.5.17, A.8.12 |
| Journalisation et supervision | Logs JSON et logger de sécurité, audit EKS, Loki ; Prometheus, Grafana, alertes | A.8.15, A.8.16 |
| Sauvegarde | `pg_dump` quotidien vers un bucket versionné, chiffré, rétention 30 jours | A.8.13 |
| Configuration en code | Terraform, Kustomize, workflows, état distant verrouillé | A.8.9 |
| Séparation des environnements | Namespaces et overlays dev / prod, Pod Security Admission | A.8.31 |
| Accès au code | Dépôt Git, CI obligatoire, rôles AWS restreints à `main` et à l'environnement `production` | A.8.4 |
| Sécurité dans le pipeline | Tests, lint sécurité, Trivy (dépendances et images), `npm audit` ; contrôle des fichiers par le worker | A.8.25, A.8.28, A.8.7 |

Un contrôle d'isolation est vérifié par test automatique : un utilisateur qui demande le ticket d'un autre reçoit une réponse 404, et l'événement `access_denied` est journalisé.

# 9. FinOps

## 9.1 Coût chiffré

Estimation mensuelle pour l'architecture cible (2 nœuds `t3.medium`, région `eu-west-3`), calculée par `finops/cost_estimate.py`. Les prix des instances EC2 viennent d'un relevé public ; les autres prix unitaires sont des hypothèses à confirmer dans l'AWS Pricing Calculator ⚠️.

| Poste | Référence ($/mois) |
|---|---|
| Plan de contrôle EKS | 73,0 |
| 2 × t3.medium on-demand (0,0472 $/h) | 68,9 |
| NAT Gateway × 2 + trafic | 71,5 |
| Volumes EBS gp3 | 6,3 |
| S3 et clé KMS | 1,5 |
| **Total de référence** | **≈ 221** |

## 9.2 Optimisations appliquées

| # | Optimisation | Où | Effet estimé |
|---|---|---|---|
| 1 | Une seule NAT Gateway (compromis : pas de redondance de sortie) | `main.tf` | ≈ −35 $/mois |
| 2 | Nœuds Spot (variable `node_capacity_type`) : ≈ 0,0094 $/h contre 0,0472 $/h | `variables.tf` | ≈ −55 $/mois |
| 3 | Cycle de vie S3 : Standard-IA après 30 jours, purge des anciennes versions, abandon des envois incomplets ; `bucket_key_enabled` réduit les appels KMS | `storage.tf` | Faible à cette échelle, croissant avec les données |
| 4 | Images multi-stage : moins de stockage, de transfert et de temps de démarrage | Dockerfiles | ⚠️ à mesurer |
| 5 | Requests/limits proches du besoin + autoscaling | Manifests | ⚠️ à mesurer |
| 6 | Environnement détruit hors démonstration (40 h/mois) | `terraform.yml` | ≈ −115 $/mois par rapport au scénario 2 |

**Cumul** : on passe de ≈ 221 à ≈ 131 $/mois en appliquant les optimisations 1 et 2 (−41 %), et à ≈ 16 $/mois si le cluster n'existe que 40 heures par mois.

## 9.3 Mesures

⚠️ Tableau à compléter après exécution de `finops/measure-images.sh` et de `kubectl top pods` : tailles des images avant / après (Mo), consommation réelle des pods comparée aux requests, capture du calculateur ou de Cost Explorer.

# 10. Difficultés, arbitrages et limites

## 10.1 Arbitrages assumés

| Choix | Alternative | Raison de l'arbitrage |
|---|---|---|
| PostgreSQL et RabbitMQ dans le cluster | RDS, Amazon MQ | Démontre le stockage persistant et le coût ; en production réelle, un service managé (sauvegardes, haute disponibilité) serait préférable |
| Rolling update avec retour arrière | Canary, blue/green | Suffisant pour la charge du projet, simple à raisonner ; le canary est documenté mais pas implémenté |
| Secret créé par la CI depuis les secrets GitHub | External Secrets / AWS Secrets Manager | Évite une dépendance supplémentaire ; limite : les valeurs transitent par GitHub |
| Une seule NAT Gateway | Une par zone | Économie de ≈ 35 $/mois contre une moindre redondance |
| Images publiques sur GHCR | Registre privé + `imagePullSecret` | Aucun secret dans les images ; l'application n'embarque aucune donnée sensible |
| Trafic interne non chiffré | Service mesh (mTLS) | Complexité et ressources ; compensé par les NetworkPolicies |
| Rôle Terraform très large (`AdministratorAccess`) | Politique sur mesure | Simplicité pédagogique ; accessible uniquement depuis l'environnement protégé `production` |

## 10.2 Difficultés techniques rencontrées

- **Cohérence entre environnements** : le même code devait fonctionner avec MinIO (local) et S3 (production, sans clé). Solution : un endpoint et des clés optionnels, l'identité du pod faisant le reste.
- **Résolution des identifiants** dans l'URL de la base : Kubernetes interpole `$(POSTGRES_PASSWORD)`, ce qui impose des mots de passe hexadécimaux.
- **Sonde du worker** : un processus bloqué sur une connexion morte paraît « vivant » ; d'où la pulsation basée sur un fichier.
- **Dépendance circulaire Terraform** entre le cluster et le rôle du pilote de volumes.
- ⚠️ *À compléter avec vos propres difficultés rencontrées lors du déploiement réel (erreurs, temps perdu, solutions).*

## 10.3 Limites et perspectives

Absence de MFA et de limitation de débit (compensée par l'alerte sur les échecs de connexion) ; le worker ne remplace pas un antivirus (ClamAV serait la suite logique) ; aucun canal de notification Alertmanager ; pas de migrations de schéma versionnées (Alembic) ; pas de sauvegarde inter-régions ; rôle CI à restreindre au namespace.

# 11. Conclusion

Le projet livre une chaîne complète, de la modification du code à la supervision en production : une image n'est publiée qu'après lint, tests et scan ; le déploiement s'effectue sans interruption et se rétablit seul en cas d'échec ; l'infrastructure se reconstruit depuis zéro ; l'exploitation s'appuie sur des SLO mesurés et des alertes ; chaque mesure de sécurité est rattachée à un contrôle ISO 27001 ; et le coût est chiffré, avec des leviers chiffrés eux aussi.

# Annexe A — Déclaration d'applicabilité

Périmètre : plateforme HelpDesk Cloud (application, chaîne CI/CD, infrastructure AWS). Les contrôles non listés ne sont pas retenus ou relèvent de l'organisation (RH, physique), hors périmètre du projet.

| Contrôle | Mesure mise en place | Où le vérifier dans le dépôt | Écart / limite connue |
|---|---|---|---|
| **A.8.24** Cryptographie | TLS sur l'Ingress (cert-manager / Let's Encrypt) ; S3 : politique « TLS uniquement » + chiffrement SSE-KMS (clé avec rotation) ; volumes EBS et disques de nœuds chiffrés ; Secrets Kubernetes chiffrés par KMS ; mots de passe hachés Argon2 | `infra/terraform/storage.tf`, `main.tf` ; `kubernetes/overlays/prod/{ingress,storageclass}.yaml` ; `backend/app/main.py` | Trafic interne au cluster (pod à pod) non chiffré : compensé par les NetworkPolicies ; un service mesh (mTLS) serait l'évolution |
| **A.5.15** Contrôle d'accès · **A.8.2** Droits privilégiés · **A.8.3** Restriction d'accès | Rôle IAM applicatif (IRSA) limité aux deux buckets et à la clé KMS, sauvegardes en écriture seule ; chaque utilisateur ne voit que ses tickets, rôle `admin` séparé ; pods non-root, capacités Linux supprimées ; ServiceAccount dédié | `infra/terraform/iam.tf` ; `backend/app/main.py` (`get_ticket_for_user`) ; `kubernetes/base/*.yaml` | Pas de `Role`/`RoleBinding` Kubernetes sur mesure pour les humains ; le rôle CI a l'accès administrateur du cluster (à restreindre au namespace) |
| **A.8.5** Authentification sécurisée | JWT signé, expiration 30 min, Argon2, mot de passe ≥ 8 caractères, comptes désactivables, échec de connexion journalisé et compté | `backend/app/main.py`, `config.py` | Pas de MFA ni de limitation de débit : l'alerte `HelpDeskLoginFailuresBurst` détecte la force brute sans la bloquer |
| **A.5.17** Informations d'authentification · **A.8.12** Prévention des fuites de données | Aucun secret dans Git (`.env` ignoré, variables obligatoires sans valeur par défaut, démarrage refusé si absentes) ; Secret Kubernetes créé hors Git (CI / script) ; accès S3 sans clé statique ; scan Trivy des secrets en CI ; erreurs internes jamais renvoyées au client | `.gitignore`, `.env.example`, `backend/app/config.py`, `.github/workflows/ci.yml` | Pas de coffre-fort externe (External Secrets / AWS Secrets Manager) : évolution recommandée |
| **A.8.15** Journalisation | Logs JSON structurés, logger `security` (connexions, refus d'accès, suppressions), journaux d'audit EKS, agrégation Loki | `backend/app/logging_config.py`, `infra/terraform/main.tf`, `kubernetes/monitoring/` | Rétention Loki limitée à 7 jours dans ce projet |
| **A.8.16** Activités de surveillance | Prometheus, Grafana, alertes (erreurs 5xx, latence, indisponibilité, worker bloqué, rafale de connexions, redémarrages) | `kubernetes/monitoring/` | Aucun canal de notification Alertmanager configuré (à brancher sur e-mail / Slack) |
| **A.8.13** Sauvegarde | CronJob quotidien `pg_dump` vers un bucket dédié, versionné, chiffré, rétention 30 jours ; versioning sur les pièces jointes | `kubernetes/base/backup-cronjob.yaml`, `backup/`, `infra/terraform/storage.tf` | Test de restauration à documenter avec une capture (`docs/DEPLOIEMENT.md`) ; pas de sauvegarde inter-régions |
| **A.8.9** Gestion de la configuration | Tout est décrit en code versionné : Terraform, Kustomize, Dockerfiles, workflows ; état Terraform distant, chiffré, verrouillé | `infra/`, `kubernetes/`, `.github/` | Fichier `.terraform.lock.hcl` à committer après le premier `init` |
| **A.8.31** Séparation des environnements | Namespaces `helpdesk-dev` et `helpdesk-prod`, overlays distincts, Pod Security Admission activée, production déployée seulement depuis `main` via l'environnement GitHub protégé | `kubernetes/overlays/`, `.github/workflows/ci.yml` | Dev et prod peuvent partager le même cluster ; un cluster distinct serait préférable en production réelle |
| **A.8.4** Accès au code source | Dépôt Git ; CI obligatoire avant fusion ; rôles AWS assumables uniquement depuis `main` / l'environnement `production` (condition OIDC) | `infra/bootstrap/main.tf` | À activer dans GitHub : protection de la branche `main` (revue obligatoire, checks requis) |
| **A.8.25** Cycle de vie de développement sécurisé · **A.8.28** Codage sécurisé · **A.8.7** Protection contre les logiciels malveillants | Tests automatisés, lint avec règles de sécurité (ruff « S »), scan Trivy des dépendances et des images (bloquant sur HIGH/CRITICAL), `npm audit`, images minimales non-root ; le worker rejette les extensions exécutables et les contenus incohérents avec leur type | `.github/workflows/ci.yml`, `backend/ruff.toml`, `backend/worker.py` | Le worker n'est pas un antivirus : un scan ClamAV s'y insérerait |

# Annexe B — Éléments à compléter avant remise

| # | Élément | Section | Comment l'obtenir |
|---|---|---|---|
| 1 | Résultats des 5 tests de résilience + captures | 4.4 | `./scripts/resilience-tests.sh` |
| 2 | Capture du tableau de bord Grafana et d'une alerte | 7.4 | Port-forward Grafana, générer de la charge |
| 3 | Capture du pipeline CI vert et du déploiement | 5 | Onglet *Actions* de GitHub |
| 4 | Tailles d'images avant / après | 9.3 | `./finops/measure-images.sh` |
| 5 | Consommation réelle des pods | 9.3 | `kubectl top pods -n helpdesk-prod` |
| 6 | Vérification des prix dans le calculateur AWS | 9.1 | calculator.aws |
| 7 | Test de restauration de sauvegarde | 8 | `docs/DEPLOIEMENT.md` §5 |
| 8 | Difficultés personnelles rencontrées | 10.2 | À rédiger |
