FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/uv
WORKDIR /app
ENV UV_NO_DEV=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# Dependencies first: this layer is reused until uv.lock changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --frozen --no-install-workspace --package caseops

# Then the world package only. Other members' pyproject files are copied only so
# the lockfile matches; harness and chatter are not installed in this image.
COPY pyproject.toml uv.lock ./
COPY packages/harness/pyproject.toml ./packages/harness/
COPY packages/chatter/pyproject.toml ./packages/chatter/
COPY packages/caseops ./packages/caseops
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --package caseops
ENV PATH="/app/.venv/bin:$PATH"

# Bake the seeded world into the image. Every container starts from this file.
RUN mkdir /world && python -m caseops.seed /world/world.db

EXPOSE 8000
CMD ["python", "-m", "caseops.mcp_server", "/world/world.db"]
