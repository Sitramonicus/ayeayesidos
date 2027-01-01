"""
v1.4-cinderella.py — Cinderella (Ashley) Ignis Striker DPS Module
HOLD_BAR_ACTION: "lmb" (120 Overheat -> Enhanced Charged Attack)
Protected Windows:
  - Strict 12.2s Q-lockout during Quenched State (never press Q early).
  - Disables Yellow Orb interrupts during her 12s Quenched burst so she stays on field,
    then re-enables Yellow Orb interrupts during Q-locked downtime to yield cleanly.
"""

import time

ID = "cinderella"
NAME = "Cinderella (Ashley)"
ALIASES = ("cinderella", "ashley", "cind", "ash")
ROLE = "dps"
ELEMENT = "ignis"
HOLD_BAR_ACTION = "lmb"


def run_turn(router, state, slot, next_slot, sct, box):
    prev_orb_int = router.orb_interrupt_enabled
    try:
        # 1. Build Vengeful Flame with NP3-speed LMB + F weave (allow orb swap if Q locked)
        router.orb_interrupt_enabled = router.is_q_locked(slot)
        if not router.weave_attack(
            slot, duration=0.80, allow_e=False, allow_f=True, allow_q=False,
            hold_bar_action="lmb", hold_dur=0.45, stop_on_orb=router.is_q_locked(slot),
        ):
            return {"swapped_to": None}

        # 2. Re-Smelt (Hold E) to convert Vengeful Flame -> Overheat (no LMB spam during channel)
        router.orb_interrupt_enabled = False
        if not router.hold_key("e", duration=0.52):
            return {"swapped_to": None}

        # 3. Spend 120 Overheat via Enhanced Charged Attack (Hold LMB)
        if not router.hold_lmb(duration=0.45):
            return {"swapped_to": None}

        # 4. Cast Q (Carriage of Conflagration) & enforce 12.2s Q-lockout
        if router.tap_q(slot):
            router.lock_q(slot, 12.2)
            quenched_end = time.monotonic() + 11.6
            while time.monotonic() < quenched_end and not router.aborted():
                if not router.weave_attack(
                    slot, duration=2.2, allow_e=True, allow_f=True, allow_q=False,
                    hold_bar_action="lmb", hold_dur=0.44, stop_on_orb=False,
                ):
                    break
                if not router.hold_lmb(duration=0.44):
                    break
            router.orb_interrupt_enabled = True
            router.weave_attack(
                slot, duration=0.55, allow_e=True, allow_f=True, allow_q=False,
                hold_bar_action="lmb", hold_dur=0.40, stop_on_orb=True,
            )
        else:
            # Q locked / cooldown: continuous NP3-style weave until Yellow Orb yields
            router.orb_interrupt_enabled = True
            router.weave_attack(
                slot, duration=2.6, allow_e=True, allow_f=True, allow_q=False,
                hold_bar_action="lmb", hold_dur=0.45, stop_on_orb=True,
            )
        return {"swapped_to": None, "revisit_sec": 0.0}
    finally:
        router.orb_interrupt_enabled = prev_orb_int
