"""End-to-end hardware check: engine on :8017 in hardware mode + every simulator for 30 s + a fridge photo.

uv run --project engine python tools/sim-devices/e2e.py [--port 8017] [--duration 30]
Exit code 0 when every hard check passes. Checks owned by other areas (presence, NILM) are reported, not enforced.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "tools" / "sim-devices"
KINDS = ("ble", "csi", "thermal", "motion", "power")


def kill_tree(p: subprocess.Popen) -> None:
    if p.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, check=False)
    else:
        p.terminate()
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()


def wait_health(base: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{base}/engine/health", timeout=2).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return False


class WsTap(threading.Thread):
    def __init__(self, url: str) -> None:
        super().__init__(daemon=True)
        self.url = url
        self.counts: dict[str, int] = {}
        self.power_sources: set[str] = set()
        self.ble_beliefs = 0
        self.stop = threading.Event()
        self.error: str | None = None

    def run(self) -> None:
        try:
            from websockets.sync.client import connect

            with connect(self.url, max_size=None, open_timeout=10) as ws:
                while not self.stop.is_set():
                    try:
                        msg = json.loads(ws.recv(timeout=1.0))
                    except TimeoutError:
                        continue
                    t = msg.get("type", "?")
                    self.counts[t] = self.counts.get(t, 0) + 1
                    if t == "power.frame":
                        self.power_sources.add(msg["frame"]["source"]["kind"])
                    if t == "tick":
                        for b in msg["tick"].get("beliefs", []):
                            if "ble" in (b.get("perMethod") or {}):
                                self.ble_beliefs += 1
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8017)
    ap.add_argument("--duration", type=float, default=30)
    a = ap.parse_args()
    base = f"http://127.0.0.1:{a.port}"
    tmp = Path(tempfile.mkdtemp(prefix="homeostat-e2e-"))
    env = {**os.environ, "HOMEOSTAT_HARDWARE_STATE": str(tmp / "devices.json"), "PYTHONUNBUFFERED": "1"}
    env.pop("HOMEOSTAT_KEY", None)
    log = (tmp / "engine.log").open("w", encoding="utf-8")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    engine = subprocess.Popen(
        [
            "uv",
            "run",
            "--project",
            str(ROOT / "engine"),
            "python",
            "-m",
            "homeostat",
            "--port",
            str(a.port),
            "--mode",
            "hardware",
            "--log-level",
            "warning",
        ],
        cwd=ROOT,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        creationflags=flags,
    )
    sims: subprocess.Popen | None = None
    failures: list[str] = []
    notes: list[str] = []

    def check(ok: bool, what: str) -> None:
        print(("PASS " if ok else "FAIL ") + what, flush=True)
        if not ok:
            failures.append(what)

    try:
        if not wait_health(base, 120):
            check(False, "engine answered /engine/health within 120 s")
            return 1
        health = httpx.get(f"{base}/engine/health").json()
        plugins = {p["area"]: p["kind"] for p in health["plugins"]}
        check(
            plugins.get("hardware") == "real" and plugins.get("fridge") == "real",
            f"hardware and fridge plugins are real (got {plugins.get('hardware')}, {plugins.get('fridge')})",
        )
        check(health["mode"] == "hardware", "engine runs in hardware mode")
        tap = WsTap(f"ws://127.0.0.1:{a.port}/engine/ws")
        tap.start()
        sims = subprocess.Popen(
            [
                "uv",
                "run",
                "--project",
                str(SIM),
                "sim-devices",
                "--engine",
                base,
                "--duration",
                str(a.duration),
                "--assign",
                "--camera-interval",
                "8",
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=flags,
        )
        out, _ = sims.communicate(timeout=a.duration + 120)
        check(sims.returncode == 0, f"simulators exited cleanly (code {sims.returncode})")
        summary = json.loads(out[out.index("{") :]) if "{" in out else {}
        devices = httpx.get(f"{base}/engine/hardware/devices").json()["devices"]
        by_id = {d["id"]: d for d in devices}
        missing = [k for k in summary if k not in by_id]
        check(bool(summary) and not missing, f"all {len(summary)} simulated devices registered (missing {missing})")
        offline = [d["id"] for d in devices if d["status"] != "online"]
        check(not offline, f"devices online right after the run (offline: {offline})")
        quiet = [d["id"] for d in devices if d["readings"] < 2]
        check(not quiet, f"every device delivered readings (quiet: {quiet})")
        unassigned = [d["id"] for d in devices if not d["room"]]
        check(not unassigned, f"every device assigned to a room (unassigned: {unassigned})")
        check(all(d["source"]["kind"] == "synthetic" for d in devices), "simulated devices are labelled synthetic")
        errors = {k: v["errors"] for k, v in summary.items() if v["errors"]}
        check(not errors, f"no rejected posts from simulators ({errors})")
        stats = httpx.get(f"{base}/engine/hardware/stats").json()
        check(
            all(stats["emitted"][k] > 0 for k in KINDS), f"hardware.reading emitted for every kind {stats['emitted']}"
        )
        check(stats["frames"] >= 2, f"camera frames received ({stats['frames']})")
        jpg = httpx.get(f"{base}/engine/hardware/camera/latest.jpg")
        check(jpg.status_code == 200 and jpg.content[:3] == b"\xff\xd8\xff", "latest camera frame served as JPEG")
        t0 = time.monotonic()
        r = httpx.post(f"{base}/engine/fridge/analyze", json={"useLatestFrame": True}, timeout=180)
        fridge = r.json().get("analysis", {}) if r.status_code == 200 else {}
        check(
            r.status_code == 200 and bool(fridge.get("ingredients")) and bool(fridge.get("dishes")),
            f"fridge analysis of the latest frame has items and dishes (path {fridge.get('path')}, "
            f"{len(fridge.get('ingredients', []))} items, {len(fridge.get('dishes', []))} dishes, "
            f"{time.monotonic() - t0:.1f} s)",
        )
        if fridge:
            print("     items:", ", ".join(f"{i['name']} {i['confidence']:.2f}" for i in fridge["ingredients"]))
            print("     dishes:", "; ".join(f"{d['name']} (missing {len(d['missing'])})" for d in fridge["dishes"]))
            if fridge.get("note"):
                print("     note:", fridge["note"])
        photo = SIM / "assets" / "fridge" / "fridge-06.jpg"
        r = httpx.post(
            f"{base}/engine/fridge/analyze",
            content=photo.read_bytes(),
            headers={"Content-Type": "image/jpeg"},
            timeout=180,
        )
        check(r.status_code == 200 and r.json()["analysis"]["imageSource"] == "upload", "uploaded photo analysed")
        tap.stop.set()
        tap.join(timeout=5)
        check(
            tap.error is None and tap.counts.get("hardware", 0) > 0,
            f"WebSocket carried hardware messages ({tap.counts.get('hardware', 0)}; error {tap.error})",
        )
        notes.append(f"WS message counts: {tap.counts}")
        notes.append(f"power.frame sources seen: {sorted(tap.power_sources)} (NILM consumes hardware.reading)")
        notes.append(f"tick beliefs with a BLE posterior: {tap.ble_beliefs} (presence consumes hardware.reading)")
        traces = httpx.get(f"{base}/engine/trace", params={"limit": 2000, "module": "hardware.ingest"}).json()["events"]
        check(any(t["title"].startswith("new device") for t in traces), "first contact of new devices traced")
    finally:
        if sims is not None:
            kill_tree(sims)
        kill_tree(engine)
        log.close()
    for n in notes:
        print("INFO", n)
    if failures:
        print(f"engine log: {tmp / 'engine.log'}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    print("RESULT", "OK" if not failures else f"{len(failures)} FAILED")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
