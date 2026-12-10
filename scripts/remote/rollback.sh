#!/bin/sh
set -eu
cd "$1"
test -f image-tag.previous
tag=$(cut -d= -f2 image-tag.previous)
case "$tag" in ''|*[!0-9a-f]*) exit 1;; esac
repo=ghcr.io/caiofontesg/pequeno-principe
if ! docker image inspect "$repo:$tag" >/dev/null 2>&1; then
    if docker image inspect "pequeno-principe:$tag" >/dev/null 2>&1; then
        docker tag "pequeno-principe:$tag" "$repo:$tag"
    elif ! IMAGE_TAG="$tag" docker compose pull; then
        echo 'Falha ao baixar a imagem. Se o pacote for privado, torne-o público no GitHub Packages.' >&2
        exit 1
    fi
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
