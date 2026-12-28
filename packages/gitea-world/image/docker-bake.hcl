# Both images carry the same seeded world, so always build them together:
#   docker buildx bake -f packages/gitea-world/image/docker-bake.hcl
group "default" {
  targets = ["server", "tools"]
}

target "server" {
  context    = "."
  dockerfile = "packages/gitea-world/image/Dockerfile"
  target     = "server"
  tags       = ["gitea-world:local"]
}

target "tools" {
  inherits = ["server"]
  target   = "tools"
  tags     = ["gitea-world-tools:local"]
}
