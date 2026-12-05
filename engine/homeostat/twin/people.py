import zlib

import numpy as np

from ..models.comfort import Clothing, Person, PreferenceSummary, PreferenceVector

LATENT_DIM = 8

TSHIRT = Clothing(label="T-shirt", clo=0.5)
HOODIE = Clothing(label="hoodie", clo=1.0)
JUMPER = Clothing(label="jumper", clo=0.8)
SHIRT = Clothing(label="shirt", clo=0.6)

_PEOPLE = [
    dict(
        id="ava",
        name="Ava",
        color="#38bdf8",
        carries=["phone", "watch"],
        clothing=TSHIRT,
        summary=PreferenceSummary(temp_c=19.0, light=0.6, volume=0.4),
        traits=["likes it cool", "T-shirt indoors all year", "early riser, cycles to work"],
        bio="Junior doctor. Up at 06:30, out on the bike by 07:45, cooks most evenings.",
        sleeps_in="bedroom",
    ),
    dict(
        id="ben",
        name="Ben",
        color="#f59e0b",
        carries=["phone"],
        clothing=SHIRT,
        summary=PreferenceSummary(temp_c=21.0, light=0.9, volume=0.7),
        traits=["loves bright light", "works from home in the study", "games in the evening"],
        bio="Software tester working from home. Gym at lunch, console and loud TV at night.",
        sleeps_in="study",
    ),
    dict(
        id="cleo",
        name="Cleo",
        color="#a78bfa",
        carries=["phone", "watch"],
        clothing=JUMPER,
        summary=PreferenceSummary(temp_c=22.0, light=0.25, volume=0.3),
        traits=["hates bright light (migraines)", "feels the cold", "PhD student, studies at home mornings"],
        bio="PhD student. Reads in the living room in the morning, at the university in the afternoon.",
        sleeps_in="bedroom",
    ),
]


def make_people(seed: int) -> list[Person]:
    out = []
    for p in _PEOPLE:
        rng = np.random.default_rng([seed, zlib.crc32(str(p["id"]).encode())])
        latent = [round(float(v), 4) for v in rng.normal(0, 0.5, LATENT_DIM)]
        summary: PreferenceSummary = p["summary"]  # type: ignore[assignment]
        out.append(
            Person(
                id=p["id"],  # type: ignore[arg-type]
                name=p["name"],  # type: ignore[arg-type]
                color=p["color"],  # type: ignore[arg-type]
                carries=p["carries"],  # type: ignore[arg-type]
                clothing=p["clothing"],  # type: ignore[arg-type]
                prefs=PreferenceVector(latent=latent, summary=summary.model_copy(), confidence=0.3, updates=[]),
                traits=p["traits"],  # type: ignore[arg-type]
                bio=p["bio"],  # type: ignore[arg-type]
                sleeps_in=p["sleeps_in"],  # type: ignore[arg-type]
            )
        )
    return out


def default_clothing(person_id: str) -> Clothing:
    for p in _PEOPLE:
        if p["id"] == person_id:
            return p["clothing"]  # type: ignore[return-value]
    return SHIRT


# Activity chains: (start "HH:MM", room, activity, posture, events). Each activity lasts until the next one.
# Events: ("appliance", id, offset_min, duration_min) | ("water", fixture, offset_min, duration_min)
#         | ("sound", sound, offset_min)
Step = tuple[str, str, str, str, list[tuple]]

