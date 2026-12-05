"""Download a class-targeted subset of FSD50K without fetching the 30 GB split archive.

Zenodo serves the multi-part zip with HTTP range support, so we read the central
directory from the last part and pull only the selected members.
"""

import argparse
import ast
import csv
import json
import random
import struct
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import threading

import requests

ROOT = Path(__file__).resolve().parents[2] / "data" / "raw" / "fsd50k"
URL = "https://zenodo.org/api/records/4060432/files/{}/content"
PART = 3221225472
ARCHIVES = {
    "dev": ([f"FSD50K.dev_audio.z0{i}" for i in range(1, 6)] + ["FSD50K.dev_audio.zip"], 2306663327),
    "eval": (["FSD50K.eval_audio.z01", "FSD50K.eval_audio.zip"], 3037675767),
}

WATER = {"Water_tap_and_faucet", "Sink_(filling_or_washing)", "Bathtub_(filling_or_washing)", "Fill_(with_liquid)", "Pour"}
OTHER_HOUSEHOLD = [
    "Toilet_flush", "Knock", "Microwave_oven", "Mechanical_fan", "Cupboard_open_or_close", "Drawer_open_or_close",
    "Dishes_and_pots_and_pans", "Cutlery_and_silverware", "Frying_(food)", "Chopping_(food)", "Typing",
    "Keys_jangling", "Walk_and_footsteps", "Cough", "Sneeze", "Laughter", "Dog", "Cat", "Music", "Rain", "Wind",
    "Bird", "Telephone", "Printer", "Zipper_(clothing)", "Scissors", "Writing", "Tick-tock", "Crumpling_and_crinkling",
    "Clapping", "Finger_snapping", "Breathing", "Car_passing_by", "Traffic_noise_and_roadway_noise", "Bicycle_bell",
    "Doorbell", "Packing_tape_and_duct_tape", "Tearing", "Rattle", "Squeak", "Crackle", "Engine", "Buzz", "Hiss",
]
TAGS = {
    "washing": ("washing-machine", "washingmachine", "washer", "laundry", "washing", "spin-cycle"),
    "fridge": ("fridge", "refrigerator", "freezer", "refrigerador"),
    "kettle": ("kettle",),
    "smoke": ("smoke-alarm", "smoke-detector", "fire-alarm", "smokealarm", "smoke"),
    "beep": ("beep", "beeps", "beeping", "bleep"),
}


def tags_of(info):
    raw = info.get("tags", [])
    if isinstance(raw, str):
        try:
            raw = ast.literal_eval(raw)
        except (ValueError, SyntaxError):
            raw = raw.split()
    return {t.lower() for t in raw}


def tag_hit(info, keys):
    tags = tags_of(info)
    title = info.get("title", "").lower()
    return any(k in tags for k in keys) or any(k.replace("-", " ") in title for k in keys if len(k) > 4)


def assign(labels, info):
    has_speech = bool(labels & {"Speech", "Male_speech_and_man_speaking", "Female_speech_and_woman_speaking", "Child_speech_and_kid_speaking", "Conversation", "Singing"})
    if not has_speech:
        if "Shatter" in labels:
            return "glass"
        if "Thump_and_thud" in labels:
            return "impact"
        if "Slam" in labels:
            return "door"
        if "Boiling" in labels or tag_hit(info, TAGS["kettle"]):
            return "kettle"
        if "Drip" in labels:
            return "drip"
        if tag_hit(info, TAGS["washing"]) and not labels & WATER:
            return "washing"
        if tag_hit(info, TAGS["fridge"]):
            return "fridge"
        if "Alarm" in labels and tag_hit(info, TAGS["smoke"]):
            return "smoke"
        if tag_hit(info, TAGS["beep"]) and not labels & {"Music", "Telephone", "Vehicle_horn_and_car_horn_and_honking"}:
            return "beep"
        if labels & WATER:
            return "water"
        if "Door" in labels and not labels & {"Doorbell", "Knock"}:
            return "door"
        if "Alarm" in labels and not labels & {"Telephone", "Siren", "Vehicle_horn_and_car_horn_and_honking"}:
            return "alarm_generic"
        hits = [c for c in OTHER_HOUSEHOLD if c in labels]
        if hits:
            return "other:" + hits[0]
        return "other:misc"
    if labels <= {"Speech", "Male_speech_and_man_speaking", "Female_speech_and_woman_speaking", "Child_speech_and_kid_speaking", "Conversation", "Human_voice", "Human_group_actions", "Speech_synthesizer"}:
        return "speech"
    return None


