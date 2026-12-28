# The engine's images. The name must match REPOSITORY in rollout_engine/images.py.

resource "aws_ecr_repository" "rollout" {
  name                 = "rollout"
  image_tag_mutability = "MUTABLE" # every attempt pushes its images' tags again
  force_delete         = true      # they can be built again, so they go with the cluster
}

resource "aws_ecr_lifecycle_policy" "rollout" {
  repository = aws_ecr_repository.rollout.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "In case the repository is ever left behind"
      selection = {
        tagStatus   = "any"
        countType   = "sinceImagePushed"
        countUnit   = "days"
        countNumber = 3
      }
      action = { type = "expire" }
    }]
  })
}
