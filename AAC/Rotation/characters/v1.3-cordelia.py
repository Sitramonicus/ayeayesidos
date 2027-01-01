"""
v1.3-cordelia.py — Cordelia Ignis Skill Breaker Module
HOLD_BAR_ACTION: "lmb" (Charged Attack at 40/80 Chainsaw Speed)
Protected Windows:
  - Avoid spamming LMB or E during her Lesson Served ride (cancels ride early).
  - Clean E -> 3x Basic -> Hold LMB -> Q -> brief LMB+F weave -> hand off to Main DPS.
"""

ID = "cordelia"
NAME = "Cordelia"
ALIASES = ("cordelia", "cord")
ROLE = "breaker"
ELEMENT = "ignis"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.028, 0.048)):
        return {"swapped_to": None}
    if not router.basic_chain(hits=3):
        return {"swapped_to": None}
    if not router.hold_lmb(duration=0.45):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.028, 0.048))
    router.weave_attack(
        slot, duration=0.60, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.42, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 11.0}
