#!/usr/bin/env python3
"""Dog animation data: 25 clips (12 base, 13 overlay) and 11 combinations.

Channels: body, legs(fl fr bl br), tail, head, ears, eyes, mouth, fx.
"""

from __future__ import annotations

import sys
from math import cos, pi, sin
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from sdf_core import gait, mirror_frame, mix  # noqa: E402

# ---- named head rotations (pitch, yaw, roll); face parts are rendered for every pose ----
HEAD = {
    "front": (0, 0, 0),
    "down": (-14, 0, 0),
    "sniff": (-38, 0, 0),
    "up": (18, 0, 0),
    "high": (36, 0, 0),
    "look_l": (0, -38, 0),
    "look_r": (0, 38, 0),
    "tilt_l": (0, 0, -20),
    "tilt_r": (0, 0, 20),
}
HO = (6.5, 0, 10.5)  # head pivot relative to the neck anchor
FEET = {"fl": (6.5, -4.6, 0), "fr": (4.2, 4.6, 0), "bl": (-13.2, -4.3, 0), "br": (-11.2, 4.3, 0)}
STAND = {"f": -3, "r": 0, "z": 18, "pitch": 0, "roll": 0, "yaw": 0}
SIT = {"f": -5, "r": 0, "z": 12.5, "pitch": 46, "roll": 0, "yaw": 0}
SIT_FEET = {"fl": (4.4, -4, 0), "fr": (3.4, 4, 0), "bl": (-1.5, -7.6, 0), "br": (-1.5, 7.6, 0)}
LIE = {"f": -4, "r": 0, "z": 8.2, "pitch": 5, "roll": 0, "yaw": 0}
LIE_FEET = {"fl": (12.5, -4.8, 0), "fr": (11, 4.8, 0), "bl": (-4, -8.4, 0), "br": (-4, 8.4, 0)}
BOW = {"f": -5, "r": 0, "z": 14.2, "pitch": -25, "roll": 0, "yaw": 0}
BOW_FEET = {"fl": (12.5, -4.8, 0), "fr": (11.5, 4.8, 0), "bl": FEET["bl"], "br": FEET["br"]}


def H(pose: str = "front", f: float = 0, r: float = 0, z: float = 0):
    return pose, (HO[0] + f, HO[1] + r, HO[2] + z)


def base(body, feet, head=None, tail=(0, 1, 0), ears="rest", eyes="open", mouth="closed", fx=None):
    return {"body": body, "legs": feet, "head": head or H(), "tail": tail, "ears": ears, "eyes": eyes, "mouth": mouth, "fx": fx}


def mirrored(fr):
    return mirror_frame(fr)


CLIPS: dict[str, dict] = {}


def clip(name, frames, ms, loop=True, kind="base", base_on=None, z=None, mirror=()):
    ms_list = ms if isinstance(ms, list) else [ms] * len(frames)
    assert len(ms_list) == len(frames), name
    CLIPS[name] = {
        "frames": frames,
        "ms": ms_list,
        "loop": loop,
        "kind": kind,
        "base_on": base_on,
        "z": z or {},
        "mirror": mirror,
    }


# ---- base clips: drive every channel ----
def breathe(body, feet, head=(0, 0, 0), dz=0.9, **kw):
    out = []
    for i, b in enumerate((0, 0, 1, 1, 1, 0)):
        h = (0, 1, 1, 1, 0, 0)[i]
        out.append(
            base(
                {**body, "z": body["z"] - b * dz},
                feet,
                H("front", *head[:2], head[2] - h * 0.4),
                (0, 1, 0) if i < 3 else (5, 1, 4),
                eyes="closed" if i == 4 and not kw.get("eyes") else "open",
            )
        )
    return out


BMS = [260, 200, 260, 260, 110, 200]
clip("idle", breathe(STAND, FEET), BMS)
clip("sit_idle", breathe(SIT, SIT_FEET, dz=0.8), BMS)
clip("lie_idle", breathe(LIE, LIE_FEET, dz=0.7), BMS)


def walk(i, n=8):
    t = i / n
    feet = {}
    for k, off in {"bl": 0, "fl": 0.25, "br": 0.5, "fr": 0.75}.items():
        df, z = gait(t + off, 0.6, 4.6, 4.6, 3.8)
        feet[k] = ((5.2 if k[0] == "f" else -12) + df, FEET[k][1] * 0.92, z)
    bob = cos(4 * pi * t)
    return base(
        {**STAND, "z": 18 + 0.8 * bob, "roll": 3 * round(sin(2 * pi * t))},
        feet,
        H(z=-0.7 * bob, f=0.4 * bob),
        (10 * round(sin(2 * pi * t), 1), 1, 0),
        ears="rest" if bob <= 0 else "out_s",
    )


