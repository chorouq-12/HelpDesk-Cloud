# Infrastructure as Code (Terraform / AWS)

Deux racines indépendantes :

| Dossier | Rôle | Fréquence |
|---|---|---|
| `bootstrap/` | bucket d'état, OIDC GitHub, rôles CI | une fois, en local |
| `terraform/` | VPC, EKS, S3 + KMS, rôle IAM applicatif | à chaque évolution, via CI ou en local |

## Reproduire l'infrastructure depuis zéro

```bash
# 0. Prérequis : AWS CLI configuré (aws sts get-caller-identity), Terraform >= 1.10
# 1. Bootstrap
cd infra/bootstrap
terraform init
terraform apply -var="github_repository=OWNER/REPO"
#    -> notez state_bucket, deploy_role_arn, terraform_role_arn

# 2. Infrastructure principale
cd ../terraform
cp terraform.tfvars.example terraform.tfvars   # renseigner ci_deploy_role_arn
terraform init -backend-config="bucket=<state_bucket>"
terraform plan
terraform apply
#    ~15 minutes (création du cluster EKS)

# 3. Se connecter au cluster
$(terraform output -raw kubeconfig_command)

# 4. Addons (ingress, cert-manager, monitoring) puis application : voir ../../docs/DEPLOIEMENT.md
```

## Détruire (pour ne pas payer)

```bash
cd infra/terraform && terraform destroy -var="force_destroy_buckets=true"
```
Le NAT Gateway et le plan de contrôle EKS sont facturés à l'heure : détruire dès la démo faite.
