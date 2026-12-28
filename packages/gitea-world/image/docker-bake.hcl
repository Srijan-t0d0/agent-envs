# Each world has a server image and a tools image that carry the same seeded data,
# so always build them together:
#   docker buildx bake -f packages/gitea-world/image/docker-bake.hcl
group "default" {
  targets = ["server", "tools"]
}

target "server" {
  name       = "server-${world}"
  matrix     = { world = ["storefront", "weekly-review"] }
  context    = "."
  dockerfile = "packages/gitea-world/image/Dockerfile"
  target     = "server"
  args       = { WORLD = world }
  tags       = ["gitea-world:${world}"]
}

target "tools" {
  name     = "tools-${world}"
  matrix   = { world = ["storefront", "weekly-review"] }
  inherits = ["server-${world}"]
  target   = "tools"
  tags     = ["gitea-world-tools:${world}"]
}
