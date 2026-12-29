# The bucket that keeps what the attempts left behind. It has a state of its own, so
# that destroying the cluster cannot touch it.

terraform {
  required_version = "~> 1.14"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "6.75.0"
    }
  }
}

variable "region" {
  description = "The same region as the cluster."
  type        = string
  default     = "ap-south-1"
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { Project = "rollout-engine", Part = "evidence" }
  }
}

resource "aws_s3_bucket" "evidence" {
  bucket_prefix = "rollout-evidence-"

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_s3_bucket_public_access_block" "evidence" {
  bucket                  = aws_s3_bucket.evidence.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "evidence" {
  bucket = aws_s3_bucket.evidence.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

output "bucket" {
  value = aws_s3_bucket.evidence.bucket
}
