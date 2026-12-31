#!/usr/bin/env bash
# Run from the repository root on Linux with an unprivileged nginx binary.
set -euo pipefail
test "$(id -u)" != 0
test -s frontend/dist/index.html
work=$(mktemp -d)
nginx_bin=$(command -v nginx)
cleanup() {
    if [[ -n "${edge:-}" ]]; then kill "$edge" 2>/dev/null || true; fi
    if [[ -n "${upstream:-}" ]]; then kill "$upstream" 2>/dev/null || true; fi
    wait || true
    rm -f "$work/key.pem"
}
trap cleanup EXIT
mkdir "$work/logs"
cp -r frontend/dist "$work/web"
cp "${MIME_TYPES:-/etc/nginx/mime.types}" "$work/mime.types"
sed -e "s|/tmp/|$work/|g" -e "s|/tls/|$work/|g" \
    -e "s|/srv/web|$work/web|" -e "s|/etc/nginx/|$work/|" \
    -e 's|api:8000|127.0.0.1:18080|g' -e 's/listen 8443/listen 127.0.0.1:18443/' \
    infra/release/nginx.conf > "$work/nginx.conf"
cd "$work"
umask 077
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
    -addext subjectAltName=DNS:localhost -keyout key.pem -out fullchain.pem 2>openssl.log
mkdir -p fixture/api/v1
echo ready >fixture/ready
echo routed >fixture/api/v1/check
python3 -m http.server 18080 --bind 127.0.0.1 --directory fixture >http.log 2>&1 &
upstream=$!
"$nginx_bin" -p "$work/" -c nginx.conf -e stderr -t
"$nginx_bin" -p "$work/" -c nginx.conf -e stderr -g 'daemon off;' &
edge=$!
sleep 1
kill -0 "$edge" "$upstream"
base=https://localhost:18443
probe() { curl -4 --noproxy '*' --silent --show-error --max-time 4 --cacert fullchain.pem "$@"; }
probe --fail "$base/" | cmp - web/index.html
test "$(probe --fail "$base/ready")" = ready
test "$(probe --fail "$base/api/v1/check")" = routed
test "$(probe -o /dev/null -w '%{http_code}' "$base/internal/metrics")" = 404
rc=0
curl -4 --noproxy '*' -s --max-time 4 "$base/" >/dev/null || rc=$?
test "$rc" = 60
echo "Nonroot TLS, static assets, upstream routes, metrics denial and unknown CA rejection passed"
