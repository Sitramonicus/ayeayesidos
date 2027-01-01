"""
v1.0-gucia.py — Gucia Alba Support Module
HOLD_BAR_ACTION: "e" (Intellectual Zeal -> Hold E Metaphysical Inquiry)
"""

ID = "gucia"
NAME = "Gucia"
ALIASES = ("gucia",)
ROLE = "amplify"
ELEMENT = "alba"
HOLD_BAR_ACTION = "e"


def run_turn(router, state, slot, next_slot, sct, box):
    if not router.weave_attack(
        slot, duration=0.80, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="e", hold_dur=0.52, stop_on_orb=False,
    ):
        return {"swapped_to": None}
    if not router.hold_key("e", duration=0.52, active_lmb=True):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.028, 0.048))
    return {"swapped_to": None, "revisit_sec": 22.0}
