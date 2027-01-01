"""
v1.1-tinsley.py — Tinsley Alba Skill Breaker Module
HOLD_BAR_ACTION: "lmb" (Multi-Alloy Heavy Shot)
Protected Windows:
  - Avoid spamming E during Basic/Charged chains (prevents premature Artillery Form toggle).
  - Quick-swaps directly into Main DPS mid-Heavy Shot animation.
"""

ID = "tinsley"
NAME = "Tinsley"
ALIASES = ("tinsley", "tins")
ROLE = "breaker"
ELEMENT = "alba"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    dps_slot = state.get("dps_slot") or next_slot

    if not router.basic_chain(hits=3):
        return {"swapped_to": None}
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.035, 0.055)):
        return {"swapped_to": None}

    # Fire Triple Steel Shot in Artillery Form & detonate Piercing Gaze (Q)
    if not router.weave_attack(
        slot, duration=0.55, allow_e=False, allow_f=True, allow_q=True,
        hold_bar_action="lmb", hold_dur=0.40, stop_on_orb=False,
    ):
        return {"swapped_to": None}

    if dps_slot and str(dps_slot) != str(slot):
        if router.hold_lmb_across_swap(dps_slot, charge_sec=0.38, post_swap_hold_sec=0.12):
            return {"swapped_to": str(dps_slot), "revisit_sec": 11.0}
    else:
        router.hold_lmb(duration=0.48)

    return {"swapped_to": None, "revisit_sec": 11.0}
