"""Second FSD50K pull: more clips for the weak classes and a non-target set (speech, music, applause, crowd) for false alarms.

Writes data/raw/fsd50k/extra.csv with a `role` column: train (dev), test (eval, joins the held-out set) or fa (eval,
non-target audio used only for false alarms per hour). Clips already in subset.csv are skipped.
"""

import argparse
import csv
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor

from fetch_fsd50k_subset import ROOT, WATER, Reader, assign

WEAK = {"door", "impact", "beep", "fridge", "drip"}
CAPS = {"dev": {"door": 160, "impact": 200, "beep": 110, "fridge": 200, "drip": 90},
        "eval": {"door": 50, "impact": 60, "beep": 45, "fridge": 80, "drip": 30}}
FA_KINDS = {"Applause": 35, "Music": 60, "Crowd": 35, "Cheering": 20, "Speech": 50}
TARGETS = WATER | {"Thump_and_thud", "Slam", "Door", "Shatter", "Drip", "Boiling", "Alarm", "Glass", "Crash", "Bang"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-bytes-per-clip", type=int, default=2_600_000)
    ap.add_argument("--budget-gb", type=float, default=2.5)
    args = ap.parse_args()
    meta = ROOT / "FSD50K.metadata"
    info = {"dev": json.loads((meta / "dev_clips_info_FSD50K.json").read_text(encoding="utf-8")),
            "eval": json.loads((meta / "eval_clips_info_FSD50K.json").read_text(encoding="utf-8"))}
    with open(ROOT / "subset.csv", encoding="utf-8") as f:
        have = {r["fname"] for r in csv.DictReader(f)}
    rng = random.Random(4180)
    rows, spent, t0 = [], 0, time.time()
    for split in ("eval", "dev"):
        reader = Reader(split)
        entries = reader.directory()
        by_key = {}
        with open(ROOT / "FSD50K.ground_truth" / f"{split}.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                ent = entries.get(r["fname"])
                if r["fname"] in have or ent is None or ent[2] > args.max_bytes_per_clip:
                    continue
                labels = set(r["labels"].split(","))
                cls = assign(labels, info[split].get(r["fname"], {}))
                if cls in WEAK:
                    by_key.setdefault(cls, []).append((r, cls, "train" if split == "dev" else "test"))
                elif split == "eval" and not labels & TARGETS:
                    for kind in FA_KINDS:
                        if kind in labels:
                            by_key.setdefault("fa:" + kind, []).append((r, "fa:" + kind, "fa"))
                            break
        picks = []
        for key, items in sorted(by_key.items()):
            rng.shuffle(items)
            cap = FA_KINDS[key[3:]] if key.startswith("fa:") else CAPS[split][key]
            print(split, key, len(items), "->", min(cap, len(items)), flush=True)
            picks += items[:cap]
        out_dir = ROOT / "clips" / split
        out_dir.mkdir(parents=True, exist_ok=True)

        def fetch(item):
            r = item[0]
            dst = out_dir / f"{r['fname']}.wav"
            if not dst.exists():
                tmp = dst.with_suffix(".part")
                try:
                    tmp.write_bytes(reader.member(entries[r["fname"]]))
                except Exception as e:
                    print("skip", r["fname"], e, flush=True)
                    return item, -1
                tmp.replace(dst)
            return item, dst.stat().st_size

        with ThreadPoolExecutor(4) as ex:
            for (r, cls, role), size in ex.map(fetch, picks):
                if size < 0:
                    continue
                spent += size
                if len(rows) % 100 == 0:
                    print(split, len(rows), round(spent / 1e9, 2), "GB", round(time.time() - t0), "s", flush=True)
                i = info[split].get(r["fname"], {})
                rows.append({"fname": r["fname"], "split": split if split == "eval" else r.get("split", "train"),
                             "role": role, "class": cls, "labels": r["labels"], "license": i.get("license", ""),
                             "uploader": i.get("uploader", ""), "bytes": size})
                if spent > args.budget_gb * 1e9:
                    break
        with open(ROOT / "extra.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(split, "done", len(rows), round(spent / 1e9, 2), "GB", round(time.time() - t0), "s", flush=True)


if __name__ == "__main__":
    main()
