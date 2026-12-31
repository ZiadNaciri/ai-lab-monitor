#!/usr/bin/env python3
"""Serve the live AI lab dashboard on Ubuntu loopback."""

import argparse
from collections import deque
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
from urllib.parse import urlsplit

from monitor_lab import LOG_DIR, ROOT, command


WEB_ROOT = Path(__file__).with_name("docs")
BACKUP_STATUS = ROOT / "backups" / "verified" / "status.json"
WINDOWS_POWERSHELL = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
WINDOWS_STATUS = r"""
$boot = $null
try { $boot = (Get-CimInstance Win32_OperatingSystem -ErrorAction Stop).LastBootUpTime.ToUniversalTime().ToString('o') } catch {}
$log = Join-Path $env:LOCALAPPDATA 'AI Lab\Boot\startup-latest.log'
$recovered = $null
$healthy = $null
if (Test-Path -LiteralPath $log) {
    $recovered = (Get-Item -LiteralPath $log).LastWriteTimeUtc.ToString('o')
    $lines = @(Get-Content -LiteralPath $log -ErrorAction SilentlyContinue)
    $healthy = (
        ($lines -contains 'Ubuntu WSL: OK') -and ($lines -contains 'Tailscale: OK') -and
        ($lines -contains 'Opportunity Hunter localhost: OK') -and
        ($lines -contains 'LM Studio localhost: HTTP 401 (expected 401 without a token)')
    )
}
$status = 0
try {
    $request = New-Object -ComObject 'WinHttp.WinHttpRequest.5.1'
    $request.SetProxy(1)
    $request.SetTimeouts(1000, 1000, 1000, 2000)
    $request.Open('GET', 'http://127.0.0.1:1234/v1/models', $false)
    $request.Send()
    $status = [int]$request.Status
} catch {}
@{boot_at=$boot; recovery_at=$recovered; recovery_ok=$healthy; model_status=$status} | ConvertTo-Json -Compress
"""

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/dashboard.js": ("dashboard.js", "text/javascript; charset=utf-8"),
    "/benchmarks.json": ("benchmarks.json", "application/json; charset=utf-8"),
}


def json_object(value):
    try:
        obj = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return obj if isinstance(obj, dict) else {}


def parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    return stamp.astimezone(timezone.utc) if stamp.tzinfo else None


def number(obj, field):
    value = obj.get(field)
    return value if type(value) in (float, int) and math.isfinite(value) and value >= 0 else None


