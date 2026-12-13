#!/bin/sh
# Run from the Docker host with a trusted QuendAward Plus custom-format archive.
set -eu
archive=${1:?Usage: sh deploy/restore-rehearsal.sh FILE.dump}
test -f "$archive"
actor=$(id -un)
digest=$(sha256sum < "$archive" | cut -d' ' -f1)
instance=$(docker run -d --network none -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17)
trap 'docker rm -fv "$instance" >/dev/null' EXIT
tries=0
until docker exec "$instance" pg_isready -h 127.0.0.1 -U postgres >/dev/null; do
    tries=$((tries + 1))
    [ "$tries" -lt 60 ] || exit 1
    sleep 1
done
docker exec "$instance" createdb -U postgres rehearsal
docker exec -i "$instance" pg_restore -U postgres --no-owner --no-acl --single-transaction --exit-on-error -d rehearsal < "$archive"
docker exec -i "$instance" psql -X -U postgres -d rehearsal -v ON_ERROR_STOP=1 -v actor="$actor" -v digest="$digest" <<'SQL'
INSERT INTO coordination_backupaudit (created_at, actor, action, sha256)
VALUES (CURRENT_TIMESTAMP, :'actor', 'restore-test', :'digest');
SELECT count(*) AS operators FROM coordination_operator;
SELECT count(*) AS awards FROM coordination_award;
SELECT count(*) AS qsos FROM coordination_qso;
SELECT count(*) AS images FROM coordination_awardimage;
SQL
# Keep the receipt on the host after the disposable database has been removed.
umask 077
receipt=$(mktemp "./quendaward-restore-XXXXXXXX")
printf 'UTC=%s actor=%s action=restore-test sha256=%s\n' "$(date -u +%FT%TZ)" "$actor" "$digest" > "$receipt"
printf 'Restauración verificada. Registro: %s\n' "$receipt"
