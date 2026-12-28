# Public subnets and no NAT gateway: the machines have public addresses, but the
# cluster's security group lets nothing in from outside.

data "aws_ec2_instance_type_offerings" "node" {
  location_type = "availability-zone-id"
  filter {
    name   = "instance-type"
    values = [var.instance_type]
  }
}

locals {
  # EKS refuses subnets in these zones.
  refused_zones = ["use1-az3", "usw1-az2", "cac1-az3"]
  # EKS wants two zones. The machines use only the first, as traffic between zones costs money.
  zones = slice(
    sort(setsubtract(data.aws_ec2_instance_type_offerings.node.locations, local.refused_zones)), 0, 2
  )
}

resource "aws_vpc" "rollout" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_hostnames = true
  tags                 = { Name = local.name }
}

resource "aws_internet_gateway" "rollout" {
  vpc_id = aws_vpc.rollout.id
  tags   = { Name = local.name }
}

resource "aws_subnet" "public" {
  count                   = 2
  vpc_id                  = aws_vpc.rollout.id
  cidr_block              = cidrsubnet(aws_vpc.rollout.cidr_block, 2, count.index)
  availability_zone_id    = local.zones[count.index]
  map_public_ip_on_launch = true
  tags                    = { Name = "${local.name}-${count.index}" }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.rollout.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.rollout.id
  }
  tags = { Name = local.name }
}

resource "aws_route_table_association" "public" {
  count          = 2
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}
