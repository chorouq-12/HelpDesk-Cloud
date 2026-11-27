variable "region" {
  description = "Région AWS (eu-west-3 = Paris)."
  type        = string
  default     = "eu-west-3"
}

variable "project" {
  type    = string
  default = "helpdesk"
}

variable "environment" {
  type    = string
  default = "prod"
}

variable "kubernetes_version" {
  description = "Version d'EKS (vérifier les versions prises en charge avant d'appliquer)."
  type        = string
  default     = "1.33"
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "node_instance_types" {
  type    = list(string)
  default = ["t3.medium"]
}

variable "node_capacity_type" {
  description = "ON_DEMAND (stable) ou SPOT (~60-70 % moins cher, interruptible) — levier FinOps."
  type        = string
  default     = "ON_DEMAND"

  validation {
    condition     = contains(["ON_DEMAND", "SPOT"], var.node_capacity_type)
    error_message = "node_capacity_type doit valoir ON_DEMAND ou SPOT."
  }
}

variable "node_min_size" {
  type    = number
  default = 2
}

variable "node_desired_size" {
  type    = number
  default = 2
}

variable "node_max_size" {
  type    = number
  default = 4
}

variable "app_namespace" {
  description = "Namespace Kubernetes de l'application (lié au rôle IAM IRSA)."
  type        = string
  default     = "helpdesk-prod"
}

variable "app_service_account" {
  type    = string
  default = "helpdesk-app"
}

variable "ci_deploy_role_arn" {
  description = "ARN du rôle IAM utilisé par GitHub Actions pour déployer (sortie de ../bootstrap). Vide = aucun accès CI."
  type        = string
  default     = ""
}

variable "allowed_api_cidrs" {
  description = "CIDR autorisés à joindre l'API publique du cluster. Restreindre à votre IP dès que possible."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "force_destroy_buckets" {
  description = "true uniquement pour un environnement jetable : autorise la suppression de buckets non vides."
  type        = bool
  default     = false
}
