import argparse
import io
import json
import time
import zipfile
from collections import defaultdict

import numpy as np

from common import RAW, load_mat_bytes
from httpzip import HttpRangeFile, QuotaError, open_remote_zip

PARTS = {
    "E01": ("1ExV3AQeHstQ3Z1VBFOC0z1BDtTD5nZ1B", 22301071119),
    "E02": ("1oIPGmsjDlzQsnTDVzIhYRQq-3BHTxQ8o", 20886295287),
    "E03": ("1WjfPToIpi1a0cRYBvIr2yZoq_2jQpPQq", 18864127686),
    "E04": ("1-XTwxO0ymJ1AtI5HsOOjD-XTrIHKPaA1", 20953639005),
}
OUT = RAW / "mm-fi"


def url(fid: str) -> str:
    return f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t"


def is_target(name: str) -> bool:
    return "/wifi-csi/" in name or name.endswith("ground_truth.npy")


def fetch_part(env: str, subjects: int, actions: list[str], deadline: float, log) -> None:
    fid, size = PARTS[env]
    z, f = open_remote_zip(url(fid), size)
    infos = z.infolist()
    (OUT / f"{env}_index.json").write_text(json.dumps([(i.filename, i.header_offset, i.compress_size) for i in infos]))
    log(f"{env}: {len(infos)} entries, CD fetched {f.fetched / 1e6:.1f} MB in {f.requests} requests")
    seqs = defaultdict(list)
    for i in infos:
        p = i.filename.split("/")
        if len(p) >= 4 and is_target(i.filename) and not i.is_dir():
            seqs[(p[-4] if "/wifi-csi/" in i.filename else p[-3], p[-3] if "/wifi-csi/" in i.filename else p[-2])].append(i)
    subs = sorted({s for s, _ in seqs})[:subjects]
    order = sorted(i.header_offset for i in infos)
    nxt = {o: order[k + 1] if k + 1 < len(order) else size for k, o in enumerate(order)}
    for s in subs:
        for a in actions:
            members = seqs.get((s, a))
            if not members:
                continue
            dest = OUT / env / s / a
            if (dest / "wifi.npz").exists():
                continue
            if time.time() > deadline:
                log("deadline reached")
                return
            spans = []
            for m in sorted(members, key=lambda m: m.header_offset):
                lo, hi = m.header_offset, nxt[m.header_offset] - 1
                if spans and lo - spans[-1][1] < (2 << 20):
                    spans[-1][1] = max(spans[-1][1], hi)
                else:
                    spans.append([lo, hi])
            for lo, hi in spans:
                f.fetch(lo, hi)
            frames, gt = [], None
            for m in sorted(members, key=lambda m: m.filename):
                data = z.read(m)
                if m.filename.endswith("ground_truth.npy"):
                    gt = np.load(io.BytesIO(data), allow_pickle=False)
                else:
                    mat = load_mat_bytes(data)
                    frames.append((m.filename.rsplit("/", 1)[-1], mat["CSIamp"].astype(np.float32), mat["CSIphase"].astype(np.float32)))
            dest.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(
                dest / "wifi.npz",
                amp=np.stack([fr[1] for fr in frames]),
                phase=np.stack([fr[2] for fr in frames]),
                names=np.array([fr[0] for fr in frames]),
                gt=gt if gt is not None else np.zeros(0),
            )
            log(f"{env}/{s}/{a}: {len(frames)} frames, gt {None if gt is None else gt.shape}, {len(spans)} spans, total {f.fetched / 1e6:.0f} MB")
            f.starts.clear()
            f.blobs.clear()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--envs", default="E04,E02,E01,E03")
    ap.add_argument("--subjects", type=int, default=3)
    ap.add_argument("--minutes", type=float, default=20)
    args = ap.parse_args()
    deadline = time.time() + args.minutes * 60
    OUT.mkdir(parents=True, exist_ok=True)
    logf = open(OUT / "fetch.log", "a", encoding="utf-8")

    def log(msg: str) -> None:
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        logf.write(line + "\n")
        logf.flush()

    actions = [f"A{i:02d}" for i in range(1, 28)]
    done = False
    while not done and time.time() < deadline:
        for env in args.envs.split(","):
            try:
                fetch_part(env, args.subjects, actions, deadline, log)
                done = True
                break
            except (QuotaError, IOError, zipfile.BadZipFile, KeyError) as e:
                log(f"{env}: failed: {e}")
        if not done:
            time.sleep(60)


if __name__ == "__main__":
    main()
