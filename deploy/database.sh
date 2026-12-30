#!/bin/bash
set -euo pipefail
umask 077
cd /backups

backup() (
    set -e
    work=$(mktemp -d .partial-XXXXXXXX)
    trap 'rm -f "$work/database.dump" "$work/SHA256SUMS"; rmdir "$work" 2>/dev/null || true' EXIT
    name="scap-$(date -u +%Y%m%dT%H%M%SZ)-${work#.partial-}"
    pg_dump --format=custom --no-owner --file="$work/database.dump"
    pg_restore --list "$work/database.dump" >/dev/null
    (cd "$work"; sha256sum database.dump >SHA256SUMS)
    mv -T "$work" "$name"
    echo "$name"
)

restore() {
    [[ "$1" =~ ^scap-[0-9]{8}T[0-9]{6}Z-[[:alnum:]]{8}$ ]] || exit 2
    cd "$1"
    [[ $(sha256sum database.dump) == "$(cat SHA256SUMS)" ]] || { echo "Checksum mismatch" >&2; exit 1; }
    pg_restore --list database.dump >/dev/null
    # Roles are cluster objects. Recreate only in a brand new dedicated cluster.
    psql -X -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
DO $$
BEGIN
    IF current_database() <> 'scap' OR EXISTS (SELECT FROM pg_tables WHERE schemaname='public')
       OR EXISTS (SELECT FROM pg_roles WHERE rolname IN ('scap_web','scap_runtime_' || md5(current_database()))) THEN
        RAISE EXCEPTION 'Restore requires an empty SCAP cluster';
    END IF;
    EXECUTE format('CREATE ROLE %I NOLOGIN NOBYPASSRLS', 'scap_runtime_' || md5(current_database()));
    CREATE ROLE scap_web NOLOGIN NOINHERIT;
END $$;
COMMIT;
SQL
    pg_restore --exit-on-error --single-transaction --no-owner --dbname="$PGDATABASE" database.dump
    echo "Restored $1. Run the migration job before accepting traffic."
}

case "$1" in
    backup) backup ;;
    restore) restore "${2:?archive directory name required}" ;;
    schedule)
        [[ "$KEEP_DAYS" =~ ^[1-9][0-9]*$ && "$INTERVAL_HOURS" =~ ^[1-9][0-9]*$ ]] || exit 2
        while true; do
            bash "$0" backup
            # Only expire completed, managed snapshots after a successful backup.
            for dir in scap-????????T??????Z-????????; do
                [[ "$dir" =~ ^scap-[0-9]{8}T[0-9]{6}Z-[[:alnum:]]{8}$ && ! -L "$dir" && -f "$dir/SHA256SUMS" ]] || continue
                if [[ -n $(find "$dir" -maxdepth 0 -mtime "+$KEEP_DAYS" -print) ]]; then
                    rm -f -- "$dir/database.dump" "$dir/SHA256SUMS"
                    rmdir -- "$dir"
                fi
            done
            sleep "${INTERVAL_HOURS}h"
        done ;;
    *) exit 2 ;;
esac
