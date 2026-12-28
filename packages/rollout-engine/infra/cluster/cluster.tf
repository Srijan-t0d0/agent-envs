# The control plane, and the rule engine that keeps an agent away from its database.

resource "aws_iam_role" "cluster" {
  name = "${local.name}-cluster"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "eks.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "cluster" {
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_eks_cluster" "rollout" {
  name     = local.name
  version  = var.kubernetes_version
  role_arn = aws_iam_role.cluster.arn

  # Otherwise EKS installs a network plugin that ignores every NetworkPolicy.
  bootstrap_self_managed_addons = false

  access_config {
    authentication_mode                         = "API"
    bootstrap_cluster_creator_admin_permissions = true
  }

  # An old version must fail to start rather than cost six times as much.
  upgrade_policy {
    support_type = "STANDARD"
  }

  vpc_config {
    subnet_ids              = aws_subnet.public[*].id
    endpoint_public_access  = true
    public_access_cidrs     = [var.my_address]
    endpoint_private_access = true # the machines' own way in
  }

  depends_on = [aws_iam_role_policy_attachment.cluster]
}

data "aws_eks_addon_version" "latest" {
  for_each           = toset(["vpc-cni", "kube-proxy", "coredns"])
  addon_name         = each.key
  kubernetes_version = aws_eks_cluster.rollout.version
  most_recent        = true
}

# Isolation depends on this: without enableNetworkPolicy the cluster accepts the engine's
# rules and does nothing with them. The machines wait for it, so no pod can run without it.
resource "aws_eks_addon" "network" {
  cluster_name  = aws_eks_cluster.rollout.name
  addon_name    = "vpc-cni"
  addon_version = data.aws_eks_addon_version.latest["vpc-cni"].version

  configuration_values = jsonencode({
    enableNetworkPolicy = "true"
    env = {
      # By default a new pod may talk to everything until its rules arrive.
      NETWORK_POLICY_ENFORCING_MODE = "strict"
      # 110 pods on a machine, instead of the 58 that its single addresses allow.
      ENABLE_PREFIX_DELEGATION = "true"
      ADDITIONAL_ENI_TAGS      = jsonencode(local.tags)
    }
  })
}

resource "aws_eks_addon" "kube_proxy" {
  cluster_name  = aws_eks_cluster.rollout.name
  addon_name    = "kube-proxy"
  addon_version = data.aws_eks_addon_version.latest["kube-proxy"].version
}

# In strict mode the name server is closed as well, until a rule opens it.
resource "kubernetes_network_policy_v1" "name_server" {
  metadata {
    name      = "name-server"
    namespace = "kube-system"
  }
  spec {
    pod_selector {
      match_labels = { "k8s-app" = "kube-dns" }
    }
    policy_types = ["Ingress", "Egress"]
    ingress {}
    egress {}
  }
}

resource "aws_eks_addon" "name_server" {
  cluster_name  = aws_eks_cluster.rollout.name
  addon_name    = "coredns"
  addon_version = data.aws_eks_addon_version.latest["coredns"].version

  depends_on = [aws_eks_node_group.rollout, kubernetes_network_policy_v1.name_server]
}
