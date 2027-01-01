"""
v1.4-firtho.py — Firtho Radiatio Sustain Healer Module
HOLD_BAR_ACTION: "e" (18 Special Serum -> Second Heart)
Fixes:
  - Eliminates idle standing time after E!
  - Hold E (Second Heart) with red-flash early release -> Q -> continuous NP3-speed
    LMB + F weave (never E spam) to build Special Serum & Reactor Energy until swap.
"""

try:
    from Rotation import hud_sensors
except ImportError:
    import hud_sensors

ID = "firtho"
NAME = "Firtho"
ALIASES = ("firtho", "firt")
ROLE = "sustain"
ELEMENT = "radiatio"
HOLD_BAR_ACTION = "e"


def run_turn(router, state, slot, next_slot, sct, box):
    hold_sec = float(state.get("firtho_hold_sec", 0.45))

    def _hit_cap_check():
        if sct is None or box is None:
            return False
        flashed, _ = hud_sensors.detect_red_flash(sct, box)
        return flashed

    # 1. Hold E (Second Heart) with active LMB + red-flash early release
    if not router.hold_key("e", duration=hold_sec, early_stop_fn=_hit_cap_check, active_lmb=True):
        return {"swapped_to": None}

    # 2. Ultimate (Q) for team heal + 30% Ult Charge Efficiency
    router.tap_q(slot, gap=(0.025, 0.042))

    # 3. Continuous LMB + F weave (no E spam) to eliminate idle time & build Serum/Reactor
    router.weave_attack(
        slot, duration=0.90, allow_e=False, allow_f=True, allow_q=False,
        hold_bar_action="e", hold_dur=hold_sec, early_stop_fn=_hit_cap_check, stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 36.0}
