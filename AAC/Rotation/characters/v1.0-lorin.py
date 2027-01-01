"""
v1.0-lorin.py — Lorin Fulmen Resonance Breaker Module
HOLD_BAR_ACTION: "e" (2 Combat Instinct stacks -> Silverfist Wallop)
"""

ID = "lorin"
NAME = "Lorin"
ALIASES = ("lorin",)
ROLE = "breaker"
ELEMENT = "fulmen"
HOLD_BAR_ACTION = "e"


def run_turn(router, state, slot, next_slot, sct, box):
    # 1. Build Street Smarts via Basic -> Tap E -> Q -> Hold E (Silverfist Wallop) -> Shift (Sway)
    if not router.basic_chain(hits=4):
        return {"swapped_to": None}
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.030, 0.050)):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.028, 0.048))

    if not router.hold_key("e", duration=0.55, active_lmb=True):
        return {"swapped_to": None}
    router.tap_key("shift", hold=(0.022, 0.036), gap=(0.020, 0.035))

    router.weave_attack(
        slot, duration=0.80, allow_e=True, allow_f=True, allow_q=False,
        hold_bar_action="e", hold_dur=0.55, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 11.0}
