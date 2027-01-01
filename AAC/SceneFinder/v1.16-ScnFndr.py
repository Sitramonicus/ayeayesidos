"""
v1.16-ScnFndr.py — Modular Scene Finder (Strict-Sequence Bounded 4-Worker OCR, Timeout-Guarded Workers, Single-Frame Capture)
Location: D:\\Silver Palace Test\\AAC\\SceneFinder\\v1.16-ScnFndr.py

Features:
  - Two-Pass NP9/Space Pipeline: Precomputed Sobel edge maps + dHash + lazy Windows OCR.
  - Persistent background WinRT OCR worker (~30-60ms/crop, zero per-call PowerShell spawn).
  - Backward-compatible `scenarios` + `quest_pas` (sequential) + `non_quest_pas` (always-on).
  - Action types: "click" (default), "tap_key", "hold_key", "sprint_walk".
  - Bright-text mask diff gate for Perma-Active OCR rules to avoid continuous OCR spam.
"""

import os
import re
import json
import time
import atexit
import base64
import difflib
import tempfile
import threading
import queue
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

try:
    _RESAMPLE_BILINEAR = Image.Resampling.BILINEAR
    _RESAMPLE_LANCZOS = Image.Resampling.LANCZOS
except AttributeError:
    _RESAMPLE_BILINEAR = Image.BILINEAR
    _RESAMPLE_LANCZOS = Image.LANCZOS

BASE_DIR = Path(__file__).resolve().parent
SCENES_DIR = BASE_DIR / "Scenes"
CROPS_DIR = SCENES_DIR / "crops"
SCENARIOS_FILE = SCENES_DIR / "scenarios.json"

DEFAULT_HOLD_E_PAS = {
    "id": "pas_hold_e",
    "label": "Hold E (OCR Backup)",
    "enabled": True,
    "scope": "combat",
    "anchor_roi": None,
    "crop_file": "",
    "dhash": None,
    "dhash_max_dist": 24,
    "edge_threshold": 0.52,
    "ocr_roi": [0.585, 0.885, 0.065, 0.060],
    "ocr_text": "HOLD|HOLD E",
    "ocr_threshold": 0.68,
    "ocr_interval": 0.25,
    "cooldown": 4.5,
    "action_type": "hold_key",
    "key": "e",
    "hold_duration": 2.5,
    "click": None,
}

_OCR_BACKEND = None
try:
    import winocr  # type: ignore
    _OCR_BACKEND = "winocr"
except Exception:
    try:
        import asyncio
        import winsdk.windows.media.ocr as _winsdk_ocr  # type: ignore
        import winsdk.windows.graphics.imaging as _winsdk_img  # type: ignore
        import winsdk.windows.storage.streams as _winsdk_streams  # type: ignore
        _OCR_BACKEND = "winsdk"
    except Exception:
        _OCR_BACKEND = "powershell"


def ensure_dirs():
    SCENES_DIR.mkdir(parents=True, exist_ok=True)
    CROPS_DIR.mkdir(parents=True, exist_ok=True)


def compute_dhash(pil_img, hash_size=8):
    """64-bit horizontal gradient difference hash."""
    gray = pil_img.convert("L").resize((hash_size + 1, hash_size), _RESAMPLE_BILINEAR)
    arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bit_count = int(diff.size)
    packed = np.packbits(diff.reshape(-1), bitorder="big")
    bits = int.from_bytes(packed.tobytes(), "big")
    padding = (-bit_count) & 7
    return bits >> padding if padding else bits


def hamming_distance(h1, h2):
    return (int(h1) ^ int(h2)).bit_count()


def _sobel_magnitude(gray_arr):
    """Pure-NumPy 3x3 Sobel gradient magnitude (background- & brightness-invariant)."""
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


def _prepare_ref_edge(ref_img, max_dim=160):
    """Precomputes normalized Sobel edge map for a reference crop once on reload."""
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


def _sobel_ncc_precomputed(ref_edge, live_img):
    """Fast Sobel-edge NCC against precomputed reference edge map."""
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


def sobel_edge_ncc(ref_img, live_img, max_dim=160):
    """Standalone Sobel-edge NCC helper (compatibility wrapper)."""
    return _sobel_ncc_precomputed(_prepare_ref_edge(ref_img, max_dim=max_dim), live_img)


def _text_contrast_mask(pil_img, min_contrast=14.0):
    """Relative contrast mask (captures both bright-on-dark and dark-on-light UI text)."""
    small = pil_img.convert("L").resize((24, 12), _RESAMPLE_BILINEAR)
    arr = np.asarray(small, dtype=np.uint8)
    p10, p90 = np.percentile(arr, (10.0, 90.0))
    contrast = float(p90 - p10)
    if contrast < min_contrast:
        return None
    med = float(np.median(arr))
    return np.abs(arr.astype(np.float32) - med) >= max(12.0, contrast * 0.35)


def _prep_ocr_image(pil_img):
    """Upscale, auto-invert dark UI backgrounds, and add a 24px quiet-zone border."""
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

    gray = ImageOps.autocontrast(gray, cutoff=1)
    return ImageOps.expand(gray, border=24, fill=255)


