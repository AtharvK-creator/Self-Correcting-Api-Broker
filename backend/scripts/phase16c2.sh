#!/usr/bin/env bash
# From backend/ with the offline evaluation environment active and PostgreSQL tools on PATH.
set -euo pipefail
umask 077
src="$PWD/../out/scab-bench-v1"
model="$PWD/../out/phase16b1"
dest=$(mktemp -d "$PWD/../out/remediation.XXXXXXXX")
echo "Evidence directory $dest"
export PYTHONDONTWRITEBYTECODE=1
python -m pytest -p no:cacheprovider tests/test_phase16c2.py tests/test_phase16c2_remediation.py tests/test_intelligence.py -q
run_job() (
mode=$1
work=$(mktemp -d)
mkdir "$work/code"
cp -r app alembic alembic.ini "$work/code/"
cd "$work/code"
port=$(python -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
password=$(python -c "import secrets;print(secrets.token_hex(20))")
umask 077
echo "$password" > "$work/pgpass"
initdb -D "$work/db" -U broker_test -A scram-sha-256 --pwfile="$work/pgpass" --locale=C.UTF-8 > "$work/init.log"
pg_ctl -D "$work/db" -o "-h 127.0.0.1 -k $work -p $port" -l "$work/postgres.log" -w start
trap 'pg_ctl -D "$work/db" -w stop && python -c "import shutil,sys;shutil.rmtree(sys.argv[1])" "$work"' EXIT
PGPASSWORD=$password createdb -h 127.0.0.1 -p "$port" -U broker_test broker_test
export APP_ENV=testing LLM_PROVIDER=mock SECRET_KEY=integration-test-secret-key-32-chars-ok
export DATABASE_URL="postgresql+asyncpg://broker_test:$password@127.0.0.1:$port/broker_test"
export DATABASE_URL_SYNC="postgresql://broker_test:$password@127.0.0.1:$port/broker_test"
alembic upgrade head > "$work/migrate.log" 2>&1 || { tail -6 "$work/migrate.log"; exit 1; }
export PYTHONHASHSEED=42 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 LLM_ENABLED=false BENCH_MARKER=$(python -c "import secrets;print(secrets.token_hex(18))")
PGPASSWORD=$password psql -h 127.0.0.1 -p "$port" -U broker_test -d broker_test -v ON_ERROR_STOP=1 -c "create table calibration_sandbox(token text);insert into calibration_sandbox values ('$BENCH_MARKER');"
python -m app.evaluation.calibration.runner "$src" "$model" "$dest" "$mode" > "$work/run.log" 2>&1 || { tail -45 "$work/run.log" |cut -c1-200; exit 1; }
tail -1 "$work/run.log"
)
run_job check
run_job baseline
run_job control
python -B -m app.evaluation.calibration.diagnostics "$PWD/../out" "$dest"
