"""
v1.3-captain_kaboom.py — Captain Kaboom Radiatio Skill Breaker Module
HOLD_BAR_ACTION: "lmb" (90 Pressure -> Twist and Dust / Faulty Part Removal)
Quirk:
  - Level 3 Charged Attack holds LMB continuously *through* the swap key into Main DPS
    so her spinning attack finishes off-field while Cinderella enters immediately.
"""

ID = "captain_kaboom"
NAME = "Captain Kaboom"
ALIASES = ("captain_kaboom", "captain kaboom", "kaboom", "ck")
ROLE = "breaker"
ELEMENT = "radiatio"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    dps_slot = state.get("dps_slot") or next_slot

    # 1. Build Pressure with NP3-speed LMB + F weave (HoldBarWatcher triggers Hold LMB if ready)
    if not router.weave_attack(
        slot, duration=0.65, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.44, stop_on_orb=True,
    ):
        return {"swapped_to": None}

    # 2. Skill (E, Maximum Current) + Ultimate (Q, Clockwork Bear)
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.028, 0.045)):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.028, 0.048))

    # 3. 2 quick Basics -> Hold LMB continuously *through* swap into Main DPS
    if not router.basic_chain(hits=2):
        return {"swapped_to": None}

    if dps_slot and str(dps_slot) != str(slot):
        if router.hold_lmb_across_swap(dps_slot, charge_sec=0.35, post_swap_hold_sec=0.14):
            return {"swapped_to": str(dps_slot), "revisit_sec": 11.0}
    else:
        router.hold_lmb(duration=0.46)

    return {"swapped_to": None, "revisit_sec": 11.0}
