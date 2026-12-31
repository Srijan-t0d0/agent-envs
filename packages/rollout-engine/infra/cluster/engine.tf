# The machine that runs the engine and its agents. Being next to the pods, it reaches
# desktops directly, and the cluster's API carries no clicks and no screenshots.
# Nothing may connect to it: people log in through Session Manager.

data "aws_ssm_parameter" "engine_image" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

data "aws_caller_identity" "current" {}

resource "aws_iam_role" "engine" {
  name = "${local.name}-engine"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "engine_login" {
  role       = aws_iam_role.engine.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "engine" {
  name = "run-attempts"
  role = aws_iam_role.engine.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "eks:DescribeCluster" # for update-kubeconfig
        Resource = aws_eks_cluster.rollout.arn
      },
      {
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken" # AWS has no narrower form of this one
        Resource = "*"
      },
      {
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:CompleteLayerUpload",
          "ecr:GetDownloadUrlForLayer",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart",
        ]
        Resource = aws_ecr_repository.rollout.arn
      },
      {
        # The bucket of ../evidence, whose name AWS finishes. It may add, never delete.
        Effect   = "Allow"
        Action   = ["s3:GetObject", "s3:PutObject", "s3:AbortMultipartUpload"]
        Resource = "arn:aws:s3:::rollout-evidence-*/*"
        Condition = {
          StringEquals = { "s3:ResourceAccount" = data.aws_caller_identity.current.account_id }
        }
      },
    ]
  })
}

resource "aws_iam_instance_profile" "engine" {
  name = "${local.name}-engine"
  role = aws_iam_role.engine.name
}

# The engine makes namespaces and reads the machines' settings, and only an
# administrator may do both.
resource "aws_eks_access_entry" "engine" {
  cluster_name  = aws_eks_cluster.rollout.name
  principal_arn = aws_iam_role.engine.arn
}

resource "aws_eks_access_policy_association" "engine" {
  cluster_name  = aws_eks_cluster.rollout.name
  principal_arn = aws_eks_access_entry.engine.principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }
}

resource "aws_security_group" "engine" {
  name        = "${local.name}-engine"
  description = "The engine may connect out. Nothing may connect in."
  vpc_id      = aws_vpc.rollout.id
  tags        = { Name = "${local.name}-engine" }
}

resource "aws_vpc_security_group_egress_rule" "engine" {
  security_group_id = aws_security_group.engine.id
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

# EKS gives one group to the API, the machines and the pods. This opens it to the engine.
resource "aws_vpc_security_group_ingress_rule" "engine" {
  for_each = {
    api      = 443
    desktops = 8081 # PORT in harness/desktop_server.py
  }
  description                  = "The engine, to the ${each.key}"
  security_group_id            = aws_eks_cluster.rollout.vpc_config[0].cluster_security_group_id
  referenced_security_group_id = aws_security_group.engine.id
  ip_protocol                  = "tcp"
  from_port                    = each.value
  to_port                      = each.value
}

resource "aws_instance" "engine" {
  ami                    = data.aws_ssm_parameter.engine_image.insecure_value
  instance_type          = var.engine_type
  subnet_id              = aws_subnet.public[0].id # the zone of the other machines
  vpc_security_group_ids = [aws_security_group.engine.id]
  iam_instance_profile   = aws_iam_instance_profile.engine.name
  user_data              = file("${path.module}/engine-setup.sh")
  tags                   = { Name = "${local.name}-engine" }
  volume_tags            = merge(local.tags, { Name = "${local.name}-engine" })

  # One hop ends at the machine, so a container that is being built gets no credentials.
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 50
    encrypted   = true
  }

  # A newer image must not replace the machine in the middle of a session.
  lifecycle {
    ignore_changes = [ami]
  }

  depends_on = [aws_route_table_association.public]
}
