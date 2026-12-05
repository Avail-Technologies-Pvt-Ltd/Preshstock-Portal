#!/bin/bash
set -e
cd "$(dirname "$0")/.."
sed -i 's/^TAG=.*/TAG=latest/' .env.prod 2>/dev/null || true
docker compose -f docker-compose.prod.yml pull web
docker compose -f docker-compose.prod.yml up -d --remove-orphans
docker image prune -f
docker compose -f docker-compose.prod.yml ps
