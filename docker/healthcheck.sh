#!/bin/sh
# Container health: /api/health over HTTP, or HTTPS when TLS_CERTFILE is set.
# With TLS_CLIENT_CA the server requires a client certificate the probe does not
# have, so only the listening port is checked.
if [ -n "${TLS_CLIENT_CA}" ]; then
    exec python -c "import socket; socket.create_connection(('localhost', 8000), 5).close()"
elif [ -n "${TLS_CERTFILE}" ]; then
    exec curl -fsk https://localhost:8000/api/health
fi
exec curl -fs http://localhost:8000/api/health
