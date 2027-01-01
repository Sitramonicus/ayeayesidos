"""
v1.1-alf.py — Alf Ignis Resonance DPS Module
HOLD_BAR_ACTION: "lmb" (6 Special Ammo -> Artless Strike)
"""

try:
    from Rotation import hud_sensors
except ImportError:
    import hud_sensors

ID = "alf"
NAME = "Alf"
ALIASES = ("alf", "alp")
ROLE = "dps"
ELEMENT = "ignis"
HOLD_BAR_ACTION = "lmb"


def _dodge_if_red_flash(router, sct, box):
    if sct is None or box is None:
        return False
    flashed, _ = hud_sensors.detect_red_flash(sct, box)
    if flashed:
        router.tap_key("shift", hold=(0.022, 0.036), gap=(0.018, 0.032))
        return True
    return False


def run_turn(router, state, slot, next_slot, sct, box):
    if bool(state.get("alf_overworld_mode", False)):
        for _ in range(4):
            if router.aborted():
                break
            router.tap_lmb()
            router.tap_key("e")
            router.tap_key("shift")
        return {"swapped_to": None, "revisit_sec": 0.0}

    if not router.tap_key("e", hold=(0.026, 0.042), gap=(0.030, 0.050)):
        return {"swapped_to": None}

    for _ in range(6):
        if router.aborted():
            return {"swapped_to": None}
        _dodge_if_red_flash(router, sct, box)
        if not router.tap_lmb():
            return {"swapped_to": None}

    if not router.hold_lmb(duration=0.48):
        return {"swapped_to": None}

    if router.tap_q(slot, gap=(0.035, 0.060)):
        _dodge_if_red_flash(router, sct, box)
        router.hold_lmb(duration=0.48)

    router.weave_attack(
        slot, duration=1.4, allow_e=True, allow_f=True, allow_q=False,
        hold_bar_action="lmb", hold_dur=0.46, early_stop_fn=lambda: _dodge_if_red_flash(router, sct, box),
        stop_on_orb=True,
    )
    return {"swapped_to": None, "revisit_sec": 0.0}
