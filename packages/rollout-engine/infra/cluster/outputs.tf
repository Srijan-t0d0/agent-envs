output "region" {
  value = var.region
}

output "cluster" {
  value = aws_eks_cluster.rollout.name
}

output "registry" {
  description = "For the engine's --registry."
  value       = split("/", aws_ecr_repository.rollout.repository_url)[0]
}
