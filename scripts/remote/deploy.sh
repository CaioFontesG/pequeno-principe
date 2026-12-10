#!/bin/sh
set -eu
cd "$1"
tag=$2
cookies=$3
docker load -i "image-$tag.tar.gz"
chmod 600 .env.new
# Compose settings are managed by this script, not the local environment.
sed '/^[[:space:]]*\(IMAGE_TAG\|COMPOSE_FILE\)[[:space:]]*=/d' .env.new > .env.next
chmod 600 .env.next
if [ "$cookies" = yes ]; then
    chmod 644 cookies.new
    mv cookies.new cookies.txt
    printf '\nCOMPOSE_FILE=docker-compose.yml:docker-compose.cookies.yml\n' >> .env.next
else
    rm -f cookies.txt cookies.new
fi
printf '\nIMAGE_TAG=%s\n' "$tag" >> .env.next
mv .env.next .env
IMAGE_TAG="$tag" docker compose up -d
if [ -f image-tag.env ] && [ "$(cat image-tag.env)" != "IMAGE_TAG=$tag" ]; then
    cp image-tag.env image-tag.previous
fi
printf 'IMAGE_TAG=%s\n' "$tag" > image-tag.env
current=$tag
previous=$(cut -d= -f2 image-tag.previous 2>/dev/null || true)
docker image ls pequeno-principe --format '{{.Tag}}' | while IFS= read -r candidate; do
    case "$candidate" in "$current"|"$previous"|latest|'<none>') continue;; esac
    docker image rm "pequeno-principe:$candidate" || true
done
docker compose ps
docker compose logs --tail 50
