#!/bin/sh
set -eu
umask 022
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH GIT_TERMINAL_PROMPT=0
dir=${1:-/home/caio/pequeno-principe}
source_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
for tool in git flock docker crontab; do command -v "$tool" >/dev/null 2>&1 || { echo "Falta: $tool" >&2; exit 1; }; done
docker info >/dev/null 2>&1 || { echo 'Docker inacessivel.' >&2; exit 1; }
docker buildx version >/dev/null 2>&1 || { echo 'Docker buildx indisponivel.' >&2; exit 1; }
mkdir -p "$dir"
dir=$(CDPATH='' cd -- "$dir" && pwd -P)
exec 9>"$dir/deploy.lock"
flock -w 300 9 || exit 1
url=https://github.com/CaioFontesG/pequeno-principe.git
if [ ! -e "$dir/src" ]; then git clone --no-checkout "$url" "$dir/src"; fi
[ -d "$dir/src/.git" ] && [ "$(git -C "$dir/src" remote get-url origin)" = "$url" ] || { echo 'Checkout invalido.' >&2; exit 1; }
builder=pequeno-principe-builder
container=buildx_buildkit_${builder}0
expected='100000 50000 1073741824 1073741824 128'
actual=$(docker inspect -f '{{.HostConfig.CpuPeriod}} {{.HostConfig.CpuQuota}} {{.HostConfig.Memory}} {{.HostConfig.MemorySwap}} {{.HostConfig.CpuShares}}' "$container" 2>/dev/null || :)
if [ "$actual" != "$expected" ]; then
    if docker buildx inspect "$builder" >/dev/null 2>&1; then docker buildx rm "$builder"; fi
    docker buildx create --name "$builder" --driver docker-container --driver-opt cpu-period=100000 --driver-opt cpu-quota=50000 --driver-opt memory=1g --driver-opt memory-swap=1g --driver-opt cpu-shares=128
fi
docker buildx inspect "$builder" --bootstrap >/dev/null
actual=$(docker inspect -f '{{.HostConfig.CpuPeriod}} {{.HostConfig.CpuQuota}} {{.HostConfig.Memory}} {{.HostConfig.MemorySwap}} {{.HostConfig.CpuShares}}' "$container")
[ "$actual" = "$expected" ] || { echo 'Limites do builder nao foram aplicados.' >&2; exit 1; }
docker buildx stop "$builder" >/dev/null
if [ -f "$dir/docker-compose.yml" ]; then cp "$dir/docker-compose.yml" "$dir/docker-compose.yml.previous"; fi
for file in watch.sh rollback.sh logs.sh; do cp "$source_dir/$file" "$dir/$file.new"; chmod 700 "$dir/$file.new"; mv "$dir/$file.new" "$dir/$file"; done
cp "$source_dir/docker-compose.yml" "$dir/docker-compose.yml"
if ! (cd "$dir" && docker compose config -q); then
    [ ! -f "$dir/docker-compose.yml.previous" ] || cp "$dir/docker-compose.yml.previous" "$dir/docker-compose.yml"
    echo 'Compose invalido; restaurado quando disponivel.' >&2; exit 1
fi
cron=$(mktemp "$dir/.cron.XXXXXX")
trap 'rm -f "$cron"' EXIT HUP INT TERM
crontab -l 2>/dev/null | sed '/# pequeno-principe-watch$/d' > "$cron" || :
printf '*/5 * * * * %s/watch.sh # pequeno-principe-watch\n' "$dir" >> "$cron"
crontab "$cron"
flock -u 9
if [ ! -f "$dir/watch.paused" ]; then "$dir/watch.sh"; fi
"$dir/watch.sh" status
