output "cluster_name" {
  value = module.eks.cluster_name
}

output "region" {
  value = var.region
}

output "attachments_bucket" {
  value = aws_s3_bucket.this["attachments"].id
}

output "backups_bucket" {
  value = aws_s3_bucket.this["backups"].id
}

output "app_role_arn" {
  description = "À copier dans la variable GitHub APP_ROLE_ARN (annotation IRSA du ServiceAccount)."
  value       = aws_iam_role.app.arn
}

output "kubeconfig_command" {
  value = "aws eks update-kubeconfig --region ${var.region} --name ${module.eks.cluster_name}"
}
