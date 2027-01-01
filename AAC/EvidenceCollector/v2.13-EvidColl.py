r"""
v2.12-EvidColl.py — Self-Contained Modular Evidence Collector (Zero Raw SendInput/Hooks)
Location: D:\Silver Palace Test\AAC\EvidenceCollector\v2.12-EvidColl.py

Improvements over v2.3 (White-on-White Hand/Chest Eye + Overshoot Recovery):
  - White-on-White Sharp-Outline Gate (`white_eye_edge_threshold = 0.405`,
    `eye_white_max = 0.92`): On DX11 gamma-boosted white skin/fabric (like Alf's
    hand & chest), the eye's outer white spikes blend into the white background
    (score ~0.427, white ~0.84) while its dark outline remains razor-sharp
    (`edge_mean >= 80`, `edge_std >= 60`). This catches white-on-white eyes on the
    first pass while keeping 0 false positives across all Alf & Collect frames.
  - Compact-Eye Threshold Tuning (`compact_edge_threshold = 0.62`): Keeps compact
    eyes (~0.68–0.81) while filtering background specks (~0.60).
  - Overshoot Reverse-Inch Recovery (`recover_key = "auto"` -> W when holding S):
    Tracks `unclicked_seen` during a pause and only inches back if an unclicked eye
    vanished from momentum (never after a successful click).
"""

import io
import os
import re
import json
import math
import time
import base64
import difflib
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

try:
    import cv2  # type: ignore
    _HAS_CV2 = True
except Exception:
    cv2 = None
    _HAS_CV2 = False

if _HAS_CV2:
    try:
        # Scale-level parallelism below is more efficient than nested OpenCV pools.
        cv2.setNumThreads(1)
    except Exception:
        pass

# matchTemplate releases the GIL in OpenCV; keep a small persistent pool so
# independent template scales can be searched concurrently without per-scan startup.
_EYE_MATCH_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="EyeMatch")

try:
    _RESAMPLE_BILINEAR = Image.Resampling.BILINEAR
    _RESAMPLE_LANCZOS = Image.Resampling.LANCZOS
except AttributeError:
    _RESAMPLE_BILINEAR = Image.BILINEAR
    _RESAMPLE_LANCZOS = Image.LANCZOS

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"

DEFAULT_CONFIG = {
    "config_version": 16,
    "hold_key": "s",
    "recover_key": "auto",
    "recover_max_taps": 4,
    "recover_tap_ms": 45.0,
    "recover_settle_ms": 65.0,
    "recover_cooldown_sec": 1.80,
    "ocr_roi": [0.740, 0.110, 0.185, 0.065],
    "ocr_text": "Press to collect evidence|collect evidence",
    "ocr_threshold": 0.68,
    "duration_sec": 15.0,
    "search_roi": [0.02, 0.08, 0.92, 0.80],
    "eye_scales": [0.032, 0.037, 0.043],
    "compact_eye_scales": [0.014, 0.017, 0.021, 0.026],
    "eye_edge_threshold": 0.46,
    "white_eye_edge_threshold": 0.405,
    "gray_eye_threshold": 0.66,
    "white_eye_min_edge_mean": 80.0,
    "white_eye_min_edge_std": 60.0,
    "compact_edge_threshold": 0.62,
    "eye_white_threshold": 0.18,
    "eye_white_max": 0.92,
    "min_edge_mean": 18.0,
    "min_edge_std": 22.0,
    "min_luma_contrast": 16.0,
    "compact_min_contrast": 28.0,
    "confirm_frames": 2,
    "clear_frames": 2,
    "high_conf_bypass": 0.52,
    "max_pause_sec": 1.50,
    "nms_min_dist": 0.045,
    "cruise_pattern": "hold_then_bursts",
    "quick_hold_sec": 0.48,
    "burst_count": 3,
    "w_pulse_hold_sec": 0.13,
    "w_pulse_rest_sec": 0.055,
    "w_settle_sec": 0.004,
    "click_cooldown_sec": 0.30,
    "target_clicks": 4,
    "predict_lead_ms": 34.0,
    "predict_damping": 0.80,
}

_EMBEDDED_EYE_B64 = (
    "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"
)

_EMBEDDED_COMPACT_EYE_B64 = (
    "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"
)


def ensure_setup():
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        CONFIG_FILE.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")


def _load_eye_rgba():
    for name in ("eye.png", "eye", "eye.jpg", "eye.webp"):
        p = BASE_DIR / name
        if p.exists():
            try:
                img = Image.open(p).convert("RGBA")
                arr = np.array(img)
                ys, xs = np.where(arr[:, :, 3] > 20)
                if ys.size > 0 and xs.size > 0:
                    return img.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
                return img
            except Exception:
                pass
    raw = base64.b64decode(_EMBEDDED_EYE_B64)
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def _load_compact_eye_rgba():
    raw = base64.b64decode(_EMBEDDED_COMPACT_EYE_B64)
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def _sobel_np(gray_arr):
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


