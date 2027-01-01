"""
v1.8-cynthia_ii.py — Cynthia II Alba Universal Support Module
HOLD_BAR_ACTION: "lmb" (100 Sweetness -> Sweetie Bomb, 15% DMG-taken debuff)
Fixes over v1.7:
  - Enforces an 8.0s E-cast cooldown + single E tap on entry so E is NEVER burst/re-cast.
  - Waits 0.24s after swap-in before E, then waits up to 1.35s for manual QTE wheel
    and holds until clear_streak=5 (~150ms) so multi-jump QTEs aren't cut off.
  - Adds a clean post-Q settle so her Ultimate animation finishes before Rotator swaps out
    (preventing outgoing swap keys from getting swallowed and Cinderella from bursting E on Cynthia).
"""

import time

try:
    from Rotation import qte_wheel
except ImportError:
    import qte_wheel

ID = "cynthia_ii"
NAME = "Cynthia II"
ALIASES = ("cynthia_ii", "cynthia ii", "cynthia", "cynthia2", "cyn")
ROLE = "amplify"
ELEMENT = "alba"
HOLD_BAR_ACTION = "lmb"
HAS_QTE_WHEEL = True


def run_turn(router, state, slot, next_slot, sct, box):
    p2_skip_hold = bool(state.get("cynthia_p2_skip_hold", False))
    prev_orb_int = router.orb_interrupt_enabled
    router.orb_interrupt_enabled = False
    router.qte_guard_enabled = False

    try:
        # 1. Let Tactical Assault switch-in settle so E isn't swallowed
        if not router.sleep_checked(0.24):
            return {"swapped_to": None}

        # 2. Press E ONCE when called (strictly no E burst/spam)
        now_m = time.monotonic()
        last_e = float(state.get("cynthia_last_e_ts", 0.0))
        if now_m - last_e >= 8.0:
            if not router.tap_key("e", hold=(0.030, 0.046), gap=(0.045, 0.070), respect_orb=False):
                return {"swapped_to": None}
            state["cynthia_last_e_ts"] = time.monotonic()

            # 3. Manual QTE protection: freeze ALL macro inputs while wheel is active
            router.qte_guard_enabled = True
            qte_wheel.wait_while_wheel_visible(
                router, sct, box,
                appear_wait_sec=1.35,
                max_hold_sec=6.0,
                clear_streak=5,
            )
            if router.aborted():
                return {"swapped_to": None}

        # 4. Re-enable orb interrupts for Sweetness Hold LMB + Q + LMB/F weave (E disabled)
        router.orb_interrupt_enabled = prev_orb_int

        if not p2_skip_hold:
            if not router.hold_lmb(duration=0.48):
                return {"swapped_to": None}

        if router.tap_q(slot, gap=(0.035, 0.055)):
            # Let Crescent Boon animation settle before swapping so outgoing swap isn't swallowed
            router.weave_attack(
                slot, duration=0.55, allow_e=False, allow_f=True, allow_q=False,
                hold_bar_action="lmb", hold_dur=0.42, stop_on_orb=True,
            )
        else:
            router.weave_attack(
                slot, duration=0.35, allow_e=False, allow_f=True, allow_q=False,
                hold_bar_action="lmb", hold_dur=0.42, stop_on_orb=True,
            )
        return {"swapped_to": None, "revisit_sec": 20.0}
    finally:
        router.qte_guard_enabled = False
        router.orb_interrupt_enabled = prev_orb_int
