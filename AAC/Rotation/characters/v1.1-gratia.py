"""
v1.1-gratia.py — Gratia Glacies Sustain Shielder Module
HOLD_BAR_ACTION: "lmb" (Lv.2 Charged Attack -> 4th Basic shortcut)
Protected Windows:
  - Avoid spamming E before the 5th Basic strike (5th strike + E quick-casts Flowing Shield).
"""

ID = "gratia"
NAME = "Gratia"
ALIASES = ("gratia", "grat")
ROLE = "sustain"
ELEMENT = "glacies"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    # 5-hit Basic chain -> E quick-casts Flowing Shield on 5th hit
    if not router.basic_chain(hits=5):
        return {"swapped_to": None}
    if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.030, 0.050)):
        return {"swapped_to": None}
    if not router.hold_lmb(duration=0.46):
        return {"swapped_to": None}
    router.tap_q(slot, gap=(0.028, 0.048))
    router.weave_attack(
        slot, duration=0.55, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.44, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 36.0}