def _nms_eye_candidates(cands, nms_dist):
    """Greedy eye-candidate NMS with the original axis-aligned suppression rule.

    Candidates must already be sorted in descending tuple order, as in the
    original scanner. Spatial buckets limit comparisons to nearby candidates
    without changing which candidates survive.
    """
    if nms_dist <= 0.0:
        kept = []
        for sc, white, scale, cx, cy in cands:
            if all(abs(cx - item["cx"]) > nms_dist or abs(cy - item["cy"]) > nms_dist for item in kept):
                kept.append({"cx": cx, "cy": cy, "score": sc, "white": white, "scale": scale})
        return kept

    cell_size = nms_dist
    buckets = {}
    kept = []
    for sc, white, scale, cx, cy in cands:
        cell_x = math.floor(cx / cell_size)
        cell_y = math.floor(cy / cell_size)
        suppressed = False
        for bx in (cell_x - 1, cell_x, cell_x + 1):
            for by in (cell_y - 1, cell_y, cell_y + 1):
                for other_x, other_y in buckets.get((bx, by), ()):
                    if abs(cx - other_x) <= nms_dist and abs(cy - other_y) <= nms_dist:
                        suppressed = True
                        break
                if suppressed:
                    break
            if suppressed:
                break
        if not suppressed:
            kept.append({"cx": cx, "cy": cy, "score": sc, "white": white, "scale": scale})
            buckets.setdefault((cell_x, cell_y), []).append((cx, cy))
    return kept


def _match_template_ncc(haystack, needle):
    """Uses cv2.matchTemplate if available, else fast FFT-based NCC in pure NumPy."""
    if _HAS_CV2:
        return cv2.matchTemplate(haystack, needle, cv2.TM_CCOEFF_NORMED)

    H, W = haystack.shape
    h, w = needle.shape
    if h > H or w > W:
        return np.zeros((1, 1), dtype=np.float32)

    t = needle.astype(np.float64)
    t_zero = t - t.mean()
    t_norm = np.sqrt(np.sum(t_zero ** 2))
    if t_norm <= 1e-6:
        return np.zeros((H - h + 1, W - w + 1), dtype=np.float32)

    fh = 1 << (H + h - 1).bit_length()
    fw = 1 << (W + w - 1).bit_length()
    f_img = np.fft.rfft2(haystack.astype(np.float64), s=(fh, fw))
    f_tpl = np.fft.rfft2(t_zero[::-1, ::-1], s=(fh, fw))
    corr = np.fft.irfft2(f_img * f_tpl, s=(fh, fw))[h - 1 : H, w - 1 : W]

    img64 = haystack.astype(np.float64)
    s1 = np.pad(img64, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    s2 = np.pad(img64 * img64, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    win_sum = s1[h:, w:] - s1[:-h, w:] - s1[h:, :-w] + s1[:-h, :-w]
    win_sq = s2[h:, w:] - s2[:-h, w:] - s2[h:, :-w] + s2[:-h, :-w]
    n = float(h * w)
    var = np.maximum(win_sq - (win_sum ** 2) / n, 1e-6)
    denom = t_norm * np.sqrt(var)
    return (corr / denom).astype(np.float32)


def _fallback_winrt_ocr(pil_img):
    """Lightweight standalone WinRT OCR fallback if ScnFndr's ocr_fn is not passed."""
    gray = pil_img.convert("L")
    w, h = gray.size
    if h < 100 or w < 240:
        scale = max(2, min(4, int(round(130 / max(1, h)))))
        gray = gray.resize((w * scale, h * scale), _RESAMPLE_LANCZOS)
    arr = np.asarray(gray, dtype=np.uint8)
    if arr.size >= 16:
        border = np.concatenate([arr[0, :], arr[-1, :], arr[:, 0], arr[:, -1]])
        if float(border.mean()) < 128.0:
            gray = ImageOps.invert(gray)
    gray = ImageOps.expand(ImageOps.autocontrast(gray, cutoff=1), border=24, fill=255)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp_path = tf.name
        gray.save(tmp_path, format="PNG")
        esc = tmp_path.replace("'", "''")
        ps = (
            "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
            "$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]; "
            "$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]; "
            "$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]; "
            "$asTask=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]; "
            "function Await($op,$type){$m=$asTask.MakeGenericMethod($type);$t=$m.Invoke($null,@($op));$t.Wait();return $t.Result}; "
            f"$f=Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{esc}')) ([Windows.Storage.StorageFile]); "
            "$s=Await ($f.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]); "
            "$d=Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($s)) ([Windows.Graphics.Imaging.BitmapDecoder]); "
            "$b=Await ($d.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]); "
            "$e=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages(); "
            "if($e -ne $null){$r=Await ($e.RecognizeAsync($b)) ([Windows.Media.Ocr.OcrResult]); Write-Output $r.Text}; $s.Dispose()"
        )
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps],
            capture_output=True, text=True, timeout=4.0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return (proc.stdout or "").strip()
    except Exception:
        return ""
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _match_ocr_text(raw, spec, thresh):
    norm = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (raw or "").lower())).strip()
    if not norm:
        return False, 0.0
    best = 0.0
    for phrase in [p.strip().lower() for p in re.split(r"[|,]", spec) if p.strip()]:
        if phrase in norm:
            return True, 1.0
        s = difflib.SequenceMatcher(None, phrase, norm).ratio()
        if s > best:
            best = s
    return best >= thresh, best


