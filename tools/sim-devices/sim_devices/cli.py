from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
import time

from .client import EngineClient, log
from .devices import KIND_ALIASES, default_fleet
from .world import DEFAULT_WALKS, World


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="sim-devices", description="Emulate Homeostat hardware against the ingest API")
    p.add_argument("kinds", nargs="*", default=["all"], help="all, or any of: " + ", ".join(KIND_ALIASES))
    p.add_argument("--engine", default=os.environ.get("HOMEOSTAT_ENGINE_URL", "http://localhost:8000"))
    p.add_argument("--key", default=os.environ.get("HOMEOSTAT_KEY"))
    p.add_argument("--duration", type=float, default=0, help="seconds to run, 0 = until Ctrl+C")
    p.add_argument("--assign", action="store_true", help="assign each device to its simulated room after registering")
    p.add_argument("--csi-rate", type=int, default=20)
    p.add_argument("--camera-interval", type=float, default=10.0)
    p.add_argument("--walk", action="append", default=[], metavar="PERSON=ROOM:S,ROOM:S", help="override a walk")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


async def run(args: argparse.Namespace) -> dict:
    walks = dict(DEFAULT_WALKS)
    for w in args.walk:
        person, _, spec = w.partition("=")
        walks[person] = spec
    world = World(walks, seed=args.seed)
    fleet = default_fleet(rate_hz=args.csi_rate, camera_interval=args.camera_interval)
    if "all" not in args.kinds:
        wanted = tuple(KIND_ALIASES[k] for k in args.kinds)
        fleet = [d for d in fleet if isinstance(d, wanted)]
    client = EngineClient(args.engine, args.key)
    if not await client.wait_ready(timeout=30):
        await client.close()
        raise SystemExit(f"engine not reachable at {args.engine}")
    stop = asyncio.Event()
    t0 = time.monotonic()
    tasks = [asyncio.create_task(d.run(client, world, t0, stop)) for d in fleet]
    if args.assign:
        await asyncio.sleep(1.0)
        for d in fleet:
            try:
                await client.http.patch(f"/engine/hardware/devices/{d.id}", json={"room": d.room})
            except Exception as e:  # noqa: BLE001
                log.warning("assign %s failed: %s", d.id, e)
    try:
        if args.duration > 0:
            await asyncio.sleep(args.duration)
        else:
            await asyncio.Event().wait()
    except asyncio.CancelledError:
        pass
    finally:
        stop.set()
        await asyncio.gather(*tasks, return_exceptions=True)
        await client.close()
    return {d.id: {"kind": d.kind, "room": d.room, "sent": d.sent, "errors": d.errors} for d in fleet}


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s %(message)s")
    unknown = [k for k in args.kinds if k != "all" and k not in KIND_ALIASES]
    if unknown:
        sys.exit(f"unknown kinds: {unknown}")
    try:
        summary = asyncio.run(run(args))
    except KeyboardInterrupt:
        return
    print(json.dumps(summary, indent=2))
