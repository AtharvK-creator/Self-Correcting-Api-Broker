"""Internal Prometheus endpoint and independent alert delivery loop."""
import json
import os
import re
import shutil
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def probe(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as res:
            return res.status == 200
    except OSError:
        return False


def inspect(root, hours):
    archives = [p.stat().st_mtime for p in root.iterdir()
                if re.fullmatch(r"scap-\d{8}T\d{6}Z-[a-zA-Z0-9]{8}", p.name)
                and not p.is_symlink() and p.is_dir()]
    age = time.time() - max(archives) if archives else -1
    disk = shutil.disk_usage(root)
    return {
        "api": probe("http://backend:8000/health/ready"),
        "frontend": probe("http://frontend:3000/login"),
        "proxy": probe("http://edge:8081/ping"),
        "backup": 0 <= age < (hours + 1) * 3600,
        "space": disk.free > disk.total * 0.1,
    }, int(age)


def notify(endpoint, faults):
    payload = {"service": "scap", "status": "firing" if faults else "resolved", "checks": sorted(faults)}
    print(json.dumps(payload), flush=True)
    if endpoint:
        parsed = urlsplit(endpoint)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None:
            raise ValueError("HTTPS webhook required")
        req = urllib.request.Request(endpoint, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=5):
            pass


class Alerts:
    def __init__(self):
        self.sent = set()
        self.previous = set()
        self.at = 0

    def update(self, checks, endpoint, now):
        failed = {k for k, ok in checks.items() if not ok}
        active = failed & (self.previous | self.sent)
        self.previous = failed
        if active != self.sent or (active and now - self.at >= 3600):
            notify(endpoint, active)
            self.sent, self.at = active, now


snapshot = (0, {}, -1)


class Metrics(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        stamp, checks, age = snapshot
        if self.path not in ("/metrics", "/health"):
            return self.send_error(404)
        fresh = time.monotonic() - stamp < 100 and bool(checks)
        self.send_response(200 if fresh and (self.path == "/metrics" or all(checks.values())) else 503)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.end_headers()
        for key, ok in checks.items():
            self.wfile.write(f'scap_check_up{{check="{key}"}} {int(ok)}\n'.encode())
        self.wfile.write(f"scap_backup_age_seconds {age}\n".encode())


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", 9090), Metrics)
    Thread(target=server.serve_forever, daemon=True).start()
    alerts = Alerts()
    while True:
        try:
            checks, age = inspect(Path("/backups"), int(os.environ["INTERVAL_HOURS"]))
        except OSError:
            checks, age = {"monitor": False}, -1
        snapshot = (time.monotonic(), checks, age)
        try:
            alerts.update(checks, os.getenv("ALERT_WEBHOOK"), time.monotonic())
        except Exception as exc:
            print("Alert delivery failed", type(exc).__name__, flush=True)
        time.sleep(30 if all(checks.values()) or alerts.sent else 10)