clip("walk", [walk(i) for i in range(8)], 90)


def run(i, n=6):
    t = i / n
    feet = {}
    for k, off in {"bl": 0, "br": 0.10, "fl": 0.48, "fr": 0.58}.items():
        df, z = gait(t + off, 0.42, 8, 6.8, 5.5)
        feet[k] = ((5 if k[0] == "f" else -11) + df, FEET[k][1] * 0.85, z)
    s, c = sin(2 * pi * t), cos(2 * pi * t)
    return base(
        {**STAND, "z": 18.5 - 1.8 * c, "pitch": 9 * round(s, 1)},
        feet,
        H("front" if s >= -0.2 else "down", f=1 + s, z=-1.5 - s),
        (0, 0.72, -10 + 8 * s),
        ears=["back", "out", "out", "back", "rest", "rest"][i],
    )


clip("run", [run(i) for i in range(6)], 70)


def _to(b, ft, ts, **k):
    return [base(mix(STAND, b, t), mix(FEET, ft, t), **k) for t in ts]


clip("sit", _to(SIT, SIT_FEET, (0, 0.35, 0.8, 1.06, 1)), [90, 80, 80, 90, 200], loop=False)
clip(
    "lie",
    _to(SIT, SIT_FEET, (0.3, 0.9)) + [base(mix(SIT, LIE, t), mix(SIT_FEET, LIE_FEET, t)) for t in (0.5, 0.9, 1)],
    [90, 110, 100, 100, 200],
    loop=False,
)


def sleep(i):
    b = (0, 1, 1, 0)[i]
    return base(
        {**LIE, "f": -3, "z": 7.8 - 0.9 * b},
        LIE_FEET,
        H("down", 3, 0, -8.6 + 0.9 * b),
        (85, 1.1, 0),
        eyes="closed",
        fx=(None, "z1", "z2", "z2")[i],
    )


clip("sleep", [sleep(i) for i in range(4)], [450, 500, 500, 450])


def shake(i):
    s = (0, 1, -1, 1, -1, 1, -1, 0)[i]
    return base(
        {**STAND, "z": 17, "roll": 15 * s},
        mix(FEET, {k: (v[0], v[1] * 1.35, 0) for k, v in FEET.items()}, 1),
        H(("down", "tilt_l", "tilt_r")[s], 0, -1.5 * s, -2),
        (-28 * s, 1, 0),
        ears="wide" if s else "out",
        eyes="closed",
        fx=(None, "drops1", "drops2")[abs(s) * (1 + i % 2)],
    )


clip("shake", [shake(i) for i in range(8)], [120] + [60] * 6 + [140])


def scratch(i):
    s = (0, 1, 0, -1)[i]
    return base(
        {**SIT, "roll": -7, "z": 12.5},
        {**SIT_FEET, "br": (-0.5 + 1.6 * s, 13, 15.5 + 2.4 * s)},
        H("tilt_r", -2, 2, -3 + 0.5 * s),
        (0, 1, -10),
        ears="rest" if s < 1 else "out",
        eyes="happy",
    )


clip(
    "scratch",
    [scratch(i) for i in range(4)],
    60,
    z={
        "S": {"br": "neck"},
        "SE": {"br": "ear_r"},
        "E": {"br": "ear_r"},
        "NE": {"br": "ear_r"},
        "N": {"br": "ear_r"},
        "SW": {"bl": "ear_l"},
        "W": {"bl": "ear_l"},
        "NW": {"bl": "ear_l"},
    },
    mirror=("SW", "W", "NW"),
)


def bow(t, **k):
    return base(
        mix(STAND, BOW, t),
        mix(FEET, BOW_FEET, t),
        H("up" if t > 0.6 else "down" if t else "front", 1.5 * t, 0, -4.5 * t),
        (0, 1 - 0.15 * t, 14 * t),
        eyes="closed" if t > 0.6 else "open",
        **k,
    )


clip("stretch", [bow(0), bow(0.45), bow(0.9), bow(1.05), bow(1), bow(0.5)], [200, 110, 120, 420, 420, 140])

AIR = {k: (v[0] + (3.5 if k[0] == "f" else -3.5), v[1], 9.5) for k, v in FEET.items()}
jump_f = [
    base({**STAND, "z": 14}, FEET, H("down", z=-1), ears="rest"),
    base({**STAND, "z": 20, "pitch": 16}, {**FEET, "fl": (9, -4.6, 9), "fr": (8, 4.6, 8)}, H("up"), (0, 0.8, -15), ears="rest"),
    base({**STAND, "z": 24.5}, AIR, H(), ears="out"),
    base({**STAND, "z": 23.5, "pitch": -6}, AIR, H(), (0, 1, 10), ears="wide"),
    base({**STAND, "z": 20, "pitch": -10}, {**FEET, "bl": (-14, -4.3, 7), "br": (-13, 4.3, 7)}, H("down"), (0, 1, 15), ears="wide"),
    base({**STAND, "z": 14.5}, FEET, H("down", z=-1.5), ears="rest"),
    base(STAND, FEET),
]
clip("jump", jump_f, [130, 70, 90, 90, 70, 100, 160])


