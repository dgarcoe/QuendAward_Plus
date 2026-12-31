#!/usr/bin/env bash
set -euo pipefail
caller_dir=$PWD
cd "$(dirname "${BASH_SOURCE[0]}")"

usage() {
    echo 'Uso: ./deploy.sh start|update|stop|restart|logs [servicio...]|status|backup|restore FILE.dump|compose [argumentos...]'
}
die() { echo "$*" >&2; exit 1; }

action=${1:-help}
case "$action" in
    help|-h|--help) usage; exit 0 ;;
    logs|compose) ;;
    restore) (( $# == 2 )) || die "Uso: ./deploy.sh restore FILE.dump" ;;
    start|update|stop|restart|status|backup) (( $# == 1 )) || die "Sobran argumentos" ;;
    *) usage >&2; exit 2 ;;
esac
shift
[[ -f .env ]] || die 'Falta .env. Revisa .env.example.'
if [[ $action == update ]]; then
    git pull --ff-only
    exec ./deploy.sh start
fi

# Only read literal deployment switches. Never source secrets as shell code.
setting() {
    awk -v key="$1" '
        $0 ~ "^[[:space:]]*" key "[[:space:]]*=" {
            sub(/^[^=]*=[[:space:]]*/, "")
            sub(/[[:space:]]+#.*/, "")
            sub(/[[:space:]]+$/, "")
            gsub(/^["\047]|["\047]$/, "")
            value=$0
        }
        END {print value}' .env
}
enabled() {
    case "$(setting "$1")" in
        1|true|yes) return 0 ;;
        0|false|no|"") return 1 ;;
        *) die "$1 debe ser 0 o 1" ;;
    esac
}

args=(--env-file .env)
files=(-f compose.yaml)
if enabled DEPLOY_PROXY; then
    files+=(-f compose.proxy.yaml)
fi
if enabled DEPLOY_LDAP || [[ -n $(setting LDAP_ISSUER) ]]; then
    [[ -f deploy/.env ]] || die 'Falta deploy/.env para LDAP'
    args+=(--env-file deploy/.env)
    files+=(-f compose.ldap.yaml)
fi
args+=("${files[@]}")
apps=(web qso-worker)
if enabled DEPLOY_TELEGRAM; then
    [[ -n $(setting TELEGRAM_BOT_TOKEN) ]] || die 'Falta TELEGRAM_BOT_TOKEN en .env'
    args+=(--profile telegram)
    apps+=(telegram-bot)
fi
compose() { docker compose "${args[@]}" "$@"; }

case "$action" in
    restore)
        archive=$1
        [[ $archive == /* ]] || archive="$caller_dir/$archive"
        source deploy/restore.sh
        ;;
    start)
        if [[ -n $(setting LDAP_ISSUER) ]]; then
            [[ -s deploy/ldap-ca.pem ]] || die 'Falta deploy/ldap-ca.pem'
        fi
        compose config --quiet
        compose build "${apps[@]}"
        compose up -d --wait db
        compose run --rm --no-deps web python manage.py migrate --noinput
        compose up -d
        nginx=$(setting DEPLOY_NGINX_CONTAINER)
        if [[ -n $nginx ]]; then
            docker exec "$nginx" nginx -t
            docker exec "$nginx" nginx -s reload
        fi
        ;;
    stop|restart) compose "$action" ;;
    status) compose ps -a ;;
    logs) compose logs --tail=100 -f "$@" ;;
    compose) compose "$@" ;;
    backup)
        umask 077
        dir="${HOME:?}/quendaward-backups"
        mkdir -p "$dir"
        tmp=$(mktemp "$dir/quendaward-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")
        trap 'rm -f -- "$tmp"' EXIT
        compose exec -T db sh -ec 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$tmp"
        [[ -s $tmp ]] || die 'Copia vacía'
        mv "$tmp" "$tmp.dump"
        echo "$tmp.dump"
        ;;
esac
