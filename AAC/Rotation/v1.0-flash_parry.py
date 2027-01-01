"""
v1.0-flash_parry.py — Ultra-Fast Priority Flash Dodge & Parry Watcher (NP1 / NP2 / NP3 / NP4)
Location: D:\\Silver Palace Test\\AAC\\Rotation\\v1.0-flash_parry.py

Calibrated from Flash_Dodge_and_Parry (1536x960):
  - Solid 43x43 indicator square at cx=0.2350, cy=0.3896 (rx=0.2214, ry=0.3677, rw=0.0280, rh=0.0448)
  - Yellow (255, 215, 0) [with optional white "2"]: Priority Parry -> Right Click + Space simultaneously
  - Red (255, 30, 30)    [with optional white "2"]: Priority Dodge -> Left Shift

Trigger schedule per instance (box lasts ~500ms):
  1. Start of detection (0ms)
  2. +250ms if still present
  3. +100ms if still present
  4. +100ms if still present (max 4 triggers) -> 1.5s cooldown
"""

import time
import numpy as np

# Padded ROI around (cx=0.2350, cy=0.3896) to tolerate 16:9 / 16:10 scaling
BOX_ROI = (0.210, 0.354, 0.050, 0.072)

POLL_INTERVAL_SEC = 0.003   # ~333 Hz priority polling
RETRIGGER_DELAYS = (0.250, 0.100, 0.100)  # +250ms, +100ms, +100ms (max 4 total)
MAX_TRIGGERS = 4
COOLDOWN_SEC = 1.500
CLEAR_STREAK_RESET = 3      # ~9ms clear before resetting early if <4 triggers


def get_roi_rect(box):
    gx, gy, w, h = box
    rx, ry, rw, rh = BOX_ROI
    return {
        "left": gx + int(w * rx),
        "top": gy + int(h * ry),
        "width": max(24, int(w * rw)),
        "height": max(24, int(h * rh)),
    }


def detect_flash_box(bgra_bytes, width, height):
    """
    Detects the solid Yellow (255, 215, 0) or Red (255, 30, 30) square (with optional white "2").
    Returns ("yellow" | "red" | None, score_float).
    """
    if width <= 8 or height <= 8 or not bgra_bytes:
        return None, 0.0

    arr = np.frombuffer(bgra_bytes, dtype=np.uint8).reshape(height, width, 4)
    b = arr[:, :, 0].astype(np.int16)
    g = arr[:, :, 1].astype(np.int16)
    r = arr[:, :, 2].astype(np.int16)

    total_px = float(width * height)

    # Yellow: (255, 215, 0) with tolerance
    y_mask = (r >= 225) & (g >= 180) & (g <= 245) & (b <= 40) & ((r - b) >= 195) & ((g - b) >= 150)
    y_cnt = int(np.count_nonzero(y_mask))
    y_frac = y_cnt / total_px

    # Red: (255, 30, 30) with tolerance
    r_mask = (r >= 225) & (g <= 65) & (b <= 65) & ((r - g) >= 170) & ((r - b) >= 170)
    r_cnt = int(np.count_nonzero(r_mask))
    r_frac = r_cnt / total_px

    # Check solid-square geometry (at least 14 rows & 14 cols have dense color/white)
    if y_frac >= 0.16 and y_frac >= r_frac:
        w_mask = (r >= 205) & (g >= 205) & (b >= 205)
        comb = y_mask | w_mask
        row_ok = int(np.count_nonzero(comb.sum(axis=1) >= max(10, int(width * 0.28))))
        col_ok = int(np.count_nonzero(comb.sum(axis=0) >= max(10, int(height * 0.28))))
        if row_ok >= max(12, int(height * 0.28)) and col_ok >= max(12, int(width * 0.28)):
            return "yellow", y_frac

    if r_frac >= 0.16:
        w_mask = (r >= 205) & (g >= 205) & (b >= 205)
        comb = r_mask | w_mask
        row_ok = int(np.count_nonzero(comb.sum(axis=1) >= max(10, int(width * 0.28))))
        col_ok = int(np.count_nonzero(comb.sum(axis=0) >= max(10, int(height * 0.28))))
        if row_ok >= max(12, int(height * 0.28)) and col_ok >= max(12, int(width * 0.28)):
            return "red", r_frac

    return None, max(y_frac, r_frac)