CHAINS: dict[str, list[Step]] = {
    "ava": [
        ("00:00", "bedroom", "sleeping", "lying", []),
        ("06:30", "bathroom", "showering", "standing", [("appliance", "shower", 1, 8), ("water", "toilet", 0, 1)]),
        ("06:45", "bedroom", "dressing", "standing", [("appliance", "hairdryer", 2, 5)]),
        (
            "07:00",
            "kitchen",
            "making breakfast",
            "standing",
            [("appliance", "kettle", 0, 3), ("appliance", "toaster", 2, 3), ("water", "kitchen_tap", 0, 1)],
        ),
        ("07:20", "kitchen", "eating", "sitting", []),
        ("07:40", "hall", "leaving", "standing", [("sound", "door_slam", 4)]),
        ("07:45", "away", "at work", "standing", []),
        ("17:45", "hall", "arriving", "standing", [("sound", "door_slam", 0)]),
        ("17:50", "kitchen", "cooking", "standing", [("appliance", "hob", 5, 30), ("water", "kitchen_tap", 2, 2)]),
        ("18:40", "kitchen", "eating", "sitting", []),
        ("19:10", "living", "relaxing", "sitting", []),
        ("21:00", "kitchen", "making tea", "standing", [("appliance", "kettle", 0, 3), ("water", "kitchen_tap", 0, 1)]),
        ("21:10", "living", "reading", "sitting", []),
        ("22:30", "bathroom", "brushing teeth", "standing", [("water", "basin", 0, 2), ("water", "toilet", 3, 1)]),
        ("22:45", "bedroom", "sleeping", "lying", []),
    ],
    "ben": [
        ("00:00", "study", "sleeping", "lying", []),
        ("07:20", "bathroom", "showering", "standing", [("appliance", "shower", 1, 10)]),
        (
            "07:35",
            "kitchen",
            "making breakfast",
            "standing",
            [("appliance", "kettle", 0, 3), ("appliance", "microwave", 4, 2), ("water", "kitchen_tap", 0, 1)],
        ),
        ("07:55", "study", "working", "sitting", [("appliance", "laptop", 0, 225)]),
        ("11:40", "kitchen", "making coffee", "standing", [("appliance", "kettle", 0, 3)]),
        ("11:50", "study", "working", "sitting", []),
        ("12:10", "hall", "leaving", "standing", [("sound", "door_slam", 3)]),
        ("12:15", "away", "at the gym", "standing", []),
        ("13:30", "hall", "arriving", "standing", [("sound", "door_slam", 0)]),
        ("13:35", "kitchen", "lunch", "standing", [("appliance", "microwave", 2, 3)]),
        ("14:00", "study", "working", "sitting", [("appliance", "laptop", 0, 240)]),
        ("18:00", "kitchen", "snack", "standing", [("water", "kitchen_tap", 1, 1)]),
        ("18:15", "study", "working", "sitting", []),
        ("19:00", "kitchen", "loading dishwasher", "standing", [("appliance", "dishwasher", 10, 120)]),
        ("19:15", "living", "gaming", "sitting", [("appliance", "tv", 0, 225), ("appliance", "console", 0, 225)]),
        ("23:00", "bathroom", "brushing teeth", "standing", [("water", "basin", 0, 2)]),
        ("23:10", "study", "sleeping", "lying", []),
    ],
    "cleo": [
        ("00:00", "bedroom", "sleeping", "lying", []),
        ("07:05", "bathroom", "showering", "standing", [("appliance", "shower", 1, 9)]),
        ("07:20", "bedroom", "dressing", "standing", []),
        (
            "07:40",
            "kitchen",
            "making breakfast",
            "standing",
            [("appliance", "kettle", 0, 3), ("water", "kitchen_tap", 0, 1)],
        ),
        ("08:00", "living", "studying", "sitting", []),
        ("10:30", "kitchen", "making tea", "standing", [("appliance", "kettle", 0, 3)]),
        ("10:40", "living", "studying", "sitting", []),
        ("11:40", "hall", "leaving", "standing", [("sound", "door_slam", 4)]),
        ("11:45", "away", "at university", "standing", []),
        ("17:30", "hall", "arriving", "standing", [("sound", "door_slam", 0)]),
        ("17:35", "bedroom", "changing", "standing", []),
        ("17:50", "kitchen", "making tea", "standing", [("appliance", "kettle", 0, 3)]),
        ("18:00", "living", "relaxing", "sitting", []),
        (
            "19:30",
            "kitchen",
            "cooking",
            "standing",
            [("appliance", "hob", 0, 25), ("appliance", "washing_machine", 28, 120), ("water", "kitchen_tap", 1, 2)],
        ),
        ("20:00", "kitchen", "eating", "sitting", []),
        ("20:20", "living", "watching TV", "sitting", []),
        ("22:00", "bathroom", "brushing teeth", "standing", [("water", "basin", 0, 2), ("water", "toilet", 3, 1)]),
        ("22:15", "bedroom", "sleeping", "lying", []),
    ],
}
