#!/bin/sh
set -eu
cd "$1"
docker compose logs -f --tail 100
