#!/usr/bin/env bash
# Start from backend/ with pgvector, PostgreSQL tools, and the installed Python environment.
set -eu
umask 077
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
mkdir -p ../out
dest=$(mktemp -d "$PWD/../out/workshop-XXXXXXXX")
echo "$dest"
export DEMO_PASS=$(python -c 'import secrets;print(secrets.token_urlsafe(24))')
printf '%s' "$DEMO_PASS" > "$dest/login"
export CORS_ALLOW_ORIGINS=http://127.0.0.1:39812
work=$(mktemp -d)
echo "Disposable cluster: $work"
umask 077
mkdir "$work/code"
cp -r app alembic alembic.ini "$work/code/"
cp ../demo/showcase.py "$work/code/"
cd "$work/code"
port=$(python -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
password=$(python -c "import secrets;print(secrets.token_hex(20))")
umask 077
echo "$password" > "$work/pgpass"
initdb -D "$work/db" -U broker_test -A scram-sha-256 --pwfile="$work/pgpass" --locale=C.UTF-8 > "$work/init.log"
pg_ctl -D "$work/db" -o "-h 127.0.0.1 -k $work -p $port" -l "$work/postgres.log" -w start
trap 'pg_ctl -D "$work/db" -w stop' EXIT
PGPASSWORD=$password createdb -h 127.0.0.1 -p "$port" -U broker_test broker_test
export APP_ENV=testing LLM_PROVIDER=mock SECRET_KEY=$(python -c 'import secrets;print(secrets.token_hex(36))')
export DATABASE_URL="postgresql+asyncpg://broker_test:$password@127.0.0.1:$port/broker_test"
export DATABASE_URL_SYNC="postgresql://broker_test:$password@127.0.0.1:$port/broker_test"
alembic upgrade head > "$work/migrate.log" 2>&1 || { tail -6 "$work/migrate.log"; exit 1; }
export PUBLIC_REPAIR_SYMBOLS='["matte","satin"]'

export PYTHONHASHSEED=42 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 LLM_ENABLED=false BENCH_MARKER=$(python -c "import secrets;print(secrets.token_hex(18))")
PGPASSWORD=$password psql -h 127.0.0.1 -p "$port" -U broker_test -d broker_test -v ON_ERROR_STOP=1 -c "create table calibration_sandbox(token text);insert into calibration_sandbox values ('$BENCH_MARKER');"
python -u showcase.py "$dest" > "$work/seed.log" 2>&1 &
pid=$!
while [ ! -f "$dest/traces.json" ]; do
  if ! kill -0 "$pid" 2>/dev/null; then tail -18 "$work/seed.log" | cut -c1-170; exit 1; fi
  sleep 1
done
echo "Ready on 127.0.0.1:39811. Create STOP in the printed workshop directory to stop."
wait "$pid"