CAPS = {"dev": {"default": 150, "other": 450, "speech": 130, "alarm_generic": 80, "beep": 100},
        "eval": {"default": 80, "other": 260, "speech": 70, "alarm_generic": 40, "beep": 50}}


class Throttle:
    def __init__(self, per_minute):
        self.gap = 60.0 / per_minute
        self.next = 0.0
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            now = time.time()
            t = max(now, self.next)
            self.next = t + self.gap
        time.sleep(max(0.0, t - now))


THROTTLE = Throttle(120)


class Reader:
    def __init__(self, split):
        self.parts, last_size = ARCHIVES[split]
        self.sizes = [PART] * (len(self.parts) - 1) + [last_size]
        self.s = requests.Session()

    def get(self, disk, start, length):
        out = bytearray()
        while length > 0:
            n = min(length, self.sizes[disk] - start)
            for attempt in range(8):
                THROTTLE.wait()
                try:
                    r = self.s.get(URL.format(self.parts[disk]), headers={"Range": f"bytes={start}-{start + n - 1}"}, timeout=120)
                    if r.status_code == 206 and len(r.content) == n:
                        break
                    if r.status_code == 429:
                        time.sleep(float(r.headers.get("retry-after", 60)))
                        continue
                except requests.RequestException:
                    pass
                time.sleep(2 * (attempt + 1))
            else:
                raise RuntimeError(f"range fetch failed {self.parts[disk]} {start}+{n}")
            out += r.content
            length -= n
            disk += 1
            start = 0
        return bytes(out)

    def _advance(self, disk, offset):
        while offset >= self.sizes[disk]:
            offset -= self.sizes[disk]
            disk += 1
        return disk, offset

    def directory(self):
        last = len(self.parts) - 1
        tail_len = 1 << 16
        tail = self.get(last, self.sizes[last] - tail_len, tail_len)
        p = tail.rfind(b"PK\x05\x06")
        _, _, cd_disk, _, n_total, cd_size, cd_off, _ = struct.unpack("<IHHHHIIH", tail[p:p + 22])
        if cd_off == 0xFFFFFFFF or n_total == 0xFFFF or cd_disk == 0xFFFF:
            loc = tail[p - 20:p]
            _, z64_disk, z64_off, _ = struct.unpack("<IIQI", loc)
            rec = self.get(z64_disk, z64_off, 56)
            _, _, _, _, _, cd_disk, _, n_total, cd_size, cd_off = struct.unpack("<IQHHIIQQQQ", rec)
        cd = self.get(cd_disk, cd_off, cd_size)
        entries = {}
        i = 0
        while i + 46 <= len(cd) and cd[i:i + 4] == b"PK\x01\x02":
            (_, _, _, _, method, _, _, _, csize, usize, nlen, elen, clen, disk, _, _, lho) = struct.unpack("<IHHHHHHIIIHHHHHII", cd[i:i + 46])
            name = cd[i + 46:i + 46 + nlen].decode("utf-8", "replace")
            extra = cd[i + 46 + nlen:i + 46 + nlen + elen]
            j = 0
            while j + 4 <= len(extra):
                hid, hlen = struct.unpack("<HH", extra[j:j + 4])
                if hid == 1:
                    vals = extra[j + 4:j + 4 + hlen]
                    k = 0
                    if usize == 0xFFFFFFFF:
                        usize = struct.unpack("<Q", vals[k:k + 8])[0]; k += 8
                    if csize == 0xFFFFFFFF:
                        csize = struct.unpack("<Q", vals[k:k + 8])[0]; k += 8
                    if lho == 0xFFFFFFFF:
                        lho = struct.unpack("<Q", vals[k:k + 8])[0]; k += 8
                    if disk == 0xFFFF:
                        disk = struct.unpack("<I", vals[k:k + 4])[0]
                j += 4 + hlen
            entries[Path(name).stem] = (disk, lho, csize, method)
            i += 46 + nlen + elen + clen
        return entries

    def member(self, entry, name_len=12, slack=256):
        disk, lho, csize, method = entry
        want = min(30 + name_len + slack + csize, sum(self.sizes[disk:]) - lho)
        blob = self.get(disk, lho, want)
        nlen, elen = struct.unpack("<HH", blob[26:30])
        start = 30 + nlen + elen
        if start + csize > len(blob):
            blob += self.get(*self._advance(disk, lho + len(blob)), start + csize - len(blob))
        data = blob[start:start + csize]
        if method == 8:
            data = zlib.decompressobj(-15).decompress(data)
        return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget-gb", type=float, default=4.0)
    ap.add_argument("--max-bytes-per-clip", type=int, default=2_600_000)
    args = ap.parse_args()
    meta = ROOT / "FSD50K.metadata"
    info = {"dev": json.loads((meta / "dev_clips_info_FSD50K.json").read_text(encoding="utf-8")),
            "eval": json.loads((meta / "eval_clips_info_FSD50K.json").read_text(encoding="utf-8"))}
    rng = random.Random(418)
    rows = []
    spent = 0
    budget = int(args.budget_gb * 1e9)
    t0 = time.time()
    for split in ("eval", "dev"):
        reader = Reader(split)
        entries = reader.directory()
        print(split, "central directory entries", len(entries), flush=True)
        by_cls = {}
        with open(ROOT / "FSD50K.ground_truth" / f"{split}.csv", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                labels = set(r["labels"].split(","))
                cls = assign(labels, info[split].get(r["fname"], {}))
                ent = entries.get(r["fname"])
                if cls is None or ent is None or ent[2] > args.max_bytes_per_clip:
                    continue
                key = "other" if cls.startswith("other:") else cls
                by_cls.setdefault(key, []).append((r, cls))
        picks = []
        for key, items in sorted(by_cls.items()):
            rng.shuffle(items)
            if key == "other":
                per_sub = {}
                for it in items:
                    per_sub.setdefault(it[1], []).append(it)
                cap = CAPS[split]["other"]
                chosen = []
                while len(chosen) < cap and any(per_sub.values()):
                    for sub in sorted(per_sub):
                        if per_sub[sub] and len(chosen) < cap:
                            chosen.append(per_sub[sub].pop())
                items = chosen
            else:
                items = items[:CAPS[split].get(key, CAPS[split]["default"])]
            print(split, key, len(items), flush=True)
            picks += [(r, cls, key) for r, cls in items]
        out_dir = ROOT / "clips" / split
        out_dir.mkdir(parents=True, exist_ok=True)

        def fetch(item):
            r, cls, key = item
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
            for (r, cls, key), size in ex.map(fetch, picks):
                if size < 0:
                    continue
                spent += size
                if len(rows) % 100 == 0:
                    print(split, len(rows), round(spent / 1e9, 2), "GB", round(time.time() - t0), "s", flush=True)
                i = info[split].get(r["fname"], {})
                rows.append({"fname": r["fname"], "split": split if split == "eval" else r.get("split", "train"),
                             "class": key, "subclass": cls, "labels": r["labels"], "license": i.get("license", ""),
                             "uploader": i.get("uploader", ""), "title": i.get("title", "")})
                if spent > budget:
                    raise SystemExit(f"budget exceeded at {spent} bytes")
        print(split, "done", len(rows), "clips", round(spent / 1e9, 2), "GB", round(time.time() - t0), "s", flush=True)
    with open(ROOT / "subset.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print("total", len(rows), round(spent / 1e9, 2), "GB", round(time.time() - t0), "s")


if __name__ == "__main__":
    main()
