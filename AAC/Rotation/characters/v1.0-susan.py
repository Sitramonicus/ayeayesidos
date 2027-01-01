"""
v1.0-susan.py — Susan Gravitas Support Module
HOLD_BAR_ACTION: "lmb" (Silvered Missive pull at full Joint Delivery)
Protected Windows:
  - Hit-counted combo: 4x Basic -> E (Multi-Line Delivery) -> 1x Basic -> Hold E -> Hold LMB -> Q.
"""

ID = "susan"
NAME = "Susan"
ALIASES = ("susan",)
ROLE = "amplify"
ELEMENT = "gravitas"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    if not router.basic_chain(hits=4):
        return {"swapped_to": None}
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.028, 0.048)):
        return {"swapped_to": None}
    if not router.basic_chain(hits=1):
        return {"swapped_to": None}
    if not router.hold_key("e", duration=0.46):
        return {"swapped_to": None}
    if not router.hold_lmb(duration=0.46):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.028, 0.048))
    return {"swapped_to": None, "revisit_sec": 24.0}
