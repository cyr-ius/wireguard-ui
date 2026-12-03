# Docker & Docker Compose

## Published image vs local build

Two ways to obtain the image:

- **Published image**: `cyrius44/wireguard-ui:latest` (multi-arch `linux/amd64`/`linux/arm64`) — see [Quick start](../demarrage/quickstart-docker.md).
- **Local build**: `docker-compose.yaml` at the repository root builds the image from the local `Dockerfile`.

```bash
docker compose up -d --build
```

## `Dockerfile` — multi-stage build

### Stage 1 — Angular frontend build

```dockerfile
FROM node:24-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build
```

Output: `frontend/dist/wireguard-ui/browser`.

### Stage 2 — final image (backend + assets)

```dockerfile
FROM python:3.14-alpine

RUN apk add --no-cache curl wireguard-tools iptables supervisor ca-certificates

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
COPY ./docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

WORKDIR /app
RUN --mount=type=bind,source=backend/pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=backend/uv.lock,target=uv.lock \
    uv sync --frozen --no-dev

COPY --from=frontend-builder /build/frontend/dist/wireguard-ui/browser ./frontend
COPY backend ./backend

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/api/health || exit 1

VOLUME [ "/etc/wireguard", "/var/lib/wireguard-ui" ]
EXPOSE 8000/tcp 51820/udp
CMD ["/entrypoint.sh"]
```

Key points:

- **`wireguard-tools`**, **`iptables`**: required for `wg`/`wg-quick` and NAT rules to work inside the container.
- **`uv sync --frozen --no-dev`**: installs exactly the dependencies locked in `uv.lock`, without dev tools (`ruff`, `mypy`…).
- The Angular build (`./frontend`) and the backend code (`./backend`) are copied side by side under `/app`, matching the layout expected by `main.py` (`serve_spa` walks up to `parents[2]` then down into `frontend/`).
- Built-in **`HEALTHCHECK`** on `/api/health`.
- Two declared volumes: `/etc/wireguard` (WireGuard config) and `/var/lib/wireguard-ui` (application data).

### Why the container runs as root

The development standard asks for a non-root user; this image keeps root on purpose. The application drives the WireGuard interface itself: `wg-quick up/down` creates and removes the interface and its routes with `ip`, applies the `PostUp`/`PostDown` firewall rules with `iptables`, and the backend rewrites `/etc/wireguard/wg0.conf`. These need `CAP_NET_ADMIN` in the network namespace of the container, which a non-root process only gets through file capabilities on each binary, not on the shell scripts (`wg-quick`) or the commands an administrator writes in `PostUp`.

What limits the risk:

- The container gets **`NET_ADMIN` only** (`cap_add`), never `--privileged` nor the host network: root inside cannot reach the host's interfaces or files beyond the two volumes.
- Commands are run with `create_subprocess_exec` and an argument list, never through a shell; WireGuard errors stay in the server logs.
- Every route that changes the server or its peers requires the `admin` role.
- Running behind a reverse proxy, or with `TLS_*`, keeps the API off the plain network.

## `docker/entrypoint.sh`

The script applies the migrations (`alembic upgrade head`), then starts `uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --workers 1`. When `TLS_CERTFILE` and `TLS_KEYFILE` are set it adds `--ssl-certfile`/`--ssl-keyfile` and serves HTTPS; `TLS_CLIENT_CA` also requires a client certificate (`--ssl-ca-certs`, `--ssl-cert-reqs 2`). `docker/healthcheck.sh` probes `/api/health` over HTTP or HTTPS accordingly, and only the listening port under mutual TLS.

It is **this script**, not `main.py`, that applies database migrations on every container startup — see [Database & migrations](../architecture/base-de-donnees.md#applying-migrations). `--workers 1`: a single Uvicorn worker, which drives the WireGuard interface (rate limiting itself is shared by every worker through the database).

## `docker-compose.yaml` (local build)

```yaml
services:
  wireguard-ui:
    build:
      context: .
      dockerfile: Dockerfile
    container_name: wireguard-ui
    restart: unless-stopped
    environment:
      - LOG_LEVEL=${LOG_LEVEL:-INFO}
    volumes:
      - wg_config:/etc/wireguard
      - wg_data:/var/lib/wireguard-ui
    cap_add:
      - NET_ADMIN
    ports:
      - 51820:51820/udp
      - 8000:8000/tcp
    sysctls:
      - net.ipv4.ip_forward=1
      - net.ipv4.conf.all.src_valid_mark=1
volumes:
  wg_config:
  wg_data:
```

!!! tip "Adding variables"
This file only defines `LOG_LEVEL`. Add `ADMIN_USERNAME`, `SECRET_KEY`, etc. in the `environment:` section, or create a `.env` file next to `docker-compose.yaml` (Docker Compose loads it automatically) — see [Environment variables](../demarrage/variables-environnement.md).

## Container startup sequence

```mermaid
sequenceDiagram
    participant Docker
    participant Entrypoint as entrypoint.sh
    participant Alembic
    participant Uvicorn
    participant App as lifespan (main.py)

    Docker->>Entrypoint: runs /entrypoint.sh
    Entrypoint->>Alembic: alembic upgrade head
    Alembic-->>Entrypoint: schema up to date
    Entrypoint->>Uvicorn: exec uvicorn backend.app.main:app
    Uvicorn->>App: lifespan startup
    App->>App: seed_initial_data()
    App->>App: auto_start_wireguard() if WIREGUARD_AUTOSTART
    App-->>Uvicorn: ready to receive requests
```