class EvidenceCollector:
    def __init__(self, config_path=CONFIG_FILE):
        self.config_path = Path(config_path)
        self._last_mtime = -1
        self._last_reload_check = 0.0
        self._reload_check_interval = 0.20
        self.cfg = dict(DEFAULT_CONFIG)
        self._lock = threading.Lock()
        self._work_w = 760
        self._templates = []
        ensure_setup()
        self.reload_if_changed(force=True)
        self._build_templates()

    def reload_if_changed(self, force=False):
        now_mono = time.monotonic()
        if not force and (now_mono - self._last_reload_check) < self._reload_check_interval:
            return False
        self._last_reload_check = now_mono
        if not self.config_path.exists():
            return False
        try:
            mt = self.config_path.stat().st_mtime_ns
        except OSError:
            return False
        if not force and mt == self._last_mtime:
            return False
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                merged = dict(DEFAULT_CONFIG)
                merged.update(data)
                ver = int(data.get("config_version", 1))
                if ver < 16:
                    merged["config_version"] = 16
                    merged.setdefault("gray_eye_threshold", 0.66)
                    if "hold_key" not in data or ver < 9:
                        merged["hold_key"] = "s"
                    if float(data.get("duration_sec", 5.0)) == 5.0:
                        merged["duration_sec"] = 15.0
                    merged["search_roi"] = [0.02, 0.08, 0.92, 0.80]
                    merged["compact_eye_scales"] = [0.014, 0.017, 0.021, 0.026]
                    merged["compact_edge_threshold"] = 0.62
                    merged["compact_min_contrast"] = 28.0
                    merged["eye_white_max"] = 0.92
                    merged["eye_edge_threshold"] = 0.46
                    merged["white_eye_edge_threshold"] = 0.405
                    merged["white_eye_min_edge_mean"] = 80.0
                    merged["white_eye_min_edge_std"] = 60.0
                    merged["recover_key"] = data.get("recover_key", "auto")
                    merged["recover_max_taps"] = int(data.get("recover_max_taps", 4))
                    merged["recover_tap_ms"] = float(data.get("recover_tap_ms", 45.0))
                    merged["recover_settle_ms"] = float(data.get("recover_settle_ms", 65.0))
                    merged["recover_cooldown_sec"] = float(data.get("recover_cooldown_sec", 1.80))
                    merged["cruise_pattern"] = "hold_then_bursts"
                    merged["quick_hold_sec"] = 0.48
                    merged["burst_count"] = 3
                    merged["w_pulse_hold_sec"] = 0.13
                    merged["w_pulse_rest_sec"] = 0.055
                    merged["w_settle_sec"] = 0.004
                    merged["max_pause_sec"] = 1.50
                    merged["clear_frames"] = 2
                    merged["click_cooldown_sec"] = 0.30
                    merged["target_clicks"] = 4
                    merged["high_conf_bypass"] = 0.52
                    merged["predict_lead_ms"] = 34.0
                    merged["predict_damping"] = 0.80
                    if float(data.get("eye_white_threshold", 0.17)) == 0.17:
                        merged["eye_white_threshold"] = 0.18
                    self.config_path.write_text(json.dumps(merged, indent=2), encoding="utf-8")
                    mt = self.config_path.stat().st_mtime_ns
                self.cfg = merged
                self._last_mtime = mt
                self._build_templates()
                return True
        except Exception:
            pass
        return False

    def _build_templates(self):
        built = []
        eye_img = _load_eye_rgba()
        ew, eh = eye_img.size
        ey_arr = np.array(eye_img)
        ey_gray = np.asarray(eye_img.convert("L"), dtype=np.float32)
        ey_mask = (ey_arr[:, :, 3] > 20).astype(np.float32)

        for wr in self.cfg.get("eye_scales", DEFAULT_CONFIG["eye_scales"]):
            tw = max(10, int(round(self._work_w * float(wr))))
            th = max(7, int(round(tw * eh / max(1, ew))))
            tg = np.asarray(Image.fromarray(ey_gray).resize((tw, th), _RESAMPLE_BILINEAR), dtype=np.float32)
            tm = np.asarray(Image.fromarray((ey_mask * 255).astype(np.uint8)).resize((tw, th), _RESAMPLE_BILINEAR), dtype=np.float32)
            tm = (tm > 127.0).astype(np.float32)
            te = _sobel_np(tg) * tm
            built.append(("star", float(wr), tw, th, te))
            built.append(("star_gray", float(wr), tw, th, (tg, tm)))

        c_img = _load_compact_eye_rgba()
        cw_0, ch_0 = c_img.size
        c_arr = np.array(c_img)
        c_gray = np.asarray(c_img.convert("L"), dtype=np.float32)
        c_mask = (c_arr[:, :, 3] > 20).astype(np.float32)
        for wr in self.cfg.get("compact_eye_scales", DEFAULT_CONFIG["compact_eye_scales"]):
            tw = max(10, int(round(self._work_w * float(wr))))
            th = max(8, int(round(tw * ch_0 / max(1, cw_0))))
            tg = np.asarray(Image.fromarray(c_gray).resize((tw, th), _RESAMPLE_BILINEAR), dtype=np.float32)
            tm = np.asarray(Image.fromarray((c_mask * 255).astype(np.uint8)).resize((tw, th), _RESAMPLE_BILINEAR), dtype=np.float32)
            tm = (tm > 127.0).astype(np.float32)
            te = _sobel_np(tg) * tm
            built.append(("compact", float(wr), tw, th, te))

        self._templates = built

    def check_collect_prompt(self, sct, box, ocr_fn=None):
        """Returns (passed: bool, raw_text: str, score: float)."""
        self.reload_if_changed()
        gx, gy, w, h = box
        rx, ry, rw, rh = self.cfg.get("ocr_roi", DEFAULT_CONFIG["ocr_roi"])
        shot = sct.grab({
            "left": gx + int(round(w * rx)),
            "top": gy + int(round(h * ry)),
            "width": max(8, int(round(w * rw))),
            "height": max(8, int(round(h * rh))),
        })
        crop = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        fn = ocr_fn or _fallback_winrt_ocr
        raw = fn(crop)
        ok, score = _match_ocr_text(
            raw,
            self.cfg.get("ocr_text", DEFAULT_CONFIG["ocr_text"]),
            float(self.cfg.get("ocr_threshold", 0.68)),
        )
        return ok, raw, score

    def _scan_bgra(self, bgra_arr, orig_w, orig_h, roi_offset=(0.0, 0.0), roi_scale=(1.0, 1.0), apply_hud_mask=True):
        """Core fast BGRA->Sobel->NCC dual-template eye scanner with gamma/white-texture hardening."""
        work_w = max(48, int(round(self._work_w * roi_scale[0])))
        work_h = max(36, int(round(work_w * (orig_h / max(1, orig_w)))))

        if _HAS_CV2:
            small_bgra = cv2.resize(bgra_arr, (work_w, work_h), interpolation=cv2.INTER_LINEAR)
            gray = cv2.cvtColor(small_bgra, cv2.COLOR_BGRA2GRAY).astype(np.float32)
            gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
            edge = np.hypot(gx, gy)
            white_map = (np.min(small_bgra[:, :, :3], axis=2) >= 185).astype(np.float32)
        else:
            rgb_full = bgra_arr[:, :, 2::-1]
            pil_small = Image.fromarray(rgb_full, "RGB").resize((work_w, work_h), _RESAMPLE_BILINEAR)
            rgb = np.asarray(pil_small, dtype=np.uint8)
            gray = np.asarray(pil_small.convert("L"), dtype=np.float32)
            edge = _sobel_np(gray)
            white_map = (np.min(rgb, axis=2) >= 185).astype(np.float32)

        edge_thr = float(self.cfg.get("eye_edge_threshold", 0.46))
        white_edge_thr = float(self.cfg.get("white_eye_edge_threshold", 0.405))
        gray_eye_thr = float(self.cfg.get("gray_eye_threshold", 0.66))
        white_em_min = float(self.cfg.get("white_eye_min_edge_mean", 80.0))
        white_es_min = float(self.cfg.get("white_eye_min_edge_std", 60.0))
        compact_thr = float(self.cfg.get("compact_edge_threshold", 0.62))
        white_thr = float(self.cfg.get("eye_white_threshold", 0.18))
        white_max = float(self.cfg.get("eye_white_max", 0.92))
        min_edge_mean = float(self.cfg.get("min_edge_mean", 18.0))
        min_edge_std = float(self.cfg.get("min_edge_std", 22.0))
        min_contrast = float(self.cfg.get("min_luma_contrast", 16.0))
        compact_contrast = float(self.cfg.get("compact_min_contrast", 28.0))
        nms_dist = float(self.cfg.get("nms_min_dist", 0.045))

        ox, oy = roi_offset
        sx, sy = roi_scale
        templates = [t for t in self._templates if t[3] <= work_h and t[2] <= work_w]

        def _scan_template(template):
            kind, wr, tw, th, te = template
            if kind == "star_gray":
                if not _HAS_CV2:
                    return []
                tg_g, tm_g = te
                thr = gray_eye_thr
                c_req = min_contrast
                res = cv2.matchTemplate(gray, tg_g, cv2.TM_CCOEFF_NORMED, mask=tm_g)
                res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)
            else:
                thr = compact_thr if kind == "compact" else min(edge_thr, white_edge_thr)
                c_req = compact_contrast if kind == "compact" else min_contrast
                res = _match_template_ncc(edge, te)
            # Above-threshold response maps often contain dense plateaus around a
            # single eye. Local peaks avoid repeating percentile work for each pixel.
            if _HAS_CV2 and res.size > 0:
                peak_map = cv2.dilate(res, np.ones((3, 3), dtype=np.uint8))
                peak_mask = (res >= thr) & (res >= (peak_map - 1e-6))
                peak_y, peak_x = np.where(peak_mask)
            else:
                peak_y, peak_x = np.where(res >= thr)
            # Bound worst-case Python post-processing while retaining the strongest
            # matches from every template scale. All original quality gates remain.
            if peak_x.size > 384:
                peak_scores = res[peak_y, peak_x]
                keep_idx = np.argpartition(peak_scores, -384)[-384:]
                keep_idx = keep_idx[np.argsort(peak_scores[keep_idx])[::-1]]
                py, px = peak_y[keep_idx], peak_x[keep_idx]
            else:
                py, px = peak_y, peak_x
            local = []
            for y, x in zip(py, px):
                sc_val = float(res[y, x])
                cx = ox + ((x + tw * 0.5) / work_w) * sx
                cy = oy + ((y + th * 0.5) / work_h) * sy
                if apply_hud_mask:
                    if cx > 0.72 and cy < 0.42:
                        continue
                    if cx > 0.80 and cy > 0.86:
                        continue
                    if cx < 0.22 and cy > 0.93:
                        continue
                patch_w = white_map[y : y + th, x : x + tw]
                w_ratio = float(patch_w.mean()) if patch_w.size else 0.0
                if w_ratio < white_thr or w_ratio > white_max:
                    continue

                patch_e = edge[y : y + th, x : x + tw]
                em = float(patch_e.mean())
                es = float(patch_e.std())
                if em < min_edge_mean or es < min_edge_std:
                    continue
                # Preserve the special white-on-white eye gate exactly.
                if kind == "star" and sc_val < edge_thr:
                    if em < white_em_min or es < white_es_min:
                        continue

                patch_g = gray[y : y + th, x : x + tw]
                p10, p90 = np.percentile(patch_g, (10.0, 90.0))
                if (float(p90) - float(p10)) < c_req:
                    continue
                local.append((sc_val, w_ratio, wr, cx, cy))
            return local

        # OpenCV's template matcher releases the GIL. Evaluating the seven scale
        # templates in parallel removes the serial scale-by-scale scan, while
        # the no-OpenCV FFT fallback stays sequential to avoid excess memory use.
        if _HAS_CV2 and len(templates) > 1:
            cands = []
            for found in _EYE_MATCH_POOL.map(_scan_template, templates):
                cands.extend(found)
        else:
            cands = []
            for template in templates:
                cands.extend(_scan_template(template))

        cands.sort(reverse=True)
        return _nms_eye_candidates(cands, nms_dist)

    def find_eyes_pil(self, full_img):
        """Detects all visible evidence eye icons in a PIL Image."""
        self.reload_if_changed()
        rgba = np.asarray(full_img.convert("RGBA"))
        bgra = rgba[:, :, [2, 1, 0, 3]]
        sx, sy, sw, sh = self.cfg.get("search_roi", DEFAULT_CONFIG["search_roi"])
        H, W = bgra.shape[:2]
        x1, y1 = int(round(W * sx)), int(round(H * sy))
        x2, y2 = int(round(W * (sx + sw))), int(round(H * (sy + sh)))
        sub = bgra[y1:y2, x1:x2]
        return self._scan_bgra(sub, sub.shape[1], sub.shape[0], roi_offset=(sx, sy), roi_scale=(sw, sh))

    def find_eyes(self, sct, box):
        """Grabs only the playable search_roi (~20-25ms total scan)."""
        self.reload_if_changed()
        gx, gy, w, h = box
        sx, sy, sw, sh = self.cfg.get("search_roi", DEFAULT_CONFIG["search_roi"])
        left = gx + int(round(w * sx))
        top = gy + int(round(h * sy))
        cw = max(16, int(round(w * sw)))
        ch = max(16, int(round(h * sh)))
        shot = sct.grab({"left": left, "top": top, "width": cw, "height": ch})
        bgra = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        return self._scan_bgra(bgra, shot.width, shot.height, roi_offset=(sx, sy), roi_scale=(sw, sh))

    def find_eye_near(self, sct, box, cx, cy, rx=0.11, ry=0.13):
        """Ultra-fast (<3ms) local ROI scan around a previously spotted eye."""
        self.reload_if_changed()
        gx, gy, w, h = box
        x1 = max(0.0, cx - rx)
        y1 = max(0.0, cy - ry)
        x2 = min(1.0, cx + rx)
        y2 = min(1.0, cy + ry)
        rw = max(0.05, x2 - x1)
        rh = max(0.05, y2 - y1)
        left = gx + int(round(w * x1))
        top = gy + int(round(h * y1))
        cw = max(16, int(round(w * rw)))
        ch = max(16, int(round(h * rh)))
        shot = sct.grab({"left": left, "top": top, "width": cw, "height": ch})
        bgra = np.frombuffer(shot.bgra, dtype=np.uint8).reshape(shot.height, shot.width, 4)
        return self._scan_bgra(bgra, shot.width, shot.height, roi_offset=(x1, y1), roi_scale=(rw, rh), apply_hud_mask=True)

    def run_session(self, sct, box, send_key, move_abs, click_at, get_box, should_abort, ocr_fn=None):
        """
        Full self-contained Evidence Collector session:
          - Holds `hold_key` (default 's') while no eye is visible.
          - Pauses `hold_key` when any eye is seen, fires 1 predicted lead click
            (if moving) + up to `target_clicks` rapid direct clicks on the locked
            target (`pick`), exiting early the instant the eye disappears.
        """
        self.reload_if_changed()
        prompt_ok = False
        raw_txt = ""
        for _ in range(3):
            if should_abort():
                return False
            prompt_ok, raw_txt, _sc = self.check_collect_prompt(sct, box, ocr_fn=ocr_fn)
            if prompt_ok:
                break
            time.sleep(0.12)

        if not prompt_ok:
            print(f"[EVIDCOLL] Prompt not found (OCR={raw_txt!r}).", flush=True)
            return False

        hold_key = str(self.cfg.get("hold_key", "s") or "s").strip().lower()
        hold_lbl = hold_key.upper()
        rec_cfg = str(self.cfg.get("recover_key", "auto") or "auto").strip().lower()
        if rec_cfg == "auto":
            recover_key = "w" if hold_key == "s" else ("s" if hold_key == "w" else "")
        else:
            recover_key = "" if rec_cfg in ("none", "off", "false") else rec_cfg
        recover_max_taps = max(0, int(self.cfg.get("recover_max_taps", 4)))
        recover_tap_sec = max(0.015, float(self.cfg.get("recover_tap_ms", 45.0)) / 1000.0)
        recover_settle_sec = max(0.020, float(self.cfg.get("recover_settle_ms", 65.0)) / 1000.0)
        recover_cd = max(0.40, float(self.cfg.get("recover_cooldown_sec", 1.80)))
        dur = float(self.cfg.get("duration_sec", 15.0))
        cruise_pattern = str(self.cfg.get("cruise_pattern", "hold_then_bursts") or "hold_then_bursts").strip().lower()
        quick_hold_sec = max(0.10, float(self.cfg.get("quick_hold_sec", 0.48)))
        burst_count = max(1, int(self.cfg.get("burst_count", 3)))
        pulse_hold = float(self.cfg.get("w_pulse_hold_sec", 0.13))
        pulse_rest = float(self.cfg.get("w_pulse_rest_sec", 0.055))
        settle_sec = float(self.cfg.get("w_settle_sec", 0.004))
        click_cd = float(self.cfg.get("click_cooldown_sec", 0.30))
        target_clicks = max(1, int(self.cfg.get("target_clicks", 4)))
        lead_sec = float(self.cfg.get("predict_lead_ms", 34.0)) / 1000.0
        damping = float(self.cfg.get("predict_damping", 0.80))
        confirm_frames = max(1, int(self.cfg.get("confirm_frames", 2)))
        clear_frames = max(1, int(self.cfg.get("clear_frames", 2)))
        high_conf_bypass = float(self.cfg.get("high_conf_bypass", 0.52))
        max_pause_sec = float(self.cfg.get("max_pause_sec", 1.50))

        print(f"[EVIDCOLL] Prompt confirmed ({raw_txt!r}) -> Cruise {hold_lbl} (pause-on-any-eye) for {dur:.1f}s", flush=True)

        clicked_hist = []    # [(cx, cy, ts)]
        prev_tracks = []     # [(cx, cy, vx, vy, hits, ts)]
        unclicked_seen = []  # [(cx, cy, score, ts)] eyes spotted during pause not yet clicked
        w_held = False
        w_phase_ts = time.time()
        pause_started_at = None
        last_recover_ts = 0.0
        miss_streak = 0
        active_move_sec = 0.0
        session_start = w_phase_ts
        max_wall_sec = max(dur * 3.5, dur + 30.0)
        cruise_phase = "quick_hold" if cruise_pattern == "hold_then_bursts" else "burst"
        bursts_done = 0

        def _active_elapsed():
            return active_move_sec + ((time.time() - w_phase_ts) if w_held else 0.0)

        def _time_done():
            return _active_elapsed() >= dur or (time.time() - session_start) >= max_wall_sec

        def _set_hold(down):
            nonlocal w_held, w_phase_ts, active_move_sec
            now_h = time.time()
            if down and not w_held:
                send_key(hold_key, True)
                w_held = True
                w_phase_ts = now_h
            elif not down and w_held:
                active_move_sec += max(0.0, now_h - w_phase_ts)
                send_key(hold_key, False)
                w_held = False

        try:
            _set_hold(True)

            while not _time_done() and not should_abort():
                box = get_box()
                if box is None:
                    break

                # Ordered cruise: quick hold -> downward bursts -> repeat (pause time excluded from duration)
                now_p = time.time()
                if w_held and pulse_rest > 0.0 and pulse_hold > 0.0:
                    target_hold = quick_hold_sec if cruise_phase == "quick_hold" else pulse_hold
                    if (now_p - w_phase_ts) >= target_hold:
                        _set_hold(False)
                        time.sleep(pulse_rest)
                        if _time_done() or should_abort():
                            break
                        if cruise_pattern == "hold_then_bursts":
                            if cruise_phase == "quick_hold":
                                cruise_phase = "burst"
                                bursts_done = 0
                            else:
                                bursts_done += 1
                                if bursts_done >= burst_count:
                                    cruise_phase = "quick_hold"
                                    bursts_done = 0
                        _set_hold(True)

                eyes = self.find_eyes(sct, box)
                t_scan = time.time()
                clicked_hist = [(x, y, t) for (x, y, t) in clicked_hist if t_scan - t < click_cd]

                # Update EMA velocity & hit streak for all visible eyes
                new_tracks = []
                recent = [tr for tr in prev_tracks if 0.010 <= (t_scan - tr[5]) <= 0.18]
                for e in eyes:
                    vx = vy = 0.0
                    hits = 1
                    if recent:
                        cand = min(recent, key=lambda p: abs(p[0] - e["cx"]) + abs(p[1] - e["cy"]))
                        if abs(cand[0] - e["cx"]) <= 0.09 and abs(cand[1] - e["cy"]) <= 0.09:
                            dt_p = max(0.010, t_scan - cand[5])
                            raw_vx = max(-0.65, min(0.65, (e["cx"] - cand[0]) / dt_p))
                            raw_vy = max(-0.65, min(0.65, (e["cy"] - cand[1]) / dt_p))
                            if cand[2] != 0.0 or cand[3] != 0.0:
                                vx = (0.5 * raw_vx) if (raw_vx * cand[2] < 0) else (0.65 * raw_vx + 0.35 * cand[2])
                                vy = (0.5 * raw_vy) if (raw_vy * cand[3] < 0) else (0.65 * raw_vy + 0.35 * cand[3])
                            else:
                                vx, vy = raw_vx, raw_vy
                            hits = cand[4] + 1
                    e["vx"], e["vy"], e["hits"] = vx, vy, hits
                    new_tracks.append((e["cx"], e["cy"], vx, vy, hits, t_scan))

                if eyes:
                    miss_streak = 0
                    if pause_started_at is None:
                        pause_started_at = t_scan

                    unclicked = [
                        e for e in eyes
                        if all(abs(e["cx"] - hx) > 0.042 or abs(e["cy"] - hy) > 0.042 for hx, hy, _ in clicked_hist)
                    ]

                    # Never resume hold_key while an unclicked eye is present; only enforce max_pause_sec
                    # when no unclicked eye remains (e.g., stuck on already-clicked eyes).
                    if unclicked or (t_scan - pause_started_at) < max_pause_sec:
                        if w_held:
                            _set_hold(False)
                            print(f"[EVIDCOLL] Eye(s) seen ({len(eyes)}) -> Pausing {hold_lbl}", flush=True)
                    elif not w_held and not _time_done() and not should_abort():
                        _set_hold(True)
                        print(f"[EVIDCOLL] Max pause reached -> Resuming {hold_lbl}", flush=True)

                    # Track confirmed/high-conf unclicked eyes seen while paused so overshoot recovery
                    # only triggers if an unclicked eye vanishes without being clicked.
                    for e in unclicked:
                        if e["hits"] >= confirm_frames or e["score"] >= 0.48:
                            unclicked_seen = [
                                (ux, uy, usc, uts) for (ux, uy, usc, uts) in unclicked_seen
                                if (t_scan - uts) < 1.2 and (abs(e["cx"] - ux) > 0.075 or abs(e["cy"] - uy) > 0.075)
                            ]
                            unclicked_seen.append((e["cx"], e["cy"], e["score"], t_scan))

                    target = next(
                        (e for e in unclicked if e["hits"] >= confirm_frames or e["score"] >= high_conf_bypass),
                        None,
                    )
                    if target is not None:
                        if w_held:
                            _set_hold(False)
                        vx, vy = target.get("vx", 0.0), target.get("vy", 0.0)
                        gx, gy, w, h = box
                        pre_x = max(0.02, min(0.98, target["cx"] + vx * 0.015))
                        pre_y = max(0.02, min(0.98, target["cy"] + vy * 0.015))
                        move_abs(gx + w * pre_x, gy + h * pre_y)
                        if settle_sec > 0.0:
                            time.sleep(settle_sec)

                        fresh = self.find_eye_near(sct, box, target["cx"], target["cy"])
                        t_lock = time.time()
                        if fresh:
                            pick = min(fresh, key=lambda f: abs(f["cx"] - target["cx"]) + abs(f["cy"] - target["cy"]))
                            if abs(pick["cx"] - target["cx"]) > 0.09 or abs(pick["cy"] - target["cy"]) > 0.09:
                                pick = target
                        else:
                            pick = target

                        dt_v = t_lock - t_scan
                        if dt_v >= 0.006:
                            lvx = max(-0.65, min(0.65, (pick["cx"] - target["cx"]) / dt_v))
                            lvy = max(-0.65, min(0.65, (pick["cy"] - target["cy"]) / dt_v))
                            if vx != 0.0 or vy != 0.0:
                                vx = (0.5 * lvx) if (lvx * vx < 0) else (0.60 * vx + 0.40 * lvx)
                                vy = (0.5 * lvy) if (lvy * vy < 0) else (0.60 * vy + 0.40 * lvy)
                            else:
                                vx, vy = lvx, lvy

                        # 1. Optional lead click only if target is genuinely moving
                        if math.hypot(vx, vy) > 0.04:
                            pred_cx = max(0.02, min(0.98, pick["cx"] + vx * lead_sec * damping))
                            pred_cy = max(0.02, min(0.98, pick["cy"] + vy * lead_sec * damping))
                            click_at(gx + w * pred_cx, gy + h * pred_cy, f"EyePred({pick['score']:.2f})")

                        # 2. Up to `target_clicks` rapid direct clicks on locked target (`pick`),
                        #    exiting early if a <3ms near-scan confirms the eye already disappeared.
                        last_cx, last_cy = pick["cx"], pick["cy"]
                        for c_idx in range(target_clicks):
                            if _time_done() or should_abort():
                                break
                            if c_idx > 0:
                                chk = self.find_eye_near(sct, box, last_cx, last_cy, rx=0.075, ry=0.09)
                                if not chk:
                                    break
                                near = min(chk, key=lambda f: abs(f["cx"] - last_cx) + abs(f["cy"] - last_cy))
                                if abs(near["cx"] - last_cx) <= 0.06 and abs(near["cy"] - last_cy) <= 0.06:
                                    last_cx, last_cy = near["cx"], near["cy"]
                                    pick = near
                            click_at(gx + w * last_cx, gy + h * last_cy, f"Eye({pick['score']:.2f})")

                        t_done = time.time()
                        pause_started_at = t_done
                        clicked_hist.append((last_cx, last_cy, t_done))
                        # Remove from unclicked_seen so a successful click never triggers reverse recovery
                        unclicked_seen = [
                            (ux, uy, usc, uts) for (ux, uy, usc, uts) in unclicked_seen
                            if abs(ux - last_cx) > 0.085 or abs(uy - last_cy) > 0.085
                        ]
                    elif unclicked:
                        if w_held:
                            _set_hold(False)
                        gx, gy, w, h = box
                        move_abs(gx + w * unclicked[0]["cx"], gy + h * unclicked[0]["cy"])
                else:
                    miss_streak += 1
                    # Overshoot recovery: if paused on an unclicked eye that vanished before being clicked,
                    # check wider local ROI first (border drift), then inch reverse key (e.g. W) to re-acquire.
                    unclicked_seen = [
                        (ux, uy, usc, uts) for (ux, uy, usc, uts) in unclicked_seen
                        if (t_scan - uts) < 1.0 and all(abs(ux - hx) > 0.05 or abs(uy - hy) > 0.05 for hx, hy, _ in clicked_hist)
                    ]
                    if (
                        unclicked_seen
                        and not w_held
                        and recover_key
                        and recover_max_taps > 0
                        and (t_scan - last_recover_ts) >= recover_cd
                        and not _time_done()
                        and not should_abort()
                    ):
                        ux, uy, _usc, _uts = unclicked_seen[-1]
                        near_chk = self.find_eye_near(sct, box, ux, uy, rx=0.14, ry=0.16)
                        if near_chk:
                            pick = min(near_chk, key=lambda f: abs(f["cx"] - ux) + abs(f["cy"] - uy))
                            gx, gy, w, h = box
                            click_at(gx + w * pick["cx"], gy + h * pick["cy"], f"EyeEdge({pick['score']:.2f})")
                            clicked_hist.append((pick["cx"], pick["cy"], time.time()))
                            unclicked_seen = []
                            miss_streak = 0
                        else:
                            last_recover_ts = t_scan
                            print(f"[EVIDCOLL] Unclicked eye vanished on pause -> Inching {recover_key.upper()} to re-acquire", flush=True)
                            reacquired = False
                            for _tap in range(recover_max_taps):
                                if _time_done() or should_abort():
                                    break
                                send_key(recover_key, True)
                                try:
                                    time.sleep(recover_tap_sec)
                                finally:
                                    send_key(recover_key, False)
                                time.sleep(recover_settle_sec)
                                chk = self.find_eyes(sct, box)
                                if chk:
                                    print(f"[EVIDCOLL] Re-acquired eye after {recover_key.upper()} tap", flush=True)
                                    reacquired = True
                                    miss_streak = 0
                                    pause_started_at = time.time()
                                    break
                            if not reacquired:
                                unclicked_seen = []
                    if miss_streak >= clear_frames:
                        pause_started_at = None
                        unclicked_seen = []
                        if not w_held and not _time_done() and not should_abort():
                            _set_hold(True)
                            print(f"[EVIDCOLL] Eyes cleared -> Resuming {hold_lbl}", flush=True)

                prev_tracks = new_tracks
                time.sleep(0.002)
        finally:
            _set_hold(False)
            print(f"[EVIDCOLL] {dur:.0f}s Evidence run finished (active_move={active_move_sec:.2f}s).", flush=True)
        return True


_DEFAULT_COLLECTOR = None


def get_collector():
    global _DEFAULT_COLLECTOR
    if _DEFAULT_COLLECTOR is None:
        _DEFAULT_COLLECTOR = EvidenceCollector()
    return _DEFAULT_COLLECTOR


def check_collect_prompt(sct, box, ocr_fn=None):
    return get_collector().check_collect_prompt(sct, box, ocr_fn=ocr_fn)


def find_eyes(sct, box):
    return get_collector().find_eyes(sct, box)


def find_eye_near(sct, box, cx, cy):
    return get_collector().find_eye_near(sct, box, cx, cy)


def get_duration():
    return float(get_collector().cfg.get("duration_sec", 15.0))


def get_predict_params():
    cfg = get_collector().cfg
    return float(cfg.get("predict_lead_ms", 34.0)) / 1000.0, float(cfg.get("predict_damping", 0.80))


def run_evidence_session(sct, box, send_key, move_abs, click_at, get_box, should_abort, ocr_fn=None):
    return get_collector().run_session(sct, box, send_key, move_abs, click_at, get_box, should_abort, ocr_fn=ocr_fn)
