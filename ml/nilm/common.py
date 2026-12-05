from pathlib import Path

import numpy as np
import torch
from torch import nn

REPO = Path(__file__).resolve().parents[2]
RAW = REPO / "data" / "raw" / "ukdale"
PREPARED = RAW / "prepared"
ARTIFACTS = REPO / "engine" / "artifacts" / "nilm"

SAMPLE_S = 6
WINDOW = 599
GAP_S = 30
AGG_MEAN = 522.0
AGG_STD = 814.0

APPLIANCES = {
    "kettle": {"label": "Kettle", "mean": 700.0, "std": 1000.0, "on_w": 2000.0, "max_w": 3100.0,
               "train": {1: "kettle_h1_2017", 5: 18}, "test": {2: 8}},
    "fridge": {"label": "Fridge", "mean": 200.0, "std": 400.0, "on_w": 50.0, "max_w": 300.0,
               "train": {1: 12, 5: 19}, "test": {2: 14}},
    "washing_machine": {"label": "Washing machine", "mean": 400.0, "std": 700.0, "on_w": 20.0, "max_w": 2500.0,
                        "train": {1: 5, 5: 24}, "test": {2: 12}},
    "dishwasher": {"label": "Dishwasher", "mean": 700.0, "std": 1000.0, "on_w": 10.0, "max_w": 2500.0,
                   "train": {1: 6, 5: 22}, "test": {2: 13}},
    "microwave": {"label": "Microwave", "mean": 500.0, "std": 800.0, "on_w": 200.0, "max_w": 3000.0,
                  "train": {1: 13, 5: 23}, "test": {2: 15}},
}

HOUSE_METERS = {
    1: {"label": "UK-DALE house 1", "meters": {5: "washer dryer", 6: "dish washer", 12: "fridge freezer", 13: "microwave"}},
    2: {"label": "UK-DALE house 2", "meters": {8: "kettle", 12: "washing machine", 13: "dish washer", 14: "fridge", 15: "microwave"}},
    5: {"label": "UK-DALE house 5", "meters": {18: "kettle", 19: "fridge freezer", 22: "dish washer", 23: "microwave", 24: "washer dryer"}},
}


class Seq2Point(nn.Module):
    def __init__(self, window: int = WINDOW, hidden: int = 128):
        super().__init__()
        self.conv = nn.Sequential(
            nn.Conv1d(1, 30, 10, padding="same"), nn.ReLU(),
            nn.Conv1d(30, 30, 8, padding="same"), nn.ReLU(),
            nn.Conv1d(30, 40, 6, padding="same"), nn.ReLU(),
            nn.Conv1d(40, 50, 5, padding="same"), nn.ReLU(),
            nn.Dropout(0.2),
            nn.Conv1d(50, 50, 5, padding="same"), nn.ReLU(),
            nn.Dropout(0.2),
        )
        self.head = nn.Sequential(nn.Flatten(), nn.Linear(50 * window, hidden), nn.ReLU(), nn.Dropout(0.2), nn.Linear(hidden, 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(self.conv(x.unsqueeze(1))).squeeze(-1)


def house_path(house: int) -> Path:
    return PREPARED / f"h{house}.npz"


def load_house(house: int) -> dict[str, np.ndarray]:
    with np.load(house_path(house), allow_pickle=False) as z:
        return {k: z[k] for k in z.files}


def valid_starts(mains: np.ndarray, breaks: np.ndarray, target: np.ndarray, window: int = WINDOW) -> np.ndarray:
    bad = np.isnan(mains).astype(np.int32)
    brk = breaks.astype(np.int32)
    cb = np.concatenate([[0], np.cumsum(bad)])
    ck = np.concatenate([[0], np.cumsum(brk)])
    n = len(mains) - window + 1
    if n <= 0:
        return np.zeros(0, dtype=np.int64)
    s = np.arange(n)
    ok = (cb[s + window] - cb[s] == 0) & (ck[s + window] - ck[s + 1] == 0)
    ok &= ~np.isnan(target[s + window // 2])
    return s[ok].astype(np.int64)


def metrics(pred: np.ndarray, truth: np.ndarray, on_w: float) -> dict[str, float]:
    pred = np.asarray(pred, dtype=np.float64)
    truth = np.asarray(truth, dtype=np.float64)
    mae = float(np.mean(np.abs(pred - truth)))
    sae = float(abs(pred.sum() - truth.sum()) / max(truth.sum(), 1e-9))
    p_on = pred >= on_w
    t_on = truth >= on_w
    tp = float(np.sum(p_on & t_on))
    fp = float(np.sum(p_on & ~t_on))
    fn = float(np.sum(~p_on & t_on))
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"maeW": round(mae, 2), "sae": round(sae, 4), "f1": round(f1, 4), "precision": round(prec, 4),
            "recall": round(rec, 4), "onFractionTruth": round(float(t_on.mean()), 5)}
