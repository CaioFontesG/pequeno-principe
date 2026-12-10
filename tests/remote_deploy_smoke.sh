#!/bin/sh
set -eu
root=$(pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/bin" "$tmp/app"
cat > "$tmp/bin/docker" <<'EOF'
#!/bin/sh
echo "$*" >> "$CALLS"
case "$*" in
  'image inspect pequeno-principe:abc1234') exit 0;;
  'image inspect '*) exit 1;;
  'compose pull') [ "${FAIL_PULL:-0}" = 0 ];;
esac
EOF
chmod +x "$tmp/bin/docker"
export PATH="$tmp/bin:$PATH" CALLS="$tmp/calls"
printf 'IMAGE_TAG=abc1234\n' > "$tmp/app/image-tag.env"
printf 'IMAGE_TAG=abc1234\n' > "$tmp/app/.env"
printf 'TOKEN=dummy\n' > "$tmp/app/.env.new"
export FAIL_PULL=1
if sh "$root/scripts/remote/deploy.sh" "$tmp/app" def5678 no ghcr; then exit 1; fi
test "$(cat "$tmp/app/.env")" = 'IMAGE_TAG=abc1234'
test "$(cat "$tmp/app/image-tag.env")" = 'IMAGE_TAG=abc1234'
! grep -q 'compose up' "$CALLS"
export FAIL_PULL=0
sh "$root/scripts/remote/deploy.sh" "$tmp/app" def5678 no ghcr
test "$(cat "$tmp/app/image-tag.previous")" = 'IMAGE_TAG=abc1234'
grep -q 'tag pequeno-principe:abc1234 ghcr.io/caiofontesg/pequeno-principe:abc1234' "$CALLS"
sh "$root/scripts/remote/rollback.sh" "$tmp/app"
test "$(cat "$tmp/app/image-tag.env")" = 'IMAGE_TAG=abc1234'
