"""
v1.4-hud_sensors.py — Modular Visual Sensors for NP4 Combat Rotation
Includes:
  - YellowOrbWatcher: Exact NP3 Synergy/Yellow Orb detector (SYN_X=0.104, SYN_Y=0.840)
    with 3-sample burst confirmation and SYN_RETRY_DELAY=1.8s re-arming.
  - HoldBarWatcher:   NP3 bottom-center Hold-Bar + [HOLD] badge detector.
  - detect_red_flash():   Enemy red-flash telegraph (Alf dodge reload / Firtho hit-cap).
  - detect_stun_prompt(): Execution / Stun prompt cue to fast-track to Main DPS.
"""

import collections
import time
import numpy as np


RED_FLASH_ROI = (0.30, 0.22, 0.40, 0.46)
EXEC_PROMPT_ROI = (0.43, 0.42, 0.14, 0.16)

# NP3 Synergy / Yellow Orb coordinates & thresholds
SYN_X, SYN_Y, SYN_W, SYN_H = 0.104, 0.840, 0.020, 0.038
SYN_READY_RATIO = 0.24
SYN_EMPTY_RATIO = 0.12
SYN_CONFIRM_SAMPLES = 3
SYN_RESET_SAMPLES = 4
SYN_COOLDOWN = 2.0
SYN_RETRY_DELAY = 1.8

# NP3 Bottom-Center Hold Bar & Badge coordinates
HOLD_BAR_ROI = (0.540, 0.903, 0.038, 0.016)
HOLD_BADGE_ROI = (0.613, 0.893, 0.024, 0.042)
HOLD_CONFIRM_SAMPLES = 2
HOLD_RESET_SAMPLES = 4
HOLD_COOLDOWN = 2.2


def eval_synergy_score(bgra):
    samples = len(bgra) // 8
    if samples <= 0 or len(bgra) < 3:
        return 0.0
    raw = np.frombuffer(bgra, dtype=np.uint8)
    b = raw[0::8].astype(np.int16)
    g = raw[1::8].astype(np.int16)
    r = raw[2::8].astype(np.int16)
    hits = np.count_nonzero((r > 105) & (g > 85) & ((r - b) > 42) & ((g - b) > 26))
    return float(hits) / max(1, samples)


def eval_holde_layers(bar_bgra, bw, bh, badge_bgra, ew, eh):
    """Color-invariant 2-layer check for bottom-center Hold bar + [HOLD] badge."""
    if bw <= 1 or bh <= 1 or ew <= 1 or eh <= 1:
        return False
    bar_px = np.frombuffer(bar_bgra, dtype=np.uint8).reshape(bh, bw, 4).astype(np.uint16)
    bar_luma = ((77 * bar_px[:, :, 2] + 150 * bar_px[:, :, 1] + 29 * bar_px[:, :, 0]) >> 8).astype(np.int16)
    split_y = max(1, int(bh * 0.35))
    above = bar_luma[:split_y, :]
    abv_mean = float(above.sum(dtype=np.int64)) / max(1, above.size)
    lower_start = max(split_y + 1, int(bh * 0.50))
    lower = bar_luma[lower_start:, :].reshape(-1)
    if lower.size:
        p90_idx = int(0.90 * (int(lower.size) - 1))
        bar_p90 = int(np.partition(lower, p90_idx)[p90_idx])
    else:
        bar_p90 = 0
    step_above = bar_p90 - abv_mean
    l1_bar = (bar_p90 >= 155) and (step_above >= 40 or abv_mean >= 190)

    badge_px = np.frombuffer(badge_bgra, dtype=np.uint8).reshape(eh, ew, 4).astype(np.uint16)
    lumas = ((77 * badge_px[:, :, 2] + 150 * badge_px[:, :, 1] + 29 * badge_px[:, :, 0]) >> 8).astype(np.int16)
    h_end = max(2, int(eh * 0.33))
    h_diff = np.abs(lumas[:h_end, 1:] - lumas[:h_end, :-1])
    h_dx = float(h_diff.sum(dtype=np.int64)) / max(1, h_end * (ew - 1))

    e_base = lumas[h_end:eh - 1, :-1]
    e_dx = float(np.abs(lumas[h_end:eh - 1, 1:] - e_base).sum(dtype=np.int64)) / max(1, int(e_base.size))
    e_dy = float(np.abs(lumas[h_end + 1:eh, :-1] - e_base).sum(dtype=np.int64)) / max(1, int(e_base.size))
    l2_badge = (h_dx >= 6.5) and (e_dx >= 12.0) and (e_dy >= 12.0)
    return bool(l1_bar and l2_badge)


