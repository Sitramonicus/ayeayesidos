"""
v1.8-qte_wheel.py — Strict ScnFndr-Backed QTE Wheel Detector for Cynthia II
Fixes over v1.7:
  - Supports both 16:9 and 16:10 aspect ratios for the static [E] badge ROI
    (previously 16:10 shifted the badge outside DEFAULT_BADGE_ROI).
  - Keeps saved Scenario Mode (SceneFinder/Scenes/scenarios.json "qte"/"wheel")
    as top priority, with dual-gate polar ring + badge verification as fallback.
"""

import json
import math
import time
from pathlib import Path
import numpy as np
from PIL import Image

ROTATION_DIR = Path(__file__).resolve().parent
SCENES_DIR = ROTATION_DIR.parent / "SceneFinder" / "Scenes"
SCENARIOS_FILE = SCENES_DIR / "scenarios.json"
CROPS_DIR = SCENES_DIR / "crops"
BADGE_REF_PATH = ROTATION_DIR / "qte_badge_ref.png"

DEFAULT_WHEEL_CENTER = (0.625, 0.468)
DEFAULT_SIDE_H_RATIO = 0.210
DEFAULT_BADGE_ROI = (0.602, 0.562, 0.044, 0.070)

try:
    _RESAMPLE_BILINEAR = Image.Resampling.BILINEAR
except AttributeError:
    _RESAMPLE_BILINEAR = Image.BILINEAR


def _compute_dhash(pil_img, hash_size=8):
    gray = pil_img.convert("L").resize((hash_size + 1, hash_size), _RESAMPLE_BILINEAR)
    arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bit_count = int(diff.size)
    packed = np.packbits(diff.reshape(-1), bitorder="big")
    bits = int.from_bytes(packed.tobytes(), "big")
    padding = (-bit_count) & 7
    return bits >> padding if padding else bits


def _hamming_dist(h1, h2):
    return (int(h1) ^ int(h2)).bit_count()


def _sobel_magnitude(gray_arr):
    a = np.pad(gray_arr.astype(np.float32), 1, mode="edge")
    gx = (
        -a[:-2, :-2] + a[:-2, 2:]
        - 2.0 * a[1:-1, :-2] + 2.0 * a[1:-1, 2:]
        - a[2:, :-2] + a[2:, 2:]
    )
    gy = (
        -a[:-2, :-2] - 2.0 * a[:-2, 1:-1] - a[:-2, 2:]
        + a[2:, :-2] + 2.0 * a[2:, 1:-1] + a[2:, 2:]
    )
    return np.hypot(gx, gy)


def _prepare_ref_edge(ref_img, max_dim=128):
    rw, rh = ref_img.size
    if rw <= 2 or rh <= 2:
        return None
    scale = min(1.0, max_dim / max(rw, rh))
    tw = max(8, int(round(rw * scale)))
    th = max(8, int(round(rh * scale)))
    r_gray = np.asarray(ref_img.convert("L").resize((tw, th), _RESAMPLE_BILINEAR), dtype=np.float32)
    e1 = _sobel_magnitude(r_gray)
    m1 = e1 - e1.mean()
    norm1 = float(np.linalg.norm(m1))
    if norm1 <= 1e-6:
        return None
    return (m1, norm1, tw, th)


def _sobel_ncc(ref_edge, live_img):
    if ref_edge is None:
        return 0.0
    m1, norm1, tw, th = ref_edge
    l_gray = np.asarray(live_img.convert("L").resize((tw, th), _RESAMPLE_BILINEAR), dtype=np.float32)
    e2 = _sobel_magnitude(l_gray)
    m2 = e2 - e2.mean()
    norm2 = float(np.linalg.norm(m2))
    if norm2 <= 1e-6:
        return 0.0
    return max(0.0, min(1.0, float(np.sum(m1 * m2) / (norm1 * norm2))))


