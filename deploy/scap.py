"""Run from a tagged SCAP checkout with Docker Compose v2 or newer."""
import argparse
import os
from pathlib import Path
import re
import secrets
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def configure(path, domain, hosts, tls, backups):
    hostname = r"[a-zA-Z0-9][a-zA-Z0-9.-]*"
    if not all(re.fullmatch(hostname, x) for x in [domain, *hosts.split(",")]):
        raise ValueError("Use hostnames only, separated by commas")
    if tls != "internal" and not re.fullmatch(r"[\w.+-]+@[\w.-]+", tls):
        raise ValueError("An ACME email or internal is required")
    if not re.fullmatch(r"[a-zA-Z0-9_./:-]+", backups):
        raise ValueError("Choose a backup directory without spaces or shell characters")
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
        for name in ("OWNER_PASSWORD", "APP_PASSWORD", "SECRET"):
            print(f"SCAP_{name}={secrets.token_hex(32)}", file=out)
        print(f"SCAP_HOSTS={hosts}\nSCAP_DOMAIN={domain}\nSCAP_TLS={tls}\nSCAP_BACKUPS={backups}", file=out)


def compose(env, project, *args, capture=False, data=None):
    if not re.fullmatch(r"scap-[a-z0-9-]+", project):
        raise ValueError("Use a dedicated scap- project")
    # Do not let unrelated shell variables override the selected installation.
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("SCAP_", "COMPOSE_"))}
    cmd = ["docker", "compose", "--env-file", str(env), "-p", project, "-f", "docker-compose.prod.yml"]
    return subprocess.run(cmd + list(args), cwd=ROOT, env=clean, check=True, text=data is None,
                          input=data.encode() if data is not None else None, stdout=subprocess.PIPE if capture else None).stdout


def deploy(dc, source):
    dc("config", "--quiet")
    if source == "build":
        dc("build", "backend", "frontend")
    elif source == "pull":
        dc("pull", "backend", "frontend")
    dc("up", "-d", "--wait", "db")
    exists = dc("exec", "-T", "db", "psql", "-U", "scap_owner", "-d", "scap", "-Atc",
                "SELECT to_regclass('public.alembic_version') IS NOT NULL", capture=True).strip()
    if exists == "t":
        dc("stop", "edge", "backend", "backup")
        dc("run", "--rm", "--no-deps", "backup", "backup")
    elif exists != "f":
        raise RuntimeError("Unable to identify database state")
    # Recreate the one-shot job even when deploying the same image again.
    dc("up", "--no-deps", "--force-recreate", "--no-start", "migrate")
    dc("up", "-d", "--no-build", "--wait", "--wait-timeout", "180")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", type=Path, default=ROOT / ".env.prod")
    parser.add_argument("--project", default="scap-production")
    commands = parser.add_subparsers(dest="action", required=True)
    init = commands.add_parser("init")
    for name in ("domain", "hosts", "tls", "backups"):
        init.add_argument("--" + name, required=True)
    commands.add_parser("deploy").add_argument("--source", choices=["build", "pull"], default="build")
    commands.add_parser("backup")
    commands.add_parser("restore").add_argument("archive")
    args = parser.parse_args()
    if args.action == "init":
        configure(args.env, args.domain, args.hosts, args.tls, args.backups)
        return

    def dc(*values, **kw):
        return compose(args.env.resolve(strict=True), args.project, *values, **kw)

    if args.action == "deploy":
        deploy(dc, args.source)
    elif args.action == "backup":
        dc("run", "--rm", "--no-deps", "backup", "backup")
    else:
        dc("up", "-d", "--wait", "db")
        dc("run", "--rm", "--no-deps", "backup", "restore", args.archive)
        print("Restore finished. Deploy this project to validate and activate.")


if __name__ == "__main__":
    main()
