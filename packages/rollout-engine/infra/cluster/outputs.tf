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

output "engine" {
  description = "The engine's machine, for aws ssm start-session."
  value       = aws_instance.engine.id
}

output "engine_address" {
  description = "For the engine's --desktop-access."
  value       = "${aws_instance.engine.private_ip}/32"
}
