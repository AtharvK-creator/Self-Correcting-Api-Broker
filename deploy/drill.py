"""Disposable HTTPS installation, upgrade and cross-cluster recovery exercise."""
from functools import partial
import json
import os
import re
import urllib.error
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import tempfile
import urllib.parse
import urllib.request

from scap import compose, configure, deploy


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def exercise(root, name, password, archive=None):
    env = root / (name + ".env")
    https = port()
    configure(env, "localhost", "api.example.org", "internal", (root / "copies").as_posix())
    with env.open("a") as f:
        print(f"SCAP_BIND=127.0.0.1\nSCAP_HTTPS_PORT={https}\nSCAP_HTTP_PORT={port()}", file=f)
        tag = os.getenv("SCAP_DRILL_API_TAG", "phase12")
        if not re.fullmatch(r"[a-z0-9-]+", tag):
            raise ValueError("Expected a local image tag")
        print(f"SCAP_API_IMAGE=scap-backend:{tag}\nSCAP_UI_IMAGE=scap-frontend:phase12", file=f)
    # The backup image's default UID can differ from the owner of the bind
    # mount. Cover scheduled, pre-upgrade and one-off backups in both projects.
    dc = partial(compose, env, name)
    if os.name == "posix":
        override = root / (name + ".yml")
        override.write_text(json.dumps({"services": {"backup": {
            "user": f"{os.getuid()}:{os.getgid()}"}}}))
        dc = partial(dc, "-f", str(override))
    try:
        if archive:
            dc("up", "-d", "--wait", "db")
            damaged = root / "copies" / "scap-20000101T000000Z-bad00000"
            damaged.mkdir()
            (damaged / "database.dump").write_bytes(b"damaged")
            (damaged / "SHA256SUMS").write_text("0" * 64 + "  database.dump")
            try:
                dc("run", "--rm", "--no-deps", "backup", "restore", damaged.name)
            except subprocess.CalledProcessError:
                print("Corrupt backup rejected")
            else:
                raise AssertionError("Corrupt restore was accepted")
            dc("run", "--rm", "--no-deps", "backup", "restore", archive)
        deploy(dc, "local")
        if not archive:
            dc("run", "--rm", "--no-deps", "-T", "migrate", "python", "-m", "scripts.create_pattern_admin",
               "--username", "operator", "--email", "operator@example.org", "--application", "default-application",
               "--environment", "production", data=(password + "\n") * 2)
        pem = dc("exec", "-T", "edge", "cat", "/data/caddy/pki/authorities/local/root.crt", capture=True)
        ctx = ssl.create_default_context(cadata=pem)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))

        def request(path, body=None, token=None):
            headers = {"Authorization": "Bearer " + token} if token else {}
            req = urllib.request.Request(f"https://localhost:{https}" + path, data=body, headers=headers)
            with opener.open(req, timeout=15) as response:
                assert response.headers.get("Strict-Transport-Security")
                return response.read()

        assert b"<html" in request("/login")
        assert json.loads(request("/health/ready"))["status"] == "ready"
        form = urllib.parse.urlencode(dict(username="operator", password=password)).encode()
        token = json.loads(request("/api/v1/auth/token", form))["access_token"]
        assert json.loads(request("/api/v1/auth/scopes", token=token))[0]["role"] == "ADMIN"
        assert json.loads(request("/api/v1/analytics/operations", token=token))["originals"] == 0
        assert json.loads(request("/api/v1/settings", token=token))["embeddings"]["nodes"] == 0
        metrics = dc("exec", "-T", "monitor", "python", "-c",
                     "import urllib.request as u; print(u.urlopen('http://localhost:9090/metrics').read().decode())",
                     capture=True)
        assert metrics.count('} 1') >= 5, metrics
        if not archive:
            if os.name == "posix":
                # Read the unmodified image identity without writing a backup.
                default_uid = compose(env, name, "run", "--rm", "--no-deps", "--entrypoint",
                                      "id", "backup", "-u", capture=True).strip()
                print(f"Backup default UID {default_uid}, drill owner UID {os.getuid()}")
            # Fail only this drill's disposable DB and verify pool recovery without an API restart.
            dc("stop", "db")
            try:
                assert json.loads(request("/health"))["status"] == "ok"
                try:
                    request("/health/ready")
                except urllib.error.HTTPError as error:
                    assert error.code == 503 and json.loads(error.read())["detail"]["database"] == "unreachable"
                else:
                    raise AssertionError("Readiness failed to reflect database loss")
            finally:
                dc("up", "-d", "--wait", "db")
            assert json.loads(request("/health/ready"))["status"] == "ready"
            assert json.loads(request("/api/v1/auth/scopes", token=token))[0]["role"] == "ADMIN"
            print("Database outage, readiness and authenticated recovery passed")
            deploy(dc, "local")
            archive = dc("run", "--rm", "--no-deps", "backup", "backup", capture=True).strip().splitlines()[-1]
            try:
                dc("run", "--rm", "--no-deps", "backup", "restore", archive)
            except subprocess.CalledProcessError:
                print("Populated restore target rejected")
            else:
                raise AssertionError("Unsafe restore")
        return archive
    except Exception:
        dc("logs", "--tail", "10", "migrate", "backend", "frontend", "edge", "monitor", "backup")
        raise
    finally:
        dc("down", "--volumes")


def main():
    with tempfile.TemporaryDirectory(prefix="scap-drill-") as folder:
        path = Path(folder)
        (path / "copies").mkdir(mode=0o755)
        name = "scap-drill-" + secrets.token_hex(6)
        password = secrets.token_hex(16)
        archive = exercise(path, name, password)
        if os.name == "posix":
            if not re.fullmatch(r"scap-[0-9]{8}T[0-9]{6}Z-[A-Za-z0-9]{8}", archive):
                raise AssertionError("Unexpected drill archive name")
            backup = path / "copies" / archive
            for item in (backup, backup / "database.dump", backup / "SHA256SUMS"):
                info = item.lstat()
                if info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise AssertionError("Expected private runner-owned backup")
            print("Private backup directory, dump and checksum ownership verified")
        exercise(path, name + "-restore", password, archive)
        print("HTTPS, runtime permissions, upgrade, monitoring and restore passed")

    # Only report success after TemporaryDirectory has removed the entire drill.
    try:
        path.lstat()
    except FileNotFoundError:
        print("Disposable drill directory cleanup passed")
    else:
        raise AssertionError("Drill directory still exists")


if __name__ == "__main__":
    main()
