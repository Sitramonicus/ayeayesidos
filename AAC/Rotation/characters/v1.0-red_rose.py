"""
v1.0-red_rose.py — Red Rose Ignis Universal Support Module
HOLD_BAR_ACTION: "lmb" (Crimson Bloom)
"""

ID = "red_rose"
NAME = "Red Rose"
ALIASES = ("red_rose", "red rose", "rose")
ROLE = "amplify"
ELEMENT = "ignis"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.030, 0.050)):
        return {"swapped_to": None}
    if not router.hold_lmb(duration=0.48):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.030, 0.052))
    router.weave_attack(
        slot, duration=0.55, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.44, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 22.0}
