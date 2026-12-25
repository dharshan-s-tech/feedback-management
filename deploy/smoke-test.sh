#!/bin/sh
# Starts compose.prod.yaml as a separate project with throw-away secrets and data, and checks what must work
# on a server: HTTPS, first administrator, sign-in, headers, virus scan, backup and restore.
# Needs Docker, curl and free ports 80 and 443. Removes everything it created. Never touches .env.
# Usage: sh deploy/smoke-test.sh   (KEEP=1 leaves the stack running)
set -eu
cd "$(dirname "$0")/.."
tmp=deploy/.smoke
site=https://localhost
api=$site/api/v1

secret() { openssl rand -hex 32; }
# Git Bash would rewrite paths inside the containers without the variable
stack() { MSYS_NO_PATHCONV=1 docker compose -p opsdesk-smoke --env-file "$tmp/env" -f compose.prod.yaml --profile tls "$@"; }
fail() { echo "FAILED: $1" >&2; stack ps -a >&2; stack logs --tail 40 backend worker frontend caddy redis backup >&2; exit 1; }
ok() { echo "ok: $1"; }
clean_up() {
    code=$?
    [ "$code" = 0 ] || echo "The test stopped before the end." >&2
    if [ "${KEEP:-}" != 1 ]; then
        stack down -v --remove-orphans > /dev/null 2>&1 || true
        # The backup files belong to root
        MSYS_NO_PATHCONV=1 docker run --rm -v "$(pwd -W 2>/dev/null || pwd)/$tmp:/smoke" postgres:16-alpine sh -c 'rm -rf /smoke/backups' > /dev/null 2>&1 || true
        rm -rf "$tmp"
    fi
    exit "$code"
}
call() { curl -sk --max-time 90 -b "$tmp/cookies" -c "$tmp/cookies" "$@"; }
post() { path=$1; shift; call -X POST -H 'Content-Type: application/json' "$api$path" -d "$1"; }
# First "key":"value" of a JSON answer
field() { sed -n "s/.*[{,]\"$1\":\"\([^\"]*\)\".*/\1/p" | head -n 1; }

[ ! -e "$tmp" ] || { echo "$tmp exists; is another test running?" >&2; exit 1; }
mkdir -p "$tmp/backups"
trap clean_up EXIT
trap 'exit 130' INT TERM

token=$(secret)
password="Aa1!$(secret)"
cat > "$tmp/env" <<EOF
ENV_FILE=$tmp/env
SECRET_KEY=$(secret)
WEBHOOK_SECRET=$(secret)
DATA_ENCRYPTION_KEY=$(secret)
POSTGRES_PASSWORD=$(secret)
REDIS_PASSWORD=$(secret)
BACKUP_ENCRYPTION_KEY=$(secret)
BACKUP_DIR=./$tmp/backups
SETUP_TOKEN=$token
FRONTEND_BASE_URL=$site
DOMAIN=localhost
HTTP_PORT=${SMOKE_HTTP_PORT:-18080}
WEB_CONCURRENCY=2
ALLOW_PUBLIC_CLIENT_SIGNUP=false
ALLOW_PUBLIC_STAFF_SIGNUP=false
EMAIL_PROVIDER=console
EOF

stack up -d --build --wait --wait-timeout 600 > "$tmp/up.log" 2>&1 || { tail -n 40 "$tmp/up.log" >&2; fail "the stack does not start"; }
ok "all services are healthy"

