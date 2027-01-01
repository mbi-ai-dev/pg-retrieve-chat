#!/usr/bin/env bash
# Smoke test of the server image (docs/spec.md 9), as in pg-retrieve-agent.
#
#   scripts/test-image.sh <image>
#
# Runs the image as OpenShift would: an arbitrary UID in group 0 and a read-only root
# filesystem. Once with sign-in, as deployed, and once in test mode, where the page can be
# loaded. No agent, core or sign-in service: none is needed to become ready.
set -euo pipefail

IMAGE=${1:?usage: $0 <image>}
ENGINE=${CONTAINER_ENGINE:-$(command -v podman || command -v docker)}
PORT=${PGC_TEST_IMAGE_PORT:-18092} # and the next one
NAME=pgc-test-image-$$
CONFIG=$(mktemp -d)

cleanup() {
    "$ENGINE" rm -f "$NAME-sign-in" "$NAME-test" >/dev/null 2>&1 || true
    rm -rf "$CONFIG"
}
trap cleanup EXIT

fail() {
    echo "FAIL: $*" >&2
    for mode in sign-in test; do "$ENGINE" logs "$NAME-$mode" 2>&1 | tail -40 >&2 || true; done
    exit 1
}

services='agent: {url: "http://127.0.0.1:9"}
core: {url: "http://127.0.0.1:9"}'
cat >"$CONFIG/sign-in.yaml" <<EOF
server: {host: 127.0.0.1, port: $PORT, public_url: "https://chat.example.org"}
sign_in: {issuer: "https://127.0.0.1:9", client_id: chat}
$services
EOF
cat >"$CONFIG/test.yaml" <<EOF
server: {host: 127.0.0.1, port: $((PORT + 1))}
$services
EOF
chmod -R a+rX "$CONFIG"

# rootless podman on a host that maps one UID can only run as the caller's
# own UID: map it onto the UID the container uses
OWN=() UID_ARGS=(--user 12345:0)
if [[ $(basename "$ENGINE") == podman ]] && [[ $(id -u) != 0 ]]; then
    OWN=(--userns=keep-id:uid=10001,gid=0)
    UID_ARGS=(--userns=keep-id:uid=12345,gid=0 --user 12345:0)
fi

start() { # mode, then further arguments
    local mode=$1
    shift
    "$ENGINE" run -d --name "$NAME-$mode" --network host --read-only "${UID_ARGS[@]}" \
        -v "$CONFIG:/config:ro,Z" -e "PG_RETRIEVE_CHAT_CONFIG=/config/$mode.yaml" "$@" \
        "$IMAGE" >/dev/null || fail "$mode did not start"
}
status() { curl -sS -o /dev/null -w '%{http_code}' "$@"; }
wait_ready() {
    for _ in $(seq 1 60); do
        if curl -fsS "$1/ready" >/dev/null 2>&1; then return; fi
        sleep 0.5
    done
    fail "$1 did not get ready"
}

echo "1. the CLI runs, the default user is not root, SSL_CERT_FILE names a file"
"$ENGINE" run --rm "${OWN[@]}" "$IMAGE" --version || fail "--version"
"$ENGINE" run --rm "${OWN[@]}" --entrypoint sh "$IMAGE" -c \
    'test "$(id -u)" != 0 && test -s "$SSL_CERT_FILE"' || fail "user or SSL_CERT_FILE"

# each mode has its own mount label under SELinux (Z), so one runs after the other
echo "2. with sign-in: ready, and nothing without a session"
start sign-in -e PG_RETRIEVE_CHAT_CLIENT_SECRET=none
url=http://127.0.0.1:$PORT
wait_ready "$url"
curl -fsS "$url/health" >/dev/null || fail "/health"
code=$(status "$url/chat/session")
[[ $code == 401 ]] || fail "/chat/session without a session: $code"

echo "3. it stops on SIGTERM"
"$ENGINE" stop -t 20 "$NAME-sign-in" >/dev/null
code=$("$ENGINE" inspect -f '{{.State.ExitCode}}' "$NAME-sign-in")
[[ $code == 0 || $code == 143 ]] || fail "exit code $code after SIGTERM"

echo "4. in test mode: the page and its libraries are in the image, behind the key"
start test -e PG_RETRIEVE_TOKEN=none -e PG_RETRIEVE_CHAT_KEY=smoke
url=http://127.0.0.1:$((PORT + 1))
wait_ready "$url"
code=$(status "$url/")
[[ $code == 401 ]] || fail "the page without the key: $code"
jar=$CONFIG/cookies
curl -fsSL -c "$jar" -b "$jar" "$url/?key=smoke" | grep -q '<script' || fail "the page"
script=$(curl -fsS -b "$jar" "$url/" | grep -o 'assets/index-[^"]*\.js') || fail "no script in the page"
worker=$(curl -fsS -b "$jar" "$url/static/$script" | grep -o 'assets/pdf\.worker[^"`]*\.mjs' | head -1)
[[ -n $worker ]] || fail "no PDF worker in the script"
for file in "$script" "$worker" \
    wasm/jbig2_nowasm_fallback.js wasm/openjpeg_nowasm_fallback.js; do
    type=$(curl -fsS -b "$jar" -o /dev/null -w '%{content_type}' "$url/static/$file") ||
        fail "$file"
    [[ $type == text/javascript* ]] || fail "$file is served as $type" # else browsers refuse it
done
echo "image $IMAGE passed"
