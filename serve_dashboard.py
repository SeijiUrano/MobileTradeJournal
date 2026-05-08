#!/usr/bin/env python3
"""Always-on local server for the trading dashboard.

Endpoints:
  GET  /                          → serves trading-dashboard.html
  GET  /trading-dashboard.html    → same
  GET  /data.json                 → returns saved dashboard state
  POST /data.json                 → saves dashboard state (body = JSON)
  GET  /reports                   → list of report filenames (newest first)
  GET  /reports/<name>            → markdown report content
  POST /reports/<name>            → write a report (body = markdown text)
"""
import http.server
import socketserver
import os
import json

PORT = 7777
DIR = "/Users/Shared/TradingDashboard"
DATA_FILE = os.path.join(DIR, "data.json")
REPORTS_DIR = os.path.join(DIR, "reports")
BACKUPS_DIR = os.path.join(DIR, "backups")
SNAPSHOTS_DIR = os.path.join(DIR, "snapshots")
HOME = os.path.expanduser("~")
PLIST_PATH = os.path.join(HOME, "Library/LaunchAgents/com.user.tradingdashboard.plist")
COMMANDS_DIR = os.path.join(HOME, ".claude/commands")
MAX_BACKUPS = 30

os.makedirs(REPORTS_DIR, exist_ok=True)
os.makedirs(BACKUPS_DIR, exist_ok=True)
os.makedirs(SNAPSHOTS_DIR, exist_ok=True)
os.chdir(DIR)


def create_snapshot():
    """Bundle the live dashboard + data + scripts + commands into a tar.gz.
    Returns the snapshot filename."""
    import datetime as _dt
    import tarfile
    import io
    import shutil
    import tempfile

    ts = _dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    name = f"trading-dashboard-v1-{ts}"
    out_path = os.path.join(SNAPSHOTS_DIR, f"{name}.tar.gz")

    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, name)
        os.makedirs(work)

        # Core files
        for src in (
            os.path.join(DIR, "trading-dashboard.html"),
            os.path.join(DIR, "serve_dashboard.py"),
            os.path.join(DIR, "generate_report.py"),
            os.path.join(DIR, "data.json"),
        ):
            if os.path.exists(src):
                shutil.copy(src, work)

        # launchd plist
        if os.path.exists(PLIST_PATH):
            shutil.copy(PLIST_PATH, work)

        # slash commands
        cmd_dir = os.path.join(work, "slash-commands")
        if os.path.isdir(COMMANDS_DIR):
            os.makedirs(cmd_dir, exist_ok=True)
            for f in ("daily-report.md", "weekly-report.md"):
                src = os.path.join(COMMANDS_DIR, f)
                if os.path.exists(src):
                    shutil.copy(src, cmd_dir)

        # reports
        reports_src = REPORTS_DIR
        if os.path.isdir(reports_src):
            shutil.copytree(reports_src, os.path.join(work, "reports"), dirs_exist_ok=True)

        # README
        with open(os.path.join(work, "README.md"), "w") as f:
            f.write(f"""# Trading Dashboard — Snapshot

**Captured:** {ts}

## Files

- `trading-dashboard.html` — full single-file SPA
- `serve_dashboard.py` — local HTTP server (port 7777)
- `generate_report.py` — heuristic stats report generator
- `data.json` — trading data at moment of snapshot
- `com.user.tradingdashboard.plist` — launchd agent
- `slash-commands/` — /daily-report and /weekly-report
- `reports/` — all generated reports

## Restore

```bash
launchctl unload ~/Library/LaunchAgents/com.user.tradingdashboard.plist
SNAP=/Users/Shared/TradingDashboard/snapshots/{name}
cp $SNAP/trading-dashboard.html /Users/Shared/TradingDashboard/
cp $SNAP/serve_dashboard.py /Users/Shared/TradingDashboard/
cp $SNAP/generate_report.py /Users/Shared/TradingDashboard/
cp $SNAP/data.json /Users/Shared/TradingDashboard/
launchctl load ~/Library/LaunchAgents/com.user.tradingdashboard.plist
```
""")

        with tarfile.open(out_path, "w:gz") as tar:
            tar.add(work, arcname=name)

    return os.path.basename(out_path), os.path.getsize(out_path)


def rotate_backups():
    """Keep only the most recent MAX_BACKUPS snapshots."""
    try:
        files = sorted(
            [f for f in os.listdir(BACKUPS_DIR) if f.startswith("data-") and f.endswith(".json")]
        )
        excess = len(files) - MAX_BACKUPS
        for old in files[:max(0, excess)]:
            try:
                os.remove(os.path.join(BACKUPS_DIR, old))
            except Exception:
                pass
    except Exception:
        pass


