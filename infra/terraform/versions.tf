terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.80"
    }
  }

  # État distant chiffré avec verrou (A.8.9). Le bucket est créé par ../bootstrap.
  # Renseigner `bucket` via : terraform init -backend-config="bucket=<nom>" (voir README).
  backend "s3" {
    key          = "helpdesk/prod/terraform.tfstate"
    region       = "eu-west-3"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = var.project
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}
