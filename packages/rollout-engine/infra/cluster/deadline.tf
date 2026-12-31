# Deletes the cluster and the engine's machine by itself if nobody destroyed it in time. AWS runs this, so it
# works with your computer switched off.

locals {
  # The provider does not promise a format for created_at, only the order of its parts.
  created_at = "${substr(aws_eks_cluster.rollout.created_at, 0, 10)}T${substr(aws_eks_cluster.rollout.created_at, 11, 8)}Z"
  deadline   = timeadd(local.created_at, "${var.hours_to_live}h")

  deletions = {
    machines = {
      action = "deleteNodegroup"
      input  = { ClusterName = local.name, NodegroupName = local.name }
    }
    cluster = {
      action = "deleteCluster"
      input  = { Name = local.name }
    }
    engine = {
      action = "terminateInstances"
      input  = { InstanceIds = [aws_instance.engine.id] }
    }
  }
}

resource "aws_iam_role" "deadline" {
  name = "${local.name}-deadline"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "scheduler.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "deadline" {
  name = "delete-the-cluster"
  role = aws_iam_role.deadline.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = ["eks:DeleteNodegroup", "eks:DeleteCluster"]
        Resource = [
          aws_eks_cluster.rollout.arn,
          "${replace(aws_eks_cluster.rollout.arn, ":cluster/", ":nodegroup/")}/*",
        ]
      },
      {
        Effect   = "Allow"
        Action   = "ec2:TerminateInstances"
        Resource = aws_instance.engine.arn
      },
    ]
  })
}

# AWS refuses to delete a cluster that still has machines. The calls are repeated, so
# the cluster goes at the first try after its machines are gone.
resource "aws_scheduler_schedule" "deadline" {
  for_each            = local.deletions
  name                = "${local.name}-delete-${each.key}"
  schedule_expression = "rate(10 minutes)"
  start_date          = local.deadline

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:${each.key == "engine" ? "ec2" : "eks"}:${each.value.action}"
    role_arn = aws_iam_role.deadline.arn
    input    = jsonencode(each.value.input)
  }

  depends_on = [aws_iam_role_policy.deadline]
}
