"""Clip manifest for the home-event head: ESC-50 + FSD50K subset, mapped to home-event classes."""

import csv
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ESC = REPO / "data" / "raw" / "esc50" / "ESC-50-master"
FSD = REPO / "data" / "raw" / "fsd50k"

CLASSES = [
    "running_water", "dripping", "kettle", "door_slam", "impact", "washing_machine",
    "washing_done", "fridge_hum", "glass_break", "smoke_alarm", "speech", "other",
]
HOME_EVENT = {
    "running_water": "leak", "dripping": "drip", "kettle": "kettle", "door_slam": "door", "impact": "fall",
    "washing_machine": "washing", "washing_done": "washing_done", "fridge_hum": "fridge", "glass_break": "glass",
    "smoke_alarm": "smoke", "speech": "speech", "other": "other",
}
LABELS = {
    "running_water": "running water / possible leak", "dripping": "dripping tap", "kettle": "kettle boiling",
    "door_slam": "door slam", "impact": "impact / possible fall", "washing_machine": "washing machine running",
    "washing_done": "appliance beep (washing machine finished?)", "fridge_hum": "fridge compressor hum",
    "glass_break": "glass break", "smoke_alarm": "alarm beeping (smoke alarm?)", "speech": "speech (ignored)",
    "other": "silence / other",
}
EVENT_LIKE = {"door_slam", "impact", "glass_break", "washing_done", "dripping"}

ESC_MAP = {
    "pouring_water": "running_water", "water_drops": "dripping", "glass_breaking": "glass_break",
    "washing_machine": "washing_machine", "clock_alarm": "smoke_alarm",
}
FSD_MAP = {
    "water": "running_water", "drip": "dripping", "kettle": "kettle", "door": "door_slam", "impact": "impact",
    "washing": "washing_machine", "beep": "washing_done", "fridge": "fridge_hum", "glass": "glass_break",
    "smoke": "smoke_alarm", "alarm_generic": "smoke_alarm", "speech": "speech", "other": "other",
}


@dataclass(frozen=True)
class Clip:
    id: str
    path: Path
    cls: str
    split: str
    source: str
    detail: str
    license: str


def esc50_clips():
    out = []
    with open(ESC / "meta" / "esc50.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            fold = int(r["fold"])
            split = "train" if fold <= 3 else ("val" if fold == 4 else "test")
            out.append(Clip(f"esc50:{r['filename']}", ESC / "audio" / r["filename"], ESC_MAP.get(r["category"], "other"),
                            split, "ESC-50", r["category"], "CC BY-NC 3.0 (ESC-50)"))
    return out


def fsd50k_clips():
    path = FSD / "subset.csv"
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            split = {"eval": "test", "val": "val"}.get(r["split"], "train")
            folder = "eval" if r["split"] == "eval" else "dev"
            wav = FSD / "clips" / folder / f"{r['fname']}.wav"
            if wav.exists():
                out.append(Clip(f"fsd50k:{r['fname']}", wav, FSD_MAP[r["class"]], split, "FSD50K", r["subclass"], r["license"]))
    return out


def all_clips():
    return esc50_clips() + fsd50k_clips()


def extra_clips():
    """Second FSD50K pull (fetch_fsd50k_extra.py); split 'fa' is non-target audio kept out of training and tuning."""
    path = FSD / "extra.csv"
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            folder = "dev" if r["role"] == "train" else "eval"
            wav = FSD / "clips" / folder / f"{r['fname']}.wav"
            if not wav.exists():
                continue
            if r["role"] == "fa":
                cls, split = ("speech" if r["class"] == "fa:Speech" else "other"), "fa"
            else:
                cls = FSD_MAP[r["class"]]
                split = "test" if r["role"] == "test" else ("val" if r["split"] == "val" else "train")
            out.append(Clip(f"fsd50k:{r['fname']}", wav, cls, split, "FSD50K", r["class"], r["license"]))
    return out
