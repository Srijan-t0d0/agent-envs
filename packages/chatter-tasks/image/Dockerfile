# The app, its MCP tools and the grader: one image, so they always share one version.
#   docker build -f packages/chatter-tasks/image/Dockerfile -t chatter-world:dev .
FROM node:24-slim AS frontend
WORKDIR /repo/apps/chatter-web
COPY apps/chatter-web/package.json apps/chatter-web/package-lock.json ./
RUN npm ci
COPY apps/chatter-web ./
# The Vite config reads the development ports from here.
COPY packages/chatter/src/chatter/dev_config.json /repo/packages/chatter/src/chatter/
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.6 /uv /bin/uv
COPY packages/chatter /src/chatter
COPY packages/chatter-tasks /src/chatter-tasks
RUN uv pip install --system --no-cache --no-sources /src/chatter /src/chatter-tasks
COPY --from=frontend /repo/apps/chatter-web/dist /frontend
