"""
v1.0-munin.py — Detective (Munin) Gravitas Skill Striker DPS Module
HOLD_BAR_ACTION: "e" (100 Gravity Overdrive -> Piercing Shot)
"""

ID = "munin"
NAME = "Detective (Munin)"
ALIASES = ("munin", "detective", "detective_munin")
ROLE = "dps"
ELEMENT = "gravitas"
HOLD_BAR_ACTION = "e"


def run_turn(router, state, slot, next_slot, sct, box):
    # 1. Deploy Gravity Field (E) + Ultimate (Q)
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.030, 0.050)):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.028, 0.048))

    # 2. Continuous LMB + F weave; HoldBarWatcher triggers Hold E (Gravity Overdrive) when full
    router.weave_attack(
        slot, duration=3.5, allow_e=False, allow_f=True, allow_q=True,
        hold_bar_action="e", hold_dur=0.60, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 0.0}
