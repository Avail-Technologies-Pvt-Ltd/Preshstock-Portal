#!/bin/bash
set -e
cd "$(dirname "$0")/.."

TARGET_TAG="$1"
if [ -z "$TARGET_TAG" ]; then
    read -p "Enter version tag to rollback to (e.g. v1.0.0): " TARGET_TAG
fi
if [ -z "$TARGET_TAG" ]; then
    echo "[ERROR] No version specified."
    exit 1
fi

sed -i "s/^TAG=.*/TAG=$TARGET_TAG/" .env.prod
docker compose -f docker-compose.prod.yml pull web
docker compose -f docker-compose.prod.yml up -d --remove-orphans web
docker compose -f docker-compose.prod.yml ps
