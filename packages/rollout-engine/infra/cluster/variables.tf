variable "region" {
  type    = string
  default = "ap-south-1"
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
    condition     = contains([1, 2, 3, 4, 5, 6, 7], var.node_count)
    error_message = "node_count must be from 1 to 7."
  }
}

variable "instance_type" {
  description = "An arm64 (Graviton) type, because the images are built on Apple Silicon."
  type        = string
  default     = "m7g.2xlarge"
}

variable "engine_type" {
  description = "The engine's own machine, also arm64: it builds the images."
  type        = string
  default     = "m7g.2xlarge"
}

variable "hours_to_live" {
  description = "Hours after its creation at which AWS deletes the cluster by itself."
  type        = number
  default     = 4

  validation {
    condition     = contains([1, 2, 3, 4, 5, 6, 7, 8], var.hours_to_live)
    error_message = "hours_to_live must be a whole number from 1 to 8."
  }
}

variable "kubernetes_version" {
  type    = string
  default = "1.36"
}
