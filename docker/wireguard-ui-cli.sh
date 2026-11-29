#!/bin/sh
# Administration command line of WireGuard UI, e.g.:
#   docker exec -it wireguard-ui wireguard-ui-cli reset-password admin
set -e

cd /app
exec python -m backend.app.cli "$@"
