"""
v1.0-morgane.py — Morgane Ferrugo Resonance Support Module
HOLD_BAR_ACTION: "lmb" (10-stack Torment Charged Attack detonation)
Protected Windows:
  - Avoid spamming LMB during Hold E (Reality Revealed channel).
  - Q deploys persistent vine flower and auto-swaps.
"""

ID = "morgane"
NAME = "Morgane"
ALIASES = ("morgane", "morg")
ROLE = "amplify"
ELEMENT = "ferrugo"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    # 1. Channel Reality Revealed (Hold E) to stack Torment without LMB interruption
    if not router.hold_key("e", duration=0.60):
        return {"swapped_to": None}

    # 2. Detonate Torment via Charged Attack (Hold LMB) for team Resonance CRIT buff
    if not router.hold_lmb(duration=0.48):
        return {"swapped_to": None}

    # 3. Ultimate (Q) deploys off-field vine flower
    if router.tap_q(slot, gap=(0.040, 0.068)):
        auto_next = str((int(slot) % 4) + 1) if str(slot).isdigit() else next_slot
        return {"swapped_to": auto_next, "revisit_sec": 24.0}

    router.weave_attack(
        slot, duration=0.50, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.45, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 24.0}
