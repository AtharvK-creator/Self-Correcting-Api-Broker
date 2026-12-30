#!/usr/bin/env bash
# Run from backend with the local virtualenv activated and PostgreSQL 16 on PATH.
set -eu
mode=${1:-demo}
case "$mode" in demo|probe|development) ;; *) exit 2;; esac
export PYTHONDONTWRITEBYTECODE=1
umask 077
mkdir -p ../out
model="$PWD/../out/phase16b1"
dest=$(mktemp -d "$PWD/../out/accelerated-$mode-XXXXXXXX")
echo "$dest"
mkdir -p "$dest"
work=$(mktemp -d)
echo "Disposable cluster: $work"
umask 077
mkdir "$work/code"
cp -r app alembic alembic.ini "$work/code/"
cd "$work/code"
port=$(python -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
password=$(python -c "import secrets;print(secrets.token_hex(20))")
umask 077
echo "$password" > "$work/pgpass"
initdb -D "$work/db" -U broker_test -A scram-sha-256 --pwfile="$work/pgpass" --locale=C.UTF-8 > "$work/init.log"
pg_ctl -D "$work/db" -o "-h 127.0.0.1 -k $work -p $port" -l "$work/postgres.log" -w start
trap 'pg_ctl -D "$work/db" -w stop' EXIT
PGPASSWORD=$password createdb -h 127.0.0.1 -p "$port" -U broker_test broker_test
export APP_ENV=testing LLM_PROVIDER=mock SECRET_KEY=integration-test-secret-key-32-chars-ok
export DATABASE_URL="postgresql+asyncpg://broker_test:$password@127.0.0.1:$port/broker_test"
export DATABASE_URL_SYNC="postgresql://broker_test:$password@127.0.0.1:$port/broker_test"
alembic upgrade head > "$work/migrate.log" 2>&1 || { tail -6 "$work/migrate.log"; exit 1; }
export PUBLIC_REPAIR_SYMBOLS='["matte","satin"]'

export PYTHONHASHSEED=42 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 LLM_ENABLED=false BENCH_MARKER=$(python -c "import secrets;print(secrets.token_hex(18))")
PGPASSWORD=$password psql -h 127.0.0.1 -p "$port" -U broker_test -d broker_test -v ON_ERROR_STOP=1 -c "create table calibration_sandbox(token text);insert into calibration_sandbox values ('$BENCH_MARKER');"
/usr/bin/time -v -o "$dest/resources.txt" python -m app.evaluation.accelerated.study "$model" "$dest" "$mode" > "$work/run.log" 2>&1 || { tail -45 "$work/run.log" |cut -c1-200; exit 1; }
grep -E '^(B[0-5] |development |probe |demo )' "$work/run.log"
