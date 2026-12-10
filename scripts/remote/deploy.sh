#!/bin/sh
set -eu
cd "$1"
tag=$2
cookies=$3
repo=ghcr.io/caiofontesg/pequeno-principe
transport=${4:-ssh}
# Preserve the pre-GHCR image under the new name for rollback.
old=$(cut -d= -f2 image-tag.env 2>/dev/null || true)
case "$old" in ''|*[!0-9a-f]*) old=;; esac
if [ -n "$old" ] && docker image inspect "pequeno-principe:$old" >/dev/null 2>&1; then
    docker tag "pequeno-principe:$old" "$repo:$old"
fi
if [ "$transport" = ghcr ]; then
    # A first installation has no active environment yet; Compose requires it.
    if [ ! -f .env ]; then
        cp .env.new .env
        chmod 600 .env
    fi
    if ! IMAGE_TAG="$tag" docker compose pull; then
        echo 'Falha ao baixar a imagem. Se o pacote ainda for privado, torne-o público no GitHub Packages e tente novamente.' >&2
        exit 1
    fi
else
    docker load -i "image-$tag.tar.gz"
fi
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
