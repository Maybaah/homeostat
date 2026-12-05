from ..core.state import slug
from ..models.core import DataSource
from ..models.home import RoomInput, RoomOutput
from ..models.presence import SensingMethod
from ..twin.house import EDGES, ROOMS

TWIN_SENSOR = DataSource(kind="synthetic", name="twin sensor", note="value simulated by the digital twin")
LIVE_SENSOR = DataSource(kind="live-hardware", name="device ingest")

INPUT_METHOD: dict[str, SensingMethod] = {
    "ble": "ble",
    "thermal": "thermal",
    "motion": "motion",
    "csi": "csi",
    "power": "nilm",
    "microphone": "audio",
}
INPUT_LABEL = {
    "ble": "BLE scanner",
    "thermal": "Thermal array",
    "motion": "PIR motion",
    "csi": "Wi-Fi CSI link",
    "power": "Mains power meter",
    "microphone": "Microphone",
    "temperature": "Temperature",
    "humidity": "Humidity",
    "illuminance": "Light level",
    "door": "Door contact",
    "water": "Water flow",
    "camera": "Camera",
}
INPUT_UNIT = {
    "temperature": "°C",
    "humidity": "%",
    "illuminance": "lux",
    "power": "W",
    "water": "L/min",
    "thermal": "people",
    "ble": "devices",
}
OUTPUT_LABEL = {
    "light": "Ceiling light",
    "heating": "Radiator valve",
    "speaker": "Speaker",
    "tv": "TV",
    "blind": "Blind",
    "alert": "Alert",
    "plug": "Smart plug",
    "fan": "Extractor fan",
}
OUTPUT_UNIT = {"light": "%", "heating": "°C", "speaker": "%", "tv": "%", "blind": "%"}

UK_TERRACE: dict[str, tuple[list[str], list[str]]] = {
    "hall": (["ble", "motion", "temperature", "door", "microphone"], ["light", "alert"]),
    "living": (
        ["ble", "motion", "thermal", "csi", "temperature", "humidity", "illuminance", "microphone"],
        ["light", "heating", "tv", "speaker", "blind"],
    ),
    "kitchen": (
        ["ble", "motion", "csi", "power", "temperature", "humidity", "illuminance", "microphone", "water"],
        ["light", "heating", "speaker", "alert"],
    ),
    "landing": (["motion"], ["light"]),
    "bedroom": (["ble", "motion", "thermal", "temperature", "illuminance"], ["light", "heating", "blind"]),
    "study": (["ble", "motion", "csi", "temperature", "illuminance"], ["light", "heating", "speaker"]),
    "bathroom": (["motion", "temperature", "humidity", "microphone", "water"], ["light", "heating", "fan"]),
}


def make_input(
    room: str,
    kind: str,
    *,
    existing: set[str],
    method: str | None = None,
    label: str | None = None,
    device: str | None = None,
) -> RoomInput:
    iid = _unique(f"{room}-{kind}", existing)
    return RoomInput(
        id=iid,
        room=room,
        kind=kind,  # type: ignore[arg-type]
        method=method or INPUT_METHOD.get(kind),  # type: ignore[arg-type]
        label=label or INPUT_LABEL.get(kind, kind),
        value=None,
        unit=INPUT_UNIT.get(kind),
        source=LIVE_SENSOR if device else TWIN_SENSOR,
        device=device,
    )


def make_output(room: str, kind: str, *, existing: set[str], label: str | None = None) -> RoomOutput:
    oid = _unique(f"{room}-{kind}", existing)
    return RoomOutput(
        id=oid,
        room=room,
        kind=kind,
        label=label or OUTPUT_LABEL.get(kind, kind),
        on=False,  # type: ignore[arg-type]
        level=0.0 if kind in ("light", "speaker", "tv", "blind") else None,
        target=None,
        unit=OUTPUT_UNIT.get(kind),
        mode="auto",
    )


def _unique(base: str, existing: set[str]) -> str:
    base = slug(base)
    if base not in existing:
        existing.add(base)
        return base
    n = 2
    while f"{base}-{n}" in existing:
        n += 1
    existing.add(f"{base}-{n}")
    return f"{base}-{n}"


def preset(name: str) -> tuple[list, list, list[RoomInput], list[RoomOutput]]:
    rooms = [r.model_copy(deep=True) for r in ROOMS]
    edges = [e.model_copy(deep=True) for e in EDGES]
    inputs: list[RoomInput] = []
    outputs: list[RoomOutput] = []
    if name == "uk-terrace":
        ids: set[str] = set()
        for room, (ins, outs) in UK_TERRACE.items():
            inputs += [make_input(room, k, existing=ids) for k in ins]
            outputs += [make_output(room, k, existing=ids) for k in outs]
    elif name != "bare":
        raise ValueError(f"unknown preset {name}; use bare or uk-terrace")
    return rooms, edges, inputs, outputs
