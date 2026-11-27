# FinOps — coût chiffré et optimisations

> Les prix EC2 (t3.medium en `eu-west-3` : on-demand 0,0472 $/h, spot ≈ 0,0083 à 0,0107 $/h) proviennent de https://www.doit.com/compute/spot/eu-west-3/t3.medium. Les autres prix unitaires (EKS, NAT, EBS, S3) sont des hypothèses courantes à **confirmer dans l'AWS Pricing Calculator** avant remise du rapport. Le modèle est dans `finops/cost_estimate.py` : modifiez les prix puis relancez-le.

## Estimation mensuelle (2 nœuds, ~30 Go de trafic sortant, 20 Go de stockage objet)

| Scénario | $/mois | Levier appliqué dans le code |
|---|---|---|
| Référence : 2 NAT, nœuds on-demand, S3 Standard | ≈ 221 | — |
| 1. Une seule NAT Gateway | ≈ 186 | `single_nat_gateway = true` (`infra/terraform/main.tf`) |
| 2. Nœuds Spot | ≈ 131 | `node_capacity_type = "SPOT"` (variable Terraform) |
| 3. Cycle de vie S3 (Standard-IA après 30 j, purge des versions) | ≈ 131 | `aws_s3_bucket_lifecycle_configuration` (`storage.tf`) |
| 4. Cluster détruit hors démos (40 h/mois) | ≈ 16 | `terraform destroy` / workflow `terraform.yml` |

Le plan de contrôle EKS (73 $/mois) et la NAT Gateway (36 $/mois) sont des coûts fixes tant que le cluster existe : détruire l'environnement entre deux démos est le levier le plus puissant pour un projet de formation.

## Optimisations appliquées dans le dépôt

| # | Optimisation | Effet attendu | Mesure à produire |
|---|---|---|---|
| 1 | Images multi-stage, utilisateur non-root, `npm ci`, `.dockerignore` | Images plus petites : moins de stockage registre, de bande passante, démarrages plus rapides | `./finops/measure-images.sh` (avant / après, en Mo) |
| 2 | Requests/limits calibrées + HPA 2→5 | Capacité payée proche du besoin réel | `kubectl top pods` à vide et sous charge, à comparer aux requests |
| 3 | Une seule NAT Gateway | ≈ −35 $/mois | Ligne NAT dans Cost Explorer |
| 4 | Nœuds Spot (variable) | ≈ −55 $/mois | Prix spot réels et interruptions observées |
| 5 | Cycle de vie S3 + `bucket_key_enabled` | Stockage plus économe, moins d'appels KMS | Coût S3 / KMS dans Cost Explorer |
| 6 | Arrêt de l'environnement hors usage | Voir scénario 4 | Heures de fonctionnement réelles |

## Mesures à compléter (obligatoire pour la note : « effet mesuré »)

| Mesure | Avant | Après | Date / commande |
|---|---|---|---|
| Taille image backend | ⚠️ à mesurer | ⚠️ à mesurer | `finops/measure-images.sh` |
| Taille image frontend | ⚠️ à mesurer | ⚠️ à mesurer | idem |
| CPU / mémoire réels d'un pod backend vs requests | ⚠️ | ⚠️ | `kubectl top pod -n helpdesk-prod` |
| Facture ou estimation du calculateur AWS | ⚠️ | ⚠️ | capture dans `docs/preuves/` |
