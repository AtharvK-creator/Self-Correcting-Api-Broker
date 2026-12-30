# Phase 12 — Production deployment and DevOps

The Phase 11 baseline at `7fb7f24` supplied Alembic migrations, readiness checks, scoped application access and development containers. The [production runbook](PRODUCTION.md) describes the separate single-host deployment, upgrade procedure and disaster recovery drill.

| Roadmap item | Delivery |
| --- | --- |
| Docker | Dedicated production builds with pinned bases, locked Python packages, standalone Next.js, restricted build contexts, non-root application processes, internal PostgreSQL and persistent volumes |
| CI/CD | GitHub Actions regression and deployment checks, version-tag delivery of the tested images to GHCR, customer-controlled rollout |
| HTTPS | Caddy with same-origin UI and API routing, automatic certificate management or a local CA for private installations |
| Migrations | A pre-upgrade backup, serialized one-shot migration, permission and data checks, and startup dependencies |
| Monitoring and alerts | Internal Prometheus endpoint, health checks, logs, sustained-failure and recovery notifications, optional HTTPS webhook |
| Backup and disaster recovery | Scheduled and manual PostgreSQL archives, checksums, retention, empty-target restore, role reconstruction and an isolated recovery drill |
| Documentation | Installation, account provisioning, upgrade, rollback, backup and recovery instructions |

## Verification

- The complete isolated regression suite passed 251 tests with one Starlette test-client deprecation warning. Six additional operations tests passed. Both production images built from pinned inputs. The non-root API image also ran focused Phase 9 and 11 tests after a fresh migration.
- The [drill](../deploy/drill.py) uses a private test CA, checks HTTPS login, authorization, analytics, settings and monitoring, repeats deployment, and verifies a restored operator account in a second PostgreSQL cluster. It exercises rejection of nonempty targets and invalid checksums.
- Actionlint validated the workflow locally. GitHub-hosted execution, registry publication, customer DNS, public certificate issuance, external webhook delivery and off-host storage replication require deployment configuration. No publication or customer deployment took place.

## Development database

Restarting Docker Desktop resumed the existing development backend, whose startup command automatically advanced the local database from 0006 to 0007. A checksum-verified dump was saved under the ignored output directory before reversal. The migration was reversed inside a locked transaction after verifying the expected revision and empty graph and embedding tables. The original 0006 revision and table counts were verified, including one application, four environments, 16 policies and 26 evaluation runs.

The existing development container still runs `alembic upgrade head` on startup. A future restart can reapply 0007. The production stack uses its own volumes and explicit migration job. Do not point deployment tooling at the development database.
