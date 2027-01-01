"""
v1.0-argos.py — Argos Glacies Support Module
HOLD_BAR_ACTION: "lmb"
Rotation: Basic Chain -> E -> Q (10s Tipsy) -> E (Brimming Champagne, spends Bubbles)
"""

ID = "argos"
NAME = "Argos"
ALIASES = ("argos",)
ROLE = "amplify"
ELEMENT = "glacies"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    if not router.basic_chain(hits=3):
        return {"swapped_to": None}
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.028, 0.048)):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.035, 0.060))
    # Brimming Champagne during Tipsy
    router.tap_key("e", hold=(0.024, 0.038), gap=(0.025, 0.042))
    router.weave_attack(
        slot, duration=0.65, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.45, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 22.0}
