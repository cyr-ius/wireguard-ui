# ─── Stage 1: Build Angular Frontend ──────────────────────────────────────
# Same major version as the CI (web-ci.yml): its npm wrote package-lock.json.
FROM node:26-alpine@sha256:5f34ae846dc28d3666d2929d94301a3cf79ca946c36f467525ee869dfb171e33 AS frontend-builder

WORKDIR /build/frontend

# Install dependencies
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

# Copy source and build
COPY frontend/ ./
RUN npm run build

# ─── Stage 2: Final container ─────────────────────────────────────────────
FROM python:3.14-alpine@sha256:9d944bbbe74e157fd2489f44c5217fdf29c5edde90a11f1a99626570ae0ce193

# No USER: the process runs as root on purpose. wg-quick, ip and iptables need
# CAP_NET_ADMIN, granted to the container with cap_add (never --privileged).
# See docs/deploiement/docker.md, "Why the container runs as root".

LABEL maintainer="cyr-ius <https://github.com/cyr-ius>"
LABEL org.opencontainers.image.title="WireGuardUI"
LABEL org.opencontainers.image.description="WireGuardUI - Secure tunnel management"
LABEL org.opencontainers.image.source="https://github.com/cyr-ius/wireguard-ui"
LABEL org.opencontainers.image.url="https://github.com/cyr-ius/wireguard-ui"
LABEL org.opencontainers.image.licenses="MIT"

RUN apk add --no-cache \
    curl \
    wireguard-tools \
    iptables \
    supervisor \
    ca-certificates


# Pinned by version and digest: Dependabot (docker ecosystem) proposes the updates.
COPY --from=ghcr.io/astral-sh/uv:0.13.8@sha256:5cc1805e2426484abca4ad46ea783bab281fdb225fd82d8ce6d66a81254bac85 /uv /usr/local/bin/uv

# Copy Supervisor configuration template file
COPY ./docker/entrypoint.sh /entrypoint.sh
COPY ./docker/healthcheck.sh /healthcheck.sh
COPY ./docker/wireguard-ui-cli.sh /usr/local/bin/wireguard-ui-cli
RUN chmod +x /entrypoint.sh /healthcheck.sh /usr/local/bin/wireguard-ui-cli

ENV UV_NO_CACHE=true
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV UV_PROJECT_ENVIRONMENT=/app/.venv
ENV PYTHONUNBUFFERED=1
ENV PATH="$UV_PROJECT_ENVIRONMENT/bin:$PATH"

WORKDIR /app

RUN --mount=type=bind,source=backend/pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=backend/uv.lock,target=uv.lock \
    uv sync --frozen --no-dev

COPY --from=frontend-builder /build/frontend/dist/wireguard-ui/browser ./frontend

COPY backend ./backend

ARG VERSION
ENV APP_VERSION=${VERSION:-"1.0.0"}

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD /healthcheck.sh || exit 1

VOLUME [ "/etc/wireguard", "/var/lib/wireguard-ui" ]

EXPOSE 8000/tcp 51820/udp

CMD ["/entrypoint.sh"]
