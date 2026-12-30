#!/usr/bin/env bash
# From the root of a clean checkout with the release environment activated.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -B -m unittest discover -s deploy
cd backend
work=$(mktemp -d)
echo "Disposable cluster: $work"
umask 077
mkdir "$work/code"
cp -r app alembic alembic.ini tests tests_integration scripts pytest.ini "$work/code/"
cd "$work/code"
port=$(python -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')
password=$(python -c "import secrets;print(secrets.token_hex(20))")
umask 077
echo "$password" > "$work/pgpass"
initdb -D "$work/db" -U broker_test -A scram-sha-256 --pwfile="$work/pgpass" --locale=C.UTF-8 > "$work/init.log"
pg_ctl -D "$work/db" -o "-h 127.0.0.1 -k $work -p $port" -l "$work/postgres.log" -w start
trap 'pg_ctl -D "$work/db" -w stop' EXIT
PGPASSWORD=$password createdb -h 127.0.0.1 -p "$port" -U broker_test broker_test
export APP_ENV=testing LLM_PROVIDER=mock SECRET_KEY=$(python -c "import secrets; print(secrets.token_hex(32))")
export DATABASE_URL="postgresql+asyncpg://broker_test:$password@127.0.0.1:$port/broker_test"
export DATABASE_URL_SYNC="postgresql://broker_test:$password@127.0.0.1:$port/broker_test"
alembic upgrade head > "$work/migrate.log" 2>&1 || { tail -6 "$work/migrate.log"; exit 1; }

export SCAP_SOAK=1
python -m pytest -q -p no:cacheprovider tests tests_integration -rs --tb=short > "$work/check.log" 2>&1 || { tail -22 "$work/check.log" |cut -c1-170;exit 1; }
tail -6 "$work/check.log"
python scripts/validate_v2_migration.py | tail -1
