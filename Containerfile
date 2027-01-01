# The pg-retrieve-chat server image (docs/spec.md 9).
#
#   podman build -t pg-retrieve-chat .
#   podman run --rm -p 8080:8080 -e PG_RETRIEVE_CHAT_CLIENT_SECRET -v ./config:/config:ro \
#       -e PG_RETRIEVE_CHAT_CONFIG=/config/chat.yaml pg-retrieve-chat
#
# Three stages: Node builds the page; uv installs the locked dependencies and the package with
# the page into /app/.venv; the runtime stage holds only that environment, without Node. Nothing
# site-specific.

ARG PYTHON_VERSION=3.14
ARG NODE_VERSION=24

FROM docker.io/library/node:${NODE_VERSION}-slim AS page

WORKDIR /src/web
COPY web/package.json web/package-lock.json web/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY web ./
RUN npm run build


FROM docker.io/library/python:${PYTHON_VERSION}-slim AS build

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /src
# dependencies first, in a layer of their own
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-editable --no-install-project
COPY LICENSE NOTICE ./
COPY src ./src
COPY --from=page /src/src/pg_retrieve_chat/static ./src/pg_retrieve_chat/static
RUN uv sync --locked --no-dev --no-editable


FROM docker.io/library/python:${PYTHON_VERSION}-slim

ARG VERSION=unknown
ARG REVISION=unknown
LABEL org.opencontainers.image.title="pg-retrieve-chat" \
      org.opencontainers.image.description="Chat page on top of pg-retrieve-agent" \
      org.opencontainers.image.source="https://github.com/mbi-ai-dev/pg-retrieve-chat" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}"

RUN useradd --uid 10001 --gid 0 --home-dir /app --no-create-home \
        --shell /usr/sbin/nologin pg-retrieve-chat

# owned by root, readable by everyone, writable by no one
COPY --from=build /app/.venv /app/.venv

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt

WORKDIR /app
USER 10001:0
EXPOSE 8080
ENTRYPOINT ["pg-retrieve-chat"]
CMD ["serve"]
