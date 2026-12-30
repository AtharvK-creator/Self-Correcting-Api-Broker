# SCAP single-host production runbook

## Install

Use a dedicated Linux host with Docker Engine, Compose v2.24 or newer, Python 3.11+, Git, persistent storage and outbound access to the configured APIs. Use one trusted Docker administrator. Point the application DNS name at this host, allow TCP 80 and 443 and keep every other service private. Use an encrypted filesystem for database storage and backups. Keep a second encrypted copy off the machine. Run commands from the same release checkout. Python on Windows can also run the disposable drill against Docker Desktop Linux containers.

Create a dedicated backup directory owned by the deployment operator. Its top level needs listing permission for monitor UID 10001. Archives inside are private to root. Use a new path for each installation. Do not use the development Compose file, database, volumes or environment file.

```sh
python3 deploy/scap.py init --domain scap.example.org --tls ops@example.org --hosts orders.example.org,billing.example.org --backups /srv/scap/backups
python3 deploy/scap.py deploy
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
curl -fsS https://scap.example.org/health/ready
```

Replace the example names with your DNS name, ACME contact and exact upstream hostnames. The generated `.env.prod` contains distinct signing, database owner and web login secrets. Init refuses to overwrite it. Restrict its permissions, escrow it separately and exclude it from source control. Docker administrators can inspect container environments. Changing the owner password in the file alone cannot rotate an initialized database password. Use a coordinated PostgreSQL credential rotation. The production API runs as a non-owner role. Only the private migration and backup jobs need database owner access.

Caddy obtains and renews a certificate, redirects HTTP, and routes the UI and API under one HTTPS origin. The UI uses relative URLs. For a private test deployment use `--tls internal`, distribute only the public root certificate from the edge container at `/data/caddy/pki/authorities/local/root.crt`, and trust it on the client. Keep the private key protected. Only the gateway publishes ports. Keep the Docker networks private as the API trusts the gateway's forwarded client address. This profile runs one API process with process-local rate limiting. Do not scale horizontally without shared controls.

Create the initial account interactively after the health checks pass.

```sh
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm --no-deps migrate python -m scripts.create_pattern_admin --username operator --email ops@example.org --application default-application --environment production
```

Open `/login`, verify the selected application and environment, check Policies and Settings, and confirm the dashboard loads. Use the same provisioning command with `--role REVIEWER`, `DEVELOPER` or `VIEWER` for separate accounts. Registration is disabled. Deterministic recovery works with the default model setting disabled. Before opting into paid calls set a reviewed cost bound, provider and credentials using the SCAP variables in the Compose file. Keep the Phase 10 embedding maintenance process separate. See [embedding operations](PHASE_10_REPORT.md).

## Upgrade and rollback

The [workflow](../.github/workflows/production.yml) tests pull requests, main or master updates and version tags. Image publication requires a separate manual run on a selected v-prefixed tag with publish_images enabled. Keep this option off unless the registry release has been separately approved. Review dependency notices and spending controls first.

Schedule a maintenance window and serialize deployments. The wrapper builds or pulls first, checks database state, stops ingress, the API and snapshot scheduler for an existing installation, then takes a mandatory backup. It recreates the migration job, which holds a PostgreSQL advisory lock, upgrades to head, grants runtime permissions and validates data before startup. A failed backup or migration stops rollout. Do not bypass dependencies with an isolated backend start. Database validation can take time on large graphs. Review logs and allow for additional time on large installations.

```sh
docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 100 migrate backend backup monitor
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm --no-deps migrate python scripts/validate_v2_migration.py
```

If the schema is unchanged and compatible, redeploy the previous checkout and digest pair. For incompatible changes use the pre-upgrade snapshot and matching release in a separate cluster. Never downgrade or clear the only copy. Preserve the failed environment for investigation and reconcile requests accepted after the snapshot before switching traffic.

## Monitoring and alerts

The monitor checks API readiness including database connectivity, UI availability, gateway liveness, backup age and backup storage space. It samples healthy services every 30 seconds and retries a new failure after 10 seconds. Two failed observations fire a JSON log event, with hourly reminders and a resolved event on recovery. Set `SCAP_ALERT_WEBHOOK` to a trusted HTTPS endpoint accepting JSON POSTs with service, status and checks. Without it alerts remain in container logs. Failed deliveries retry without logging webhook credentials. Verify receipt in staging by temporarily stopping the UI and then restarting it. Alert state is in memory.

Scrape `http://monitor:9090/metrics` from the private services network for `scap_check_up` and `scap_backup_age_seconds`. Monitor health returns 503 for unhealthy or stale readings. Alert on missed scrapes too. Independently probe the public HTTPS readiness URL and certificate expiry from outside the host. Monitor database disk space, system resources and off-host replication separately. Internal checks cannot report total host failure.

## Back up and recover

The scheduler takes an immediate snapshot and repeats every 24 hours by default. Set positive integer `SCAP_BACKUP_HOURS` and `SCAP_KEEP_DAYS` to adjust the interval and retention. Completed snapshots older than the retention window are pruned only after a successful scheduled dump. The default retention is 14 days. Backup age alarms fire after one missed interval plus an hour. Ensure capacity for the next snapshot before cleanup. Use a separate backup root per cluster.

```sh
python3 deploy/scap.py backup
```

Copy each completed `scap-...` directory with its custom-format PostgreSQL dump and SHA-256 manifest to protected off-host storage. The checksum detects accidental corruption. Verify provenance before restoring. Protect the release bundle, deployment configuration and certificate state separately. The recovery point depends on the last good replicated snapshot. Measure restoration time on representative data before committing to recovery targets.

On a separate host or isolated project, use a fresh configuration with the same application hostname or a private recovery hostname, a new backup directory containing the chosen archive, and fresh credentials. The database name must stay `scap` because the scoped role depends on that name. On the same host choose different published ports and bind loopback until cutover. Use the matching release first.

```sh
python3 deploy/scap.py --env .env.recovery --project scap-recovery init --domain recovery.example.org --tls ops@example.org --hosts orders.example.org --backups /srv/scap/recovery
python3 deploy/scap.py --env .env.recovery --project scap-recovery restore ARCHIVE_DIRECTORY_NAME
python3 deploy/scap.py --env .env.recovery --project scap-recovery deploy
```

Restore starts only PostgreSQL, verifies the checksum and dump catalog, rejects existing tables or SCAP roles, recreates the non-login roles and imports in one transaction. If it fails, preserve the logs and retry on a new empty project. Deployment restores login permissions and checks scope policies and graph integrity. Verify accounts, audit history, counts, policies, graph and settings before directing traffic to the recovered service. Reconcile uncertain upstream dispatches manually. Avoid replaying writes. Re-enable monitoring and scheduled copies. Test recovery regularly using a trusted archive.

## Rehearsal

From the repository root run the following. The drill uses random Compose projects and loopback ports, an ephemeral certificate authority, generated test credentials, and a temporary backup directory. It removes only its own test projects. It does not send external webhooks or make paid model calls.

```sh
python3 -B -m unittest discover -s deploy
docker build -f backend/Dockerfile.prod -t scap-backend:phase12 backend
docker build -f frontend/Dockerfile.prod -t scap-frontend:phase12 frontend
python3 -B deploy/drill.py
```