class YellowOrbWatcher:
    """NP3-grade Synergy/Yellow Orb detector designed for background vision polling."""

    def __init__(self):
        self.armed = True
        self.reset_streak = 0
        self.last_fire = 0.0

    def reset(self):
        self.armed = True
        self.reset_streak = 0

    def poll(self, sct, box):
        if sct is None or box is None:
            return False
        now = time.monotonic()
        gx, gy, w, h = box
        rect = {
            "left": gx + int(w * SYN_X),
            "top": gy + int(h * SYN_Y),
            "width": max(16, int(w * SYN_W)),
            "height": max(18, int(h * SYN_H)),
        }
        shot = sct.grab(rect)
        score = eval_synergy_score(shot.bgra)
        ready = score >= SYN_READY_RATIO

        if not self.armed:
            self.reset_streak = self.reset_streak + 1 if score <= SYN_EMPTY_RATIO else 0
            if self.reset_streak >= SYN_RESET_SAMPLES:
                self.armed = True
                self.reset_streak = 0
            elif ready and (now - self.last_fire >= SYN_RETRY_DELAY):
                self.armed = True
                self.reset_streak = 0
            else:
                return False

        if ready and (now - self.last_fire >= SYN_COOLDOWN):
            burst_hits = 1
            for _ in range(2):
                time.sleep(0.025)
                b_img = sct.grab(rect)
                if eval_synergy_score(b_img.bgra) >= SYN_READY_RATIO:
                    burst_hits += 1
            if burst_hits >= SYN_CONFIRM_SAMPLES:
                self.armed = False
                self.reset_streak = 0
                self.last_fire = time.monotonic()
                return True
        return False


class HoldBarWatcher:
    """Stateful NP3-style bottom-center Hold-Bar watcher for Hold LMB / Hold E."""

    def __init__(self):
        self.hist = collections.deque(maxlen=4)
        self.armed = True
        self.reset_streak = 0
        self.last_fire = 0.0

    def reset(self):
        self.hist.clear()
        self.armed = True
        self.reset_streak = 0

    def poll(self, sct, box):
        if sct is None or box is None:
            return False
        now = time.monotonic()
        gx, gy, w, h = box
        bx, by, bw, bh = HOLD_BAR_ROI
        kx, ky, kw, kh = HOLD_BADGE_ROI
        bar_img = sct.grab({
            "left": gx + int(w * bx),
            "top": gy + int(h * by),
            "width": max(24, int(w * bw)),
            "height": max(10, int(h * bh)),
        })
        badge_img = sct.grab({
            "left": gx + int(w * kx),
            "top": gy + int(h * ky),
            "width": max(20, int(w * kw)),
            "height": max(24, int(h * kh)),
        })
        ready = eval_holde_layers(
            bar_img.bgra, bar_img.width, bar_img.height,
            badge_img.bgra, badge_img.width, badge_img.height,
        )
        self.hist.append(1 if ready else 0)

        if not self.armed:
            self.reset_streak = self.reset_streak + 1 if not ready else 0
            if self.reset_streak >= HOLD_RESET_SAMPLES:
                self.armed = True
                self.reset_streak = 0
                self.hist.clear()
            return False

        if sum(self.hist) >= HOLD_CONFIRM_SAMPLES and (now - self.last_fire >= HOLD_COOLDOWN):
            self.armed = False
            self.reset_streak = 0
            self.last_fire = now
            self.hist.clear()
            return True
        return False


def detect_red_flash(sct, box, roi=RED_FLASH_ROI, ratio_thresh=0.018):
    """Detects intense crimson/red attack telegraph flashes around the player/enemy center."""
    if sct is None or box is None:
        return False, 0.0
    gx, gy, w, h = box
    rx, ry, rw, rh = roi
    shot = sct.grab({
        "left": gx + int(w * rx),
        "top": gy + int(h * ry),
        "width": max(24, int(w * rw)),
        "height": max(24, int(h * rh)),
    })
    bgra = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(-1, 4)
    sub = bgra[::4]
    b = sub[:, 0].astype(np.int16)
    g = sub[:, 1].astype(np.int16)
    r = sub[:, 2].astype(np.int16)
    red_hits = np.count_nonzero((r >= 190) & ((r - g) >= 85) & ((r - b) >= 85))
    ratio = float(red_hits) / max(1, len(sub))
    return (ratio >= ratio_thresh), ratio


def detect_stun_prompt(sct, box, roi=EXEC_PROMPT_ROI, bright_thresh=0.22):
    """Lightweight center Execution / Stun-window indicator check."""
    if sct is None or box is None:
        return False, 0.0
    gx, gy, w, h = box
    rx, ry, rw, rh = roi
    shot = sct.grab({
        "left": gx + int(w * rx),
        "top": gy + int(h * ry),
        "width": max(16, int(w * rw)),
        "height": max(16, int(h * rh)),
    })
    bgra = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(-1, 4)
    sub = bgra[::2]
    b = sub[:, 0].astype(np.int16)
    g = sub[:, 1].astype(np.int16)
    r = sub[:, 2].astype(np.int16)
    gold_or_white = np.count_nonzero((r >= 195) & (g >= 170) & ((r - b) >= 35))
    ratio = float(gold_or_white) / max(1, len(sub))
    return (ratio >= bright_thresh), ratio
