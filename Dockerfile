FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/uv
WORKDIR /app
ENV UV_NO_DEV=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# Dependencies first: this layer is reused until uv.lock changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --frozen --no-install-workspace --package caseops

# Then the world package only. uv checks the lockfile against every workspace
# member, so their pyproject files are needed; none of them is installed here.
COPY pyproject.toml uv.lock ./
COPY packages/chatter/pyproject.toml ./packages/chatter/
COPY packages/rollout-engine/pyproject.toml ./packages/rollout-engine/
COPY packages/chatter-tasks/pyproject.toml ./packages/chatter-tasks/
COPY packages/dashboard/pyproject.toml ./packages/dashboard/
COPY packages/gitea-world/pyproject.toml ./packages/gitea-world/
COPY packages/harness/pyproject.toml ./packages/harness/
COPY packages/shop-corpus/pyproject.toml ./packages/shop-corpus/
COPY packages/caseops ./packages/caseops
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --package caseops
ENV PATH="/app/.venv/bin:$PATH"

# Bake the seeded world into the image. Every container starts from this file.
RUN mkdir /world && python -m caseops.seed /world/world.db

EXPOSE 8000
# If the server stops during a trial it leaves a note beside the world, so the
# grader can tell a crash from an agent that did nothing. The shell would ignore
# a polite stop, and the world is disposable, so Docker may kill it at once.
STOPSIGNAL SIGKILL
CMD ["sh", "-c", "python -m caseops.mcp_server /world/world.db; echo \"exit code $?\" > /world/server-stopped"]
