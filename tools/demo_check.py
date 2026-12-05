"""End-to-end check of the eight demo beats (docs/SPEC.md section 1) through the public API and WebSocket only.

uv run --project engine python tools/demo_check.py [--port 0] [--keep-log]

Starts the engine on a free port in twin mode, drives it like the UI would and prints a pass/fail table.
Exit code 0 when every check passes.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
SIM = ROOT / "tools" / "sim-devices"
FRIDGE_PHOTO = SIM / "assets" / "fridge" / "fridge-01.jpg"
BELIEF_WITHIN_S = 10.0


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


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


def until(fn: Callable[[], Any], timeout: float, every: float = 0.25) -> Any:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = fn()
        except (httpx.HTTPError, KeyError, ValueError, TypeError, StopIteration):
            last = None
        if last:
            return last
        time.sleep(every)
    return last


class WsTap(threading.Thread):
    def __init__(self, url: str) -> None:
        super().__init__(daemon=True)
        self.url = url
        self.msgs: dict[str, deque] = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.error: str | None = None
        self.ws = None

    def run(self) -> None:
        try:
            from websockets.sync.client import connect

            with connect(self.url, max_size=None, open_timeout=10) as ws:
                self.ws = ws
                while not self.stop.is_set():
                    try:
                        msg = json.loads(ws.recv(timeout=1.0))
                    except TimeoutError:
                        continue
                    with self.lock:
                        self.msgs.setdefault(msg.get("type", "?"), deque(maxlen=600)).append((time.monotonic(), msg))
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"

    def send(self, obj: dict) -> None:
        if self.ws is not None:
            self.ws.send(json.dumps(obj))

    def find(self, kind: str, pred: Callable[[dict], bool], since: float = 0.0) -> dict | None:
        with self.lock:
            items = list(self.msgs.get(kind, ()))
        for t, m in reversed(items):
            if t >= since:
                try:
                    if pred(m):
                        return m
                except (KeyError, TypeError, IndexError):
                    continue
        return None


class Check:
    def __init__(self, base: str, tap: WsTap) -> None:
        self.base = base
        self.tap = tap
        self.http = httpx.Client(base_url=base, timeout=60)
        self.rows: list[tuple[str, str, bool, str]] = []

    def get(self, path: str, **params: Any) -> Any:
        r = self.http.get(f"/engine{path}", params=params)
        r.raise_for_status()
        return r.json()

    def post(self, path: str, body: Any = None, **kw: Any) -> Any:
        r = self.http.post(f"/engine{path}", json=body, **kw)
        r.raise_for_status()
        return r.json()

    def record(self, beat: str, what: str, ok: bool, detail: str) -> None:
        self.rows.append((beat, what, bool(ok), detail))
        print(f"{'PASS' if ok else 'FAIL'} [{beat}] {what}: {detail}", flush=True)

    def run(self, beat: str, what: str, fn: Callable[[], tuple[bool, str]]) -> None:
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001
            ok, detail = False, f"{type(e).__name__}: {e}"
        self.record(beat, what, ok, detail)

    def control(self, **body: Any) -> dict:
        return self.post("/twin/control", body)

    def beliefs(self) -> dict[str, dict]:
        return {b["person"]: b for b in self.get("/presence/beliefs")["beliefs"]}

    def truth(self) -> dict[str, str]:
        return {t["person"]: t["room"] for t in self.get("/twin/state")["truth"]}

    def belief_matches(self, people: list[str] | None = None) -> dict | None:
        truth, bel = self.truth(), self.beliefs()
        people = people or list(truth)
        return truth if all(bel[p]["room"] == truth[p] for p in people) else None

    def wait_twin_seconds(self, fn: Callable[[], Any], twin_s: float) -> tuple[Any, float]:
        speed = float(self.get("/state")["clock"]["speed"]) or 1.0
        t0 = time.monotonic()
        res = until(fn, twin_s / speed + 2.0)
        return res, (time.monotonic() - t0) * speed

    # beats ---------------------------------------------------------------------------------------------
    def beat1_graph(self) -> tuple[bool, str]:
        st = self.post("/home/reset", {"preset": "bare"})
        if not st["rooms"]:
            self.post("/home/rooms", {"name": "Studio", "id": "studio", "kind": "living"})
            st = self.get("/state")
        room = st["rooms"][0]["id"]
        iq = lambda: next(r for r in self.get("/home/skills")["rooms"] if r["room"] == room)  # noqa: E731
        steps = [("bare", iq())]
        light = self.post("/home/outputs", {"room": room, "kind": "light"})
        time.sleep(1.5)
        light_now = next(o for o in self.get("/home/outputs", room=room)["outputs"] if o["id"] == light["id"])
        steps.append(("+light", iq()))
        for kind in ("motion", "ble", "temperature"):
            self.post("/home/inputs", {"room": room, "kind": kind})
            steps.append((f"+{kind}", iq()))
        self.post("/home/outputs", {"room": room, "kind": "heating"})
        steps.append(("+radiator", iq()))
        iqs = [s[1]["iq"] for s in steps]
        nskills = [len([k for k in s[1]["skills"] if k["unlocked"]]) for s in steps]
        ok = iqs[0] == 0 and not light_now["on"] and all(b >= a for a, b in zip(iqs, iqs[1:], strict=False))
        ok = ok and iqs[-1] > iqs[1] and nskills[-1] > nskills[1]
        trail = ", ".join(f"{n} iq {i:.0f}/{k} skills" for (n, _), i, k in zip(steps, iqs, nskills, strict=True))
        return ok, f"light stays {'on' if light_now['on'] else 'off'} when bare; {trail}"

    def reset_terrace(self) -> None:
        self.post("/home/reset", {"preset": "uk-terrace"})
        self.control(action="reset")
        self.control(action="speed", speed=10)
        time.sleep(1.0)

    def beat2_move(self) -> tuple[bool, str]:
        self.reset_terrace()
        self.control(action="speed", speed=1)
        truth = self.truth()
        rooms = [r["id"] for r in self.get("/state")["rooms"]]
        target = next(r for r in ("kitchen", "living", "study", "bathroom") if r in rooms and r != truth["ava"])
        self.post("/twin/move", {"person": "ava", "room": target})
        res, took = self.wait_twin_seconds(lambda: self.beliefs()["ava"]["room"] == target, 5.0)
        return bool(res), f"ava dragged to {target}: belief followed after {took:.1f} s twin time (limit 5 s)"

    def beat2_heading(self) -> tuple[bool, str]:
        self.control(action="scenario", scenario="demo-day")
        self.control(action="speed", speed=30)
        since = time.monotonic()
        m = until(
            lambda: self.tap.find("tick", lambda x: any(b.get("headingTo") for b in x["tick"]["beliefs"]), since),
            40,
        )
        if not m:
            return False, "no belief carried headingTo within 40 s at 30x"
        b = next(b for b in m["tick"]["beliefs"] if b.get("headingTo"))
        h = b["headingTo"]
        return True, f"{b['person']} in {b['room']} heading to {h['room']} p={h['prob']:.2f} eta {h['etaS']:.0f}s"

    def beat2_scenarios(self) -> tuple[bool, str]:
        out, bad = [], []
        for sc in self.get("/twin/scenarios")["scenarios"]:
            sid = sc["id"]
            self.control(action="scenario", scenario=sid)
            self.control(action="speed", speed=1)
            res, took = self.wait_twin_seconds(self.belief_matches, BELIEF_WITHIN_S)
            out.append(f"{sid} {took:.0f}s" if res else f"{sid} MISS")
            if not res:
                bel = self.beliefs()
                bad.append(f"{sid}: " + ", ".join(f"{p} {bel[p]['room']}/{r}" for p, r in self.truth().items()))
        detail = f"belief == truth within {BELIEF_WITHIN_S:.0f} s twin time: " + ", ".join(out)
        return not bad, detail + ("; " + "; ".join(bad) if bad else "")

    def comfort(self, room: str, dim: str) -> dict | None:
        ds = self.get("/comfort", room=room)["decisions"]
        return next((d for d in ds if d["dimension"] == dim), None)

    def beat3_hoodie(self) -> tuple[bool, str]:
        self.control(action="scenario", scenario="hoodie-day")
        self.control(action="speed", speed=2)

        def shifted() -> dict | None:
            d = self.comfort("living", "temperature")
            ava = next((p for p in d["perPerson"] if p["person"] == "ava"), None) if d else None
            return {"d": d, "ava": ava} if ava and ava.get("contextShift") else None

        r = until(shifted, 20)
        if not r:
            return False, "no contextShift on Ava's living-room temperature within 20 s"
        cs = r["ava"]["contextShift"]
        return abs(cs["delta"]) > 0.05, (
            f"ava ideal {r['ava']['ideal']:.1f}°C, shift {cs['delta']:+.1f} ({cs['reason']}); "
            f"room target {r['d']['target']:.1f}°C ({r['d']['method']})"
        )

    def beat3_conflict(self) -> tuple[bool, str]:
        self.control(action="scenario", scenario="light-conflict")
        self.control(action="speed", speed=1)

        def compromise() -> dict | None:
            d = self.comfort("living", "light")
            people = {p["person"] for p in d["perPerson"]} if d else set()
            return d if d and d["method"] == "compromise" and {"ben", "cleo"} <= people else None

        d = until(compromise, 20)
        if not d:
            return False, "living light never became a Ben+Cleo compromise within 20 s"
        ideals = {p["person"]: p["ideal"] for p in d["perPerson"]}
        lo, hi = min(ideals["ben"], ideals["cleo"]), max(ideals["ben"], ideals["cleo"])
        return lo <= d["target"] <= hi, f"ben {ideals['ben']:.0f}%, cleo {ideals['cleo']:.0f}% -> {d['target']:.0f}%"

    def beat4_feedback(self) -> tuple[bool, str]:
        self.post("/comfort/reset")
        room = self.beliefs()["ava"]["room"]
        before = self.comfort(room, "temperature")
        r = self.post("/feedback", {"person": "ava", "text": "I'm too cold", "room": room})
        after = next((d for d in r.get("decisions", []) if d["dimension"] == "temperature"), None)
        after = after or self.comfort(room, "temperature")
        vec_changed = r["before"].get("latent") != r["after"].get("latent")
        ideal_up = r.get("idealAfter", 0) > r.get("idealBefore", 0)
        tgt = (before["target"] if before else None, after["target"] if after else None)
        tgt_up = None not in tgt and tgt[1] > tgt[0]
        return vec_changed and ideal_up and tgt_up, (
            f"ava in {room}: ideal {r.get('idealBefore', 0):.2f} -> {r.get('idealAfter', 0):.2f}°C, "
            f"latent changed {vec_changed}, target {tgt[0]} -> {tgt[1]}"
        )

    def beat5_csi(self) -> tuple[bool, str]:
        st = self.get("/state")
        csi_rooms = sorted({i["room"] for i in st["inputs"] if i["kind"] == "csi" or i.get("method") == "csi"})
        if not csi_rooms:
            return False, "uk-terrace has no CSI input"
        room = csi_rooms[0]
        self.control(action="speed", speed=1)
        self.tap.send({"type": "focus", "room": room})
        since = time.monotonic()
        self.post("/twin/move", {"person": "ben", "room": room})

        def real_window(m: dict) -> bool:
            w = m["window"]
            src = w["inference"].get("sources", {})
            return w["room"] == room and all(src.get(k, {}).get("kind") == "dataset" for k in ("amplitude", "activity"))

        m = until(lambda: self.tap.find("csi.window", real_window, since), 15)
        self.tap.send({"type": "focus", "room": None})
        if not m:
            return False, f"no csi.window for {room} with dataset amplitude + activity within 15 s"
        w = m["window"]
        act = w["inference"]["activity"]
        return True, (
            f"{room}: {act['label']} {act['confidence']:.2f} by {w['inference'].get('model')}, "
            f"amplitude from {w['inference']['sources']['amplitude']['name']}"
        )

    def beat5_kettle(self) -> tuple[bool, str]:
        self.control(action="speed", speed=4)
        since = time.monotonic()
        self.post("/twin/trigger", {"kind": "appliance", "appliance": "kettle", "on": True, "durationS": 180})
        pf = until(
            lambda: self.tap.find(
                "power.frame",
                lambda m: any(a["id"] == "kettle" and a["estimateW"] > 1000 for a in m["frame"]["appliances"]),
                since,
            ),
            45,
        )
        fl = until(
            lambda: self.tap.find(
                "flows",
                lambda m: any(
                    "kettle" in ln["source"] + ln["target"] and ln["value"] > 0 for ln in m["graph"]["links"]
                ),
                since,
            ),
            20,
        )
        if not pf:
            return False, "kettle never estimated on in power.frame within 180 s twin time (NILM runs 30 s behind)"
        k = next(a for a in pf["frame"]["appliances"] if a["id"] == "kettle")
        return bool(fl), (
            f"NILM kettle {k['estimateW']:.0f} W (on={k['on']}) of {pf['frame']['aggregateW']:.0f} W "
            f"({pf['frame']['model']}); "
            f"in flows: {bool(fl)}"
        )

    def beat5_kettle_scenario(self) -> tuple[bool, str]:
        since = time.monotonic()
        self.control(action="scenario", scenario="kettle")
        self.control(action="speed", speed=4)
        pf = until(
            lambda: self.tap.find(
                "power.frame",
                lambda m: (m["frame"].get("truth") or {}).get("perAppliance", {}).get("kettle", 0) > 1000,
                since,
            ),
            45,
        )
        if not pf:
            return False, "kettle scenario: no kettle above 1 kW in power.frame truth within 180 s twin time"
        w = pf["frame"]["truth"]["perAppliance"]["kettle"]
        return True, f"truth kettle {w:.0f} W of {pf['frame']['aggregateW']:.0f} W at {pf['frame']['t']}"

    def beat6_eco(self) -> tuple[bool, str]:
        p0 = self.get("/energy/plan", eco=0)["plan"]
        p1 = self.get("/energy/plan", eco=1)["plan"]
        starts = lambda p: {ld["appliance"]: ld["plannedStart"] for ld in p["loads"]}  # noqa: E731
        differ = starts(p0) != starts(p1) or p0["savings"] != p1["savings"]
        s0, s1 = p0["savings"], p1["savings"]
        ok = differ and (s1["carbonKg"] > 0 or s1["costGbp"] > 0) and (s0["costGbp"] > 0 or s0["carbonKg"] > 0)
        return ok, (
            f"eco 0: -£{s0['costGbp']:.2f}, -{s0['carbonKg']:.2f} kg; eco 1: -£{s1['costGbp']:.2f}, "
            f"-{s1['carbonKg']:.2f} kg; plans differ {differ}"
        )

    def beat7_leak(self) -> tuple[bool, str]:
        st = self.get("/state")
        mic = next((i for i in st["inputs"] if i["kind"] == "microphone"), None)
        body: dict[str, Any] = {"label": "running_water", "confidence": 0.94}
        if mic:
            body["device"] = mic["id"]
            expected = mic["room"]
        else:
            body["room"] = expected = "kitchen"
        ev = self.post("/audio/event", body)["event"]
        msg = (ev.get("homeEvent") or {}).get("message", "")
        return msg.startswith("WATER LEAK") and ev["room"] == expected, f"{msg} (expected room {expected})"

    def beat7_fused(self) -> tuple[bool, str]:
        nodes = (("demo-node-kitchen", "kitchen", 0.8, -18.0), ("demo-node-bath", "bathroom", 0.7, -40.0))
        for nid, room, _, level in nodes:
            self.post("/audio/nodes/heartbeat", {"nodeId": nid, "nodeName": nid, "room": room, "levelDb": level})
        out: list[dict[str, Any]] = []

        def send(n: tuple[str, str, float, float]) -> None:
            body = {"label": "glass_break", "classId": "glass_break", "confidence": n[2], "room": n[1],
                    "nodeId": n[0], "nodeName": n[0], "levelDb": n[3]}
            out.append(httpx.post(f"{self.base}/engine/audio/event", json=body, timeout=10).json()["event"])

        threads = [threading.Thread(target=send, args=(n,)) for n in nodes]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        ids = {e["id"] for e in out}
        ev = out[0]
        rooms = [s["room"] for s in ev.get("sources", [])]
        ok = len(ids) == 1 and ev["room"] == "kitchen" and rooms == ["kitchen", "bathroom"]
        return ok, f"{len(ids)} event(s), room {ev['room']}, confidence {ev['confidence']}, sources {rooms}"

    def beat8_devices(self, env: dict) -> tuple[bool, str]:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        p = subprocess.Popen(
            ["uv", "run", "--project", str(SIM), "sim-devices", "--engine", self.base, "--duration", "8", "--assign"],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            creationflags=flags,
        )
        try:
            out, _ = p.communicate(timeout=180)
        finally:
            kill_tree(p)
        summary = json.loads(out[out.index("{") :]) if "{" in out else {}
        devices = {d["id"]: d for d in self.get("/hardware/devices")["devices"]}
        missing = [k for k in summary if k not in devices]
        ok = p.returncode == 0 and bool(summary) and not missing
        return ok, f"{len(summary)} simulated devices, {len(devices)} registered, missing {missing}"

    def beat8_fridge(self) -> tuple[bool, str]:
        r = self.http.post(
            "/engine/fridge/analyze",
            params={"path": "local"},
            content=FRIDGE_PHOTO.read_bytes(),
            headers={"Content-Type": "image/jpeg"},
        )
        r.raise_for_status()
        a = r.json()["analysis"]
        items = [i["name"] for i in a["ingredients"]]
        dishes = [d["name"] for d in a["dishes"]]
        detail = f"{a['path']}: {len(items)} items ({', '.join(items[:4])}), dishes {dishes[:3]}"
        return bool(items) and bool(dishes), detail


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--keep-log", action="store_true")
    a = ap.parse_args()
    port = a.port or free_port()
    base = f"http://127.0.0.1:{port}"
    tmp = Path(tempfile.mkdtemp(prefix="homeostat-demo-"))
    env = {**os.environ, "HOMEOSTAT_HARDWARE_STATE": str(tmp / "devices.json"), "PYTHONUNBUFFERED": "1", "HOMEOSTAT_LLM": "local"}
    env.pop("HOMEOSTAT_KEY", None)
    log_path = tmp / "engine.log"
    log = log_path.open("w", encoding="utf-8")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    cmd = ["uv", "run", "--project", str(ROOT / "engine"), "python", "-m", "homeostat", "--port", str(port)]
    engine = subprocess.Popen(
        [*cmd, "--log-level", "warning"], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, creationflags=flags
    )
    tap = WsTap(f"ws://127.0.0.1:{port}/engine/ws")
    try:
        up = until(lambda: httpx.get(f"{base}/engine/health", timeout=2).status_code == 200, 150, 0.5)
        if not up:
            print(f"engine did not start on {port}; log {log_path}")
            return 1
        tap.start()
        c = Check(base, tap)
        health = c.get("/health")
        stubs = [p["area"] for p in health["plugins"] if p["kind"] != "real"]
        c.record("0", "every area loads its real plugin", not stubs, f"stubs: {stubs or 'none'}")
        c.run("1", "bare room does nothing, inputs/outputs unlock skills", c.beat1_graph)
        c.run("2", "dragged person followed by the belief", c.beat2_move)
        c.run("2", "heading-to published", c.beat2_heading)
        c.run("2", "belief follows truth after every named scenario", c.beat2_scenarios)
        c.run("3", "hoodie shifts Ava's target (contextShift)", c.beat3_hoodie)
        c.run("3", "Ben + Cleo light conflict gives a compromise", c.beat3_conflict)
        c.run("4", "'I'm too cold' changes the vector and the target", c.beat4_feedback)
        c.run("5", "moving a person yields a real-dataset csi.window", c.beat5_csi)
        c.run("5", "kettle in power.frame estimate and in flows", c.beat5_kettle)
        c.run("5", "kettle scenario reaches the mains", c.beat5_kettle_scenario)
        c.run("6", "eco 0 vs 1 gives different plans with savings", c.beat6_eco)
        c.run("7", "running water -> WATER LEAK in the right room", c.beat7_leak)
        c.run("7", "two microphone nodes -> one fused event in the louder room", c.beat7_fused)
        c.run("8", "device simulators register devices", lambda: c.beat8_devices(env))
        c.run("8", "fridge photo returns items and dishes", c.beat8_fridge)
        c.record("-", "WebSocket stayed up", tap.error is None, tap.error or "ok")
    finally:
        tap.stop.set()
        kill_tree(engine)
        log.close()
    width = max(len(r[1]) for r in c.rows)
    print("\nbeat  result  check")
    for beat, what, ok, _ in c.rows:
        print(f"{beat:>4}  {'PASS' if ok else 'FAIL':6}  {what:<{width}}")
    failed = [r for r in c.rows if not r[2]]
    print(
        f"\n{len(c.rows) - len(failed)}/{len(c.rows)} passed"
        + (f"; engine log {log_path}" if failed or a.keep_log else "")
    )
    if not failed and not a.keep_log:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