class _PersistentWinRTOcr:
    """Keeps one hidden PowerShell WinRT OCR worker alive over stdin/stdout with bounded timeout."""

    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None
        self._reply_q = None

    def _start(self):
        ps_loop = (
            "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
            "$null = [Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]; "
            "$null = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]; "
            "$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]; "
            "$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | "
            "Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and "
            "$_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]; "
            "function Await($op, $type) { $m = $asTask.MakeGenericMethod($type); "
            "$t = $m.Invoke($null, @($op)); $t.Wait(); return $t.Result }; "
            "$eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages(); "
            "while (($p = [Console]::In.ReadLine()) -ne $null) { "
            "if ($p -eq '__EXIT__') { break }; "
            "try { "
            "if ($eng -eq $null) { [Console]::Out.WriteLine('OK:'); continue }; "
            "$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile]); "
            "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]); "
            "$dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder]); "
            "$bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]); "
            "$res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult]); "
            "$stream.Dispose(); "
            "$b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($res.Text)); "
            "[Console]::Out.WriteLine('OK:' + $b64) "
            "} catch { [Console]::Out.WriteLine('ERR:') } }"
        )
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps_loop],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
            creationflags=creation_flags,
        )
        rq = queue.Queue()

        def _reader(p=proc, q_out=rq):
            try:
                while True:
                    line = p.stdout.readline()
                    if not line:
                        break
                    q_out.put(line)
            except Exception:
                pass

        threading.Thread(target=_reader, name="ScnFndr-OcrRead", daemon=True).start()
        self._proc = proc
        self._reply_q = rq

    def _kill_proc_locked(self):
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None
            self._reply_q = None

    def recognize(self, prepped_img, timeout_sec=0.45):
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
                tmp_path = tf.name
            prepped_img.save(tmp_path, format="PNG")
            with self._lock:
                if self._proc is None or self._proc.poll() is not None or self._reply_q is None:
                    self._start()
                while not self._reply_q.empty():
                    try:
                        self._reply_q.get_nowait()
                    except queue.Empty:
                        break
                self._proc.stdin.write(tmp_path + "\n")
                self._proc.stdin.flush()
                try:
                    reply = self._reply_q.get(timeout=timeout_sec).strip()
                except queue.Empty:
                    self._kill_proc_locked()
                    return ""
            if reply.startswith("OK:"):
                return base64.b64decode(reply[3:]).decode("utf-8", errors="ignore").strip()
            return ""
        except Exception:
            with self._lock:
                self._kill_proc_locked()
            return ""
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    def warm_up(self):
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                try:
                    self._start()
                except Exception:
                    pass

    def close(self):
        with self._lock:
            if self._proc is not None:
                try:
                    if self._proc.poll() is None and self._proc.stdin:
                        self._proc.stdin.write("__EXIT__\n")
                        self._proc.stdin.flush()
                except Exception:
                    pass
                try:
                    self._proc.terminate()
                except Exception:
                    pass
                self._proc = None


_PS_WORKERS = tuple(_PersistentWinRTOcr() for _ in range(4))
_PS_WORKER_QUEUE = queue.Queue()
for _w in _PS_WORKERS:
    _PS_WORKER_QUEUE.put(_w)


def shutdown():
    for _w in _PS_WORKERS:
        _w.close()


atexit.register(shutdown)
if _OCR_BACKEND == "powershell":
    def _warm_all_ps():
        for _w in _PS_WORKERS:
            _w.warm_up()
    threading.Thread(target=_warm_all_ps, name="ScnFndr-OcrWarm", daemon=True).start()


def run_windows_ocr(pil_img):
    """Runs Windows built-in WinRT OCR on a small PIL crop."""
    prepped = _prep_ocr_image(pil_img)

    if _OCR_BACKEND == "winocr":
        try:
            res = winocr.recognize_pil_sync(prepped, lang="en")
            return (res.text or "").strip()
        except Exception:
            pass

    if _OCR_BACKEND == "winsdk":
        try:
            rgba = prepped.convert("RGBA")
            raw = rgba.tobytes()

            async def _recognize():
                writer = _winsdk_streams.DataWriter()
                writer.write_bytes(raw)
                ibuf = writer.detach_buffer()
                sbmp = _winsdk_img.SoftwareBitmap.create_copy_from_buffer(
                    ibuf, _winsdk_img.BitmapPixelFormat.RGBA8, rgba.width, rgba.height,
                )
                engine = _winsdk_ocr.OcrEngine.try_create_from_user_profile_languages()
                if engine is None:
                    return ""
                result = await engine.recognize_async(sbmp)
                return result.text or ""

            return asyncio.run(_recognize()).strip()
        except Exception:
            pass

    worker = _PS_WORKER_QUEUE.get()
    try:
        return worker.recognize(prepped)
    finally:
        _PS_WORKER_QUEUE.put(worker)


_CONFUSABLES = str.maketrans({
    "0": "o", "1": "l", "|": "l", "@": "a", "$": "s", "š": "s", "5": "s",
})