def _load_saved_qte_scenarios():
    rules = []
    if not SCENARIOS_FILE.exists():
        return rules
    try:
        data = json.loads(SCENARIOS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return rules

    all_entries = []
    for key in ("scenarios", "non_quest_pas", "quest_pas"):
        val = data.get(key)
        if isinstance(val, list):
            all_entries.extend(val)

    for sc in all_entries:
        if not isinstance(sc, dict) or not sc.get("enabled", True):
            continue
        ident = f"{sc.get('id', '')} {sc.get('label', '')}".lower()
        if "qte" not in ident and "wheel" not in ident:
            continue
        roi = sc.get("anchor_roi")
        crop_file = sc.get("crop_file", "")
        if not roi or len(roi) != 4 or not crop_file:
            continue
        crop_path = CROPS_DIR / crop_file
        if not crop_path.exists():
            continue
        try:
            ref_img = Image.open(crop_path).convert("RGB")
            ref_edge = _prepare_ref_edge(ref_img, max_dim=160)
            ref_dhash = sc.get("dhash")
            if ref_dhash is None:
                ref_dhash = _compute_dhash(ref_img)
            rules.append({
                "id": sc.get("id", "qte"),
                "roi": tuple(float(x) for x in roi),
                "ref_edge": ref_edge,
                "ref_dhash": int(ref_dhash),
                "dhash_max_dist": int(sc.get("dhash_max_dist", 20)),
                "edge_threshold": float(sc.get("edge_threshold", 0.45)),
            })
        except Exception:
            continue
    return rules


def _load_badge_ref():
    if not BADGE_REF_PATH.exists():
        return None, None
    try:
        im = Image.open(BADGE_REF_PATH).convert("RGB")
        return _prepare_ref_edge(im, max_dim=96), _compute_dhash(im)
    except Exception:
        return None, None


_SAVED_QTE_RULES = _load_saved_qte_scenarios()
_BADGE_EDGE, _BADGE_DHASH = _load_badge_ref()


def reload_qte_scenarios():
    global _SAVED_QTE_RULES, _BADGE_EDGE, _BADGE_DHASH
    _SAVED_QTE_RULES = _load_saved_qte_scenarios()
    _BADGE_EDGE, _BADGE_DHASH = _load_badge_ref()
    return len(_SAVED_QTE_RULES)


def _grab_pil(sct, gx, gy, w, h, roi):
    rx, ry, rw, rh = roi
    shot = sct.grab({
        "left": gx + int(w * rx),
        "top": gy + int(h * ry),
        "width": max(16, int(w * rw)),
        "height": max(16, int(h * rh)),
    })
    return Image.frombytes("RGB", (shot.width, shot.height), shot.bgra, "raw", "BGRX")


def _candidate_centers(w, h):
    cx0, cy0 = DEFAULT_WHEEL_CENTER
    aspect = (w / float(h)) if h > 0 else (16.0 / 9.0)
    centers = [(cx0, cy0)]
    if aspect < 1.68:
        cx_scaled = 0.5 + (cx0 - 0.5) * ((16.0 / 9.0) / max(1.2, aspect))
        centers.append((cx_scaled, cy0))
    return centers


def _badge_rois_for_aspect(w, h):
    rx, ry, rw, rh = DEFAULT_BADGE_ROI
    rois = [(rx, ry, rw, rh)]
    aspect = (w / float(h)) if h > 0 else (16.0 / 9.0)
    if aspect < 1.68:
        cx_mid = rx + rw * 0.5
        cx_scaled = 0.5 + (cx_mid - 0.5) * ((16.0 / 9.0) / max(1.2, aspect))
        rw_scaled = rw * ((16.0 / 9.0) / max(1.2, aspect))
        rois.append((cx_scaled - rw_scaled * 0.5, ry, rw_scaled, rh))
    return rois


def _make_square_grab_rect_at(gx, gy, w, h, cx_norm, cy_norm, side_h=DEFAULT_SIDE_H_RATIO):
    cx = gx + w * cx_norm
    cy = gy + h * cy_norm
    side = max(48, int(round(h * side_h)))
    half = side // 2
    return {
        "left": int(round(cx)) - half,
        "top": int(round(cy)) - half,
        "width": side,
        "height": side,
    }


def _extract_polar_profile(bgra_arr, n_bins=180):
    h, w = bgra_arr.shape[:2]
    if h < 32 or w < 32:
        return None, None, 0.0, 255.0
    cy, cx = h * 0.5, w * 0.5
    min_dim = float(min(h, w))
    r_in = min_dim * 0.19
    r_out = min_dim * 0.45
    r_bg_in = min_dim * 0.06
    r_bg_out = min_dim * 0.17

    yy, xx = np.ogrid[:h, :w]
    dy = yy.astype(np.float32) - cy
    dx = xx.astype(np.float32) - cx
    rr = np.hypot(dx, dy)
    ring_mask = (rr >= r_in) & (rr <= r_out)
    bg_mask = (rr >= r_bg_in) & (rr <= r_bg_out)
    if not np.any(ring_mask) or not np.any(bg_mask):
        return None, None, 0.0, 255.0

    b = bgra_arr[:, :, 0].astype(np.float32)
    g = bgra_arr[:, :, 1].astype(np.float32)
    r = bgra_arr[:, :, 2].astype(np.float32)

    max_c = np.maximum(np.maximum(r, g), b)
    min_c = np.minimum(np.minimum(r, g), b)
    sat = max_c - min_c
    luma = 0.114 * b + 0.587 * g + 0.299 * r

    needle_px = np.maximum(0.0, luma - 0.50 * sat)
    warm_chroma = np.maximum(0.0, (r - b) + 0.45 * (g - b))
    target_px = warm_chroma * np.clip(sat / 80.0, 0.0, 1.5)

    angles = (np.arctan2(dy, dx) + math.tau) % math.tau
    bins = np.clip((angles / math.tau * n_bins).astype(np.int32), 0, n_bins - 1)
    flat_bins = bins[ring_mask]
    counts = np.maximum(np.bincount(flat_bins, minlength=n_bins).astype(np.float32), 1.0)

    needle_prof = np.bincount(flat_bins, weights=needle_px[ring_mask], minlength=n_bins).astype(np.float32) / counts
    target_prof = np.bincount(flat_bins, weights=target_px[ring_mask], minlength=n_bins).astype(np.float32) / counts

    needle_prof = 0.25 * np.roll(needle_prof, 1) + 0.50 * needle_prof + 0.25 * np.roll(needle_prof, -1)
    target_prof = 0.25 * np.roll(target_prof, 1) + 0.50 * target_prof + 0.25 * np.roll(target_prof, -1)

    bg_luma = float(np.mean(luma[bg_mask]))
    ring_peak = float(np.max(luma[ring_mask]))
    ring_contrast = ring_peak - bg_luma
    return needle_prof, target_prof, ring_contrast, bg_luma


def _find_target_arc(target_prof):
    if target_prof is None:
        return None, 0.0, 0.0, 0.0, 0.0
    n = len(target_prof)
    med = float(np.median(target_prof))
    warm_frac = float(np.mean(target_prof > 8.0))
    excess = np.maximum(0.0, target_prof - med)

    win_bins = max(10, int(round(n * 0.14)))
    ext = np.concatenate([excess, excess[:win_bins - 1]])
    csum = np.concatenate([[0.0], np.cumsum(ext)])
    win_means = (csum[win_bins:] - csum[:-win_bins]) / float(win_bins)

    best_start = int(np.argmax(win_means))
    best_mean = float(win_means[best_start])
    if best_mean < 9.5:
        return None, 0.0, best_mean, med, warm_frac

    arc_bins = (best_start + np.arange(-4, win_bins + 4)) % n
    local_vals = target_prof[arc_bins]
    local_peak = float(np.max(local_vals))
    thr = med + max(6.0, (local_peak - med) * 0.40)
    active = arc_bins[local_vals >= thr]
    if active.size < 4:
        active = (best_start + np.arange(win_bins)) % n

    ang = (active.astype(np.float32) / n) * math.tau
    cx = float(np.mean(np.cos(ang)))
    cy = float(np.mean(np.sin(ang)))
    center_rad = (math.atan2(cy, cx) + math.tau) % math.tau
    width_rad = (float(active.size) / n) * math.tau
    return center_rad, width_rad, best_mean, med, warm_frac


def _grab_best_wheel(sct, gx, gy, w, h):
    best = None
    best_score = -1.0
    for c in _candidate_centers(w, h):
        rect = _make_square_grab_rect_at(gx, gy, w, h, c[0], c[1])
        shot = sct.grab(rect)
        bgra = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        _, target_prof, contrast, bg_luma = _extract_polar_profile(bgra)
        t_rad, w_rad, arc_mean, arc_med, warm_frac = _find_target_arc(target_prof)
        score = (warm_frac * 40.0) + arc_mean * 2.0 + (contrast * 0.25 if contrast >= 55.0 else 0.0)
        if best is None or score > best_score:
            best_score = score
            best = (c, contrast, bg_luma, t_rad, w_rad, arc_mean, arc_med, warm_frac)
    return best


def _badge_ok(live_badge_img):
    if _BADGE_EDGE is None:
        return True
    ncc = _sobel_ncc(_BADGE_EDGE, live_badge_img)
    dist = _hamming_dist(_BADGE_DHASH, _compute_dhash(live_badge_img))
    return (ncc >= 0.32) and (dist <= 18)


def is_wheel_visible(sct, box):
    """
    Strict QTE wheel visibility check:
      1. If user saved a "qte"/"wheel" scenario in SceneFinder/Scenes/scenarios.json,
         uses ScnFndr's exact dHash + Sobel Edge NCC matcher on that saved crop.
      2. Otherwise, checks [E] badge (16:9 & 16:10) OR high-confidence full-ring
         polar signature (warm_frac >= 0.65, arc_med >= 8.0, contrast >= 70).
    """
    if box is None or sct is None:
        return False
    gx, gy, w, h = box

    if _SAVED_QTE_RULES:
        for rule in _SAVED_QTE_RULES:
            live = _grab_pil(sct, gx, gy, w, h, rule["roi"])
            dist = _hamming_dist(rule["ref_dhash"], _compute_dhash(live))
            if dist <= rule["dhash_max_dist"]:
                ncc = _sobel_ncc(rule["ref_edge"], live)
                if ncc >= rule["edge_threshold"]:
                    return True
        return False

    _, contrast, bg_luma, t_rad, _, arc_mean, arc_med, warm_frac = _grab_best_wheel(sct, gx, gy, w, h)
    ring_basic_ok = (
        (bg_luma < 125.0)
        and (contrast >= 55.0)
        and (warm_frac >= 0.55)
        and (arc_med >= 5.0)
        and (t_rad is not None)
        and (arc_mean >= 9.5)
    )
    if not ring_basic_ok:
        return False

    # High-confidence full-ring match (e.g. QTE_placement_image_reference)
    if (warm_frac >= 0.65) and (arc_med >= 8.0) and (contrast >= 70.0):
        return True

    for broi in _badge_rois_for_aspect(w, h):
        if _badge_ok(_grab_pil(sct, gx, gy, w, h, broi)):
            return True
    return False


def wait_while_wheel_visible(router, sct, box, appear_wait_sec=1.0, max_hold_sec=4.5, clear_streak=4):
    """
    Manual-QTE safe guard:
      1. Waits up to `appear_wait_sec` for the QTE wheel to appear (if not already visible).
      2. Once visible, suppresses ALL macro inputs until the wheel disappears for
         `clear_streak` consecutive checks (~120ms, so multi-jump QTEs aren't cut off).
    """
    if box is None or sct is None:
        return False

    saw_wheel = is_wheel_visible(sct, box)
    if not saw_wheel and float(appear_wait_sec) > 0.0:
        t_appear_end = time.monotonic() + float(appear_wait_sec)
        while time.monotonic() < t_appear_end:
            if router.aborted():
                return False
            if is_wheel_visible(sct, box):
                saw_wheel = True
                break
            time.sleep(0.025)

    if not saw_wheel:
        return False

    print("[QTE] Wheel detected -> Pausing macro inputs for manual QTE...", flush=True)
    t_hold_end = time.monotonic() + max(0.5, float(max_hold_sec))
    needed_clear = max(1, int(clear_streak))
    miss_streak = 0
    while time.monotonic() < t_hold_end:
        if router.aborted():
            return True
        if is_wheel_visible(sct, box):
            miss_streak = 0
        else:
            miss_streak += 1
            if miss_streak >= needed_clear:
                print("[QTE] Wheel cleared -> Resuming rotation.", flush=True)
                return True
        time.sleep(0.030)

    print("[QTE] Wheel hold timeout -> Resuming rotation.", flush=True)
    return True


def test_wheel_pil(pil_img, aspect_override=None):
    rgba = np.asarray(pil_img.convert("RGBA"))
    bgra = rgba[:, :, [2, 1, 0, 3]]
    h, w = bgra.shape[:2]
    eff_w = int(round(h * aspect_override)) if aspect_override else w
    best_out = None
    best_score = -1.0

    badge_ok = False
    best_ncc = 0.0
    best_dist = 64
    for rx, ry, rw, rh in _badge_rois_for_aspect(eff_w, h):
        bx1, by1 = int(w * rx), int(h * ry)
        bx2, by2 = min(w, bx1 + int(w * rw)), min(h, by1 + int(h * rh))
        badge_crop = pil_img.crop((bx1, by1, bx2, by2)).convert("RGB")
        if _BADGE_EDGE is not None:
            ncc = _sobel_ncc(_BADGE_EDGE, badge_crop)
            dist = _hamming_dist(_BADGE_DHASH, _compute_dhash(badge_crop))
            best_ncc = max(best_ncc, ncc)
            best_dist = min(best_dist, dist)
            if (ncc >= 0.32) and (dist <= 18):
                badge_ok = True
        else:
            badge_ok = True

    for c in _candidate_centers(eff_w, h):
        rect = _make_square_grab_rect_at(0, 0, w, h, c[0], c[1])
        x1, y1 = max(0, rect["left"]), max(0, rect["top"])
        x2, y2 = min(w, x1 + rect["width"]), min(h, y1 + rect["height"])
        _, target_prof, contrast, bg_luma = _extract_polar_profile(bgra[y1:y2, x1:x2])
        target_rad, width_rad, best_mean, med, warm_frac = _find_target_arc(target_prof)
        ring_basic_ok = (
            (bg_luma < 125.0)
            and (contrast >= 55.0)
            and (warm_frac >= 0.55)
            and (med >= 5.0)
            and (target_rad is not None)
            and (best_mean >= 9.5)
        )
        high_conf = (warm_frac >= 0.65) and (med >= 8.0) and (contrast >= 70.0)
        visible = ring_basic_ok and (high_conf or badge_ok)
        sc = (warm_frac * 40.0) + best_mean * 2.0 + contrast * 0.2
        if best_out is None or sc > best_score:
            best_score = sc
            best_out = {
                "center": c,
                "visible": visible,
                "badge_ok": badge_ok,
                "badge_ncc": round(best_ncc, 3),
                "badge_dhash": best_dist,
                "bg_luma": round(bg_luma, 1),
                "ring_contrast": round(contrast, 1),
                "warm_frac": round(warm_frac, 2),
                "target_deg": None if target_rad is None else round(math.degrees(target_rad), 1),
            }
    return best_out
