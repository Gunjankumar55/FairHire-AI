#!/bin/sh
# Fix volume ownership when the platform starts the container as root, then drop privileges.
set -eu

if [ "$(id -u)" = "0" ]; then
    mkdir -p /data
    chown -R fairhire:fairhire /data 2>/dev/null || true
    exec gosu fairhire "$@"
fi

exec "$@"
