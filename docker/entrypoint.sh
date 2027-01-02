#!/bin/sh
set -e

# The database and wg0.conf hold private keys: new files are readable by root only.
umask 077

cd /app/backend
alembic upgrade head

cd /app

# HTTPS served by Uvicorn itself: TLS_CERTFILE and TLS_KEYFILE (PEM) enable it,
# TLS_CLIENT_CA also requires a client certificate signed by that CA (mTLS).
set -- --host 0.0.0.0 --port 8000 --workers 1
if [ -n "${TLS_CERTFILE}" ] || [ -n "${TLS_KEYFILE}" ]; then
    if [ -z "${TLS_CERTFILE}" ] || [ -z "${TLS_KEYFILE}" ]; then
        echo "error: TLS_CERTFILE and TLS_KEYFILE must be set together" >&2
        exit 1
    fi
    set -- "$@" --ssl-certfile "${TLS_CERTFILE}" --ssl-keyfile "${TLS_KEYFILE}"
    if [ -n "${TLS_CLIENT_CA}" ]; then
        # 2 = ssl.CERT_REQUIRED
        set -- "$@" --ssl-ca-certs "${TLS_CLIENT_CA}" --ssl-cert-reqs 2
    fi
elif [ -n "${TLS_CLIENT_CA}" ]; then
    echo "error: TLS_CLIENT_CA needs TLS_CERTFILE and TLS_KEYFILE" >&2
    exit 1
fi

exec uvicorn backend.app.main:app "$@"
