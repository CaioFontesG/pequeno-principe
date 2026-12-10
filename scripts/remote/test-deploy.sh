#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
mkdir "$tmp/bin" "$tmp/project"
cat > "$tmp/bin/docker" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "$DOCKER_CALLS"
if [ "$1" = load ] && [ "${FAIL_LOAD:-no}" = yes ]; then
    exit 1
fi
if [ "$1 $2 $3" = 'image ls pequeno-principe' ]; then
    printf '%s\n' aaaaaaa bbbbbbb ccccccc latest
fi
EOF
chmod +x "$tmp/bin/docker"
export PATH="$tmp/bin:$PATH" DOCKER_CALLS="$tmp/calls"
dir=$tmp/project
printf 'IMAGE_TAG=old\n' > "$dir/.env"
printf old > "$dir/cookies.txt"
printf 'DISCORD_TOKEN=x\n' > "$dir/.env.new"
printf new > "$dir/cookies.new"
if FAIL_LOAD=yes sh "$root/deploy.sh" "$dir" aaaaaaa yes; then
    echo 'deployment unexpectedly succeeded after docker load failed' >&2
    exit 1
fi
grep -q '^IMAGE_TAG=old$' "$dir/.env"
test "$(cat "$dir/cookies.txt")" = old
printf 'DISCORD_TOKEN=x\nCOMPOSE_FILE=wrong\n' > "$dir/.env.new"
printf cookies > "$dir/cookies.new"
sh "$root/deploy.sh" "$dir" aaaaaaa yes
grep -q '^COMPOSE_FILE=docker-compose.yml:docker-compose.cookies.yml$' "$dir/.env"
test "$(stat -c %a "$dir/cookies.txt")" = 644
test ! -e "$dir/image-tag.previous"
printf 'DISCORD_TOKEN=x\n' > "$dir/.env.new"
sh "$root/deploy.sh" "$dir" aaaaaaa no
test ! -e "$dir/image-tag.previous"
test ! -e "$dir/cookies.txt"
! grep -q '^COMPOSE_FILE=' "$dir/.env"
printf 'DISCORD_TOKEN=x\n' > "$dir/.env.new"
: > "$DOCKER_CALLS"
sh "$root/deploy.sh" "$dir" bbbbbbb no
grep -q '^IMAGE_TAG=aaaaaaa$' "$dir/image-tag.previous"
grep -q '^image rm pequeno-principe:ccccccc$' "$DOCKER_CALLS"
! grep -q '^image rm pequeno-principe:aaaaaaa$' "$DOCKER_CALLS"
! grep -q '^image rm pequeno-principe:bbbbbbb$' "$DOCKER_CALLS"
sh "$root/rollback.sh" "$dir"
grep -q '^IMAGE_TAG=aaaaaaa$' "$dir/image-tag.env"
grep -q '^IMAGE_TAG=bbbbbbb$' "$dir/image-tag.previous"
grep -q '^IMAGE_TAG=aaaaaaa$' "$dir/.env"
echo 'remote deployment tests passed'
