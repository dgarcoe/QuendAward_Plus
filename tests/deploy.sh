#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cp "$(dirname "$0")/../deploy.sh" "$tmp"
cd "$tmp"
export HOME=$tmp PATH="$tmp:$PATH"
mkdir deploy
cat > docker <<'MOCK'
#!/bin/bash
echo "$*" >> calls
if [[ $* == *pg_dump* ]]; then echo archive; fi
if [[ -n ${FAIL:-} && $* == *"$FAIL"* ]]; then exit 1; fi
MOCK
echo 'echo "$*" >> calls' > git
chmod +x docker git
touch .env
./deploy.sh status
grep -Fx 'compose --env-file .env -f compose.yaml ps -a' calls
cat > .env <<'ENV'
DEPLOY_PROXY="1" # proxy
LDAP_ISSUER=https://example.org/authentik/
DEPLOY_TELEGRAM=1
TELEGRAM_BOT_TOKEN=test
DEPLOY_NGINX_CONTAINER=nginx
ENV
if ./deploy.sh start; then exit 1; fi
touch deploy/.env
echo ca > deploy/ldap-ca.pem
: > calls
./deploy.sh update
grep -Fx 'pull --ff-only' calls
grep -F 'compose --env-file .env --env-file deploy/.env -f compose.yaml -f compose.proxy.yaml -f compose.ldap.yaml --profile telegram build web qso-worker telegram-bot' calls
grep -Fx 'exec nginx nginx -s reload' calls
: > calls
if FAIL=migrate ./deploy.sh start; then exit 1; fi
if grep -E ' up -d$|reload' calls; then exit 1; fi
if FAIL=pg_dump ./deploy.sh backup; then exit 1; fi
[[ -z $(ls -A quendaward-backups) ]]
archive=$(./deploy.sh backup)
[[ $(cat "$archive") == archive && $(stat -c %a "$archive") == 600 ]]
for cmd in stop restart logs status; do ./deploy.sh "$cmd"; done
echo OK
