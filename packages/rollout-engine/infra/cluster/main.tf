# A cluster for one short session: created, used and destroyed on the same day.
# Nothing here may hold evidence; that belongs in ../evidence.

terraform {
  required_version = "~> 1.14"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.75.0"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "3.6.0"
    }
  }
}

locals {
  name = "rollout"
  # EC2 and the network plugin make some resources themselves, and default_tags does
  # not reach those. They are given the same tags by name.
  tags = { Project = "rollout-engine", Part = "cluster" }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = local.tags
  }
}

provider "kubernetes" {
  host                   = aws_eks_cluster.rollout.endpoint
  cluster_ca_certificate = base64decode(aws_eks_cluster.rollout.certificate_authority[0].data)

  exec {
    api_version = "client.authentication.k8s.io/v1beta1"
    command     = "aws"
    args        = ["eks", "get-token", "--cluster-name", local.name, "--region", var.region]
  }
}
