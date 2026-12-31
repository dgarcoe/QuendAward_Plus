# Sourced by deploy.sh with the same project, service names and Compose overrides.
umask 077
[[ -f $archive && -r $archive && -s $archive ]] || die 'Fichero vacío o ilegible.'
[[ $(head -c 5 -- "$archive") == PGDMP ]] || die 'Se requiere una copia PostgreSQL en formato personalizado.'
exec 9>"$HOME/.quendaward-restore.lock"
flock -n 9 || die 'Ya hay una restauración en curso.'
work=$(mktemp -d)
paused=0
stage_created=0
dbexec() { compose exec -T db "$@"; }
sql() { dbexec psql -X -v ON_ERROR_STOP=1 -U "$dbuser" -d "$1" "${@:2}"; }
reload_proxy() {
    local nginx
    nginx=$(setting DEPLOY_NGINX_CONTAINER)
    if [[ -n $nginx ]]; then
        docker exec "$nginx" nginx -t && docker exec "$nginx" nginx -s reload
    fi
}
cleanup_restore() {
    local status=$?
    trap - EXIT
    set +e
    if (( stage_created )); then
        dbexec dropdb --if-exists -U "$dbuser" "$stage"
    fi
    if (( paused )); then
        echo 'Reanudando los servicios que estaban activos…' >&2
        compose start "${running[@]}" && reload_proxy
    fi
    rm -f -- "$work/archive.dump" "$work"/quendaward-restore-????????
    rmdir "$work"
    exit "$status"
}
trap cleanup_restore EXIT
trap 'exit 130' INT TERM
cp -- "$archive" "$work/archive.dump"
digest=$(sha256sum < "$work/archive.dump" | cut -d' ' -f1)
echo "SHA-256: $digest"
echo 'Usa únicamente copias propias de confianza. Probando en PostgreSQL aislado…'
rehearsal=$PWD/deploy/restore-rehearsal.sh
(cd "$work"; sh "$rehearsal" archive.dump)
compose up -d --no-recreate --wait db
dbuser=$(dbexec printenv POSTGRES_USER)
live=$(dbexec printenv POSTGRES_DB)
[[ $live =~ ^[a-zA-Z_][a-zA-Z0-9_]*$ && $live != postgres && $live != template* ]] || die 'Nombre de base de datos no admitido.'
suffix="$(date -u +%Y%m%d_%H%M%S)_$$"
stage="qa_restore_$suffix"
previous="qa_previous_$suffix"
dbexec createdb -U "$dbuser" -T template0 "$stage"
stage_created=1
dbexec pg_restore -U "$dbuser" --no-owner --no-acl --exit-on-error --single-transaction -d "$stage" < "$work/archive.dump"
compose run --rm --no-deps -T -e POSTGRES_DB="$stage" web python manage.py migrate --noinput
counts() {
    sql "$1" -c 'SELECT (SELECT count(*) FROM coordination_operator) AS operadores,
        (SELECT count(*) FROM coordination_award) AS indicativos,
        (SELECT count(*) FROM coordination_qso) AS qsos,
        (SELECT count(*) FROM coordination_qslcard) AS qsl,
        (SELECT count(*) FROM coordination_diploma) AS diplomas;'
}
echo "Actual ($live):"
if [[ $(sql "$live" -Atc "SELECT to_regclass('public.coordination_qso') IS NOT NULL") == t ]]; then
    counts "$live"
else
    echo 'La base actual no tiene libro de QSOs.'
fi
echo 'Copia tras aplicar las migraciones:'
counts "$stage"
echo 'Se sustituirán todos los datos de Plus, incluidas las cuentas y permisos. Se cerrarán las sesiones.'
read -r -p 'Escribe RESTAURAR para continuar: ' answer || die 'Cancelado.'
[[ $answer == RESTAURAR ]] || die 'Cancelado.'
sql "$stage" -v actor="$(id -un)" -v digest="$digest" <<'SQL'
DELETE FROM django_session;
INSERT INTO coordination_backupaudit(created_at, actor, action, sha256)
VALUES (CURRENT_TIMESTAMP, :'actor', 'restore', :'digest');
SQL
services=$(compose ps --services --status running)
running=()
for app in "${apps[@]}"; do
    if grep -Fxq "$app" <<< "$services"; then running+=("$app"); fi
done
if (( ${#running[@]} )); then
    paused=1
    compose stop "${running[@]}"
fi
backup=$(bash ./deploy.sh backup)
echo "Copia preventiva: $backup"
dbexec pg_restore --list < "$backup" >/dev/null
echo "La base anterior se conservará como $previous."
# Both renames commit together. Unexpected clients abort the switch.
sql postgres -v live="$live" -v previous="$previous" -v stage="$stage" <<'SQL'
BEGIN;
ALTER DATABASE :"live" RENAME TO :"previous";
ALTER DATABASE :"stage" RENAME TO :"live";
COMMIT;
SQL
stage_created=0
paused=0
if ! compose up -d --wait || ! reload_proxy; then
    die "Base restaurada, pero falló el arranque. Revisa ./deploy.sh status y ./deploy.sh logs. Base anterior: $previous. Copia: $backup"
fi
echo "Restauración completada. Copia preventiva: $backup"
