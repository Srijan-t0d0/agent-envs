# Two images from one seeded world; docker-bake.hcl builds both together, per world.
FROM gitea/gitea:28.5.0-rootless@sha256:90653821ae0010ec43d8cc186521dc4a967f24c48b28cece3200468e5409da06 AS gitea

FROM gitea AS seed
USER root
RUN apk add --no-cache python3
RUN mkdir /world /secrets && chown 1000:1000 /world /secrets
COPY --chown=1000:1000 packages/gitea-world/image/app.ini /world/app.ini
COPY packages/gitea-world/image/seed.sh /seed.sh
COPY packages/gitea-world/src /src
ARG WORLD
USER 1000:1000
RUN PYTHONPATH=/src sh /seed.sh "$WORLD"

# The app itself. Each container starts from its own copy of the seeded world.
FROM gitea AS server
COPY --from=seed --chown=1000:1000 /world /world
ENTRYPOINT ["/usr/bin/dumb-init", "--"]
CMD ["gitea", "-c", "/world/app.ini", "web"]

# The agent's MCP tools, plus the untouched database the verifier compares against.
FROM python:3.12-slim AS tools
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/uv
COPY packages/gitea-world/pyproject.toml /app/pyproject.toml
COPY packages/gitea-world/src /app/src
RUN uv pip install --system --no-cache /app
COPY --from=seed /world/data/gitea.db /seed/gitea.db
COPY --from=seed /secrets/agent /secrets/agent
RUN mkdir /evidence
EXPOSE 8000
CMD ["python", "-m", "gitea_world.mcp_server", "http://gitea:3000", "/secrets/agent", "/evidence/outages.log"]