def write_backup(body: bytes):
    """Write a timestamped backup of the saved state."""
    import datetime as _dt
    ts = _dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    path = os.path.join(BACKUPS_DIR, f"data-{ts}.json")
    try:
        with open(path, "wb") as f:
            f.write(body)
        rotate_backups()
    except Exception as e:
        print(f"backup failed: {e}")


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=DIR, **kwargs)

    def log_message(self, fmt, *args):
        pass

    def _json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _text(self, status, body, ctype="text/plain; charset=utf-8"):
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(b)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,DELETE,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_DELETE(self):
        if self.path.startswith("/snapshots/"):
            name = os.path.basename(self.path[len("/snapshots/"):])
            full = os.path.join(SNAPSHOTS_DIR, name)
            if not full.startswith(SNAPSHOTS_DIR) or not os.path.exists(full):
                self._json(404, {"error": "not found"})
                return
            try:
                os.remove(full)
                self._json(200, {"ok": True})
            except Exception as e:
                self._json(500, {"error": str(e)})
            return

        if self.path.startswith("/reports/"):
            name = os.path.basename(self.path[len("/reports/"):])
            full = os.path.join(REPORTS_DIR, name)
            if not full.startswith(REPORTS_DIR) or not os.path.exists(full):
                self._json(404, {"error": "not found"})
                return
            try:
                os.remove(full)
                self._json(200, {"ok": True})
            except Exception as e:
                self._json(500, {"error": str(e)})
            return
        self._json(404, {"error": "no route"})

    def do_GET(self):
        if self.path == "/mobile":
            self.send_response(302)
            self.send_header("Location", "/mobile.html")
            self.end_headers()
            return

        if self.path == "/data.json":
            try:
                if os.path.exists(DATA_FILE):
                    with open(DATA_FILE, "rb") as f:
                        body = f.read()
                else:
                    body = b"{}"
                self._text(200, body, "application/json")
            except Exception as e:
                self._json(500, {"error": str(e)})
            return

        if self.path == "/reports":
            try:
                files = sorted(
                    [f for f in os.listdir(REPORTS_DIR) if f.endswith(".md")],
                    reverse=True,
                )
                self._json(200, {"reports": files})
            except Exception as e:
                self._json(500, {"error": str(e)})
            return

        if self.path.startswith("/reports/"):
            name = os.path.basename(self.path[len("/reports/"):])
            full = os.path.join(REPORTS_DIR, name)
            if not full.startswith(REPORTS_DIR) or not os.path.exists(full):
                self._json(404, {"error": "not found"})
                return
            with open(full, "rb") as f:
                self._text(200, f.read(), "text/markdown; charset=utf-8")
            return

        if self.path == "/snapshots":
            try:
                files = sorted(
                    [f for f in os.listdir(SNAPSHOTS_DIR) if f.endswith(".tar.gz")],
                    reverse=True,
                )
                out = []
                for f in files:
                    p = os.path.join(SNAPSHOTS_DIR, f)
                    out.append({
                        "name": f,
                        "size": os.path.getsize(p),
                        "mtime": int(os.path.getmtime(p)),
                    })
                self._json(200, {"snapshots": out})
            except Exception as e:
                self._json(500, {"error": str(e)})
            return

        if self.path.startswith("/snapshots/"):
            name = os.path.basename(self.path[len("/snapshots/"):])
            full = os.path.join(SNAPSHOTS_DIR, name)
            if not full.startswith(SNAPSHOTS_DIR) or not os.path.exists(full):
                self._json(404, {"error": "not found"})
                return
            with open(full, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "application/gzip")
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/backups":
            try:
                files = sorted(
                    [f for f in os.listdir(BACKUPS_DIR) if f.startswith("data-") and f.endswith(".json")],
                    reverse=True,
                )
                # include size and mtime for UI
                out = []
                for f in files:
                    p = os.path.join(BACKUPS_DIR, f)
                    out.append({
                        "name": f,
                        "size": os.path.getsize(p),
                        "mtime": int(os.path.getmtime(p)),
                    })
                self._json(200, {"backups": out})
            except Exception as e:
                self._json(500, {"error": str(e)})
            return

        if self.path.startswith("/backups/"):
            name = os.path.basename(self.path[len("/backups/"):])
            full = os.path.join(BACKUPS_DIR, name)
            if not full.startswith(BACKUPS_DIR) or not os.path.exists(full):
                self._json(404, {"error": "not found"})
                return
            with open(full, "rb") as f:
                self._text(200, f.read(), "application/json")
            return

        super().do_GET()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)

        if self.path == "/snapshot":
            try:
                name, size = create_snapshot()
                self._json(200, {"ok": True, "name": name, "size": size})
            except Exception as e:
                self._json(500, {"error": str(e)})
            return

        if self.path == "/generate-report":
            try:
                kind = json.loads(body or b'{}').get("kind", "daily")
                if kind not in ("daily", "weekly"):
                    self._json(400, {"error": "kind must be daily or weekly"})
                    return
                import subprocess
                script = os.path.join(DIR, "generate_report.py")
                result = subprocess.run(
                    ["/usr/bin/python3", script, kind],
                    capture_output=True, text=True, timeout=30,
                )
                if result.returncode != 0:
                    self._json(500, {"error": result.stderr.strip() or "report failed"})
                    return
                report_path = result.stdout.strip()
                report_name = os.path.basename(report_path)
                self._json(200, {"ok": True, "kind": kind, "name": report_name})
            except Exception as e:
                self._json(500, {"error": str(e)})
            return

        if self.path == "/data.json":
            try:
                json.loads(body.decode("utf-8"))
                with open(DATA_FILE, "wb") as f:
                    f.write(body)
                write_backup(body)
                self._json(200, {"ok": True, "size": len(body)})
            except Exception as e:
                self._json(400, {"error": str(e)})
            return

        if self.path.startswith("/reports/"):
            name = os.path.basename(self.path[len("/reports/"):])
            if not name.endswith(".md"):
                self._json(400, {"error": "must end in .md"})
                return
            full = os.path.join(REPORTS_DIR, name)
            if not full.startswith(REPORTS_DIR):
                self._json(400, {"error": "bad path"})
                return
            with open(full, "wb") as f:
                f.write(body)
            self._json(200, {"ok": True})
            return

        self._json(404, {"error": "no route"})


socketserver.TCPServer.allow_reuse_address = True
with socketserver.TCPServer(("0.0.0.0", PORT), Handler) as httpd:
    httpd.serve_forever()