case $(curl -s -o /dev/null -w '%{http_code}' http://localhost/) in 30?) ok "HTTP leads to HTTPS" ;; *) fail "no redirect to HTTPS" ;; esac
headers=$(call -D - -o /dev/null "$site/")
for name in strict-transport-security content-security-policy x-content-type-options; do
    echo "$headers" | grep -qi "^$name:" || fail "header $name is missing"
done
ok "security headers"
[ "$(call -o /dev/null -w '%{http_code}' "$api/openapi.json")" = 404 ] || fail "the API documentation is public"
[ "$(call -o /dev/null -w '%{http_code}' "$api/tickets")" = 401 ] || fail "tickets are readable without signing in"
ok "nothing is readable without signing in"

admin="\"email\":\"admin@example.com\",\"password\":\"$password\""
[ "$(call -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' "$api/auth/setup-admin" -d "{\"name\":\"Admin\",$admin}")" = 403 ] \
    || fail "the first administrator can be created without the token"
post /auth/setup-admin "{\"name\":\"Admin\",\"setup_token\":\"$token\",$admin}" > "$tmp/answer"
rm -f "$tmp/cookies"
post /auth/login "{$admin}" > "$tmp/answer"
grep -q 'TRUE.*opsdesk\|TRUE.*token' "$tmp/cookies" || fail "sign-in: $(cat "$tmp/answer")"
ok "first administrator and sign-in"

project=$(post /projects '{"code":"SMOKE","name":"Smoke test"}' | field id)
[ -n "$project" ] || fail "no project"
ticket() { post /tickets "{\"project_id\":\"$project\",\"subject\":\"$1\",\"original_description\":\"Written by the smoke test\",\"severity\":\"low\"}" | field id; }
first=$(ticket "Before the backup")
[ -n "$first" ] || fail "no ticket"
ok "project and ticket"

upload() { call -F "ticket_id=$first" -F "file=@-;filename=$1;type=text/plain" "$api/evidence/upload"; }
answer=$(echo "just a note" | upload note.txt)
file=$(echo "$answer" | field id)
case $answer in *'"scan_verdict":"clean"'*) ;; *) fail "a harmless file is not accepted: $answer" ;; esac
# The harmless EICAR test file: split, and never on this disk, so that no scanner here reports it
answer=$(printf '%s%s' 'X5O!P%@AP[4\PZX54(P^)7CC)7}$EICAR-' 'STANDARD-ANTIVIRUS-TEST-FILE!$H+H*' | upload virus.txt)
case $answer in *'"scan_verdict":"clean"'* | *not_scanned*) fail "the virus was accepted" ;; *"found a virus"*) ;; *) fail "virus: $answer" ;; esac
ok "virus scan"

health=
for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
    health=$(call "$api/health")
    case $health in *'"worker":true'*) break ;; esac
    sleep 5
done
case $health in *'"worker":true'*) ok "worker" ;; *) fail "worker: $health" ;; esac

stack exec -T backup sh /scripts/backup.sh once > "$tmp/backup.log" 2>&1 || fail "backup: $(cat "$tmp/backup.log")"
name=$(sed -n 's/^Backup \(opsdesk-.*\) finished$/\1/p' "$tmp/backup.log")
later=$(ticket "After the backup")
stack exec -T backend sh -c 'rm -rf /app/vault_storage/*'
stack stop backend worker > /dev/null 2>&1
stack exec -T backup sh /scripts/restore.sh "$name" > "$tmp/backup.log" 2>&1 || fail "restore: $(cat "$tmp/backup.log")"
stack up -d --wait --wait-timeout 180 > "$tmp/up.log" 2>&1 || fail "no start after the restore"
status() { call -o /dev/null -w '%{http_code}' "$api/tickets/$1"; }
[ "$(status "$first")" = 200 ] || fail "the restored ticket is missing"
[ "$(status "$later")" = 404 ] || fail "the database was not replaced"
link=$(call "$api/evidence/$file/download-url" | field download_url)
[ "$(call "$site$link")" = "just a note" ] || fail "the restored file is missing"
ok "backup and restore"

for service in backend worker frontend redis; do
    # The main process and its children must not belong to root
    stack exec -T "$service" sh -c 'grep -h ^Uid: /proc/1/status' | grep -q '^Uid:[[:space:]]*0' && fail "$service runs as root"
done
ok "no service process runs as root"
echo "The production stack works."