def fire_parry_or_dodge(ctx, kind):
    """
    Immediately executes priority input:
      - yellow: Right Click + Space simultaneously
      - red:    Left Shift
    """
    send_key = ctx["send_key"]
    send_mouse = ctx["send_mouse"]
    # Pause combat loops briefly and clear held LMB so inputs aren't swallowed
    ctx["set_priority_pause"](True)
    try:
        send_mouse(0x0004)  # ensure LMB up
        if kind == "yellow":
            # Press Right Click + Space simultaneously
            send_mouse(0x0008)  # RMB down
            send_key("space", True)
            time.sleep(0.026)
            send_key("space", False)
            send_mouse(0x0010)  # RMB up
        elif kind == "red":
            send_key("shift", True)
            time.sleep(0.028)
            send_key("shift", False)
    finally:
        ctx["set_priority_pause"](False)


def run_watcher_loop(ctx):
    """
    Dedicated high-priority thread watching for Yellow/Red Flash Dodge & Parry boxes
    during NP1, NP2, NP3, and NP4.
    """
    try:
        import mss
    except Exception:
        print("[FLASH PARRY] mss unavailable -> watcher disabled.", flush=True)
        return

    active_kind = None
    trig_count = 0
    next_trig_at = 0.0
    clear_streak = 0
    cd_until = 0.0
    last_mode = -1

    with mss.MSS() as sct:
        while ctx["is_running"]():
            cur_mode = ctx["get_mode"]()
            box = ctx["get_box"]()

            if cur_mode not in (1, 2, 3, 4) or box is None:
                if active_kind is not None:
                    active_kind = None
                    trig_count = 0
                    clear_streak = 0
                last_mode = cur_mode
                time.sleep(0.040)
                continue

            if cur_mode != last_mode:
                active_kind = None
                trig_count = 0
                clear_streak = 0
                cd_until = 0.0
                last_mode = cur_mode

            now = time.perf_counter()
            if now < cd_until:
                time.sleep(0.015)
                continue

            rect = get_roi_rect(box)
            try:
                shot = sct.grab(rect)
                kind, score = detect_flash_box(shot.bgra, shot.width, shot.height)
            except Exception:
                time.sleep(0.020)
                continue

            now = time.perf_counter()

            if active_kind is None:
                if kind is not None:
                    active_kind = kind
                    trig_count = 1
                    clear_streak = 0
                    fire_parry_or_dodge(ctx, kind)
                    next_trig_at = now + RETRIGGER_DELAYS[0]
                    print(f"[FLASH PARRY] {kind.upper()} #1 (score={score:.2f})", flush=True)
            else:
                if kind == active_kind:
                    clear_streak = 0
                    if now >= next_trig_at and trig_count < MAX_TRIGGERS:
                        trig_count += 1
                        fire_parry_or_dodge(ctx, active_kind)
                        print(f"[FLASH PARRY] {active_kind.upper()} #{trig_count} (score={score:.2f})", flush=True)
                        if trig_count >= MAX_TRIGGERS:
                            cd_until = time.perf_counter() + COOLDOWN_SEC
                            active_kind = None
                            trig_count = 0
                            clear_streak = 0
                            print(f"[FLASH PARRY] Max 4 triggers -> {COOLDOWN_SEC:.1f}s cooldown.", flush=True)
                        else:
                            delay_idx = min(trig_count - 1, len(RETRIGGER_DELAYS) - 1)
                            next_trig_at = time.perf_counter() + RETRIGGER_DELAYS[delay_idx]
                else:
                    clear_streak += 1
                    if clear_streak >= CLEAR_STREAK_RESET:
                        active_kind = None
                        trig_count = 0
                        clear_streak = 0

            time.sleep(POLL_INTERVAL_SEC)
