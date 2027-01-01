"""
v1.0-grimm.py — Grimm Fulmen Support Module
HOLD_BAR_ACTION: "lmb" (3 Camera Batteries focus shot)
"""

ID = "grimm"
NAME = "Grimm"
ALIASES = ("grimm",)
ROLE = "amplify"
ELEMENT = "fulmen"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.030, 0.050)):
        return {"swapped_to": None}
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.030, 0.050)):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.030, 0.050))
    if not router.hold_lmb(duration=0.46):
        return {"swapped_to": None}
    router.tap_key("e", hold=(0.024, 0.038), gap=(0.025, 0.045))
    return {"swapped_to": None, "revisit_sec": 22.0}
