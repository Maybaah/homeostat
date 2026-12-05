import argparse
import logging
import os

import uvicorn

from .app import create_app
from .core import Engine


def main() -> None:
    parser = argparse.ArgumentParser(prog="homeostat", description="Homeostat engine")
    parser.add_argument("--host", default=os.environ.get("HOMEOSTAT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("HOMEOSTAT_PORT", "8000")))
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--day", default=None, help="demo day, ISO date")
    parser.add_argument("--start", default=None, help="start time of day, HH:MM")
    parser.add_argument("--speed", type=float, default=None)
    parser.add_argument("--mode", choices=["twin", "hardware"], default=None)
    parser.add_argument("--log-level", default=os.environ.get("HOMEOSTAT_LOG", "info"))
    args = parser.parse_args()
    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    engine = Engine(seed=args.seed, day=args.day, start=args.start, mode=args.mode, speed=args.speed)
    app = create_app(engine)
    uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level.lower(), ws_ping_interval=20)


if __name__ == "__main__":
    main()
