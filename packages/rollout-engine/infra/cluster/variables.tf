variable "region" {
  type    = string
  default = "us-east-1"
}

variable "my_address" {
  description = "The only address that may reach the cluster's API, such as 203.0.113.7/32."
  type        = string

  validation {
    condition     = can(cidrhost(var.my_address, 0)) && endswith(var.my_address, "/32")
    error_message = "Give one IPv4 address, ending in /32."
  }
}

variable "node_count" {
  description = "Machines to run. The upper limit is what caps the bill."
  type        = number
  default     = 1

  validation {
    condition     = contains([1, 2, 3, 4, 5], var.node_count)
    error_message = "node_count must be from 1 to 5."
  }
}

variable "instance_type" {
  description = "An arm64 (Graviton) type, because the images are built on Apple Silicon."
  type        = string
  default     = "m7g.2xlarge"
}

variable "kubernetes_version" {
  type    = string
  default = "1.36"
}
