"""
v1.0-feys.py — Feys Gravitas Sustain Healer Module
HOLD_BAR_ACTION: "lmb" (Stress Relief Slam)
"""

ID = "feys"
NAME = "Feys"
ALIASES = ("feys",)
ROLE = "sustain"
ELEMENT = "gravitas"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.030, 0.050)):
        return {"swapped_to": None}
    if not router.hold_lmb(duration=0.46):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.028, 0.048))
    router.weave_attack(
        slot, duration=0.60, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.44, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 36.0}