def _norm_ocr(text):
    t = (text or "").lower().translate(_CONFUSABLES)
    t = re.sub(r"[^a-z0-9\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def match_ocr_keywords(recognized_text, expected_spec, threshold=0.72):
    """Matches recognized OCR text against '|' or ',' separated expected phrases."""
    if not expected_spec or not expected_spec.strip():
        return True, 1.0
    norm_text = _norm_ocr(recognized_text)
    if not norm_text:
        return False, 0.0

    phrases = []
    for raw_phrase in re.split(r"[|,]", expected_spec):
        phrase = _norm_ocr(raw_phrase)
        if phrase:
            phrases.append(phrase)
    if not phrases:
        return True, 1.0

    best = 0.0
    words = norm_text.split()
    compact_text = norm_text.replace(" ", "")

    for phrase in phrases:
        if phrase in norm_text:
            return True, 1.0
        p_words = phrase.split()
        n = len(p_words)

        if len(words) >= n and n > 0:
            for i in range(len(words) - n + 1):
                score = difflib.SequenceMatcher(None, phrase, " ".join(words[i : i + n])).ratio()
                if score > best:
                    best = score
        else:
            score = difflib.SequenceMatcher(None, phrase, norm_text).ratio()
            if score > best:
                best = score

        compact_phrase = phrase.replace(" ", "")
        if compact_phrase and compact_text:
            plen = len(compact_phrase)
            if len(compact_text) <= plen:
                s = difflib.SequenceMatcher(None, compact_phrase, compact_text).ratio()
                if s > best:
                    best = s
            else:
                for wlen in (max(2, plen - 2), max(2, plen - 1), plen, plen + 1):
                    if wlen > len(compact_text):
                        continue
                    for i in range(len(compact_text) - wlen + 1):
                        s = difflib.SequenceMatcher(None, compact_phrase, compact_text[i : i + wlen]).ratio()
                        if s > best:
                            best = s

    return best >= threshold, best


def _grab_full_pil(sct, box):
    gx, gy, w, h = box
    shot = sct.grab({"left": gx, "top": gy, "width": max(4, w), "height": max(4, h)})
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def _grab_roi_pil(sct, box, roi):
    gx, gy, w, h = box
    rx, ry, rw, rh = roi
    x1 = max(0, min(w - 1, int(round(w * rx))))
    y1 = max(0, min(h - 1, int(round(h * ry))))
    x2 = max(x1 + 2, min(w, int(round(w * (rx + rw)))))
    y2 = max(y1 + 2, min(h, int(round(h * (ry + rh)))))
    shot = sct.grab({"left": gx + x1, "top": gy + y1, "width": max(2, x2 - x1), "height": max(2, y2 - y1)})
    return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def _crop_ratio_pil(full_img, roi):
    w, h = full_img.size
    rx, ry, rw, rh = roi
    x1 = max(0, min(w - 1, int(round(w * rx))))
    y1 = max(0, min(h - 1, int(round(h * ry))))
    x2 = max(x1 + 2, min(w, int(round(w * (rx + rw)))))
    y2 = max(y1 + 2, min(h, int(round(h * (ry + rh)))))
    return full_img.crop((x1, y1, x2, y2))


def _has_valid_action(sc):
    atype = (sc.get("action_type") or "click").lower()
    if atype == "click":
        return bool(sc.get("click"))
    if atype in ("tap_key", "hold_key"):
        return bool((sc.get("key") or "").strip())
    if atype == "sprint_walk":
        return True
    return False


class SceneFinder:
    def __init__(self, scenarios_path=SCENARIOS_FILE, crops_dir=CROPS_DIR):
        self.scenarios_path = Path(scenarios_path)
        self.crops_dir = Path(crops_dir)
        self._last_mtime_ns = -1
        self._last_reload_check = 0.0
        self._reload_check_interval = 0.20
        self._scenarios = []
        self._quest_pas = []
        self._non_quest_pas = []
        self._anchored = []
        self._ocr_only = []
        self._crop_cache = {}  # id -> (PIL.Image, int dhash, precomputed_ref_edge)
        self._pas_mask_cache = {}  # id -> (np.ndarray bool mask, last_ocr_ts, last_ocr_raw)
        self._burst_ocr_cache = {}  # roi_key -> (dhash_int, ts, raw_text)
        self._mru_hits = {}  # id -> last_match_ts
        self._ocr_rr_idx = 0
        self._scenario_rr_idx = 0  # rotating start for time-budgeted saved-scenario scans
        self._eval_last_started = 0
        self._eval_last_completed = 0
        self._cache_lock = threading.RLock()
        self._active_eval_lock = threading.RLock()
        self._active_eval_futures = set()
        self._max_eval_workers = 4
        self._pool = ThreadPoolExecutor(max_workers=self._max_eval_workers, thread_name_prefix="ScnEval")
        ensure_dirs()
        self._ensure_default_file()
        self.reload_if_changed(force=True)

    def _ensure_default_file(self):
        if not self.scenarios_path.exists():
            data = {
                "version": 2,
                "scenarios": [],
                "quest_pas": [],
                "non_quest_pas": [dict(DEFAULT_HOLD_E_PAS)],
            }
            self.scenarios_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def save_data(self, scenarios=None, quest_pas=None, non_quest_pas=None):
        data = {
            "version": 2,
            "scenarios": self._scenarios if scenarios is None else scenarios,
            "quest_pas": self._quest_pas if quest_pas is None else quest_pas,
            "non_quest_pas": self._non_quest_pas if non_quest_pas is None else non_quest_pas,
        }
        self.scenarios_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        self.reload_if_changed(force=True)

    def reload_if_changed(self, force=False):
        now_mono = time.monotonic()
        if not force and (now_mono - self._last_reload_check) < self._reload_check_interval:
            return False
        self._last_reload_check = now_mono
        if not self.scenarios_path.exists():
            if force:
                self._scenarios, self._quest_pas, self._non_quest_pas = [], [], []
                self._anchored, self._ocr_only = [], []
                self._crop_cache.clear()
            return False
        try:
            mtime = self.scenarios_path.stat().st_mtime_ns
        except OSError:
            return False
        if not force and mtime == self._last_mtime_ns:
            return False

        try:
            data = json.loads(self.scenarios_path.read_text(encoding="utf-8"))
        except Exception:
            return False

        scenarios = data.get("scenarios", []) if isinstance(data, dict) else []
        quest_pas = data.get("quest_pas", []) if isinstance(data, dict) else []
        non_quest_pas = data.get("non_quest_pas") if isinstance(data, dict) else None
        if non_quest_pas is None:
            non_quest_pas = [dict(DEFAULT_HOLD_E_PAS)]
            data["non_quest_pas"] = non_quest_pas
            data.setdefault("quest_pas", quest_pas)
            try:
                self.scenarios_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
                mtime = self.scenarios_path.stat().st_mtime_ns
            except Exception:
                pass

        new_cache = {}
        anchored = []
        ocr_only = []
        for sc in scenarios:
            if sc.get("enabled", True):
                if sc.get("anchor_roi"):
                    anchored.append(sc)
                else:
                    ocr_only.append(sc)

        for sc in scenarios + quest_pas + non_quest_pas:
            sid = sc.get("id", "")
            crop_rel = sc.get("crop_file", "")
            if crop_rel:
                crop_path = self.crops_dir / Path(crop_rel).name
                if crop_path.exists():
                    try:
                        img = Image.open(crop_path).convert("RGB")
                        dhash = sc.get("dhash")
                        if dhash is None:
                            dhash = compute_dhash(img)
                        new_cache[sid] = (img, int(dhash), _prepare_ref_edge(img))
                    except Exception:
                        pass
            deny = sc.get("deny")
            if isinstance(deny, dict):
                d_crop_rel = deny.get("crop_file", "")
                if d_crop_rel:
                    d_crop_path = self.crops_dir / Path(d_crop_rel).name
                    if d_crop_path.exists():
                        try:
                            d_img = Image.open(d_crop_path).convert("RGB")
                            d_hash = deny.get("dhash")
                            if d_hash is None:
                                d_hash = compute_dhash(d_img)
                            new_cache[f"{sid}__deny"] = (d_img, int(d_hash), _prepare_ref_edge(d_img))
                        except Exception:
                            pass

        self._scenarios = scenarios
        self._quest_pas = quest_pas
        self._non_quest_pas = non_quest_pas
        self._anchored = anchored
        self._ocr_only = ocr_only
        self._crop_cache = new_cache
        self._last_mtime_ns = mtime
        return True

    def scenario_count(self):
        self.reload_if_changed()
        return len(self._anchored) + len(self._ocr_only)

    def get_pas_lists(self):
        self.reload_if_changed()
        return list(self._quest_pas), list(self._non_quest_pas)

    def _eval_deny(self, sc, sid, grab_fn, ocr_fn, ocr_cache, use_mask_gate=False, ocr_lock=None, roi_lock_fn=None):
        """Evaluates optional deny/restriction clause. Returns (denied, deny_dhash, deny_edge, deny_ocr, deny_ocr_raw)."""
        deny = sc.get("deny")
        if not isinstance(deny, dict) or not deny.get("enabled", False):
            return False, None, None, None, ""
        d_anc = deny.get("anchor_roi")
        d_ocr_roi = deny.get("ocr_roi")
        d_ocr_text = (deny.get("ocr_text") or "").strip()
        if not d_anc and not d_ocr_text:
            return False, None, None, None, ""

        d_dhash_max = int(deny.get("dhash_max_dist", 24))
        d_edge_thresh = float(deny.get("edge_threshold", 0.52))
        d_ocr_thresh = float(deny.get("ocr_threshold", 0.72))

        d_vis_pass = True
        deny_dhash = None
        deny_edge = None
        deny_key = f"{sid}__deny"
        if d_anc and deny_key in self._crop_cache:
            _ref_img, ref_hash, ref_edge = self._crop_cache[deny_key]
            live_anc = grab_fn(d_anc)
            deny_dhash = hamming_distance(ref_hash, compute_dhash(live_anc))
            if deny_dhash > d_dhash_max:
                d_vis_pass = False
                deny_edge = 0.0
            else:
                deny_edge = _sobel_ncc_precomputed(ref_edge, live_anc)
                d_vis_pass = deny_edge >= d_edge_thresh
        elif d_anc:
            d_vis_pass = False

        d_ocr_pass = True
        deny_ocr = None
        deny_ocr_raw = ""
        if d_vis_pass and d_ocr_text:
            target_d_ocr = d_ocr_roi or d_anc
            if target_d_ocr:
                roi_key = tuple(round(float(v), 4) for v in target_d_ocr)
                if ocr_lock is not None and roi_lock_fn is not None:
                    with roi_lock_fn(roi_key):
                        with ocr_lock:
                            cached_raw = ocr_cache.get(roi_key)
                        if cached_raw is not None:
                            deny_ocr_raw = cached_raw
                        else:
                            live_crop = grab_fn(target_d_ocr)
                            if use_mask_gate:
                                mask = _text_contrast_mask(live_crop)
                                if mask is None or int(mask.sum()) < 2:
                                    deny_ocr_raw = ""
                                else:
                                    now_c = time.time()
                                    crop_hash = compute_dhash(live_crop, hash_size=8)
                                    with ocr_lock:
                                        b_prev = self._cache_get(self._burst_ocr_cache, roi_key)
                                        if b_prev is not None and (now_c - b_prev[1]) < 1.50 and hamming_distance(b_prev[0], crop_hash) <= 2:
                                            deny_ocr_raw = b_prev[2]
                                        else:
                                            deny_ocr_raw = None
                                    if deny_ocr_raw is None:
                                        deny_ocr_raw = ocr_fn(live_crop)
                                        with ocr_lock:
                                            self._cache_set(self._burst_ocr_cache, roi_key, (crop_hash, time.time(), deny_ocr_raw))
                            else:
                                deny_ocr_raw = ocr_fn(live_crop)
                            with ocr_lock:
                                ocr_cache[roi_key] = deny_ocr_raw
                else:
                    if roi_key in ocr_cache:
                        deny_ocr_raw = ocr_cache[roi_key]
                    else:
                        live_crop = grab_fn(target_d_ocr)
                        if use_mask_gate:
                            mask = _text_contrast_mask(live_crop)
                            if mask is None or int(mask.sum()) < 2:
                                deny_ocr_raw = ""
                            else:
                                deny_ocr_raw = ocr_fn(live_crop)
                        else:
                            deny_ocr_raw = ocr_fn(live_crop)
                        ocr_cache[roi_key] = deny_ocr_raw
                d_ocr_pass, deny_ocr = match_ocr_keywords(deny_ocr_raw, d_ocr_text, d_ocr_thresh)
            else:
                d_ocr_pass = False
                deny_ocr = 0.0

        denied = bool(d_vis_pass and d_ocr_pass)
        return denied, deny_dhash, deny_edge, deny_ocr, deny_ocr_raw

    def _eval_one(self, sc, grab_fn, ocr_fn, ocr_cache, use_mask_gate=False):
        sid = sc.get("id", "unnamed")
        label = sc.get("label", sid)
        anchor_roi = sc.get("anchor_roi")
        ocr_roi = sc.get("ocr_roi")
        ocr_text = (sc.get("ocr_text") or "").strip()
        dhash_max = int(sc.get("dhash_max_dist", 24))
        edge_thresh = float(sc.get("edge_threshold", 0.52))
        ocr_thresh = float(sc.get("ocr_threshold", 0.72))

        dhash_dist = None
        edge_score = None
        visual_pass = True

        if anchor_roi and sid in self._crop_cache:
            _ref_img, ref_hash, ref_edge = self._crop_cache[sid]
            live_anchor = grab_fn(anchor_roi)
            dhash_dist = hamming_distance(ref_hash, compute_dhash(live_anchor))
            if dhash_dist > dhash_max:
                visual_pass = False
                edge_score = 0.0
            else:
                edge_score = _sobel_ncc_precomputed(ref_edge, live_anchor)
                visual_pass = edge_score >= edge_thresh
        elif anchor_roi:
            visual_pass = False

        ocr_pass = True
        ocr_score = None
        ocr_raw = ""
        if visual_pass and ocr_text:
            target_ocr_roi = ocr_roi or anchor_roi
            if target_ocr_roi:
                roi_key = tuple(round(float(v), 4) for v in target_ocr_roi)
                if roi_key in ocr_cache:
                    ocr_raw = ocr_cache[roi_key]
                else:
                    live_ocr_crop = grab_fn(target_ocr_roi)
                    if use_mask_gate == "contrast_only":
                        # Instant contrast skip for NP9 / Space bursts: skip flat/blank ROIs with zero 2-frame lag
                        mask = _text_contrast_mask(live_ocr_crop)
                        if mask is None or int(mask.sum()) < 2:
                            ocr_raw = ""
                        else:
                            ocr_raw = ocr_fn(live_ocr_crop)
                    elif use_mask_gate:
                        mask = _text_contrast_mask(live_ocr_crop)
                        if mask is None or int(mask.sum()) < 2:
                            ocr_raw = ""
                        else:
                            now = time.time()
                            prev = self._cache_get(self._pas_mask_cache, sid)
                            if anchor_roi:
                                if prev is not None:
                                    prev_mask, prev_ts, prev_raw = prev
                                    diff_ratio = float(np.mean(mask != prev_mask))
                                    if prev_raw is not None and diff_ratio < 0.03 and (now - prev_ts) < 0.75:
                                        ocr_raw = prev_raw
                                    else:
                                        ocr_raw = ocr_fn(live_ocr_crop)
                                        self._cache_set(self._pas_mask_cache, sid, (mask, now, ocr_raw))
                                else:
                                    ocr_raw = ocr_fn(live_ocr_crop)
                                    self._cache_set(self._pas_mask_cache, sid, (mask, now, ocr_raw))
                            else:
                                # Stability gate for OCR-only rules: reject shifting 3D combat backgrounds
                                if prev is None:
                                    self._cache_set(self._pas_mask_cache, sid, (mask, now, None))
                                    ocr_raw = ""
                                else:
                                    prev_mask, prev_ts, prev_raw = prev
                                    diff_ratio = float(np.mean(mask != prev_mask))
                                    if diff_ratio >= 0.08:
                                        self._cache_set(self._pas_mask_cache, sid, (mask, now, None))
                                        ocr_raw = ""
                                    elif prev_raw is not None and diff_ratio < 0.03 and (now - prev_ts) < 0.75:
                                        ocr_raw = prev_raw
                                    else:
                                        ocr_raw = ocr_fn(live_ocr_crop)
                                        self._cache_set(self._pas_mask_cache, sid, (mask, now, ocr_raw))
                    else:
                        ocr_raw = ocr_fn(live_ocr_crop)
                    ocr_cache[roi_key] = ocr_raw
                ocr_pass, ocr_score = match_ocr_keywords(ocr_raw, ocr_text, ocr_thresh)
            else:
                ocr_pass = False
                ocr_score = 0.0

        passed = visual_pass and ocr_pass and _has_valid_action(sc)
        denied = False
        deny_dhash = None
        deny_edge = None
        deny_ocr = None
        deny_ocr_raw = ""
        if passed:
            denied, deny_dhash, deny_edge, deny_ocr, deny_ocr_raw = self._eval_deny(
                sc, sid, grab_fn, ocr_fn, ocr_cache, use_mask_gate=use_mask_gate,
            )
            if denied:
                passed = False
        if edge_score is not None and ocr_score is not None:
            confidence = 0.55 * edge_score + 0.45 * ocr_score
        elif edge_score is not None:
            confidence = edge_score
        elif ocr_score is not None:
            confidence = ocr_score
        else:
            confidence = 0.0

        return {
            "id": sid,
            "label": label,
            "passed": passed,
            "denied": denied,
            "deny_dhash": deny_dhash,
            "deny_edge": deny_edge,
            "deny_ocr": deny_ocr,
            "deny_ocr_raw": deny_ocr_raw,
            "confidence": confidence,
            "visual_pass": visual_pass,
            "dhash_dist": dhash_dist,
            "edge_score": edge_score,
            "ocr_pass": ocr_pass,
            "ocr_score": ocr_score,
            "ocr_raw": ocr_raw,
            "scenario": sc,
        }

    def _cache_get(self, cache, key):
        with self._cache_lock:
            return cache.get(key)

    def _cache_set(self, cache, key, value):
        with self._cache_lock:
            cache[key] = value

    def _make_cached_grabber(self, sct, box, rule_count, shared_roi_cache=None):
        """Capture once where worthwhile; safely memoize all crops for this frame."""
        roi_cache = shared_roi_cache if shared_roi_cache is not None else {}
        cache_lock = threading.RLock()
        full_img = None

        if rule_count >= 3:
            with cache_lock:
                full_entry = roi_cache.get("__full__")
            if full_entry is None or full_entry[0] != box:
                captured = _grab_full_pil(sct, box)
                with cache_lock:
                    full_entry = roi_cache.get("__full__")
                    if full_entry is None or full_entry[0] != box:
                        roi_cache["__full__"] = (box, captured)
                        full_img = captured
                    else:
                        full_img = full_entry[1]
            else:
                full_img = full_entry[1]

            def _grab_from_full(roi):
                rk = tuple(round(float(v), 4) for v in roi)
                with cache_lock:
                    crop = roi_cache.get(rk)
                    if crop is None:
                        crop = _crop_ratio_pil(full_img, roi)
                        roi_cache[rk] = crop
                    return crop

            return _grab_from_full

        def _grab_targeted(roi):
            rk = tuple(round(float(v), 4) for v in roi)
            with cache_lock:
                crop = roi_cache.get(rk)
                if crop is None:
                    crop = _grab_roi_pil(sct, box, roi)
                    roi_cache[rk] = crop
                return crop

        return _grab_targeted

    def _forget_eval_future(self, future):
        with self._active_eval_lock:
            self._active_eval_futures.discard(future)

    def _submit_eval_future(self, fn, rule):
        """Keep no more than four live jobs across overlapping scan deadlines."""
        with self._active_eval_lock:
            self._active_eval_futures = {f for f in self._active_eval_futures if not f.done()}
            if len(self._active_eval_futures) >= self._max_eval_workers:
                return None
            future = self._pool.submit(fn, rule)
            self._active_eval_futures.add(future)
            future.add_done_callback(self._forget_eval_future)
            return future

    def _active_eval_snapshot(self):
        with self._active_eval_lock:
            self._active_eval_futures = {f for f in self._active_eval_futures if not f.done()}
            return set(self._active_eval_futures)

    def _eval_batch_bounded(self, rules, grab_fn, ocr_fn, ocr_cache, use_mask_gate=False, early_exit=False, time_budget_sec=None, t_start=None):
        """Evaluates rules with bounded four-worker checks, shared OCR caches, and an optional deadline."""
        if t_start is None:
            t_start = time.perf_counter()

        ocr_lock = threading.Lock()
        roi_locks_guard = threading.Lock()
        roi_locks = {}
        budget_exceeded = False

        def _get_roi_lock(rk):
            with roi_locks_guard:
                return roi_locks.setdefault(rk, threading.Lock())

        def _eval_safe(sc):
            nonlocal budget_exceeded
            sid = sc.get("id", "unnamed")
            anchor_roi = sc.get("anchor_roi")
            ocr_roi = sc.get("ocr_roi")
            ocr_text = (sc.get("ocr_text") or "").strip()
            dhash_max = int(sc.get("dhash_max_dist", 24))
            edge_thresh = float(sc.get("edge_threshold", 0.52))
            ocr_thresh = float(sc.get("ocr_threshold", 0.72))
            dhash_dist = None
            edge_score = None
            visual_pass = True

            if anchor_roi and sid in self._crop_cache:
                _ref_img, ref_hash, ref_edge = self._crop_cache[sid]
                live_anchor = grab_fn(anchor_roi)
                dhash_dist = hamming_distance(ref_hash, compute_dhash(live_anchor))
                if dhash_dist > dhash_max:
                    visual_pass = False
                    edge_score = 0.0
                else:
                    edge_score = _sobel_ncc_precomputed(ref_edge, live_anchor)
                    visual_pass = edge_score >= edge_thresh
            elif anchor_roi:
                visual_pass = False

            ocr_pass = True
            ocr_score = None
            ocr_raw = ""
            if visual_pass and ocr_text:
                target_ocr_roi = ocr_roi or anchor_roi
                if target_ocr_roi:
                    roi_key = tuple(round(float(v), 4) for v in target_ocr_roi)
                    with _get_roi_lock(roi_key):
                        with ocr_lock:
                            cached_raw = ocr_cache.get(roi_key)
                        if cached_raw is not None:
                            ocr_raw = cached_raw
                        else:
                            live_ocr_crop = grab_fn(target_ocr_roi)
                            if use_mask_gate == "contrast_only":
                                mask = _text_contrast_mask(live_ocr_crop)
                                if mask is None or int(mask.sum()) < 2:
                                    ocr_raw = ""
                                else:
                                    now_c = time.time()
                                    crop_hash = compute_dhash(live_ocr_crop, hash_size=8)
                                    with ocr_lock:
                                        b_prev = self._cache_get(self._burst_ocr_cache, roi_key)
                                        if b_prev is not None and (now_c - b_prev[1]) < 1.50 and hamming_distance(b_prev[0], crop_hash) <= 2:
                                            ocr_raw = b_prev[2]
                                        elif time_budget_sec is not None and (time.perf_counter() - t_start) >= time_budget_sec:
                                            budget_exceeded = True
                                            ocr_raw = ""
                                        else:
                                            ocr_raw = None
                                    if ocr_raw is None:
                                        ocr_raw = ocr_fn(live_ocr_crop)
                                        with ocr_lock:
                                            self._cache_set(self._burst_ocr_cache, roi_key, (crop_hash, time.time(), ocr_raw))
                            elif use_mask_gate:
                                # The per-ROI lock already prevents duplicate work for
                                # identical ROIs. Do not hold the global OCR-cache lock
                                # across WinRT recognition: independent PAS OCRs must run
                                # concurrently on the worker pool.
                                mask = _text_contrast_mask(live_ocr_crop)
                                if mask is None or int(mask.sum()) < 2:
                                    ocr_raw = ""
                                else:
                                    now = time.time()
                                    prev = self._cache_get(self._pas_mask_cache, sid)
                                    if anchor_roi:
                                        if prev is not None:
                                            prev_mask, prev_ts, prev_raw = prev
                                            diff_ratio = float(np.mean(mask != prev_mask))
                                            if prev_raw is not None and diff_ratio < 0.03 and (now - prev_ts) < 0.75:
                                                ocr_raw = prev_raw
                                            else:
                                                ocr_raw = ocr_fn(live_ocr_crop)
                                                self._cache_set(self._pas_mask_cache, sid, (mask, now, ocr_raw))
                                        else:
                                            ocr_raw = ocr_fn(live_ocr_crop)
                                            self._cache_set(self._pas_mask_cache, sid, (mask, now, ocr_raw))
                                    else:
                                        if prev is None:
                                            self._cache_set(self._pas_mask_cache, sid, (mask, now, None))
                                            ocr_raw = ""
                                        else:
                                            prev_mask, prev_ts, prev_raw = prev
                                            diff_ratio = float(np.mean(mask != prev_mask))
                                            if diff_ratio >= 0.08:
                                                self._cache_set(self._pas_mask_cache, sid, (mask, now, None))
                                                ocr_raw = ""
                                            elif prev_raw is not None and diff_ratio < 0.03 and (now - prev_ts) < 0.75:
                                                ocr_raw = prev_raw
                                            else:
                                                ocr_raw = ocr_fn(live_ocr_crop)
                                                self._cache_set(self._pas_mask_cache, sid, (mask, now, ocr_raw))
                            else:
                                ocr_raw = ocr_fn(live_ocr_crop)
                            with ocr_lock:
                                ocr_cache[roi_key] = ocr_raw
                    ocr_pass, ocr_score = match_ocr_keywords(ocr_raw, ocr_text, ocr_thresh)
                else:
                    ocr_pass = False
                    ocr_score = 0.0

            passed = visual_pass and ocr_pass and _has_valid_action(sc)
            denied = False
            deny_dhash = None
            deny_edge = None
            deny_ocr = None
            deny_ocr_raw = ""
            if passed:
                denied, deny_dhash, deny_edge, deny_ocr, deny_ocr_raw = self._eval_deny(
                    sc, sid, grab_fn, ocr_fn, ocr_cache,
                    use_mask_gate=use_mask_gate, ocr_lock=ocr_lock, roi_lock_fn=_get_roi_lock,
                )
                if denied:
                    passed = False
            if passed:
                self._cache_set(self._mru_hits, sid, time.time())
            if edge_score is not None and ocr_score is not None:
                confidence = 0.55 * edge_score + 0.45 * ocr_score
            elif edge_score is not None:
                confidence = edge_score
            elif ocr_score is not None:
                confidence = ocr_score
            else:
                confidence = 0.0
            return {
                "id": sid,
                "label": sc.get("label", sid),
                "passed": passed,
                "denied": denied,
                "deny_dhash": deny_dhash,
                "deny_edge": deny_edge,
                "deny_ocr": deny_ocr,
                "deny_ocr_raw": deny_ocr_raw,
                "confidence": confidence,
                "visual_pass": visual_pass,
                "dhash_dist": dhash_dist,
                "edge_score": edge_score,
                "ocr_pass": ocr_pass,
                "ocr_score": ocr_score,
                "ocr_raw": ocr_raw,
                "scenario": sc,
            }

        results = []
        completed = {}
        pending = {}
        next_submit = 0
        next_ordered = 0
        self._eval_last_started = 0
        self._eval_last_completed = 0
        deadline = (t_start + time_budget_sec) if time_budget_sec is not None else None

        # Submit one ordered window of four. This can return as soon as an
        # in-order match is proven, without waiting for the slowest sibling.
        # The active-future registry also prevents old, timed-out OCR jobs from
        # allowing an unbounded executor queue to accumulate on later scans.
        while next_ordered < len(rules):
            if deadline is not None and time.perf_counter() >= deadline:
                break

            window_end = min(len(rules), next_ordered + self._max_eval_workers)
            while next_submit < window_end:
                if deadline is not None and time.perf_counter() >= deadline:
                    break
                future = self._submit_eval_future(_eval_safe, rules[next_submit])
                if future is None:
                    break
                pending[future] = next_submit
                next_submit += 1
                self._eval_last_started += 1

            active = self._active_eval_snapshot() | set(pending.keys())
            if not active:
                break

            timeout = None if deadline is None else max(0.0, deadline - time.perf_counter())
            done, _ = wait(active, timeout=timeout, return_when=FIRST_COMPLETED)
            if not done:
                break

            for future in done:
                idx = pending.pop(future, None)
                if idx is None:
                    continue  # a job left over from an earlier timed-out scan
                try:
                    completed[idx] = future.result()
                except Exception as exc:
                    sc = rules[idx]
                    completed[idx] = {
                        "id": sc.get("id", "unnamed"),
                        "label": sc.get("label", sc.get("id", "unnamed")),
                        "passed": False, "denied": False,
                        "confidence": 0.0, "visual_pass": False,
                        "dhash_dist": None, "edge_score": None,
                        "ocr_pass": False, "ocr_score": 0.0,
                        "ocr_raw": "", "error": f"{type(exc).__name__}: {exc}",
                        "scenario": sc,
                    }

            # Commit in scenario order: a quick later OCR result never outranks
            # an earlier rule whose evaluation has not finished yet.
            while next_ordered in completed:
                result = completed.pop(next_ordered)
                results.append(result)
                if early_exit and result["passed"]:
                    self._eval_last_completed = next_ordered + 1
                    return [result]
                next_ordered += 1
                self._eval_last_completed = next_ordered

            if next_ordered >= window_end:
                continue
            if deadline is not None and time.perf_counter() >= deadline:
                break

        self._eval_last_completed = next_ordered
        return results

    def evaluate_all(self, grab_fn, ocr_fn=run_windows_ocr, early_exit=False, use_mask_gate=False, time_budget_sec=None, t_start=None):
        self.reload_if_changed()
        ocr_cache = {}
        ordered = [sc for sc in self._scenarios if sc.get("enabled", True)]
        if not ordered:
            self._eval_last_started = 0
            return []

        # Strict sequence invariant: always evaluate in exact configured JSON order
        # (never rotate start_idx) so earlier rules always outrank later similar rules.
        results = self._eval_batch_bounded(
            ordered, grab_fn, ocr_fn, ocr_cache,
            use_mask_gate=use_mask_gate, early_exit=early_exit,
            time_budget_sec=time_budget_sec, t_start=t_start,
        )

        if early_exit:
            for result in results:
                if result["passed"]:
                    return [result]
        passed = [r for r in results if r["passed"]]
        failed = [r for r in results if not r["passed"]]
        return passed + failed

    def evaluate_rule_live(self, sct, box, sc, use_mask_gate=True):
        """Evaluates a single PAS rule using targeted per-ROI grabs."""
        self.reload_if_changed()
        grab_fn = self._make_cached_grabber(sct, box, 1)
        return self._eval_one(
            sc,
            grab_fn,
            run_windows_ocr,
            {},
            use_mask_gate=use_mask_gate,
        )

    def evaluate_rules_live(self, sct, box, rules, use_mask_gate=True, early_exit=False, shared_roi_cache=None):
        """Single-grab in-memory crops + bounded, ordered four-worker evaluation."""
        self.reload_if_changed()
        grab_fn = self._make_cached_grabber(sct, box, len(rules), shared_roi_cache=shared_roi_cache)
        ocr_cache = {}
        return self._eval_batch_bounded(
            list(rules), grab_fn, run_windows_ocr, ocr_cache,
            use_mask_gate=use_mask_gate, early_exit=early_exit,
            time_budget_sec=0.34 if early_exit else None,
        )

    def find_best_scene(self, sct, box, shared_roi_cache=None):
        """Single-grab in-memory crops + dHash OCR cache + hard <=0.5s scan budget."""
        t_start = time.perf_counter()
        self.reload_if_changed()
        total_rules = len(self._anchored) + len(self._ocr_only)
        grab_fn = self._make_cached_grabber(sct, box, total_rules, shared_roi_cache=shared_roi_cache)
        results = self.evaluate_all(
            grab_fn, early_exit=True, use_mask_gate="contrast_only", time_budget_sec=0.75, t_start=t_start,
        )
        if results and results[0]["passed"]:
            return results[0]
        return None

    def test_pil_image(self, full_img):
        return self.evaluate_all(lambda roi: _crop_ratio_pil(full_img, roi), early_exit=False)


_DEFAULT_FINDER = None


def get_finder():
    global _DEFAULT_FINDER
    if _DEFAULT_FINDER is None:
        _DEFAULT_FINDER = SceneFinder()
    return _DEFAULT_FINDER


def find_best_scene(sct, box, shared_roi_cache=None):
    return get_finder().find_best_scene(sct, box, shared_roi_cache=shared_roi_cache)


def scenario_count():
    return get_finder().scenario_count()


def ocr_backend_name():
    return _OCR_BACKEND
