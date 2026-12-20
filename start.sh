#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -f .env ]; then
    (umask 077
     printf 'POSTGRES_PASSWORD=%s\nAPP_PASSWORD=%s\nWEB_PORT=8000\nDB_PORT=55432\n' \
        "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')" \
        "$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')" > .env)
fi
export LOCAL_UID="$(id -u)" LOCAL_GID="$(id -g)"
mkdir -p results
docker compose up -d --build
docker compose port app 8000
