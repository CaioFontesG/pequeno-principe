#!/bin/sh
set -eu
umask 022
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH GIT_TERMINAL_PROMPT=0
dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
cd "$dir"
case ${1:-} in
    pause) touch watch.paused; echo 'Vigia pausado.'; exit 0;;
    resume) rm -f watch.paused; echo 'Vigia retomado.'; exit 0;;
    status) [ ! -f watch.paused ] || echo 'Pausado'; printf 'Implantado: '; cat watch.deployed 2>/dev/null || echo desconhecido; printf 'Falhou: '; cat watch.failed 2>/dev/null || echo nenhum; exit 0;;
    '') ;;
    *) echo 'Uso: watch.sh [pause|resume|status]' >&2; exit 1;;
esac
[ ! -f watch.paused ] || exit 0
exec 9>deploy.lock
flock -n 9 || exit 0
[ ! -f watch.paused ] || exit 0
log() {
    if [ -f watch.log ] && [ "$(wc -c < watch.log)" -ge 262144 ]; then mv -f watch.log watch.log.1; fi
    printf '%s %s\n' "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$*" >> watch.log
}
src=$dir/src
url=https://github.com/CaioFontesG/pequeno-principe.git
if [ ! -d "$src/.git" ] || [ "$(git -C "$src" remote get-url origin)" != "$url" ] || [ "$(CDPATH='' cd -- "$src" && pwd -P)" != "$src" ]; then
    log 'Checkout invalido; rode install-watch.'; exit 1
fi
if ! git -C "$src" fetch -q origin main >/dev/null 2>&1; then
    now=$(date +%s); last=$(cat watch.fetch-error 2>/dev/null || echo 0)
    if [ $((now - last)) -ge 3600 ]; then log 'Falha temporaria no fetch.'; echo "$now" > watch.fetch-error; fi
    exit 0
fi
sha=$(git -C "$src" rev-parse --short=12 origin/main)
case "$sha" in *[!0-9a-f]*|'') exit 1;; esac
[ "$sha" != "$(cat watch.deployed 2>/dev/null || :)" ] || exit 0
[ "$sha" != "$(cat watch.failed 2>/dev/null || :)" ] || exit 0
git -C "$src" reset --hard "origin/main" >/dev/null
if ! cmp -s "$src/docker-compose.yml" docker-compose.yml || ! cmp -s "$src/scripts/remote/watch.sh" watch.sh; then
    if [ "$sha" != "$(cat watch.warned 2>/dev/null || :)" ]; then log "$sha rode install-watch para atualizar"; echo "$sha" > watch.warned; fi
fi
free=$(df -Pk "$dir" | awk 'NR==2 {print $4}')
if [ "$free" -lt 2097152 ]; then log "$sha espaco livre insuficiente (minimo 2 GiB)"; exit 0; fi
start=$(date +%s)
buildlog=$(mktemp "$dir/.watch-build.XXXXXX")
trap 'rm -f "$buildlog"; docker buildx stop pequeno-principe-builder >/dev/null 2>&1 || :' EXIT HUP INT TERM
priority=''
command -v nice >/dev/null 2>&1 && priority='nice -n 10'
if command -v ionice >/dev/null 2>&1; then priority="ionice -c 2 -n 7 $priority"; fi
# Intentional word splitting: priority contains command arguments.
# shellcheck disable=SC2086
if ! $priority timeout 1800 docker buildx build --builder pequeno-principe-builder --load --provenance=false --platform linux/amd64 -t "pequeno-principe:$sha" "$src" >"$buildlog" 2>&1; then
    duration=$(($(date +%s) - start)); echo "$sha" > watch.failed
    log "$sha build falhou (${duration}s): $(tail -n 5 "$buildlog" | tr '\n' ' ' | cut -c 1-1000)"; exit 0
fi
duration=$(($(date +%s) - start))
old=$(cut -d= -f2 image-tag.env 2>/dev/null || :)
previous=$(cut -d= -f2 image-tag.previous 2>/dev/null || :)
rm -f .env.watch-backup .env.next
(umask 077; cp .env .env.watch-backup; sed '/^[[:space:]]*IMAGE_TAG[[:space:]]*=/d' .env > .env.next; printf '\nIMAGE_TAG=%s\n' "$sha" >> .env.next)
[ ! -f image-tag.env ] || cp image-tag.env image-tag.watch-backup
[ ! -f image-tag.previous ] || cp image-tag.previous image-tag.previous.watch-backup
mv .env.next .env
if [ -f image-tag.env ] && [ "$old" != "$sha" ]; then cp image-tag.env image-tag.previous; previous=$old; fi
printf 'IMAGE_TAG=%s\n' "$sha" > image-tag.env
healthy() {
    sample=$(docker compose ps -q bot)
    [ -n "$sample" ] && { [ -z "$id" ] || [ "$id" = "$sample" ]; } && id=$sample && [ "$(docker inspect -f '{{.State.Status}} {{.RestartCount}}' "$id")" = 'running 0' ]
}
ok=yes
id=''
docker compose up -d >/dev/null 2>&1 || ok=no
if [ "$ok" = yes ]; then sleep 30; healthy || ok=no; sleep 5; healthy || ok=no; fi
if [ "$ok" = no ]; then
    mv .env.watch-backup .env
    if [ -f image-tag.watch-backup ]; then mv image-tag.watch-backup image-tag.env; else rm -f image-tag.env; fi
    if [ -f image-tag.previous.watch-backup ]; then mv image-tag.previous.watch-backup image-tag.previous; else rm -f image-tag.previous; fi
    if [ -n "$old" ]; then
        if ! docker image inspect "pequeno-principe:$old" >/dev/null 2>&1 && docker image inspect "ghcr.io/caiofontesg/pequeno-principe:$old" >/dev/null 2>&1; then docker tag "ghcr.io/caiofontesg/pequeno-principe:$old" "pequeno-principe:$old"; fi
        docker compose up -d >/dev/null 2>&1 || log "$sha rollback falhou"
        log "$sha deploy falhou; rollback para $old (${duration}s)"
    else log "$sha deploy falhou; nao ha imagem anterior (${duration}s)"; fi
    echo "$sha" > watch.failed; exit 0
fi
rm -f .env.watch-backup image-tag.watch-backup image-tag.previous.watch-backup watch.failed
echo "$sha" > watch.deployed
log "$sha implantado (${duration}s)"
docker image ls pequeno-principe --format '{{.Tag}}' | while IFS= read -r candidate; do
    case "$candidate" in "$sha"|"$previous"|'<none>') continue;; esac
    [ -z "$(docker ps -aq --filter "ancestor=pequeno-principe:$candidate")" ] || continue
    docker image rm "pequeno-principe:$candidate" >/dev/null 2>&1 || :
done
if docker buildx prune --help 2>&1 | grep -q -- '--max-used-space'; then prune_option=--max-used-space; else prune_option=--keep-storage; fi
docker buildx prune --builder pequeno-principe-builder "$prune_option" 1500mb -f >/dev/null 2>&1 || log "$sha falha ao limitar cache do builder"
