"""
v1.0-bentham.py — Bentham Glacies Resonance Striker DPS Module
HOLD_BAR_ACTION: "lmb" (Hold LMB inside Contractual Circle to burn 6 Liquid Assets)
"""

ID = "bentham"
NAME = "Bentham"
ALIASES = ("bentham", "bent")
ROLE = "dps"
ELEMENT = "glacies"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    # 1. Build Liquid Assets with LMB + E + F weave
    if not router.weave_attack(
        slot, duration=1.4, allow_e=True, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.50, stop_on_orb=False,
    ):
        return {"swapped_to": None}

    # 2. Hold Dodge (Shift) to open Contractual Circle -> Hold LMB multi-strike -> Q
    if not router.hold_key("shift", duration=0.45):
        return {"swapped_to": None}
    if not router.hold_lmb(duration=0.65):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.030, 0.052))

    router.weave_attack(
        slot, duration=1.6, allow_e=True, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.55, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 0.0}
