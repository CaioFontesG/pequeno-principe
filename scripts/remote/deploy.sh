#!/bin/sh
set -eu
cd "$1"
tag=$2
cookies=$3
repo=ghcr.io/caiofontesg/pequeno-principe
transport=${4:-ssh}
exec 9>"$1/deploy.lock"
flock -w 300 9 || { echo 'Deploy ocupado.' >&2; exit 1; }
if [ "$transport" = ghcr ]; then
    docker pull "$repo:$tag"
else
    docker load -i "image-$tag.tar.gz"
fi
docker tag "$repo:$tag" "pequeno-principe:$tag"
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
for repository in "$repo" pequeno-principe; do
docker image ls "$repository" --format '{{.Tag}}' | while IFS= read -r candidate; do
    case "$candidate" in "$current"|"$previous"|latest|'<none>') continue;; esac
    docker image rm "$repository:$candidate" || true
done
done
docker compose ps
docker compose logs --tail 50
