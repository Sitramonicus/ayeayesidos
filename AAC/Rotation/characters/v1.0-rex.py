"""
v1.0-rex.py — Rex Fulmen Resonance Striker DPS Module
HOLD_BAR_ACTION: "lmb"
Protected Windows:
  - Avoid spamming LMB during his E -> E -> E chain (Dual Truncheons -> Extended Truncheon -> Nunchucks Law),
    as LMB mid-chain branches into Whirling Strike and breaks the E chain.
  - Exhausts 120 Rage with E -> E -> E before casting Q (which refills Rage).
"""

ID = "rex"
NAME = "Rex"
ALIASES = ("rex",)
ROLE = "dps"
ELEMENT = "fulmen"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    # 1. Build 120 Rage with Basic + F weave (no E spam yet)
    if not router.weave_attack(
        slot, duration=0.95, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.45, stop_on_orb=False,
    ):
        return {"swapped_to": None}

    # 2. Protected E -> E -> E chain (60 + 60 Rage -> Nunchucks Law; NO LMB mid-chain)
    for _ in range(3):
        if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.14, 0.20)):
            return {"swapped_to": None}

    # 3. Ultimate (Q) refills 120 Rage -> repeat protected E -> E -> E chain
    if router.tap_q(slot, gap=(0.045, 0.075)):
        for _ in range(3):
            if not router.tap_key("e", hold=(0.024, 0.038), gap=(0.14, 0.20)):
                break

    router.weave_attack(
        slot, duration=1.2, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.45, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 0.0}
