from dataclasses import dataclass

MOVING = {"walking", "moving", "arriving", "leaving", "placed by user"}
HOUSEWORK = {"cooking", "loading dishwasher", "making tea", "making coffee", "snack", "lunch", "cleaning", "washing up"}
CARE = {"brushing teeth", "dressing", "changing", "showering"}
TRANSITIONS = {"sitting": "sit_down", "lying": "lie_down", "standing": "stand_up"}


@dataclass(frozen=True)
class Splice:
    family: str
    activity: str
    presence: tuple[str, str] | None
    reason: str


def steady(activity: str | None, posture: str | None) -> Splice:
    if activity is None:
        return Splice("wallhack", "empty", None, "room empty: empty-room recording")
    a = activity.lower()
    if posture == "fallen":
        return Splice("ntufi", "fall", ("wallhack", "walking_waving"), "fallen posture: fall recording")
    if a in MOVING:
        return Splice("ntufi", "walk", ("wallhack", "walking"), f"{a}: walking recording")
    if posture in ("sitting", "lying"):
        return Splice("intel", "sitting", None, f"{a} ({posture}): still-person recording (seated subject)")
    if a == "loading dishwasher":
        return Splice(
            "mmfi", "picking up things", ("wallhack", "walking_waving"), f"{a}: MM-Fi 'picking up things' (pose model)"
        )
    if a in HOUSEWORK:
        return Splice("ntufi", "clean", ("wallhack", "walking_waving"), f"{a}: nearest class 'clean'")
    if a in CARE:
        return Splice(
            "mmfi",
            "raising hand (left)",
            ("wallhack", "walking_waving"),
            f"{a}: MM-Fi 'raising hand' (arm motion, pose model)",
        )
    return Splice("intel", "sitting", None, f"{a} (standing still): still-person recording")


def transition(prev_posture: str | None, posture: str | None) -> Splice | None:
    if prev_posture is None or posture is None or prev_posture == posture:
        return None
    if posture == "fallen":
        return Splice("ntufi", "fall", ("wallhack", "walking_waving"), f"{prev_posture} -> fallen: fall recording")
    act = TRANSITIONS.get(posture)
    if act is None:
        return None
    return Splice(
        "uthar", act, ("wallhack", "walking"), f"{prev_posture} -> {posture}: '{act.replace('_', ' ')}' recording"
    )
