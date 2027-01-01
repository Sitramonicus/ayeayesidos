"""
v1.0-skink.py — Skink Radiatio Support Module
HOLD_BAR_ACTION: "e" (6 Short Darts -> Hold E Chilling Malice barrage)
"""

ID = "skink"
NAME = "Skink"
ALIASES = ("skink",)
ROLE = "amplify"
ELEMENT = "radiatio"
HOLD_BAR_ACTION = "e"


def run_turn(router, state, slot, next_slot, sct, box):
    router.tap_q(slot, gap=(0.025, 0.045))
    if not router.hold_key("e", duration=0.48, active_lmb=True):
        return {"swapped_to": None}
    router.weave_attack(
        slot, duration=0.45, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="e", hold_dur=0.45, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 20.0}
