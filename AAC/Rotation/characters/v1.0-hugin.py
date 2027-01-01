"""
v1.0-hugin.py — Detective (Hugin) Gravitas Skill Striker DPS Module
HOLD_BAR_ACTION: "e" (100 Gravity Overdrive -> Piercing Shot)
"""

ID = "hugin"
NAME = "Detective (Hugin)"
ALIASES = ("hugin", "detective_hugin")
ROLE = "dps"
ELEMENT = "gravitas"
HOLD_BAR_ACTION = "e"


def run_turn(router, state, slot, next_slot, sct, box):
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.030, 0.050)):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.028, 0.048))

    router.weave_attack(
        slot, duration=3.5, allow_e=False, allow_f=True, allow_q=True,
        hold_bar_action="e", hold_dur=0.60, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 0.0}