def monitor_records(log_dir):
    history = []
    try:
        with (log_dir / "status.jsonl").open(encoding="utf-8") as source:
            history = [row for line in deque(source, maxlen=96)
                       if parse_time((row := json_object(line)).get("time")) is not None]
    except (OSError, UnicodeError):
        pass
    try:
        latest = json_object((log_dir / "latest.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        latest = {}
    if parse_time(latest.get("time")) is None:
        latest = history[-1] if history else {}
    elif not history or latest["time"] != history[-1]["time"]:
        history.append(latest)
    return latest, history


def workbench_status():
    connection = HTTPConnection("127.0.0.1", 8080, timeout=2)
    try:
        connection.request("GET", "/")
        return connection.getresponse().status
    except (OSError, HTTPException):
        return 0
    finally:
        connection.close()


def service_statuses(windows):
    state = command("systemctl", "is-active", "tailscaled")
    address = command("tailscale", "ip", "-4") if state == "active" else None
    if address:
        tailscale = ("up", "Tailscale running with an IPv4 address")
    elif state == "active":
        tailscale = ("warn", "Running without a Tailscale IPv4 address")
    else:
        tailscale = ("down", "Tailscale service is not active")

    workbench_code = workbench_status()
    if workbench_code == 200:
        workbench = ("up", "Local workbench responding")
    elif workbench_code:
        workbench = ("warn", f"Local workbench returned HTTP {workbench_code}")
    else:
        workbench = ("down", "Local workbench did not respond")

    model_code = windows.get("model_status")
    if model_code == 401:
        model = ("up", "Local API requires a token")
    elif model_code == 200:
        model = ("warn", "Local API responded without requiring a token")
    elif model_code is None:
        model = ("unknown", "Windows health check unavailable")
    elif model_code:
        model = ("warn", f"Local API returned HTTP {model_code}")
    else:
        model = ("down", "Local API did not respond")

    return [dict(id=key, name=name, state=status, detail=detail) for key, name, (status, detail) in (
        ("tailscale", "Tailscale", tailscale),
        ("workbench", "Opportunity Hunter", workbench),
        ("model", "LM Studio", model),
    )]


def timeline_for(windows, history):
    events = []
    boot = parse_time(windows.get("boot_at"))
    if boot:
        events.append((boot, "Windows booted", "Windows reported its last boot time", "neutral"))
    recovered = parse_time(windows.get("recovery_at"))
    if recovered and (not boot or recovered >= boot):
        if windows.get("recovery_ok"):
            events.append((recovered, "Startup checks passed", "WSL and lab services recovered", "up"))
        else:
            events.append((recovered, "Startup checks need attention", "The boot launcher did not record all expected checks", "warn"))
    for row in reversed(history):
        stamp = parse_time(row.get("time"))
        if stamp and (not boot or stamp >= boot) and row.get("warnings") == [] and row.get("errors") == []:
            events.append((stamp, "Monitor check passed", "Disk, memory, and Tailscale within thresholds", "up"))
            break
    return [dict(time=stamp.isoformat(), title=title, detail=detail, state=state)
            for stamp, title, detail, state in sorted(events, reverse=True)]


def backup_status(path):
    try:
        record = json_object(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        return None
    verified = parse_time(record.get("verified_at"))
    if verified is None or record.get("scope") != "local":
        return None
    return {"verified_at": verified.isoformat(), "scope": "local"}


def collect_snapshot(log_dir=LOG_DIR, backup_status_path=BACKUP_STATUS):
    latest, history = monitor_records(log_dir)
    now = datetime.now(timezone.utc)
    sampled = parse_time(latest.get("time"))
    windows = json_object(command(WINDOWS_POWERSHELL, "-NoProfile", "-NonInteractive",
                                  "-WindowStyle", "Hidden", "-Command", WINDOWS_STATUS))
    services = service_statuses(windows)
    metrics = {}
    for key, field in (("memory", "wsl_memory_available_gib"), ("storage", "windows_c_free_gib"),
                       ("load", "wsl_load_average_1m")):
        samples = [value for row in history[-12:] if (value := number(row, field)) is not None]
        metrics[key] = dict(value=number(latest, field), samples=samples)
    metrics["memory"]["total"] = number(latest, "wsl_memory_total_gib")
    metrics["storage"]["percent"] = number(latest, "windows_c_free_percent")

    warnings = []
    if not sampled:
        warnings.append("No monitor snapshot found.")
    elif now - sampled > timedelta(minutes=25):
        warnings.append("The scheduled monitor snapshot is more than 25 minutes old.")
    elif latest.get("warnings") or latest.get("errors"):
        warnings.append("The scheduled monitor reported a warning or a missing measurement.")
    return dict(sampled_at=sampled.isoformat() if sampled else None, metrics=metrics,
                services=services, timeline=timeline_for(windows, history), warnings=warnings,
                backup=backup_status(backup_status_path))


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.serve_resource()

    def do_HEAD(self):
        self.serve_resource()

    def serve_resource(self):
        if self.headers.get_all("Host") != [f"127.0.0.1:{self.server.server_port}"]:
            self.send_error(403)
            return
        path = urlsplit(self.path).path
        if path == "/api/snapshot":
            payload = json.dumps(collect_snapshot(), allow_nan=False).encode()
            content_type = "application/json; charset=utf-8"
        elif path in ASSETS:
            name, content_type = ASSETS[path]
            payload = (WEB_ROOT / name).read_bytes()
            if name == "index.html":
                payload = payload.replace(b'data-mode="demo"', b'data-mode="live"', 1)
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), DashboardHandler) as server:
        print(f"AI Lab Monitor at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
