#!/bin/sh
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/project/src/.git" "$tmp/project/src/scripts/remote"
cp scripts/remote/watch.sh "$tmp/project/watch.sh"
cp scripts/remote/watch.sh "$tmp/project/src/scripts/remote/watch.sh"
cp docker-compose.yml "$tmp/project/docker-compose.yml"
cp docker-compose.yml "$tmp/project/src/docker-compose.yml"
printf 'TOKEN=example\nIMAGE_TAG=aaaaaaaaaaaa\n' > "$tmp/project/.env"
printf 'IMAGE_TAG=aaaaaaaaaaaa\n' > "$tmp/project/image-tag.env"
cat > /usr/local/bin/git <<'EOF'
#!/bin/sh
case "$*" in
    *'remote get-url origin') echo https://github.com/CaioFontesG/pequeno-principe.git;;
    *'rev-parse --short=12 origin/main') cat "$TEST_ROOT/sha";;
esac
EOF
cat > /usr/local/bin/docker <<'EOF'
#!/bin/sh
echo "$*" >> "$TEST_ROOT/calls"
case "$*" in
    'buildx build '*) [ ! -e "$TEST_ROOT/fail-build" ];;
    'buildx prune --help') if [ ! -e "$TEST_ROOT/old-buildx" ]; then echo --max-used-space; else echo --keep-storage; fi;;
    'buildx prune '*) [ ! -e "$TEST_ROOT/fail-prune" ];;
    'compose up -d') stat -c '%a %a' "$TEST_ROOT/project/.env" "$TEST_ROOT/project/.env.watch-backup" >> "$TEST_ROOT/secret-modes";;
    'compose ps -q bot') echo bot-id;;
    *'HostConfig.CpuPeriod'*) echo '100000 50000 1073741824 1073741824 128';;
    'inspect -f '*) if [ -e "$TEST_ROOT/fail-health" ]; then echo 'restarting 1'; else echo 'running 0'; fi;;
    'image ls '*) printf '%s\n' aaaaaaaaaaaa bbbbbbbbbbbb cccccccccccc;;
esac
EOF
cat > /usr/local/bin/sleep <<'EOF'
#!/bin/sh
exit 0
EOF
chmod +x /usr/local/bin/git /usr/local/bin/docker /usr/local/bin/sleep
export TEST_ROOT="$tmp"
watch=$tmp/project/watch.sh
echo bbbbbbbbbbbb > "$tmp/sha"
echo bbbbbbbbbbbb > "$tmp/project/watch.deployed"
sh "$watch"
test ! -e "$tmp/calls"
rm "$tmp/project/watch.deployed"
sh "$watch" pause >/dev/null
sh "$watch"
test ! -e "$tmp/calls"
sh "$watch" resume >/dev/null
flock "$tmp/project/deploy.lock" sh -c 'sh "$1"' _ "$watch"
test ! -e "$tmp/calls"
(umask 077; sh "$watch")
grep -q '^buildx build ' "$tmp/calls"
grep -q '^compose up -d' "$tmp/calls"
grep -q '^image rm pequeno-principe:cccccccccccc' "$tmp/calls"
if grep -q '^image rm pequeno-principe:aaaaaaaaaaaa' "$tmp/calls"; then exit 1; fi
test "$(cat "$tmp/project/image-tag.previous")" = IMAGE_TAG=aaaaaaaaaaaa
test "$(cat "$tmp/secret-modes")" = "600 600
600 600"
grep -q 'buildx prune .*--max-used-space 1500mb' "$tmp/calls"
rm "$tmp/project/watch.deployed"
touch "$tmp/old-buildx" "$tmp/fail-prune"
: > "$tmp/calls"
sh "$watch"
test "$(cat "$tmp/project/image-tag.previous")" = IMAGE_TAG=aaaaaaaaaaaa
if grep -q '^image rm pequeno-principe:aaaaaaaaaaaa' "$tmp/calls"; then exit 1; fi
grep -q 'buildx prune .*--keep-storage 1500mb' "$tmp/calls"
grep -q 'falha ao limitar cache do builder' "$tmp/project/watch.log"
rm "$tmp/old-buildx" "$tmp/fail-prune"
echo cccccccccccc > "$tmp/sha"
touch "$tmp/fail-build"
: > "$tmp/calls"
sh "$watch"
if grep -q '^compose up' "$tmp/calls"; then exit 1; fi
: > "$tmp/calls"
sh "$watch"
test ! -s "$tmp/calls"
rm "$tmp/fail-build"
echo dddddddddddd > "$tmp/sha"
touch "$tmp/fail-health"
sh "$watch"
test "$(cat "$tmp/project/image-tag.env")" = IMAGE_TAG=bbbbbbbbbbbb
test "$(cat "$tmp/project/watch.failed")" = dddddddddddd
cat > /usr/local/bin/crontab <<'EOF'
#!/bin/sh
if [ "$1" = -l ]; then cat "$TEST_ROOT/crontab" 2>/dev/null || :; else cp "$1" "$TEST_ROOT/crontab"; fi
EOF
chmod +x /usr/local/bin/crontab
mkdir "$tmp/install"
cp scripts/remote/install-watch.sh scripts/remote/watch.sh scripts/remote/rollback.sh scripts/remote/logs.sh docker-compose.yml "$tmp/install/"
touch "$tmp/project/watch.paused"
(umask 077; sh "$tmp/install/install-watch.sh" "$tmp/project" >/dev/null)
sh "$tmp/install/install-watch.sh" "$tmp/project" >/dev/null
test "$(grep -c 'pequeno-principe-watch' "$tmp/crontab")" = 1
echo 'watch smoke tests passed'
