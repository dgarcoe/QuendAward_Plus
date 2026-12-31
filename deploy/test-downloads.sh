#!/usr/bin/env bash
# Run only synthetic traffic on a disposable, unexposed network.
set -euo pipefail
cd "$(dirname "$0")/.."
image=$(bash ./deploy.sh compose images -q web | head -1)
[[ -n $image ]] || { echo 'Build and start the updated web image first.' >&2; exit 1; }
id="qa-bench-$(openssl rand -hex 6)"
db="$id-db"
web="$id-web"
export BENCH_PASSWORD=$(openssl rand -hex 32)
export POSTGRES_PASSWORD=$BENCH_PASSWORD
docker network create --internal "$id" >/dev/null
cleanup() {
  docker rm -fv "$web" "$db" >/dev/null 2>&1 || true
  docker network rm "$id" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
docker run -d --name "$db" --network "$id" --network-alias qa-bench-db \
  --memory=512m --cpus=1 -e POSTGRES_PASSWORD -e POSTGRES_USER=bench -e POSTGRES_DB=bench postgres:17 >/dev/null
for i in {1..60}; do
  if docker exec "$db" pg_isready -h 127.0.0.1 -U bench -d bench >/dev/null; then break; fi
  sleep 1
done
docker exec "$db" pg_isready -h 127.0.0.1 -U bench -d bench
docker run -d --name "$web" --network "$id" --memory=1g --cpus=2 \
  -e BENCH_PASSWORD "$image" python -u benchmarks/downloads.py >/dev/null
while [[ $(docker inspect -f '{{.State.Running}}' "$web") == true ]]; do
  docker stats --no-stream --format '{{.Name}} CPU {{.CPUPerc}} RAM {{.MemUsage}}' "$web" "$db"
  sleep 1
done
docker logs "$web"
exit "$(docker wait "$web")"
