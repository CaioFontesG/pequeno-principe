#!/bin/sh
set -eu
umask 077
dir=$1
restart=$2
cd "$dir"
exec 9>deploy.lock
flock -w 300 9 || { echo 'Deploy ocupado.' >&2; exit 1; }
tmp=$(mktemp "$dir/.env.secrets.XXXXXX")
trap 'rm -f "$tmp"' EXIT HUP INT TERM
input=/dev/null
[ ! -f .env ] || input=.env
# Input is KEY=value, one line per key; values never pass through shell expansion.
awk '
    FILENAME == "-" {
        p = index($0, "="); key = substr($0, 1, p - 1)
        if (!p || key !~ /^(RIOT_TFT_API_KEY|RIOT_LOL_API_KEY|OPENXBL_API_KEY|DISCORD_TOKEN)$/ || key in values || index($0, "\r")) exit 1
        value = substr($0, p + 1)
        # Compose double-quoted env values: escape backslash, quote and dollar.
        encoded = ""
        for (i = 1; i <= length(value); i++) {
            c = substr(value, i, 1)
            if (c == "\\") encoded = encoded "\\\\"
            else if (c == "\"") encoded = encoded "\\\""
            else if (c == "$") encoded = encoded "$$"
            else encoded = encoded c
        }
        values[key] = key "=\"" encoded "\""; order[++count] = key
        next
    }
    {
        sub(/\r$/, "")
        line = $0; key = line
        sub(/^[[:space:]]*/, "", key); sub(/[[:space:]]*=.*/, "", key)
        if (line ~ /^[[:space:]]*[A-Za-z_][A-Za-z_0-9]*[[:space:]]*=/ && key in values) {
            if (!(key in seen)) { print values[key]; seen[key] = 1 }
            next
        }
        print line
    }
    END {
        if (!count) exit 1
        for (i = 1; i <= count; i++) if (!(order[i] in seen)) print values[order[i]]
        for (i = 1; i <= count; i++) print order[i] ": " ((order[i] in seen) ? "atualizada" : "adicionada") > "/dev/stderr"
    }
' - "$input" > "$tmp"
chmod 600 "$tmp"
mv -f "$tmp" .env
if [ "$restart" = no ]; then exit 0; fi
id=$(docker compose ps -q bot)
if [ -z "$id" ]; then
    echo 'Chaves gravadas; container nao encontrado. Reinicie o bot depois.' >&2
    exit 0
fi
image=$(docker inspect -f '{{.Config.Image}}' "$id")
case "$image" in
    pequeno-principe:*) IMAGE_TAG=${image#pequeno-principe:} ;;
    *) echo 'Imagem atual inesperada; reinicio cancelado.' >&2; exit 1 ;;
esac
case "$IMAGE_TAG" in ''|*[!a-zA-Z0-9_.-]*) echo 'Tag atual invalida; reinicio cancelado.' >&2; exit 1;; esac
export IMAGE_TAG
docker compose up -d --no-build --no-deps --force-recreate bot >/dev/null
id=$(docker compose ps -q bot)
[ -n "$id" ] || { echo 'Container nao encontrado.' >&2; exit 1; }
i=0
while [ "$i" -lt 60 ]; do
    state=$(docker inspect -f '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}sem-healthcheck{{end}}' "$id")
    case "$state" in
        'running healthy') echo 'Bot saudavel.'; exit 0;;
        'running sem-healthcheck') echo 'Bot em execucao (sem healthcheck configurado).'; exit 0;;
        *unhealthy*|exited*|dead*) echo 'Bot nao saudavel.' >&2; exit 1;;
    esac
    sleep 2; i=$((i + 1))
done
echo 'Tempo de espera pelo healthcheck esgotado.' >&2
exit 1
