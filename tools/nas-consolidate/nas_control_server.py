#!/usr/bin/env python3
"""Local control server for the NAS consolidation engine.

Serves the 3D dashboard and exposes a small JSON API so the buttons on that
dashboard actually drive the engine, rather than merely describing it.

    python3 nas_control_server.py --state-dir DIR --dest PATH \
        --source PATH [--source PATH ...] [--port 8787]

Then open http://127.0.0.1:8787

SAFETY
------
* Binds 127.0.0.1 only. It is never reachable from the network.
* The server itself never touches the NAS. It shells out to
  nas_consolidate.py, which owns every guard.
* EXECUTE-LIVE requires the dashboard to send an explicit confirmation
  phrase; the server refuses the request without it. That mirrors the
  engine's own --execute --i-understand pairing rather than bypassing it.
* Only one engine phase may run at a time.

Python 3.8+, standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, "nas_consolidate.py")
DASHBOARD = os.path.join(HERE, "dashboard.html")

CONFIRM_PHRASE = "MOVE MY FILES"

ALL_BUCKETS = ["ZIP", "MARKDOWN", "CSV", "JSON", "PYTHON_SH", "IMAGES",
               "VIDEOS", "DOCUMENTS", "AUDIO", "OTHER_REVIEW"]


class Runner:
    """Owns at most one engine subprocess."""

    def __init__(self, state_dir, dest, sources):
        self.state_dir = state_dir
        self.dest = dest
        self.sources = sources
        self.proc = None
        self.phase = None
        self.live = False
        self.started = None
        self.log = []
        self.lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, phase: str, live: bool, only: list) -> dict:
        with self.lock:
            if self.running:
                return {"ok": False, "error": f"{self.phase} already running"}

            cmd = [sys.executable, ENGINE, phase,
                   "--state-dir", self.state_dir, "--dest", self.dest]
            if phase == "discover":
                for s in self.sources:
                    cmd += ["--source", s]
            for b in only or []:
                cmd += ["--only", b]
            if phase == "execute" and live:
                cmd += ["--execute", "--i-understand"]

            self.log = [f"$ {' '.join(cmd)}"]
            self.phase = phase
            self.live = live
            self.started = datetime.now(timezone.utc).isoformat()
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1)
            threading.Thread(target=self._drain, daemon=True).start()
            return {"ok": True, "phase": phase, "live": live}

    def _drain(self):
        for line in self.proc.stdout:
            self.log.append(line.rstrip())
            if len(self.log) > 400:
                del self.log[:100]

    def control(self, command: str, disabled: list) -> dict:
        path = os.path.join(self.state_dir, "control.json")
        payload = {"command": command, "disabled_buckets": disabled or []}
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return {"ok": True, **payload}


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return default


def build_state(runner: Runner) -> dict:
    sd = runner.state_dir
    status = read_json(os.path.join(sd, "status.json"), {}) or {}
    control = read_json(os.path.join(sd, "control.json"), {}) or {}
    inv = read_json(os.path.join(sd, "inventory.json"))
    plan = read_json(os.path.join(sd, "plan.json"))

    buckets = []
    for b in ALL_BUCKETS:
        discovered = (inv or {}).get("buckets", {}).get(b, 0)
        pb = (plan or {}).get("per_bucket", {}).get(b, {})
        buckets.append({
            "name": b,
            "discovered": discovered,
            "originals": pb.get("originals", 0),
            "duplicates": pb.get("duplicates", 0),
            "bytes": pb.get("bytes", 0),
            "disabled": b in (control.get("disabled_buckets") or []),
        })

    return {
        "server_time": datetime.now(timezone.utc).isoformat(),
        "config": {"state_dir": sd, "dest": runner.dest, "sources": runner.sources},
        "engine": {
            "running": runner.running,
            "phase": runner.phase,
            "live": runner.live,
            "started": runner.started,
            "returncode": None if runner.running or runner.proc is None
                          else runner.proc.returncode,
        },
        "control": control,
        "status": status,
        "inventory": None if not inv else {
            "generated": inv.get("generated"),
            "totals": inv.get("totals"),
            "hazards": {k: v.get("count") for k, v in (inv.get("hazards") or {}).items()},
        },
        "plan": None if not plan else {"generated": plan.get("generated"),
                                       "totals": plan.get("totals")},
        "buckets": buckets,
        "log": runner.log[-60:],
    }


class Handler(BaseHTTPRequestHandler):
    runner: Runner = None

    def log_message(self, *a):  # silence per-request console spam
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            try:
                with open(DASHBOARD, "rb") as fh:
                    return self._send(200, fh.read(), "text/html; charset=utf-8")
            except OSError:
                return self._send(500, json.dumps({"error": "dashboard.html missing"}))
        if path == "/api/state":
            return self._send(200, json.dumps(build_state(self.runner)))
        return self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, json.dumps({"ok": False, "error": "bad JSON"}))

        if path == "/api/run":
            phase = payload.get("phase")
            if phase not in ("discover", "plan", "execute", "verify"):
                return self._send(400, json.dumps({"ok": False, "error": "unknown phase"}))
            live = bool(payload.get("live"))
            if phase == "execute" and live:
                if payload.get("confirm") != CONFIRM_PHRASE:
                    return self._send(400, json.dumps({
                        "ok": False,
                        "error": f'live execute requires confirm == "{CONFIRM_PHRASE}"'}))
            res = self.runner.start(phase, live, payload.get("only") or [])
            return self._send(200 if res.get("ok") else 409, json.dumps(res))

        if path == "/api/control":
            cmd = payload.get("command")
            if cmd not in ("run", "pause", "stop"):
                return self._send(400, json.dumps({"ok": False, "error": "unknown command"}))
            return self._send(200, json.dumps(
                self.runner.control(cmd, payload.get("disabled_buckets") or [])))

        return self._send(404, json.dumps({"error": "not found"}))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--state-dir", required=True)
    p.add_argument("--dest", required=True)
    p.add_argument("--source", action="append", default=[])
    p.add_argument("--port", type=int, default=8787)
    a = p.parse_args()

    os.makedirs(a.state_dir, exist_ok=True)
    Handler.runner = Runner(os.path.abspath(a.state_dir),
                            os.path.abspath(a.dest),
                            [os.path.abspath(s) for s in a.source])

    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"\n  NAS Consolidation Console")
    print(f"  http://127.0.0.1:{a.port}\n")
    print(f"  state : {Handler.runner.state_dir}")
    print(f"  dest  : {Handler.runner.dest}")
    for s in Handler.runner.sources:
        print(f"  src   : {s}")
    print("\n  Loopback only. Ctrl-C to stop.\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