# ---- overlay clips: drive only the channels they need ----
def ov(name, frames, ms, on="idle", **k):
    clip(name, frames, ms, kind="overlay", base_on=on, **k)


ov("wag", [{"tail": (s, 1, 0)} for s in (0, 26, 42, 26, 0, -26, -42, -26)], 50)
ov("blink", [{"eyes": e} for e in ("open", "half", "closed", "half")], [1400, 50, 90, 50])
ov("happy", [{"eyes": "happy"}], [600])
ov("pant", [{"mouth": "pant"}, {"mouth": "pant2"}], 130)
ov("smile", [{"mouth": "pant", "eyes": "happy"}, {"mouth": "pant2", "eyes": "happy"}], 170)
ov("lick", [{"mouth": m} for m in ("closed", "smile", "lick", "pant", "lick", "closed")], [500, 70, 90, 110, 90, 90])
ov("ear_twitch", [{"ears": e} for e in ("rest", "fwd", "perk", "rest", "perk")], [900, 60, 80, 60, 90])
ov(
    "sniff",
    [
        {"head": H("sniff", 2.5 + f, r, -18.5 + z), "ears": "fwd", "eyes": "half", "mouth": "closed"}
        for f, r, z in ((0, 0, 0), (0.9, 0, 0.9), (0, 1.5, 0), (0.9, 1.5, 0.9), (0, -1.5, 0), (0.9, -1.5, 0.9))
    ],
    100,
)
ov(
    "bark",
    [
        {"head": H(p, f, 0, z), "ears": e, "mouth": m, "eyes": "open", "fx": x}
        for p, f, z, e, m, x in (
            ("down", -1.5, -1, "rest", "closed", None),
            ("up", 0.8, 1, "back", "bark", "bark1"),
            ("up", 0.4, 1, "out", "bark", "bark2"),
            ("front", 0, 0, "rest", "smile", None),
        )
    ],
    [130, 70, 90, 150],
)
ov(
    "yawn",
    [
        {"head": H(p, f, 0, z), "ears": e, "mouth": m, "eyes": y}
        for p, f, z, e, m, y in (
            ("front", 0, 0, "rest", "closed", "open"),
            ("down", -0.5, -1, "rest", "smile", "half"),
            ("up", 0, 0, "rest", "bark", "closed"),
            ("high", -0.5, 0.5, "back", "yawn", "closed"),
            ("high", -1, 1, "back", "yawn", "closed"),
            ("up", 0, 0, "rest", "bark", "closed"),
            ("front", 0, 0, "rest", "lick", "half"),
        )
    ],
    [300, 160, 120, 360, 360, 120, 180],
)
ov("look", [{"head": H(p)} for p in ("front", "look_l", "front", "look_r")], [240, 520, 140, 520])
ov(
    "tilt",
    [
        {"head": H(p, 0, r), "ears": e}
        for p, r, e in (("front", 0, "rest"), ("tilt_l", -1, "perk"), ("front", 0, "rest"), ("tilt_r", 1, "perk"))
    ],
    [220, 700, 120, 700],
)
ov(
    "paw",
    [
        {"legs": {"fr": p}}
        for p in ((3.4, 4, 0), (9, 4.5, 7), (11, 4.5, 13), (11.5, 4.5, 10.5), (11, 4.5, 13), (9, 4.5, 7))
    ],
    [260, 90, 170, 140, 260, 90],
    on="sit_idle",
)

# ---- combinations ----
COMBOS = {
    "happy_walk": ["walk", "pant", "wag"],
    "sniff_walk": ["walk", "sniff", "wag"],
    "happy_run": ["run", "pant"],
    "sit_happy": ["sit_idle", "smile", "wag"],
    "sit_bark": ["sit_idle", "bark"],
    "sit_yawn": ["sit_idle", "yawn"],
    "give_paw": ["sit_idle", "paw", "pant", "wag"],
    "sit_tilt": ["sit_idle", "tilt"],
    "lie_pant": ["lie_idle", "pant", "wag"],
    "play_bow": ["stretch", {"clip": "bark", "only": ["mouth"]}, {"clip": "blink", "only": ["eyes"]}, "wag"],
    "stretch_yawn": ["stretch", {"clip": "yawn", "only": ["mouth"]}],
}
