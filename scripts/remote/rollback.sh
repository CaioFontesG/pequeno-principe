#!/bin/sh
set -eu
cd "$1"
exec 9>"$1/deploy.lock"
flock -w 300 9 || { echo 'Deploy ocupado.' >&2; exit 1; }
test -f image-tag.previous
tag=$(cut -d= -f2 image-tag.previous)
case "$tag" in ''|*[!0-9a-f]*) exit 1;; esac
repo=ghcr.io/caiofontesg/pequeno-principe
if ! docker image inspect "pequeno-principe:$tag" >/dev/null 2>&1; then
    docker image inspect "$repo:$tag" >/dev/null 2>&1 || docker pull "$repo:$tag"
    docker tag "$repo:$tag" "pequeno-principe:$tag"
fi
IMAGE_TAG="$tag" docker compose up -d
mv image-tag.env image-tag.swap
mv image-tag.previous image-tag.env
mv image-tag.swap image-tag.previous
sed '/^[[:space:]]*IMAGE_TAG[[:space:]]*=/d' .env > .env.next
cat image-tag.env >> .env.next
chmod 600 .env.next
mv .env.next .env
docker compose ps
