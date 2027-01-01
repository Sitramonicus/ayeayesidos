import sys
import time
import math
import ctypes
import ctypes.wintypes
import random
import threading
import collections
import re
import json
import importlib.util
import subprocess
from pathlib import Path
import mss
try:
    import numpy as _np
except Exception:
    _np = None

k32 = ctypes.windll.kernel32
u32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
shell32 = ctypes.windll.shell32
winmm = ctypes.windll.winmm

CONSOLE_TITLE = "Input Remapper"
PAS_UI_TITLE = "Input Remapper — PAS Dashboard"
TARGET_WINDOW_CLASS = "UnrealWindow"

try:
    u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except Exception:
    try:
        u32.SetProcessDPIAware()
    except Exception:
        pass

k32.SetConsoleTitleW(CONSOLE_TITLE)

KEYS = {
    "1": (0x31, 0x02), "2": (0x32, 0x03), "3": (0x33, 0x04), "4": (0x34, 0x05),
    "5": (0x35, 0x06), "6": (0x36, 0x07), "7": (0x37, 0x08), "8": (0x38, 0x09),
    "9": (0x39, 0x0A), "0": (0x30, 0x0B),
    "q": (0x51, 0x10), "w": (0x57, 0x11), "e": (0x45, 0x12), "r": (0x52, 0x13),
    "t": (0x54, 0x14), "y": (0x59, 0x15), "u": (0x55, 0x16), "i": (0x49, 0x17),
    "o": (0x4F, 0x18), "p": (0x50, 0x19), "a": (0x41, 0x1E), "s": (0x53, 0x1F),
    "d": (0x44, 0x20), "f": (0x46, 0x21), "g": (0x47, 0x22), "h": (0x48, 0x23),
    "j": (0x4A, 0x24), "k": (0x4B, 0x25), "l": (0x4C, 0x26), "z": (0x5A, 0x2C),
    "x": (0x58, 0x2D), "c": (0x43, 0x2E), "v": (0x56, 0x2F), "b": (0x42, 0x30),
    "n": (0x4E, 0x31), "m": (0x4D, 0x32),
    "esc": (0x1B, 0x01), "tab": (0x0F, 0x0F), "enter": (0x0D, 0x1C),
    "ctrl": (0x11, 0x1D), "shift": (0x10, 0x2A), "space": (0x20, 0x39),
    "np0": (0x60, 0x52), "np1": (0x61, 0x4F), "np2": (0x62, 0x50), "np3": (0x63, 0x51),
    "np4": (0x64, 0x4B), "np5": (0x65, 0x4C), "np6": (0x66, 0x4D), "np7": (0x67, 0x47),
    "np8": (0x68, 0x48), "np9": (0x69, 0x49), "npplus": (0x6B, 0x4E),
}

MODE_KEY_ALIASES = {
    "np0": 0, "numpad0": 0, "numpad 0": 0,
    "np1": 1, "numpad1": 1, "numpad 1": 1,
    "np2": 2, "numpad2": 2, "numpad 2": 2,
    "np3": 3, "numpad3": 3, "numpad 3": 3,
    "np4": 4, "numpad4": 4, "numpad 4": 4,
    "np7": 7, "numpad7": 7, "numpad 7": 7,
}

EVID_KEY_ALIASES = {"npplus", "np+", "numpad+", "numpadplus"}

MOUSE_KEY_ALIASES = {
    "lmb": (0x0002, 0x0004),
    "left click": (0x0002, 0x0004),
    "left_click": (0x0002, 0x0004),
    "leftclick": (0x0002, 0x0004),
    "rmb": (0x0008, 0x0010),
    "right click": (0x0008, 0x0010),
    "right_click": (0x0008, 0x0010),
    "rightclick": (0x0008, 0x0010),
    "mmb": (0x0020, 0x0040),
    "middle click": (0x0020, 0x0040),
    "middle_click": (0x0020, 0x0040),
    "middleclick": (0x0020, 0x0040),
}

# Raw physical scan codes (immune to NumLock & Shift translation)
NUMPAD_SCANS = {
    0x52: 0,  # Numpad 0 -> IDLE / Stop
    0x4F: 1,  # Numpad 1 -> Phase 1
    0x50: 2,  # Numpad 2 -> Phase 2 (Opener + Loop)
    0x51: 3,  # Numpad 3 -> Direct Combat Loop + Watcher
    0x4B: 4,  # Numpad 4 -> Placeholder (Reserved)
    0x47: 7,  # Numpad 7 -> Auto Sprint-Walk (Shift + W)
}

SCAN_NP9 = 0x49  # Numpad 9 -> SceneFinder trigger
SCAN_NP_PLUS = 0x4E  # Numpad + -> Evidence Collector (non-extended)
SCAN_F3 = 0x3D   # F3 -> Toggle Background Mode (PrintWindow + PostMessage)
SCAN_F4 = 0x3E   # F4 -> Configure NP4 Team Slots
SCAN_F6 = 0x40   # F6 -> Toggle PAS Dashboard UI
SCAN_F7 = 0x41   # F7 -> Cycle SceneFinder mode
SCAN_F8 = 0x42   # F8 -> Cycle Skipper mode
SCAN_F9 = 0x43   # F9 -> Cursor ratio/RGB inspector
SCAN_SPACE = 0x39

SKIP_MODES = ("OFF", "AUTO", "SPACE (36 scans)")
SCENE_MODES = (
    "OFF",
    "NP9 only",
    "NP9 + Space",
    "NP9 Toggle AUTO",
    "NP9 Toggle AUTO + Space NP9",
)
SCENE_TEXT_ACTIONS = {
    "cn-input1": "Monica",
    "cn-input2": "Citra",
    "ntrpwd": "fmanimstvgmail1",
}
QUEST_ARM_TRIGGERS = {"cn-input2", "2 confirm", "character-name2"}

ULONG_PTR = ctypes.POINTER(ctypes.wintypes.DWORD)
DWORD = ctypes.wintypes.DWORD
UINT = ctypes.wintypes.UINT
HANDLE = ctypes.wintypes.HANDLE


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.wintypes.LONG),
        ("dy", ctypes.wintypes.LONG),
        ("mouseData", DWORD),
        ("dwFlags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.wintypes.WORD),
        ("wScan", ctypes.wintypes.WORD),
        ("dwFlags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class INPUT(ctypes.Structure):
    class _I(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]

    _fields_ = [("type", DWORD), ("ii", _I)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", DWORD),
        ("scanCode", DWORD),
        ("flags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.wintypes.LONG), ("y", ctypes.wintypes.LONG)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.wintypes.LONG),
        ("top", ctypes.wintypes.LONG),
        ("right", ctypes.wintypes.LONG),
        ("bottom", ctypes.wintypes.LONG),
    ]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", DWORD),
        ("biWidth", ctypes.wintypes.LONG),
        ("biHeight", ctypes.wintypes.LONG),
        ("biPlanes", ctypes.wintypes.WORD),
        ("biBitCount", ctypes.wintypes.WORD),
        ("biCompression", DWORD),
        ("biSizeImage", DWORD),
        ("biXPelsPerMeter", ctypes.wintypes.LONG),
        ("biYPelsPerMeter", ctypes.wintypes.LONG),
        ("biClrUsed", DWORD),
        ("biClrImportant", DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [
        ("bmiHeader", BITMAPINFOHEADER),
        ("bmiColors", DWORD * 3),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", HANDLE),
        ("message", UINT),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", DWORD),
        ("pt", POINT),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM)

k32.GetCurrentThreadId.restype = DWORD
k32.GetConsoleWindow.restype = HANDLE

u32.SendInput.argtypes = [UINT, ctypes.POINTER(INPUT), ctypes.c_int]
u32.SendInput.restype = UINT
u32.GetForegroundWindow.argtypes = []
u32.GetForegroundWindow.restype = HANDLE
u32.GetWindowTextW.argtypes = [HANDLE, ctypes.wintypes.LPWSTR, ctypes.c_int]
u32.GetWindowTextW.restype = ctypes.c_int
u32.GetWindowTextLengthW.argtypes = [HANDLE]
u32.GetWindowTextLengthW.restype = ctypes.c_int
u32.GetClassNameW.argtypes = [HANDLE, ctypes.wintypes.LPWSTR, ctypes.c_int]
u32.GetClassNameW.restype = ctypes.c_int
u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
u32.GetAsyncKeyState.restype = ctypes.c_short
u32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
u32.GetCursorPos.restype = ctypes.wintypes.BOOL
u32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
u32.SetCursorPos.restype = ctypes.wintypes.BOOL
u32.GetSystemMetrics.argtypes = [ctypes.c_int]
u32.GetSystemMetrics.restype = ctypes.c_int
u32.GetClientRect.argtypes = [HANDLE, ctypes.POINTER(RECT)]
u32.GetClientRect.restype = ctypes.wintypes.BOOL
u32.IsIconic.argtypes = [HANDLE]
u32.IsIconic.restype = ctypes.wintypes.BOOL
u32.ClientToScreen.argtypes = [HANDLE, ctypes.POINTER(POINT)]
u32.ClientToScreen.restype = ctypes.wintypes.BOOL
u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.wintypes.HINSTANCE, DWORD]
u32.SetWindowsHookExW.restype = HANDLE
u32.CallNextHookEx.argtypes = [HANDLE, ctypes.c_int, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
u32.CallNextHookEx.restype = ctypes.c_ssize_t
u32.UnhookWindowsHookEx.argtypes = [HANDLE]
u32.UnhookWindowsHookEx.restype = ctypes.wintypes.BOOL
u32.GetMessageW.argtypes = [ctypes.POINTER(MSG), HANDLE, UINT, UINT]
u32.GetMessageW.restype = ctypes.c_int
u32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
u32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
u32.PostThreadMessageW.argtypes = [DWORD, UINT, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
u32.PostThreadMessageW.restype = ctypes.wintypes.BOOL
u32.PostMessageW.argtypes = [HANDLE, UINT, ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]
u32.PostMessageW.restype = ctypes.wintypes.BOOL
u32.ScreenToClient.argtypes = [HANDLE, ctypes.POINTER(POINT)]
u32.ScreenToClient.restype = ctypes.wintypes.BOOL
u32.FindWindowW.argtypes = [ctypes.wintypes.LPCWSTR, ctypes.wintypes.LPCWSTR]
u32.FindWindowW.restype = HANDLE
u32.IsWindow.argtypes = [HANDLE]
u32.IsWindow.restype = ctypes.wintypes.BOOL
u32.PrintWindow.argtypes = [HANDLE, HANDLE, UINT]
u32.PrintWindow.restype = ctypes.wintypes.BOOL
u32.GetWindowDC.argtypes = [HANDLE]
u32.GetWindowDC.restype = HANDLE
u32.ReleaseDC.argtypes = [HANDLE, HANDLE]
u32.ReleaseDC.restype = ctypes.c_int

gdi32.CreateCompatibleDC.argtypes = [HANDLE]
gdi32.CreateCompatibleDC.restype = HANDLE
gdi32.DeleteDC.argtypes = [HANDLE]
gdi32.DeleteDC.restype = ctypes.wintypes.BOOL
gdi32.CreateCompatibleBitmap.argtypes = [HANDLE, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = HANDLE
gdi32.SelectObject.argtypes = [HANDLE, HANDLE]
gdi32.SelectObject.restype = HANDLE
gdi32.DeleteObject.argtypes = [HANDLE]
gdi32.DeleteObject.restype = ctypes.wintypes.BOOL
gdi32.GetDIBits.argtypes = [HANDLE, HANDLE, UINT, UINT, ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), UINT]
gdi32.GetDIBits.restype = ctypes.c_int

# Windows 10+ Synthetic Pointer (WM_POINTER) fallback for hover/raw-input stubborn scenes
PT_TOUCH = 2
POINTER_FLAG_NONE = 0x00000000
POINTER_FLAG_NEW = 0x00000001
POINTER_FLAG_INRANGE = 0x00000002
POINTER_FLAG_INCONTACT = 0x00000004
POINTER_FLAG_PRIMARY = 0x00002000
POINTER_FLAG_DOWN = 0x00010000
POINTER_FLAG_UPDATE = 0x00020000
POINTER_FLAG_UP = 0x00040000
TOUCH_MASK_CONTACTAREA = 0x0001
TOUCH_MASK_PRESSURE = 0x0004
MOUSEEVENTF_MOVE_NOCOALESCE = 0x2000


class POINTER_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerType", DWORD),
        ("pointerId", ctypes.c_uint32),
        ("frameId", ctypes.c_uint32),
        ("pointerFlags", ctypes.c_uint32),
        ("sourceDevice", HANDLE),
        ("hwndTarget", HANDLE),
        ("ptPixelLocation", POINT),
        ("ptHimetricLocation", POINT),
        ("ptPixelLocationRaw", POINT),
        ("ptHimetricLocationRaw", POINT),
        ("dwTime", DWORD),
        ("historyCount", ctypes.c_uint32),
        ("InputData", ctypes.c_int32),
        ("dwKeyStates", DWORD),
        ("PerformanceCount", ctypes.c_uint64),
        ("ButtonChangeType", ctypes.c_int32),
    ]


class POINTER_TOUCH_INFO(ctypes.Structure):
    _fields_ = [
        ("pointerInfo", POINTER_INFO),
        ("touchFlags", ctypes.c_uint32),
        ("touchMask", ctypes.c_uint32),
        ("rcContact", RECT),
        ("rcContactRaw", RECT),
        ("orientation", ctypes.c_uint32),
        ("pressure", ctypes.c_uint32),
    ]


class POINTER_TYPE_INFO(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("touchInfo", POINTER_TOUCH_INFO)]
    _anonymous_ = ("u",)
    _fields_ = [("type", DWORD), ("u", _U)]


_HAS_SYNTH_POINTER = hasattr(u32, "CreateSyntheticPointerDevice") and hasattr(u32, "InjectSyntheticPointerInput")
if _HAS_SYNTH_POINTER:
    try:
        u32.CreateSyntheticPointerDevice.argtypes = [DWORD, ctypes.c_uint32, DWORD]
        u32.CreateSyntheticPointerDevice.restype = HANDLE
        u32.InjectSyntheticPointerInput.argtypes = [HANDLE, ctypes.POINTER(POINTER_TYPE_INFO), ctypes.c_uint32]
        u32.InjectSyntheticPointerInput.restype = ctypes.wintypes.BOOL
        u32.DestroySyntheticPointerDevice.argtypes = [HANDLE]
        u32.DestroySyntheticPointerDevice.restype = None
    except Exception:
        _HAS_SYNTH_POINTER = False

k32.GlobalAlloc.argtypes = [UINT, ctypes.c_size_t]
k32.GlobalAlloc.restype = HANDLE
k32.GlobalLock.argtypes = [HANDLE]
k32.GlobalLock.restype = ctypes.c_void_p
k32.GlobalUnlock.argtypes = [HANDLE]
k32.GlobalUnlock.restype = ctypes.wintypes.BOOL
k32.GlobalFree.argtypes = [HANDLE]
k32.GlobalFree.restype = HANDLE

u32.OpenClipboard.argtypes = [HANDLE]
u32.OpenClipboard.restype = ctypes.wintypes.BOOL
u32.CloseClipboard.argtypes = []
u32.CloseClipboard.restype = ctypes.wintypes.BOOL
u32.EmptyClipboard.argtypes = []
u32.EmptyClipboard.restype = ctypes.wintypes.BOOL
u32.GetClipboardData.argtypes = [UINT]
u32.GetClipboardData.restype = HANDLE
u32.SetClipboardData.argtypes = [UINT, HANDLE]
u32.SetClipboardData.restype = HANDLE
u32.IsClipboardFormatAvailable.argtypes = [UINT]
u32.IsClipboardFormatAvailable.restype = ctypes.wintypes.BOOL

shell32.ShellExecuteW.restype = ctypes.c_ssize_t
shell32.IsUserAnAdmin.restype = ctypes.wintypes.BOOL

# --- Shared State ---
lock = threading.RLock()
mouse_lock = threading.RLock()
mode = 0
mode_gen = 0
mode_start = 0.0
watcher_enabled = False
cached_box = None
syn_target_slot = None
holde_triggered = False
running = True
walk_held = False
hook_handle = None
hook_thread_id = None
pressed_hotkeys = set()
phase2_opened_generation = -1
bg_mode = False
target_hwnd = None
_last_mismatch_hwnd = None
_modifier_yield_until = 0.0
_suppress_yield_until = 0.0
combat_pause_active = False
combat_pause_until = 0.0
_synth_ptr_dev = None

# Skipper State (F8: fast pixel checks, never blocked by SceneFinder/OCR)
skip_mode = 2  # Default: 2=SPACE (8 scans)
skip_scans_left = 0
skip_wake_pending = False
inspect_requested = False

# SceneFinder State (F7 + NP9 + Space: runs in dedicated SceneWatch thread)
scene_mode = 2  # Default: 2=NP9 + Space
scene_auto_active = False
scene_scans_left = 0
scene_wake_pending = False
scnfndr_mod = None
scnfndr_name = None

# EvidenceCollector (Numpad *) state & dynamic module loader
evid_requested = False
evid_active = False
evid_abort_req = False
evidcoll_mod = None
evidcoll_name = None

# Rotation (Numpad 4) dynamic module loader
rotator_mod = None
rotator_name = None
rotator_ui_req = False

flash_parry_mod = None
flash_parry_name = None
flash_parry_paused = False

# Perma-Active Scenarios (PAS) State (Quest sequential + Non-Quest always-on)
pas_ui_toggle_req = False
pas_debug_misses = False
_pas_dbg_last = {}
quest_chain_armed = False
quest_idx = 0
quest_expires = {}   # idx -> timestamp
quest_status = {}    # idx -> "DONE" | "EXPIRED"
non_quest_cd = {}    # id -> last_fire_ts
non_quest_poll = {}  # id -> last_eval_monotonic_ts
_last_quest_eval = 0.0

# Shared wake, click & Hold-E coordination across threads
_last_wake_time = 0.0
_last_wake_click_ts = 0.0
_wake_in_progress = False
_wake_done_ts = 0.0
_last_skip_click_time = 0.0
_last_holde_shared_time = 0.0


def _parse_scnfndr_ver(name):
    head = Path(name).stem.split("-")[0].lstrip("vV")
    parts = re.findall(r"\d+", head)
    return tuple(int(p) for p in parts) if parts else (0,)


def load_latest_flash_parry():
    global flash_parry_mod, flash_parry_name
    rot_dir = Path(__file__).resolve().parent / "Rotation"
    if not rot_dir.exists():
        return None, None
    cands = sorted(rot_dir.glob("*-flash_parry.py"), key=lambda p: _parse_scnfndr_ver(p.name), reverse=True)
    if not cands:
        return None, None
    target = cands[0]
    try:
        spec = importlib.util.spec_from_file_location("flash_parry_dynamic", str(target))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        flash_parry_mod = mod
        flash_parry_name = target.name
        return mod, target.name
    except Exception as exc:
        print(f"[FLASH PARRY ERROR] Failed to load {target.name}: {exc}", flush=True)
        return None, None


def load_latest_rotator():
    global rotator_mod, rotator_name
    rot_dir = Path(__file__).resolve().parent / "Rotation"
    if not rot_dir.exists():
        return None, None
    cands = sorted(rot_dir.glob("*-Rotator.py"), key=lambda p: _parse_scnfndr_ver(p.name), reverse=True)
    if not cands:
        return None, None
    target = cands[0]
    try:
        spec = importlib.util.spec_from_file_location("rotator_dynamic", str(target))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        rotator_mod = mod
        rotator_name = target.name
        return mod, target.name
    except Exception as exc:
        print(f"[ROTATION ERROR] Failed to load {target.name}: {exc}", flush=True)
        return None, None


def load_latest_evidcoll():
    global evidcoll_mod, evidcoll_name
    ev_dir = Path(__file__).resolve().parent / "EvidenceCollector"
    if not ev_dir.exists():
        return None, None
    cands = sorted(ev_dir.glob("*-EvidColl.py"), key=lambda p: _parse_scnfndr_ver(p.name), reverse=True)
    if not cands:
        return None, None
    target = cands[0]
    try:
        spec = importlib.util.spec_from_file_location("evidcoll_dynamic", str(target))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        evidcoll_mod = mod
        evidcoll_name = target.name
        return mod, target.name
    except Exception as exc:
        print(f"[EVIDCOLL ERROR] Failed to load {target.name}: {exc}", flush=True)
        return None, None


def load_latest_scnfndr():
    global scnfndr_mod, scnfndr_name
    sf_dir = Path(__file__).resolve().parent / "SceneFinder"
    if not sf_dir.exists():
        return None, None
    cands = sorted(sf_dir.glob("*-ScnFndr.py"), key=lambda p: _parse_scnfndr_ver(p.name), reverse=True)
    if not cands:
        return None, None
    target = cands[0]
    try:
        spec = importlib.util.spec_from_file_location("scnfndr_dynamic", str(target))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        scnfndr_mod = mod
        scnfndr_name = target.name
        return mod, target.name
    except Exception as exc:
        print(f"[SCNFNDR ERROR] Failed to load {target.name}: {exc}", flush=True)
        return None, None


# --- Tuning Constants ---
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

HUMAN_HOLD_RANGE = (0.028, 0.048)
HUMAN_GAP_RANGE = (0.018, 0.038)
MICRO_PAUSE_CYCLES = (14, 24)
MICRO_PAUSE_RANGE = (0.075, 0.145)

HOLD_CONFIRM_SAMPLES = 3
HOLD_RESET_SAMPLES = 5
HOLD_COOLDOWN = 4.0
HOLD_DURATION_RANGE = (2.42, 2.62)

FALLBACK_ENABLED = True
FALLBACK_ATTACK_CYCLES = 180
FALLBACK_MIN_GAP = 28.0
FALLBACK_TIMER_RANGE = (34.0, 39.0)

SYN_X, SYN_Y, SYN_W, SYN_H = 0.104, 0.840, 0.020, 0.038
SYN_READY_RATIO = 0.24
SYN_EMPTY_RATIO = 0.12
SYN_CONFIRM_SAMPLES = 3
SYN_RESET_SAMPLES = 5
SYN_COOLDOWN = 2.2
SYN_RETRY_DELAY = 1.8

SLOT_1_X, SLOT_1_Y = 0.064, 0.808
SLOT_2_X, SLOT_2_Y = 0.064, 0.888
SLOT_MIN_DIFFERENCE = 7.0


# --- Timing & Input Helpers ---
def jitter(low, high):
    return random.uniform(low, high)


def human_delay(low, high):
    return random.triangular(low, high, (low + high) * 0.5)


def ensure_admin():
    """Required for UIPI compatibility when the game client runs elevated."""
    try:
        if shell32.IsUserAnAdmin():
            return
        params = subprocess.list2cmdline(sys.argv)
        res = shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
        if res <= 32:
            raise OSError(f"Administrator elevation failed (ShellExecuteW={res}).")
        raise SystemExit(0)
    except SystemExit:
        raise
    except Exception as exc:
        raise RuntimeError(f"Could not verify/request admin access: {exc}") from exc


def send_input(inp):
    return u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) == 1


def is_bg_routing():
    """Returns cached UnrealWindow HWND when F3 Background Mode is ON and game is alt-tabbed."""
    with lock:
        bg = bg_mode
        th = target_hwnd
    if not bg or not th or not u32.IsWindow(th) or u32.IsIconic(th):
        return None
    fg = u32.GetForegroundWindow()
    if fg == th:
        return None
    return th


def _post_key(hwnd, vk, sc, down=True):
    msg = 0x0100 if down else 0x0101
    lparam = 1 | ((sc & 0xFF) << 16)
    if not down:
        lparam |= (1 << 30) | (1 << 31)
    return bool(u32.PostMessageW(hwnd, msg, vk, lparam))


def _post_mouse_event(hwnd, screen_x, screen_y, button="left", down=True, move_first=True):
    pt = POINT(int(round(screen_x)), int(round(screen_y)))
    if not u32.ScreenToClient(hwnd, ctypes.byref(pt)):
        return False
    lparam = ((pt.y & 0xFFFF) << 16) | (pt.x & 0xFFFF)
    if move_first:
        u32.PostMessageW(hwnd, 0x0200, 0, lparam)
    if button == "left":
        msg = 0x0201 if down else 0x0202
        wparam = 0x0001 if down else 0
    else:
        msg = 0x0207 if down else 0x0208
        wparam = 0x0010 if down else 0
    return bool(u32.PostMessageW(hwnd, msg, wparam, lparam))


def send_key(ch, down=True):
    item = KEYS.get(ch.lower())
    if not item:
        return False
    vk, sc = item
    bg_hwnd = is_bg_routing()
    if bg_hwnd:
        return _post_key(bg_hwnd, vk, sc, down=down)
    flags = KEYEVENTF_SCANCODE | (0 if down else KEYEVENTF_KEYUP)
    return send_input(INPUT(INPUT_KEYBOARD, INPUT._I(ki=KEYBDINPUT(vk, sc, flags, 0, None))))


def send_unicode_char(ch, down=True):
    bg_hwnd = is_bg_routing()
    if bg_hwnd:
        if down:
            return bool(u32.PostMessageW(bg_hwnd, 0x0102, ord(ch), 1))
        return True
    flags = KEYEVENTF_UNICODE | (0 if down else KEYEVENTF_KEYUP)
    return send_input(INPUT(INPUT_KEYBOARD, INPUT._I(ki=KEYBDINPUT(0, ord(ch), flags, 0, None))))


def _virtual_desktop_norm(x, y):
    vx = u32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
    vy = u32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
    vw = u32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
    vh = u32.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN
    if vw <= 1 or vh <= 1:
        vx, vy = 0, 0
        vw, vh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
    dx = int(round((x - vx) * 65535 / max(vw - 1, 1)))
    dy = int(round((y - vy) * 65535 / max(vh - 1, 1)))
    return max(0, min(65535, dx)), max(0, min(65535, dy))


def post_mouse_move(screen_x, screen_y, hwnd=None):
    """Posts WM_MOUSEMOVE directly to the game window client area so UE5 Slate updates hover/wake."""
    h = hwnd or u32.GetForegroundWindow()
    if not h:
        return False
    pt = POINT(int(round(screen_x)), int(round(screen_y)))
    if not u32.ScreenToClient(h, ctypes.byref(pt)):
        return False
    lparam = ((pt.y & 0xFFFF) << 16) | (pt.x & 0xFFFF)
    return bool(u32.PostMessageW(h, 0x0200, 0, lparam))


def _ensure_pointer_device():
    global _synth_ptr_dev
    if not _HAS_SYNTH_POINTER:
        return None
    if _synth_ptr_dev is None:
        try:
            _synth_ptr_dev = u32.CreateSyntheticPointerDevice(PT_TOUCH, 1, 3)
        except Exception:
            _synth_ptr_dev = 0
    return _synth_ptr_dev if _synth_ptr_dev else None


def _make_touch_info(x, y, flags, contact_r=3):
    ix, iy = int(round(x)), int(round(y))
    pti = POINTER_TYPE_INFO()
    pti.type = PT_TOUCH
    ti = pti.touchInfo
    ti.pointerInfo.pointerType = PT_TOUCH
    ti.pointerInfo.pointerId = 0
    ti.pointerInfo.pointerFlags = flags
    ti.pointerInfo.ptPixelLocation = POINT(ix, iy)
    ti.pointerInfo.ptPixelLocationRaw = POINT(ix, iy)
    ti.touchMask = TOUCH_MASK_CONTACTAREA | TOUCH_MASK_PRESSURE
    ti.rcContact = RECT(ix - contact_r, iy - contact_r, ix + contact_r, iy + contact_r)
    ti.rcContactRaw = ti.rcContact
    ti.orientation = 90
    ti.pressure = 512 if (flags & POINTER_FLAG_INCONTACT) else 0
    return pti


def pointer_hover(x, y):
    """Injects a non-clicking WM_POINTER hover update (safe for waking Slate/UI)."""
    dev = _ensure_pointer_device()
    if not dev:
        return False
    try:
        pti = _make_touch_info(x, y, POINTER_FLAG_INRANGE | POINTER_FLAG_UPDATE, contact_r=random.randint(2, 4))
        return bool(u32.InjectSyntheticPointerInput(dev, ctypes.byref(pti), 1))
    except Exception:
        return False


def pointer_tap(x, y):
    """Injects a humanized WM_POINTER touch tap as fallback for raw-input/hover-locked scenes."""
    dev = _ensure_pointer_device()
    if not dev:
        return False
    try:
        r = random.randint(2, 5)
        down_flags = POINTER_FLAG_NEW | POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT | POINTER_FLAG_PRIMARY | POINTER_FLAG_DOWN
        up_flags = POINTER_FLAG_INRANGE | POINTER_FLAG_UP
        pti_d = _make_touch_info(x, y, down_flags, contact_r=r)
        if not u32.InjectSyntheticPointerInput(dev, ctypes.byref(pti_d), 1):
            return False
        time.sleep(human_delay(0.032, 0.058))
        pti_u = _make_touch_info(x, y, up_flags, contact_r=r)
        u32.InjectSyntheticPointerInput(dev, ctypes.byref(pti_u), 1)
        return True
    except Exception:
        return False


BASE_DIR = Path(__file__).resolve().parent
USE_HIDMAESTRO = True
USE_INTERCEPTION = True
_ic_mod = None
_ic_ready = False
_ic_init_done = False

_IC_BTN_MAP = {
    0x0002: ("down", "left"),
    0x0004: ("up", "left"),
    0x0008: ("down", "right"),
    0x0010: ("up", "right"),
    0x0020: ("down", "middle"),
    0x0040: ("up", "middle"),
}


_hm_ctx = None
_hm_mouse = None
_hm_state_cls = None
_hm_btn_enum = None
_hm_ready = False
_hm_init_done = False
_hm_buttons = 0
_hm_lock = threading.Lock()

_HM_BTN_BITS = {
    0x0002: (True, 1),   # LMB down -> HMMouseButtons.Left
    0x0004: (False, 1),  # LMB up
    0x0008: (True, 2),   # RMB down -> HMMouseButtons.Right
    0x0010: (False, 2),  # RMB up
    0x0020: (True, 4),   # MMB down -> HMMouseButtons.Middle
    0x0040: (False, 4),  # MMB up
}


def _find_hidmaestro_dll():
    candidates = [
        BASE_DIR / "HIDMaestro.Core.dll",
        BASE_DIR.parent / "HIDMaestro.Core.dll",
        Path.home() / "Downloads" / "HIDMaestro-v2.4.3" / "HIDMaestro.Core.dll",
        Path.home() / "Downloads" / "HIDMaestro-v2.4.3" / "HIDMaestroTest" / "HIDMaestro.Core.dll",
    ]
    for p in candidates:
        if p.exists():
            return p
    dl_dir = Path.home() / "Downloads"
    if dl_dir.exists():
        for folder in sorted(dl_dir.glob("HIDMaestro*"), reverse=True):
            for hit in folder.rglob("HIDMaestro.Core.dll"):
                return hit
    return None


def init_hidmaestro_driver():
    """Initializes optional HIDMaestro UMDF2 virtual mouse (user-mode Raw Input, zero kernel driver)."""
    global _hm_ctx, _hm_mouse, _hm_state_cls, _hm_btn_enum, _hm_ready, _hm_init_done
    if _hm_init_done:
        return _hm_ready
    _hm_init_done = True
    if not USE_HIDMAESTRO:
        return False
    dll_path = _find_hidmaestro_dll()
    if dll_path is None:
        print("[INPUT] HIDMaestro.Core.dll not found -> checking fallback.", flush=True)
        return False
    try:
        from pythonnet import load as _pn_load  # type: ignore
        try:
            _pn_load("coreclr")
        except Exception:
            pass
        import clr  # type: ignore
        clr.AddReference(str(dll_path))
        from HIDMaestro import HMContext, HMMouseState, HMMouseButtons  # type: ignore

        ctx = HMContext()
        ctx.LoadDefaultProfiles()
        ctx.InstallDriver()
        prof = ctx.GetProfile("logitech-g502-hero")
        if prof is None:
            raise RuntimeError("Profile 'logitech-g502-hero' not found in HIDMaestro")
        mouse = ctx.CreateController(prof, "aac-mouse")
        _hm_ctx = ctx
        _hm_mouse = mouse
        _hm_state_cls = HMMouseState
        _hm_btn_enum = HMMouseButtons
        _hm_ready = True
        mouse.SubmitMouse(HMMouseState())
        print(f"[INPUT] HIDMaestro UMDF2 virtual mouse active ({dll_path.name}).", flush=True)
        return True
    except Exception as exc:
        _hm_ctx = None
        _hm_mouse = None
        _hm_ready = False
        print(f"[INPUT] HIDMaestro unavailable ({type(exc).__name__}: {exc}) -> checking fallback.", flush=True)
        return False


def _hm_release_buttons():
    global _hm_buttons
    if not _hm_ready or _hm_mouse is None or _hm_state_cls is None:
        return
    with _hm_lock:
        _hm_buttons = 0
        try:
            _hm_mouse.SubmitMouse(_hm_state_cls())
        except Exception:
            pass


def shutdown_hidmaestro():
    global _hm_ctx, _hm_mouse, _hm_ready
    _hm_release_buttons()
    with _hm_lock:
        m, c = _hm_mouse, _hm_ctx
        _hm_mouse = None
        _hm_ctx = None
        _hm_ready = False
    for obj in (m, c):
        if obj is not None:
            try:
                obj.Dispose()
            except Exception:
                pass


def _hm_send_mouse(flags, x=0, y=0):
    """Routes ONLY bounded relative moves (flags==0x0001) and clicks through HIDMaestro.
    Absolute moves (flags & 0x8000) intentionally stay on SendInput so pointer accel never drifts."""
    global _hm_buttons
    if not _hm_ready or _hm_mouse is None or _hm_state_cls is None:
        return False
    if flags & 0x8000:
        return False
    try:
        with _hm_lock:
            if flags == 0x0001:
                dx = max(-60, min(60, int(x)))
                dy = max(-60, min(60, int(y)))
                if dx == 0 and dy == 0:
                    return True
                st = _hm_state_cls()
                st.X = dx
                st.Y = dy
                st.Buttons = _hm_btn_enum(_hm_buttons) if _hm_btn_enum is not None else _hm_buttons
                _hm_mouse.SubmitMouse(st)
                return True
            btn_spec = _HM_BTN_BITS.get(flags)
            if btn_spec is not None:
                is_down, bit = btn_spec
                if is_down:
                    _hm_buttons |= bit
                else:
                    _hm_buttons &= ~bit
                st = _hm_state_cls()
                st.X = 0
                st.Y = 0
                st.Buttons = _hm_btn_enum(_hm_buttons) if _hm_btn_enum is not None else _hm_buttons
                _hm_mouse.SubmitMouse(st)
                return True
    except Exception:
        return False
    return False


def init_interception_driver(verbose=False):
    """Initializes optional Interception kernel filter driver (zero LLMHF_INJECTED)."""
    global _ic_mod, _ic_ready, _ic_init_done
    if _ic_init_done:
        return _ic_ready
    _ic_init_done = True
    if not USE_INTERCEPTION:
        return False
    try:
        import interception as _ic  # type: ignore
        _ic.auto_capture_devices(verbose=verbose)
        _ic_mod = _ic
        _ic_ready = True
        print("[INPUT] Interception kernel driver active (hardware-level mouse/wake).", flush=True)
        return True
    except Exception:
        _ic_mod = None
        _ic_ready = False
        print("[INPUT] Interception driver not detected -> using SendInput.", flush=True)
        return False


def _ic_send_mouse(flags, x=0, y=0):
    if not _ic_ready or _ic_mod is None:
        return False
    try:
        if flags & 0x8000:
            pt = POINT()
            if u32.GetCursorPos(ctypes.byref(pt)):
                dx = int(round(x)) - pt.x
                dy = int(round(y)) - pt.y
                if dx != 0 or dy != 0:
                    _ic_mod.move_relative(dx, dy)
            else:
                _ic_mod.move_to(int(round(x)), int(round(y)))
            return True
        if flags == 0x0001:
            dx, dy = int(x), int(y)
            if dx != 0 or dy != 0:
                _ic_mod.move_relative(dx, dy)
            return True
        btn_info = _IC_BTN_MAP.get(flags)
        if btn_info is not None:
            action, btn = btn_info
            if action == "down":
                _ic_mod.mouse_down(btn)
            else:
                _ic_mod.mouse_up(btn)
            return True
    except Exception:
        return False
    return False


def send_mouse(flags, x=0, y=0, use_setcursor_fallback=True):
    if _hm_ready and _hm_send_mouse(flags, x, y):
        return True
    if _ic_ready and _ic_send_mouse(flags, x, y):
        return True
    if flags & 0x8000:
        dx, dy = _virtual_desktop_norm(x, y)
        ok = send_input(INPUT(INPUT_MOUSE, INPUT._I(mi=MOUSEINPUT(dx, dy, 0, flags | 0x4000, 0, None))))
        if use_setcursor_fallback:
            pt = POINT()
            u32.GetCursorPos(ctypes.byref(pt))
            if abs(pt.x - int(round(x))) > 3 or abs(pt.y - int(round(y))) > 3:
                u32.SetCursorPos(int(round(x)), int(round(y)))
        return ok
    dx, dy = int(x), int(y)
    # Use un-coalesced relative move so Windows never merges/drops lLastX/lLastY in WM_INPUT
    eff_flags = (flags | MOUSEEVENTF_MOVE_NOCOALESCE) if (flags == 0x0001 and (dx != 0 or dy != 0)) else flags
    pt_before = POINT()
    got_before = bool(u32.GetCursorPos(ctypes.byref(pt_before))) if (use_setcursor_fallback and flags == 0x0001 and (dx != 0 or dy != 0)) else False
    ok = send_input(INPUT(INPUT_MOUSE, INPUT._I(mi=MOUSEINPUT(dx, dy, 0, eff_flags, 0, None))))
    if got_before:
        pt_after = POINT()
        if u32.GetCursorPos(ctypes.byref(pt_after)) and pt_after.x == pt_before.x and pt_after.y == pt_before.y:
            u32.SetCursorPos(pt_before.x + dx, pt_before.y + dy)
    return ok


def release_all():
    global walk_held
    for ch in ("w", "shift", "e"):
        send_key(ch, False)
    for flag in (0x0004, 0x0010, 0x0040):
        send_mouse(flag)
    _hm_release_buttons()
    with lock:
        walk_held = False


def window_switch_yield():
    """Releases held keys and pauses briefly on Ctrl/Alt/Win so Alt+Tab / desktop switching works."""
    global _modifier_yield_until
    if is_bg_routing():
        return False
    now = time.time()
    if now < _suppress_yield_until:
        return False
    if any((u32.GetAsyncKeyState(vk) & 0x8000) != 0 for vk in (0x11, 0x12, 0x5B, 0x5C)):
        _modifier_yield_until = now + 0.30
        if walk_held:
            release_all()
        else:
            for ch in ("w", "shift", "e"):
                send_key(ch, False)
        return True
    return now < _modifier_yield_until


# --- Quest PAS State Helpers ---
def reset_quest_chain(arm=False):
    global quest_chain_armed, quest_idx
    with lock:
        quest_chain_armed = bool(arm)
        quest_idx = 0
        quest_expires.clear()
        quest_status.clear()
        if arm and scnfndr_mod is not None:
            q_list, _ = scnfndr_mod.get_finder().get_pas_lists()
            if q_list:
                ttl = int(q_list[0].get("ttl_sec", 1200))
                quest_expires[0] = time.time() + ttl
    print(f"[PAS] Quest chain {'ARMED at #1' if arm else 'RESET (waiting for 2 Confirm / Citra)'}", flush=True)


def set_quest_index(idx, arm=True):
    global quest_chain_armed, quest_idx
    with lock:
        quest_idx = max(0, int(idx))
        quest_chain_armed = bool(arm)
        quest_status.pop(quest_idx, None)
        if arm and scnfndr_mod is not None:
            q_list, _ = scnfndr_mod.get_finder().get_pas_lists()
            if 0 <= quest_idx < len(q_list):
                ttl = int(q_list[quest_idx].get("ttl_sec", 1200))
                quest_expires[quest_idx] = time.time() + ttl
    print(f"[PAS] Quest pointer -> #{quest_idx + 1} (armed={quest_chain_armed})", flush=True)


# --- Mode & Global Hook ---
def set_mode(new_mode):
    global mode, mode_gen, mode_start, watcher_enabled
    global syn_target_slot, holde_triggered, phase2_opened_generation
    global evid_requested, evid_abort_req

    # Invalidate the old generation first; active loops must abort before they
    # can issue another action. Release held inputs only after invalidation.
    with lock:
        mode = new_mode
        mode_gen += 1
        mode_start = time.time()
        watcher_enabled = False
        syn_target_slot = None
        holde_triggered = False
        phase2_opened_generation = -1
        if new_mode in (0, 1, 2, 3, 4, 7):
            evid_requested = False
            if evid_active:
                evid_abort_req = True
        gen = mode_gen

    release_all()
    labels = {
        0: "[STATE] Numpad 0 -> IDLE",
        1: "[STATE] Numpad 1 -> Phase 1 Started",
        2: "[STATE] Numpad 2 -> Phase 2 (Opener + Loop) Started",
        3: "[STATE] Numpad 3 -> Direct Combat Loop Started",
        4: "[STATE] Numpad 4 -> Team Rotation Started",
        7: "[STATE] Numpad 7 -> Auto Sprint-Walk Started",
    }
    print(f"{labels[new_mode]} | Run {gen}", flush=True)


def cycle_skip_mode():
    global skip_mode, skip_scans_left, skip_wake_pending
    with lock:
        skip_mode = (skip_mode + 1) % len(SKIP_MODES)
        skip_scans_left = 0
        skip_wake_pending = False
        cur_skip = skip_mode
    print(f"[SKIP] Mode: {SKIP_MODES[cur_skip]}", flush=True)


def cycle_scene_mode():
    global scene_mode, scene_auto_active, scene_scans_left, scene_wake_pending
    with lock:
        scene_mode = (scene_mode + 1) % len(SCENE_MODES)
        scene_auto_active = False
        scene_scans_left = 0
        scene_wake_pending = False
        cur_sc = scene_mode
    print(f"[SCNFNDR] F7 Mode: {SCENE_MODES[cur_sc]}", flush=True)


def toggle_bg_mode():
    global bg_mode
    release_all()
    with lock:
        bg_mode = not bg_mode
        cur_bg = bg_mode
    state_txt = "ON (PrintWindow + PostMessage -> UnrealWindow)" if cur_bg else "OFF (Foreground SendInput)"
    print(f"[BG] Background Mode: {state_txt}", flush=True)


def get_foreground_info():
    hwnd = u32.GetForegroundWindow()
    if not hwnd:
        return None, "", ""
    title = ""
    length = u32.GetWindowTextLengthW(hwnd)
    if length > 0:
        tbuf = ctypes.create_unicode_buffer(length + 1)
        u32.GetWindowTextW(hwnd, tbuf, length + 1)
        title = tbuf.value
    cbuf = ctypes.create_unicode_buffer(128)
    u32.GetClassNameW(hwnd, cbuf, 128)
    return hwnd, title, cbuf.value


def is_game_window(hwnd, win_class):
    return win_class == TARGET_WINDOW_CLASS and not u32.IsIconic(hwnd)


def is_hotkey_allowed(allow_console=True):
    hwnd, title, win_class = get_foreground_info()
    if not hwnd:
        return False
    if is_game_window(hwnd, win_class):
        return True
    if allow_console:
        ch = k32.GetConsoleWindow()
        tl = title.lower()
        if (ch and hwnd == ch) or (CONSOLE_TITLE.lower() in tl) or (PAS_UI_TITLE.lower() in tl):
            return True
    return False


def low_level_kb_proc(n_code, w_param, l_param):
    global skip_scans_left, skip_wake_pending, inspect_requested
    global scene_scans_left, scene_auto_active, scene_wake_pending, pas_ui_toggle_req, evid_requested, evid_abort_req, rotator_ui_req
    if n_code == 0:
        msg = int(w_param)
        if msg in (0x0100, 0x0104, 0x0101, 0x0105):
            try:
                kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (kb.flags & 0x10) and not (kb.flags & 0x01):
                    scan = int(kb.scanCode)
                    is_down = msg in (0x0100, 0x0104)
                    is_numpad_hotkey = (scan in NUMPAD_SCANS) or (scan in (SCAN_NP9, SCAN_NP_PLUS))
                    if not is_down:
                        with lock:
                            pressed_hotkeys.discard(scan)
                        if is_numpad_hotkey and is_hotkey_allowed(allow_console=True):
                            return 1
                    elif is_numpad_hotkey or scan in (SCAN_F3, SCAN_F4, SCAN_F6, SCAN_F7, SCAN_F8, SCAN_F9, SCAN_SPACE):
                        allow_console = scan != SCAN_SPACE
                        bg_global_ok = bg_mode and (scan == SCAN_F3 or NUMPAD_SCANS.get(scan) == 0)
                        if is_hotkey_allowed(allow_console=allow_console) or bg_global_ok:
                            trigger = False
                            with lock:
                                if scan not in pressed_hotkeys:
                                    pressed_hotkeys.add(scan)
                                    trigger = True
                            if trigger:
                                if scan in NUMPAD_SCANS:
                                    set_mode(NUMPAD_SCANS[scan])
                                elif scan == SCAN_F3:
                                    toggle_bg_mode()
                                elif scan == SCAN_F4:
                                    rotator_ui_req = True
                                elif scan == SCAN_F6:
                                    pas_ui_toggle_req = True
                                elif scan == SCAN_F7:
                                    cycle_scene_mode()
                                elif scan == SCAN_F8:
                                    cycle_skip_mode()
                                elif scan == SCAN_F9:
                                    inspect_requested = True
                                elif scan == SCAN_NP_PLUS:
                                    if evidcoll_mod is None:
                                        print("[EVIDCOLL] No *-EvidColl.py loaded from EvidenceCollector/", flush=True)
                                    elif mode not in (1, 2, 3, 4):
                                        if mode == 7 or walk_held:
                                            set_mode(0)
                                        evid_abort_req = False
                                        evid_requested = True
                                        print("[EVIDCOLL] Numpad + -> Starting Evidence scan...", flush=True)
                                elif scan == SCAN_NP9:
                                    if scnfndr_mod is None:
                                        print("[SCNFNDR] No *-ScnFndr.py loaded from SceneFinder/", flush=True)
                                    else:
                                        if scene_mode in (1, 2) or mode in (1, 2, 3, 4):
                                            scene_scans_left = 5
                                            print("[SCNFNDR] NP9 burst started...", flush=True)
                                        elif scene_mode in (3, 4):
                                            scene_auto_active = not scene_auto_active
                                            print(f"[SCNFNDR] AUTO: {'ON' if scene_auto_active else 'OFF'}", flush=True)
                                elif scan == SCAN_SPACE:
                                    if evid_active or evid_requested:
                                        evid_requested = False
                                        evid_abort_req = True
                                        print("[EVIDCOLL] Cancelled by Spacebar.", flush=True)
                                    else:
                                        if skip_mode in (1, 2):
                                            if mode == 0:
                                                skip_wake_pending = True
                                            if skip_mode == 2:
                                                skip_scans_left = 36
                                        if scnfndr_mod is not None and scene_mode in (2, 4):
                                            if mode == 0:
                                                scene_wake_pending = True
                                            scene_scans_left = 5
                            if is_numpad_hotkey:
                                return 1
            except Exception as exc:
                print(f"[HOTKEY ERROR] {exc}", flush=True)
    return u32.CallNextHookEx(hook_handle, n_code, w_param, l_param)


kb_callback = HOOKPROC(low_level_kb_proc)


def hotkey_thread():
    global hook_handle, hook_thread_id
    hook_thread_id = k32.GetCurrentThreadId()
    hook_handle = u32.SetWindowsHookExW(13, kb_callback, None, 0)
    if not hook_handle:
        print(f"[HOTKEY ERROR] SetWindowsHookExW failed: {ctypes.get_last_error()}", flush=True)
        return
    print("[HOTKEY] Global hook installed (Numpad + F6/F7/F8/F9/Space).", flush=True)
    msg = MSG()
    while running and u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        u32.TranslateMessage(ctypes.byref(msg))
        u32.DispatchMessageW(ctypes.byref(msg))
    if hook_handle:
        u32.UnhookWindowsHookEx(hook_handle)
        hook_handle = None


# --- Game Window (Zero OpenProcess) & Color-Invariant Vision ---
def query_game_win(require_target=True):
    global _last_mismatch_hwnd, target_hwnd
    hwnd, title, win_class = get_foreground_info()
    if hwnd and is_game_window(hwnd, win_class):
        with lock:
            target_hwnd = hwnd
    elif require_target:
        with lock:
            bg = bg_mode
            th = target_hwnd
        if bg:
            if not th or not u32.IsWindow(th) or u32.IsIconic(th):
                found = u32.FindWindowW(TARGET_WINDOW_CLASS, None)
                if found and not u32.IsIconic(found):
                    with lock:
                        target_hwnd = found
                    th = found
                else:
                    th = None
            if th:
                hwnd = th
                length = u32.GetWindowTextLengthW(th)
                if length > 0:
                    tbuf = ctypes.create_unicode_buffer(length + 1)
                    u32.GetWindowTextW(th, tbuf, length + 1)
                    title = tbuf.value
            else:
                return hwnd, None, title
        else:
            if mode != 0 and hwnd and hwnd != _last_mismatch_hwnd:
                _last_mismatch_hwnd = hwnd
                print(f"[WINDOW] Paused (foreground: title={title!r} class={win_class!r})", flush=True)
            return hwnd, None, title
    elif not hwnd:
        return None, None, ""

    rect, point = RECT(), POINT(0, 0)
    if not u32.GetClientRect(hwnd, ctypes.byref(rect)) or not u32.ClientToScreen(hwnd, ctypes.byref(point)):
        return hwnd, None, title
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if (require_target and (w < 640 or h < 400)) or w <= 0 or h <= 0:
        return hwnd, None, title
    _last_mismatch_hwnd = None
    return hwnd, (point.x, point.y, w, h), title




class _BgShot:
    """Lightweight mss.ScreenShot-compatible wrapper for cropped PrintWindow BGRA buffers."""
    __slots__ = ("width", "height", "size", "bgra", "_pixels")

    def __init__(self, width, height, bgra):
        self.width = width
        self.height = height
        self.size = (width, height)
        self.bgra = bgra
        self._pixels = None

    @property
    def pixels(self):
        if self._pixels is None:
            b = self.bgra
            w = self.width
            stride = w * 4
            self._pixels = [
                [(b[row + x + 2], b[row + x + 1], b[row + x]) for x in range(0, stride, 4)]
                for row in range(0, len(b), stride)
            ]
        return self._pixels

    def pixel(self, x, y):
        idx = (y * self.width + x) * 4
        b = self.bgra
        return (b[idx + 2], b[idx + 1], b[idx])


def _capture_hwnd_client_bgra(hwnd, client_box):
    gx, gy, cw, ch = client_box
    if cw <= 0 or ch <= 0:
        return None
    hdc_win = u32.GetWindowDC(hwnd)
    if not hdc_win:
        return None
    hdc_mem = None
    hbmp = None
    old_obj = None
    try:
        hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
        if not hdc_mem:
            return None
        hbmp = gdi32.CreateCompatibleBitmap(hdc_win, cw, ch)
        if not hbmp:
            return None
        old_obj = gdi32.SelectObject(hdc_mem, hbmp)
        # PW_CLIENTONLY (1) | PW_RENDERFULLCONTENT (2) = 3 captures DX11/DX12 client area off-screen
        ok = u32.PrintWindow(hwnd, hdc_mem, 3)
        if not ok:
            ok = u32.PrintWindow(hwnd, hdc_mem, 2)
        if not ok:
            return None
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = cw
        bmi.bmiHeader.biHeight = -ch  # Top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = 0  # BI_RGB
        buf = (ctypes.c_ubyte * (cw * ch * 4))()
        lines = gdi32.GetDIBits(hdc_mem, hbmp, 0, ch, buf, ctypes.byref(bmi), 0)
        if lines <= 0:
            return None
        return bytes(buf)
    finally:
        if hdc_mem and old_obj:
            gdi32.SelectObject(hdc_mem, old_obj)
        if hbmp:
            gdi32.DeleteObject(hbmp)
        if hdc_mem:
            gdi32.DeleteDC(hdc_mem)
        u32.ReleaseDC(hwnd, hdc_win)


class _BgSctProxy:
    """Wraps mss.MSS(); automatically switches to PrintWindow when F3 Background Mode is active."""
    def __init__(self, real_sct):
        self._sct = real_sct
        self._cache_ts = 0.0
        self._cache_hwnd = None
        self._cache_box = None
        self._cache_buf = None

    def grab(self, region):
        bg_hwnd = is_bg_routing()
        if not bg_hwnd:
            return self._sct.grab(region)
        with lock:
            box = cached_box
        if box is None:
            return self._sct.grab(region)
        gx, gy, cw, ch = box
        now = time.time()
        if (
            self._cache_buf is None
            or self._cache_hwnd != bg_hwnd
            or self._cache_box != box
            or (now - self._cache_ts) > 0.035
        ):
            buf = _capture_hwnd_client_bgra(bg_hwnd, box)
            if buf is None:
                return self._sct.grab(region)
            self._cache_hwnd = bg_hwnd
            self._cache_box = box
            self._cache_buf = buf
            self._cache_ts = now

        rx = max(0, int(region["left"]) - gx)
        ry = max(0, int(region["top"]) - gy)
        rw = max(1, min(int(region["width"]), cw - rx))
        rh = max(1, min(int(region["height"]), ch - ry))
        row_bytes = rw * 4
        full_stride = cw * 4
        src_buf = self._cache_buf
        src_view = memoryview(src_buf)
        cropped = b"".join(
            src_view[(ry + y) * full_stride + rx * 4 : (ry + y) * full_stride + rx * 4 + row_bytes]
            for y in range(rh)
        )
        return _BgShot(rw, rh, cropped)


def detect_inactive_slot(sct, box):
    gx, gy, w, h = box
    sz = max(8, int(w * 0.010))
    b1 = sct.grab({"left": gx + int(w * SLOT_1_X), "top": gy + int(h * SLOT_1_Y), "width": sz, "height": sz}).bgra
    b2 = sct.grab({"left": gx + int(w * SLOT_2_X), "top": gy + int(h * SLOT_2_Y), "width": sz, "height": sz}).bgra
    luma1 = sum((77 * b1[i + 2] + 150 * b1[i + 1] + 29 * b1[i]) >> 8 for i in range(0, len(b1), 4)) / max(1, len(b1) // 4)
    luma2 = sum((77 * b2[i + 2] + 150 * b2[i + 1] + 29 * b2[i]) >> 8 for i in range(0, len(b2), 4)) / max(1, len(b2) // 4)
    diff = abs(luma1 - luma2)
    if diff < SLOT_MIN_DIFFERENCE:
        return None, luma1, luma2, diff
    return ("1" if luma1 < luma2 else "2"), luma1, luma2, diff


def eval_synergy_score(bgra):
    samples = len(bgra) // 8
    if _np is not None and len(bgra) >= 3:
        raw = _np.frombuffer(bgra, dtype=_np.uint8)
        b = raw[0::8].astype(_np.int16)
        g = raw[1::8].astype(_np.int16)
        r = raw[2::8].astype(_np.int16)
        hits = _np.count_nonzero((r > 105) & (g > 85) & ((r - b) > 42) & ((g - b) > 26))
        return int(hits) / max(1, samples)

    hits = 0
    for i in range(0, len(bgra), 8):
        b, g, r = bgra[i], bgra[i + 1], bgra[i + 2]
        if r > 105 and g > 85 and (r - b) > 42 and (g - b) > 26:
            hits += 1
    return hits / max(1, samples)


def eval_holde_layers(bar_bgra, bw, bh, badge_bgra, ew, eh):
    """Color-invariant 2-layer check for [HOLD E] bar + text/badge gradients."""
    if _np is not None and bw > 0 and bh > 0 and ew > 1 and eh > 1:
        bar_px = _np.frombuffer(bar_bgra, dtype=_np.uint8).reshape(bh, bw, 4).astype(_np.uint16)
        bar_luma = ((77 * bar_px[:, :, 2] + 150 * bar_px[:, :, 1] + 29 * bar_px[:, :, 0]) >> 8).astype(_np.int16)
        split_y = max(1, int(bh * 0.35))
        above = bar_luma[:split_y, :]
        abv_mean = float(above.sum(dtype=_np.int64)) / max(1, above.size)
        lower_start = max(split_y + 1, int(bh * 0.50))
        lower = bar_luma[lower_start:, :].reshape(-1)
        if lower.size:
            p90_index = int(0.90 * (int(lower.size) - 1))
            bar_p90 = int(_np.partition(lower, p90_index)[p90_index])
        else:
            bar_p90 = 0
        step_above = bar_p90 - abv_mean
        l1_bar = (bar_p90 >= 155) and (step_above >= 40 or abv_mean >= 190)

        badge_px = _np.frombuffer(badge_bgra, dtype=_np.uint8).reshape(eh, ew, 4).astype(_np.uint16)
        lumas = ((77 * badge_px[:, :, 2] + 150 * badge_px[:, :, 1] + 29 * badge_px[:, :, 0]) >> 8).astype(_np.int16)
        h_end = max(2, int(eh * 0.33))
        h_diff = _np.abs(lumas[:h_end, 1:] - lumas[:h_end, :-1])
        h_cnt = h_end * (ew - 1)
        h_dx = float(h_diff.sum(dtype=_np.int64)) / max(1, h_cnt)

        e_base = lumas[h_end:eh - 1, :-1]
        e_dx_diff = _np.abs(lumas[h_end:eh - 1, 1:] - e_base)
        e_dy_diff = _np.abs(lumas[h_end + 1:eh, :-1] - e_base)
        e_cnt = int(e_base.size)
        e_dx = float(e_dx_diff.sum(dtype=_np.int64)) / max(1, e_cnt)
        e_dy = float(e_dy_diff.sum(dtype=_np.int64)) / max(1, e_cnt)
        l2_badge = (h_dx >= 6.5) and (e_dx >= 12.0) and (e_dy >= 12.0)
        return (l1_bar and l2_badge), l1_bar, l2_badge, bar_p90, step_above, h_dx, e_dx, e_dy

    split_y = max(1, int(bh * 0.35))
    abv_sum = abv_cnt = 0
    bar_lumas = []
    for y in range(bh):
        row_off = y * bw * 4
        for x in range(bw):
            idx = row_off + x * 4
            luma = (77 * bar_bgra[idx + 2] + 150 * bar_bgra[idx + 1] + 29 * bar_bgra[idx]) >> 8
            if y < split_y:
                abv_sum += luma
                abv_cnt += 1
            elif y >= max(split_y + 1, int(bh * 0.50)):
                bar_lumas.append(luma)

    abv_mean = abv_sum / max(1, abv_cnt)
    bar_p90 = sorted(bar_lumas)[int(0.90 * (len(bar_lumas) - 1))] if bar_lumas else 0
    step_above = bar_p90 - abv_mean
    l1_bar = (bar_p90 >= 155) and (step_above >= 40 or abv_mean >= 190)

    lumas = [(77 * badge_bgra[i + 2] + 150 * badge_bgra[i + 1] + 29 * badge_bgra[i]) >> 8 for i in range(0, len(badge_bgra), 4)]
    h_end = max(2, int(eh * 0.33))
    h_dx_sum = h_cnt = 0
    for y in range(h_end):
        row_off = y * ew
        for x in range(ew - 1):
            h_dx_sum += abs(lumas[row_off + x + 1] - lumas[row_off + x])
            h_cnt += 1

    e_dx_sum = e_dy_sum = e_cnt = 0
    for y in range(h_end, eh - 1):
        row_off = y * ew
        next_off = (y + 1) * ew
        for x in range(ew - 1):
            cur = lumas[row_off + x]
            e_dx_sum += abs(lumas[row_off + x + 1] - cur)
            e_dy_sum += abs(lumas[next_off + x] - cur)
            e_cnt += 1

    h_dx = h_dx_sum / max(1, h_cnt)
    e_dx = e_dx_sum / max(1, e_cnt)
    e_dy = e_dy_sum / max(1, e_cnt)
    l2_badge = (h_dx >= 6.5) and (e_dx >= 12.0) and (e_dy >= 12.0)
    return (l1_bar and l2_badge), l1_bar, l2_badge, bar_p90, step_above, h_dx, e_dx, e_dy


def set_watcher(enabled):
    global watcher_enabled
    with lock:
        watcher_enabled = enabled


def vision_thread():
    global cached_box, syn_target_slot, holde_triggered, _last_holde_shared_time
    syn_hist = collections.deque(maxlen=5)
    holde_hist = collections.deque(maxlen=5)
    syn_armed = holde_armed = True
    syn_reset = holde_reset = 0
    last_syn = last_log = last_err = 0.0
    seen_gen = -1

    with mss.MSS() as _raw_sct:

        sct = _BgSctProxy(_raw_sct)
        while running:
            try:
                _, box, _ = query_game_win()
                with lock:
                    cached_box = box
                    active = watcher_enabled and mode in (2, 3) and box is not None
                    gen = mode_gen

                if gen != seen_gen or not active:
                    syn_hist.clear()
                    holde_hist.clear()
                    syn_armed = holde_armed = True
                    syn_reset = holde_reset = 0
                    seen_gen = gen
                    if not active:
                        time.sleep(jitter(0.09, 0.13))
                        continue

                gx, gy, w, h = box
                s_img = sct.grab({"left": gx + int(w * SYN_X), "top": gy + int(h * SYN_Y), "width": max(16, int(w * SYN_W)), "height": max(18, int(h * SYN_H))})
                syn_score = eval_synergy_score(s_img.bgra)

                bar_img = sct.grab({"left": gx + int(w * 0.540), "top": gy + int(h * 0.903), "width": max(24, int(w * 0.038)), "height": max(10, int(h * 0.016))})
                badge_img = sct.grab({"left": gx + int(w * 0.613), "top": gy + int(h * 0.893), "width": max(20, int(w * 0.024)), "height": max(24, int(h * 0.042))})
                holde_ready, l1, l2, bar_p90, step_abv, h_dx, e_dx, e_dy = eval_holde_layers(
                    bar_img.bgra, bar_img.width, bar_img.height,
                    badge_img.bgra, badge_img.width, badge_img.height,
                )

                now = time.time()
                syn_ready = syn_score >= SYN_READY_RATIO
                syn_hist.append(1 if syn_ready else 0)
                holde_hist.append(1 if holde_ready else 0)

                if not syn_armed:
                    syn_reset = syn_reset + 1 if syn_score <= SYN_EMPTY_RATIO else 0
                    if syn_reset >= SYN_RESET_SAMPLES:
                        syn_armed, syn_reset = True, 0
                        syn_hist.clear()
                        print("[VISION] Synergy detector re-armed.", flush=True)
                    elif syn_ready and (now - last_syn >= SYN_RETRY_DELAY):
                        syn_armed, syn_reset = True, 0
                        syn_hist.clear()
                        print("[VISION] Synergy still full -> re-arming retry.", flush=True)

                if not holde_armed:
                    holde_reset = holde_reset + 1 if not holde_ready else 0
                    if holde_reset >= HOLD_RESET_SAMPLES:
                        holde_armed, holde_reset = True, 0
                        holde_hist.clear()
                        print("[VISION] Hold E detector re-armed.", flush=True)

                # Fast Burst Synergy Confirmation (~60-80ms instead of ~450ms)
                if syn_armed and syn_ready and (now - last_syn >= SYN_COOLDOWN):
                    burst_hits = 1
                    for _ in range(2):
                        time.sleep(human_delay(0.024, 0.038))
                        b_img = sct.grab({"left": gx + int(w * SYN_X), "top": gy + int(h * SYN_Y), "width": max(16, int(w * SYN_W)), "height": max(18, int(h * SYN_H))})
                        if eval_synergy_score(b_img.bgra) >= SYN_READY_RATIO:
                            burst_hits += 1
                    if burst_hits >= SYN_CONFIRM_SAMPLES:
                        target, luma1, luma2, diff = detect_inactive_slot(sct, box)
                        syn_armed, syn_reset, last_syn = False, 0, time.time()
                        syn_hist.clear()
                        if target is not None:
                            with lock:
                                if watcher_enabled and mode in (2, 3) and mode_gen == gen:
                                    syn_target_slot = target
                            print(f"[SYNERGY] Ready (burst) -> Slot '{target}' (luma {luma1:.1f}/{luma2:.1f}, delta {diff:.1f})", flush=True)
                        else:
                            print(f"[SYNERGY] Orb full, slot ambiguous (luma {luma1:.1f}/{luma2:.1f}, delta {diff:.1f}).", flush=True)

                if holde_armed and sum(holde_hist) >= HOLD_CONFIRM_SAMPLES and (now - _last_holde_shared_time >= HOLD_COOLDOWN):
                    with lock:
                        if watcher_enabled and mode in (2, 3) and mode_gen == gen:
                            holde_triggered = True
                    holde_armed, holde_reset = False, 0
                    _last_holde_shared_time = now
                    holde_hist.clear()
                    print(f"[HOLD E] Confirmed (3/5) -> L1={l1}(p90={bar_p90}, step={step_abv:+.0f}) L2={l2}(h={h_dx:.1f}, e={e_dx:.0f}/{e_dy:.0f})", flush=True)

                if now - last_log >= 1.0:
                    last_log = now
                    print(
                        f"[VISION] Syn={syn_score*100:4.0f}% ({'READY' if syn_ready else 'chg'}) | "
                        f"HoldE={'READY' if holde_ready else 'chg'} [L1={l1} p90={bar_p90} step={step_abv:+.0f} | "
                        f"L2={l2} h={h_dx:.1f} e={e_dx:.0f}/{e_dy:.0f}] | Armed(Syn={syn_armed}, HoldE={holde_armed})",
                        flush=True,
                    )

                time.sleep(jitter(0.11, 0.16))
            except Exception as exc:
                now = time.time()
                if now - last_err >= 2.0:
                    last_err = now
                    print(f"[VISION ERROR] {type(exc).__name__}: {exc}", flush=True)
                time.sleep(0.20)


# --- Skipper, SceneFinder & PAS Input Helpers ---
def skip_aborted(allow_scnfndr=False, allow_combat=False):
    if window_switch_yield():
        return True
    with lock:
        if not running or cached_box is None:
            return True
        if not allow_combat and mode in (1, 2, 3, 4):
            return True
        if allow_scnfndr:
            return False
        return skip_mode == 0


def wake_ui(allow_scnfndr=False, fast=False, force=False, target_box=None):
    """Multi-frame UE5 wake: starts with a cooldown-guarded light HID tap, then enters Top-Right quadrant & wiggles."""
    if is_bg_routing():
        return
    global _last_wake_time, _last_wake_click_ts, _wake_in_progress, _wake_done_ts
    now = time.time()
    min_gap = 0.12 if force else 0.40
    if now - _last_wake_time < min_gap:
        return
    _last_wake_time = now
    _wake_in_progress = True
    try:
        with mouse_lock:
            if not skip_aborted(allow_scnfndr=allow_scnfndr) and mode == 0:
                tap_cd = 1.25 if skip_mode == 1 else 0.85
                since_tap = time.time() - _last_wake_click_ts
                since_skip = time.time() - _last_skip_click_time
                if since_tap >= tap_cd and (skip_mode != 1 or since_skip >= 1.20):
                    _last_wake_click_ts = time.time()
                    send_mouse(0x0002)
                    try:
                        time.sleep(human_delay(0.016, 0.026))
                    finally:
                        send_mouse(0x0004)
                    time.sleep(human_delay(0.010, 0.016))
            pt = POINT()
            u32.GetCursorPos(ctypes.byref(pt))
            sx, sy = pt.x, pt.y
            if target_box is not None:
                gx, gy, w, h = target_box
                in_tr = (sx >= gx + w * 0.72) and (sx <= gx + w * 0.98) and (sy >= gy + h * 0.02) and (sy <= gy + h * 0.28)
                if not in_tr:
                    qx = gx + w * random.uniform(0.84, 0.90)
                    qy = gy + h * random.uniform(0.12, 0.18)
                    if _humanized_move_to(float(sx), float(sy), qx, qy, fast_click=True, allow_scnfndr=allow_scnfndr):
                        u32.GetCursorPos(ctypes.byref(pt))
                        sx, sy = pt.x, pt.y
                    else:
                        return
            if fast:
                # 4 smooth relative HID steps out + 3 steps back (~120ms) so UE5 registers >=3 HID frames
                sdx = random.choice((-1, 1)) * random.randint(5, 8)
                sdy = random.choice((-1, 1)) * random.randint(4, 6)
                for i in range(1, 5):
                    if skip_aborted(allow_scnfndr=allow_scnfndr):
                        return
                    send_mouse(0x0001, sdx, sdy)
                    if not _hm_ready:
                        u32.SetCursorPos(sx + sdx * i, sy + sdy * i)
                    post_mouse_move(sx + sdx * i, sy + sdy * i)
                    time.sleep(human_delay(0.013, 0.018))
                time.sleep(human_delay(0.018, 0.028))
                for i in (3, 2, 1):
                    if skip_aborted(allow_scnfndr=allow_scnfndr):
                        return
                    send_mouse(0x0001, -sdx, -sdy)
                    if not _hm_ready:
                        u32.SetCursorPos(sx + sdx * (i - 1), sy + sdy * (i - 1))
                    post_mouse_move(sx + sdx * (i - 1), sy + sdy * (i - 1))
                    time.sleep(human_delay(0.011, 0.016))
            else:
                total_dx = random.choice((-1, 1)) * random.randint(22, 34)
                total_dy = random.choice((-1, 1)) * random.randint(14, 24)
                steps = 4
                step_dx = max(1, abs(total_dx) // steps) * (1 if total_dx > 0 else -1)
                step_dy = max(1, abs(total_dy) // steps) * (1 if total_dy > 0 else -1)
                for i in range(1, steps + 1):
                    if skip_aborted(allow_scnfndr=allow_scnfndr):
                        return
                    nx = sx + step_dx * i
                    ny = sy + step_dy * i
                    send_mouse(0x0001, step_dx, step_dy)
                    if not _hm_ready:
                        u32.SetCursorPos(nx, ny)
                    post_mouse_move(nx, ny)
                    time.sleep(human_delay(0.016, 0.022))
                time.sleep(human_delay(0.030, 0.045))
                for i in range(steps - 1, -1, -1):
                    if skip_aborted(allow_scnfndr=allow_scnfndr):
                        return
                    nx = sx + step_dx * i
                    ny = sy + step_dy * i
                    send_mouse(0x0001, -step_dx, -step_dy)
                    u32.SetCursorPos(nx, ny)
                    post_mouse_move(nx, ny)
                    time.sleep(human_delay(0.012, 0.018))

    finally:
        _wake_done_ts = time.time()
        _wake_in_progress = False

def _move_hid_one(px, py):
    """Single bounded HIDMaestro relative step toward (px, py) for smooth Bezier travel (no inner loop)."""
    if not _hm_ready:
        send_mouse(0x8001, px, py)
        return
    pt = POINT()
    if not u32.GetCursorPos(ctypes.byref(pt)):
        send_mouse(0x8001, px, py)
        return
    dx = int(round(px)) - pt.x
    dy = int(round(py)) - pt.y
    if abs(dx) <= 1 and abs(dy) <= 1:
        return
    sdx = max(-55, min(55, int(round(dx * 0.88)) if abs(dx) > 6 else dx))
    sdy = max(-55, min(55, int(round(dy * 0.88)) if abs(dy) > 6 else dy))
    if sdx == 0 and dx != 0:
        sdx = 1 if dx > 0 else -1
    if sdy == 0 and dy != 0:
        sdy = 1 if dy > 0 else -1
    _hm_send_mouse(0x0001, sdx, sdy)


def _move_hid_step(px, py, tol=2):
    """Final closed-loop HIDMaestro settle toward (px, py); uses SendInput only if HID stalled."""
    if not _hm_ready:
        send_mouse(0x8001, px, py)
        return
    tx_i, ty_i = int(round(px)), int(round(py))
    pt = POINT()
    for _ in range(5):
        if not u32.GetCursorPos(ctypes.byref(pt)):
            break
        dx = tx_i - pt.x
        dy = ty_i - pt.y
        if abs(dx) <= tol and abs(dy) <= tol:
            return
        sdx = max(-55, min(55, int(round(dx * 0.85)) if abs(dx) > 4 else dx))
        sdy = max(-55, min(55, int(round(dy * 0.85)) if abs(dy) > 4 else dy))
        if sdx == 0 and dx != 0:
            sdx = 1 if dx > 0 else -1
        if sdy == 0 and dy != 0:
            sdy = 1 if dy > 0 else -1
        prev_x, prev_y = pt.x, pt.y
        if not _hm_send_mouse(0x0001, sdx, sdy):
            send_mouse(0x8001, px, py)
            return
        time.sleep(0.0025)
        if u32.GetCursorPos(ctypes.byref(pt)) and pt.x == prev_x and pt.y == prev_y:
            send_mouse(0x8001, px, py)
            return


def _move_mouse_segment(sx, sy, tx, ty, steps, step_lo, step_hi, curve_scale=1.0,
                        allow_scnfndr=False, allow_combat=False, bg_hwnd=None):
    """Move along a noisy cubic arc; occasionally add one tiny human correction."""
    dist = math.hypot(tx - sx, ty - sy)
    if dist < 2.0:
        return True

    dx, dy = tx - sx, ty - sy
    ang = math.atan2(dy, dx)
    perp_x, perp_y = -math.sin(ang), math.cos(ang)
    sign = random.choice((-1.0, 1.0))
    arc1 = min(dist * human_delay(0.08, 0.20), 92.0) * sign * curve_scale
    arc2 = min(dist * human_delay(0.04, 0.16), 72.0) * (-sign if random.random() < 0.34 else sign) * curve_scale
    c1x = sx + dx * random.uniform(0.20, 0.39) + perp_x * arc1
    c1y = sy + dy * random.uniform(0.20, 0.39) + perp_y * arc1
    c2x = sx + dx * random.uniform(0.61, 0.82) + perp_x * arc2
    c2y = sy + dy * random.uniform(0.61, 0.82) + perp_y * arc2

    # Low-frequency lateral sway + small correlated tremor, both fading near target.
    drift_amp = min(dist * 0.035, 8.0) * curve_scale
    drift_phase = random.uniform(0.0, math.tau)
    drift_freq = random.uniform(1.0, 2.7)
    shake_phase = random.uniform(0.0, math.tau)
    shake_freq = random.uniform(3.0, 5.5)

    backtrack_chance = 0.22
    backtrack_step = random.randint(max(2, int(steps * 0.52)), max(3, int(steps * 0.82))) if steps >= 6 and random.random() < backtrack_chance else -1
    last_x, last_y = float(sx), float(sy)
    for i in range(1, steps + 1):
        if skip_aborted(allow_scnfndr=allow_scnfndr, allow_combat=allow_combat):
            return False
        u = i / steps
        t = 1.0 - (1.0 - u) ** 2.15
        omt = 1.0 - t
        bx = (omt ** 3) * sx + 3.0 * (omt ** 2) * t * c1x + 3.0 * omt * (t ** 2) * c2x + (t ** 3) * tx
        by = (omt ** 3) * sy + 3.0 * (omt ** 2) * t * c1y + 3.0 * omt * (t ** 2) * c2y + (t ** 3) * ty
        envelope = math.sin(math.pi * u)
        drift = math.sin(u * math.pi * drift_freq + drift_phase) * drift_amp * envelope
        shake = math.sin(u * math.pi * shake_freq + shake_phase) * min(1.8, dist * 0.0025) * envelope
        px = bx + perp_x * (drift + shake) + random.uniform(-0.65, 0.65) * envelope
        py = by + perp_y * (drift + shake) + random.uniform(-0.65, 0.65) * envelope

        # One brief reverse nudge creates a small path correction, not a large detour.
        if i == backtrack_step:
            back = random.uniform(3.0, min(9.0, max(4.0, dist * 0.025))) * curve_scale
            back_x, back_y = last_x - math.cos(ang) * back, last_y - math.sin(ang) * back
            if bg_hwnd:
                post_mouse_move(back_x, back_y, hwnd=bg_hwnd)
            else:
                send_mouse(0x8001, back_x, back_y)
            time.sleep(human_delay(0.003, 0.007))

        if bg_hwnd:
            post_mouse_move(px, py, hwnd=bg_hwnd)
        else:
            send_mouse(0x8001, px, py)
        last_x, last_y = px, py
        time.sleep(human_delay(step_lo, step_hi))
    return True


def _humanized_move_to(sx, sy, tx, ty, fast_click=False, allow_scnfndr=False,
                       allow_combat=False, bg_hwnd=None):
    dist = math.hypot(tx - sx, ty - sy)
    if dist < 3.0:
        return True

    # Keep short moves snappy; longer moves often overshoot slightly, then correct.
    overshoot_chance = 0.42 if fast_click else 0.68
    if dist >= 55.0 and random.random() < overshoot_chance:
        ang = math.atan2(ty - sy, tx - sx)
        over = human_delay(2.5, 8.0) if fast_click else human_delay(5.0, 15.0)
        lateral = random.uniform(-4.0, 4.0) if fast_click else random.uniform(-5.0, 5.0)
        ox = tx + math.cos(ang) * over - math.sin(ang) * lateral
        oy = ty + math.sin(ang) * over + math.cos(ang) * lateral
        steps1 = max(8, min(17, int(dist / (85.0 if fast_click else 68.0)) + random.randint(5, 8)))
        if not _move_mouse_segment(
            sx, sy, ox, oy, steps1,
            0.0018 if fast_click else 0.0018,
            0.0034 if fast_click else 0.0038,
            0.95, allow_scnfndr, allow_combat, bg_hwnd,
        ):
            return False
        time.sleep(human_delay(0.004, 0.009) if fast_click else human_delay(0.006, 0.013))
        return _move_mouse_segment(
            ox, oy, tx, ty, random.randint(3, 5),
            0.0022, 0.0044, 0.48,
            allow_scnfndr, allow_combat, bg_hwnd,
        )

    steps = max(8, min(17, int(dist / (105.0 if fast_click else 65.0)) + random.randint(5, 8)))
    return _move_mouse_segment(
        sx, sy, tx, ty, steps,
        0.0018 if fast_click else 0.0020,
        0.0034 if fast_click else 0.0038,
        0.88 if fast_click else 1.0,
        allow_scnfndr, allow_combat, bg_hwnd,
    )


def _begin_combat_click_yield():
    global combat_pause_active
    with lock:
        combat_pause_active = True


def _end_combat_click_yield():
    global combat_pause_active, combat_pause_until
    with lock:
        combat_pause_active = False
        combat_pause_until = time.time() + human_delay(0.045, 0.085)


def set_flash_parry_pause(active):
    global flash_parry_paused
    with lock:
        flash_parry_paused = bool(active)


def combat_paused():
    with lock:
        return combat_pause_active or flash_parry_paused or (time.time() < combat_pause_until)


def human_click(x, y, label, rx=6, ry=5, allow_scnfndr=False, burst_clicks=1, fast_click=False, allow_combat=False, use_pointer=False, rel_hover_in=False):
    global _last_skip_click_time
    if skip_aborted(allow_scnfndr=allow_scnfndr, allow_combat=allow_combat):
        return False
    tx = x + max(-rx, min(rx, random.gauss(0.0, rx * 0.45)))
    ty = y + max(-ry, min(ry, random.gauss(0.0, ry * 0.45)))
    print(f"[SKIP] {label} -> ({int(tx)}, {int(ty)})", flush=True)

    bg_hwnd = is_bg_routing()
    pt = POINT()
    u32.GetCursorPos(ctypes.byref(pt))
    sx, sy = float(pt.x), float(pt.y)

    if bg_hwnd:
        with lock:
            active_box = cached_box
        if active_box:
            gx, gy, gw, gh = active_box
            sx = max(gx + 3, min(gx + gw - 4, sx))
            sy = max(gy + 3, min(gy + gh - 4, sy))

    with mouse_lock:
        if skip_aborted(allow_scnfndr=allow_scnfndr, allow_combat=allow_combat):
            return False
        # Refresh the cursor after acquiring the movement lock. A queued click
        # must not build its arc from a stale pre-lock cursor position.
        _fresh_pt = POINT()
        if u32.GetCursorPos(ctypes.byref(_fresh_pt)):
            sx, sy = float(_fresh_pt.x), float(_fresh_pt.y)

        if (not bg_hwnd) and rel_hover_in:
            off_x = random.choice((-1, 1)) * random.randint(10, 15)
            off_y = random.choice((-1, 1)) * random.randint(6, 11)
            pre_x, pre_y = tx - off_x, ty - off_y
            if not _humanized_move_to(
                sx, sy, pre_x, pre_y, fast_click=fast_click,
                allow_scnfndr=allow_scnfndr, allow_combat=allow_combat,
                bg_hwnd=None,
            ):
                return False
            if skip_aborted(allow_scnfndr=allow_scnfndr, allow_combat=allow_combat):
                return False
            send_mouse(0x8001, pre_x, pre_y)
            post_mouse_move(pre_x, pre_y)
            time.sleep(human_delay(0.008, 0.014))
            # 3 pure HIDMaestro/RawInput relative steps onto target across >2 frames (zero SendInput mixing)
            h_steps = 3
            step_lo = 0.011 if fast_click else 0.014
            step_hi = 0.016 if fast_click else 0.020
            for hi in range(1, h_steps + 1):
                if skip_aborted(allow_scnfndr=allow_scnfndr, allow_combat=allow_combat):
                    return False
                dx_h = int(round(off_x * hi / h_steps)) - int(round(off_x * (hi - 1) / h_steps))
                dy_h = int(round(off_y * hi / h_steps)) - int(round(off_y * (hi - 1) / h_steps))
                hx = pre_x + int(round(off_x * hi / h_steps))
                hy = pre_y + int(round(off_y * hi / h_steps))
                send_mouse(0x0001, dx_h, dy_h)
                post_mouse_move(hx, hy)
                time.sleep(human_delay(step_lo, step_hi))
            if _hm_ready:
                _pt_chk = POINT()
                if u32.GetCursorPos(ctypes.byref(_pt_chk)) and (abs(_pt_chk.x - int(round(tx))) > 4 or abs(_pt_chk.y - int(round(ty))) > 4):
                    _move_hid_step(tx, ty, tol=4)
                    post_mouse_move(tx, ty)
            time.sleep(human_delay(0.018, 0.028) if fast_click else human_delay(0.026, 0.042))
        else:
            if not _humanized_move_to(
                sx, sy, tx, ty, fast_click=fast_click,
                allow_scnfndr=allow_scnfndr, allow_combat=allow_combat,
                bg_hwnd=bg_hwnd,
            ):
                return False
            if skip_aborted(allow_scnfndr=allow_scnfndr, allow_combat=allow_combat):
                return False
            if bg_hwnd:
                time.sleep(human_delay(0.014, 0.028) if fast_click else human_delay(0.026, 0.052))
                for click_idx in range(max(1, burst_clicks)):
                    if skip_aborted(allow_scnfndr=allow_scnfndr, allow_combat=allow_combat):
                        return False
                    if click_idx > 0:
                        nudge_x = tx + random.choice((-1, 1, -2, 2))
                        nudge_y = ty + random.choice((-1, 1, -2, 2))
                        post_mouse_move(nudge_x, nudge_y, hwnd=bg_hwnd)
                        time.sleep(human_delay(0.010, 0.020))
                    _post_mouse_event(bg_hwnd, tx, ty, button="left", down=True, move_first=False)
                    try:
                        time.sleep(human_delay(0.032, 0.046) if fast_click else human_delay(0.044, 0.072))
                    finally:
                        _post_mouse_event(bg_hwnd, tx, ty, button="left", down=False, move_first=False)
                _last_skip_click_time = time.time()
                return True
            send_mouse(0x8001, tx, ty)
            post_mouse_move(tx, ty)
            nx_d = random.choice((-2, -1, 1, 2))
            ny_d = random.choice((-2, -1, 1, 2))
            if fast_click:
                time.sleep(human_delay(0.004, 0.007))
                send_mouse(0x0001, nx_d, 0)
                post_mouse_move(tx + nx_d, ty)
                time.sleep(human_delay(0.010, 0.016))
            else:
                time.sleep(human_delay(0.008, 0.014))
                send_mouse(0x0001, nx_d, ny_d)
                post_mouse_move(tx + nx_d, ty + ny_d)
                time.sleep(human_delay(0.028, 0.044))

        for click_idx in range(max(1, burst_clicks)):
            if skip_aborted(allow_scnfndr=allow_scnfndr, allow_combat=allow_combat):
                return False
            if click_idx > 0:
                time.sleep(human_delay(0.045, 0.075))
                send_mouse(0x0001, random.choice((-1, 1)), random.choice((-1, 1)))
                time.sleep(human_delay(0.010, 0.018))
            if use_pointer:
                # Primary: HIDMaestro (or SendInput); Tertiary: WM_POINTER tap + 1-2px HID nudge to unhide cursor
                if _hm_ready:
                    if not pointer_tap(tx, ty):
                        send_mouse(0x0002)
                        try:
                            time.sleep(human_delay(0.032, 0.046) if fast_click else human_delay(0.044, 0.072))
                        finally:
                            send_mouse(0x0004)
                    else:
                        send_mouse(0x0001, random.choice((-2, -1, 1, 2)), random.choice((-1, 1)))
                elif not pointer_tap(tx, ty):
                    send_mouse(0x0002)
                    try:
                        time.sleep(human_delay(0.032, 0.046) if fast_click else human_delay(0.044, 0.072))
                    finally:
                        send_mouse(0x0004)
            else:
                send_mouse(0x0002)
                try:
                    time.sleep(human_delay(0.032, 0.046) if fast_click else human_delay(0.044, 0.072))
                finally:
                    send_mouse(0x0004)
    _last_skip_click_time = time.time()
    return True


CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def _get_clipboard_text():
    """Reads current CF_UNICODETEXT from Windows clipboard, or None if unavailable/non-text."""
    for _ in range(3):
        if u32.OpenClipboard(None):
            try:
                if not u32.IsClipboardFormatAvailable(CF_UNICODETEXT):
                    return None
                h = u32.GetClipboardData(CF_UNICODETEXT)
                if not h:
                    return None
                ptr = k32.GlobalLock(h)
                if not ptr:
                    return None
                try:
                    return ctypes.wstring_at(ptr)
                finally:
                    k32.GlobalUnlock(h)
            finally:
                u32.CloseClipboard()
        time.sleep(0.010)
    return None


def _set_clipboard_text(text):
    """Sets CF_UNICODETEXT on Windows clipboard, or clears it when text is None."""
    for _ in range(3):
        if u32.OpenClipboard(None):
            try:
                u32.EmptyClipboard()
                if text is None:
                    return True
                raw = (text + "\0").encode("utf-16-le")
                hmem = k32.GlobalAlloc(GMEM_MOVEABLE, len(raw))
                if not hmem:
                    return False
                ptr = k32.GlobalLock(hmem)
                if not ptr:
                    k32.GlobalFree(hmem)
                    return False
                ctypes.memmove(ptr, raw, len(raw))
                k32.GlobalUnlock(hmem)
                if not u32.SetClipboardData(CF_UNICODETEXT, hmem):
                    k32.GlobalFree(hmem)
                    return False
                return True
            finally:
                u32.CloseClipboard()
        time.sleep(0.010)
    return False


def _tap_ctrl_combo(ch):
    send_key("ctrl", True)
    try:
        time.sleep(human_delay(0.018, 0.032))
        send_key(ch, True)
        try:
            time.sleep(human_delay(0.024, 0.042))
        finally:
            send_key(ch, False)
        time.sleep(human_delay(0.014, 0.026))
    finally:
        send_key("ctrl", False)


def type_ctrl_a_and_text(text, allow_scnfndr=True):
    """Selects all (Ctrl+A), pastes text atomically via clipboard (Ctrl+V), and restores/clears clipboard."""
    global _suppress_yield_until
    if skip_aborted(allow_scnfndr=allow_scnfndr):
        return False
    print(f"[SCNFNDR] Ctrl+A -> Clipboard Paste {text!r}", flush=True)
    _suppress_yield_until = time.time() + 0.55
    time.sleep(human_delay(0.075, 0.115))

    prev_clip = _get_clipboard_text()
    pasted = False
    try:
        if _set_clipboard_text(text):
            _tap_ctrl_combo("a")
            time.sleep(human_delay(0.032, 0.055))
            _tap_ctrl_combo("v")
            time.sleep(human_delay(0.055, 0.085))
            pasted = True
    finally:
        _set_clipboard_text(prev_clip)

    if pasted:
        return True

    # Fallback to direct Unicode typing if clipboard was locked externally
    _tap_ctrl_combo("a")
    time.sleep(human_delay(0.045, 0.075))
    for ch in text:
        if skip_aborted(allow_scnfndr=allow_scnfndr):
            return False
        send_unicode_char(ch, True)
        try:
            time.sleep(human_delay(0.020, 0.038))
        finally:
            send_unicode_char(ch, False)
        time.sleep(human_delay(0.015, 0.032))
    return True


_last_scene_click_lbl = ""
_last_scene_click_ts = 0.0


def execute_scene_action(res, box, source_tag="Scene", allow_combat=False):
    global holde_triggered, _last_holde_shared_time, _last_scene_click_lbl, _last_scene_click_ts
    global evid_requested, evid_abort_req
    sc = res["scenario"]
    atype = (sc.get("action_type") or "click").lower()
    lbl_key = (res.get("label") or "").strip().lower()
    id_key = (res.get("id") or "").strip().lower()

    if atype == "sprint_walk":
        if mode == 7:
            return True
        print(f"[{source_tag}] {res['label']} -> Starting Sprint-Walk (NP7)", flush=True)
        set_mode(7)
        return True

    if atype == "tap_key":
        k = (sc.get("key") or "").strip().lower()
        if not k or skip_aborted(allow_scnfndr=True, allow_combat=allow_combat):
            return False
        k_norm = re.sub(r"[\s_-]+", "", k)
        if k in EVID_KEY_ALIASES or k_norm in EVID_KEY_ALIASES:
            if evidcoll_mod is None:
                print(f"[{source_tag}] No *-EvidColl.py loaded from EvidenceCollector/", flush=True)
                return False
            if mode in (1, 2, 3, 4):
                return False
            with lock:
                if evid_active or evid_requested:
                    return True
            if mode == 7 or walk_held:
                set_mode(0)
            with lock:
                evid_abort_req = False
                evid_requested = True
            print(f"[{source_tag}] {res['label']} -> Trigger Evidence Collector (NP+)", flush=True)
            if lbl_key in QUEST_ARM_TRIGGERS or id_key in QUEST_ARM_TRIGGERS:
                reset_quest_chain(arm=True)
            return True
        if k in MODE_KEY_ALIASES or k_norm in MODE_KEY_ALIASES:
            target_mode = MODE_KEY_ALIASES.get(k, MODE_KEY_ALIASES.get(k_norm))
            if mode == target_mode:
                return True
            print(f"[{source_tag}] {res['label']} -> Switch AAC Mode ({k} -> NP{target_mode})", flush=True)
            set_mode(target_mode)
            if lbl_key in QUEST_ARM_TRIGGERS or id_key in QUEST_ARM_TRIGGERS:
                reset_quest_chain(arm=True)
            return True
        if k in MOUSE_KEY_ALIASES:
            m_down, m_up = MOUSE_KEY_ALIASES[k]
            print(f"[{source_tag}] {res['label']} -> Tap Mouse '{k}'", flush=True)
            with mouse_lock:
                send_mouse(m_down)
                try:
                    time.sleep(human_delay(0.032, 0.056))
                finally:
                    send_mouse(m_up)
            if lbl_key in QUEST_ARM_TRIGGERS or id_key in QUEST_ARM_TRIGGERS:
                reset_quest_chain(arm=True)
            return True
        if k not in KEYS:
            print(f"[{source_tag}] Unknown key {k!r} for {res['label']}", flush=True)
            return False
        print(f"[{source_tag}] {res['label']} -> Tap '{k}'", flush=True)
        send_key(k, True)
        try:
            time.sleep(human_delay(0.032, 0.056))
        finally:
            send_key(k, False)
        if lbl_key in QUEST_ARM_TRIGGERS or id_key in QUEST_ARM_TRIGGERS:
            reset_quest_chain(arm=True)
        return True

    if atype == "hold_key":
        k = (sc.get("key") or "e").strip().lower()
        dur = max(0.2, float(sc.get("hold_duration", 2.5)))
        if k == "e" and mode in (2, 3):
            now = time.time()
            if now - _last_holde_shared_time < HOLD_COOLDOWN:
                return False
            with lock:
                holde_triggered = True
            _last_holde_shared_time = now
            print(f"[{source_tag}] {res['label']} -> Triggered Combat Hold E", flush=True)
            return True
        if skip_aborted(allow_scnfndr=True, allow_combat=allow_combat):
            return False
        if k in MOUSE_KEY_ALIASES:
            m_down, m_up = MOUSE_KEY_ALIASES[k]
            print(f"[{source_tag}] {res['label']} -> Holding Mouse '{k}' ({dur:.2f}s)", flush=True)
            with mouse_lock:
                send_mouse(m_down)
                end_t = time.time() + dur
                try:
                    while time.time() < end_t and not skip_aborted(allow_scnfndr=True, allow_combat=allow_combat):
                        time.sleep(0.025)
                finally:
                    send_mouse(m_up)
            return True
        if k not in KEYS:
            print(f"[{source_tag}] Unknown hold key {k!r} for {res['label']}", flush=True)
            return False
        print(f"[{source_tag}] {res['label']} -> Holding '{k}' ({dur:.2f}s)", flush=True)
        send_key(k, True)
        end_t = time.time() + dur
        try:
            while time.time() < end_t and not skip_aborted(allow_scnfndr=True, allow_combat=allow_combat):
                time.sleep(0.025)
        finally:
            send_key(k, False)
        return True

    c = sc.get("click")
    if not c:
        return False
    gx, gy, w, h = box
    text_to_type = SCENE_TEXT_ACTIONS.get(lbl_key) or SCENE_TEXT_ACTIONS.get(id_key)
    burst = 2 if text_to_type else 1
    sc_lbl = f"{source_tag}:{res['label']}"
    now_sc = time.time()
    sc_ghost_retry = (sc_lbl == _last_scene_click_lbl) and ((now_sc - _last_scene_click_ts) < 1.8)
    clicked = human_click(
        gx + w * c["x"],
        gy + h * c["y"],
        sc_lbl,
        rx=max(3.0, w * c.get("rx", 0.01)),
        ry=max(3.0, h * c.get("ry", 0.01)),
        allow_scnfndr=True,
        burst_clicks=burst,
        fast_click=False,
        allow_combat=allow_combat,
        use_pointer=bool(sc.get("use_pointer", False)) or sc_ghost_retry,
        rel_hover_in=True,
    )
    if clicked:
        _last_scene_click_lbl, _last_scene_click_ts = sc_lbl, time.time()
    if clicked and text_to_type:
        if type_ctrl_a_and_text(text_to_type, allow_scnfndr=True):
            # Click off the input box so Spacebar never appends a trailing space
            co = sc.get("click_off")
            if isinstance(co, dict) and "x" in co and "y" in co:
                off_rx, off_ry = float(co["x"]), float(co["y"])
            else:
                off_rx = float(c["x"])
                step_y = max(0.075, float(c.get("ry", 0.015)) * 4.0)
                off_ry = c["y"] - step_y
                if off_ry < 0.05:
                    off_ry = min(0.95, c["y"] + step_y)
            time.sleep(human_delay(0.045, 0.075))
            human_click(
                gx + w * off_rx,
                gy + h * off_ry,
                f"{source_tag}:{res['label']}:Unfocus",
                rx=max(4.0, w * 0.008),
                ry=max(3.0, h * 0.006),
                allow_scnfndr=True,
                fast_click=True,
            )
        if id_key == "cn-input1" or lbl_key == "cn-input1":
            reset_quest_chain(arm=False)
        elif id_key in QUEST_ARM_TRIGGERS or lbl_key in QUEST_ARM_TRIGGERS:
            reset_quest_chain(arm=True)
    elif clicked and (id_key in QUEST_ARM_TRIGGERS or lbl_key in QUEST_ARM_TRIGGERS):
        reset_quest_chain(arm=True)
    return clicked


# 5 non-adjacent white chevron points + 2 dark-gap anti-flash points inside (0.948, 0.051, 0.024, 0.028)
_SKIP_ROI = (0.948, 0.051, 0.024, 0.028)
_SKIP_5PTS = ((0.9505, 0.0633), (0.9547, 0.0675), (0.9583, 0.0683), (0.9661, 0.0617), (0.9661, 0.0683))
_SKIP_DARK_PTS = ((0.9557, 0.0567), (0.9635, 0.0642))


def _skip_5pt_probe(bgra, rw, rh):
    """Contrast-aware 5 non-adjacent pixel probe on Top-Right Skip (>>); rejects X buttons & bright sky."""
    if rw <= 2 or rh <= 2:
        return False, 0
    rx0, ry0, r_w, r_h = _SKIP_ROI
    w_hits = 0
    w_lums = []
    for px_r, py_r in _SKIP_5PTS:
        ix = max(0, min(rw - 1, int(round(((px_r - rx0) / r_w) * rw))))
        iy = max(0, min(rh - 1, int(round(((py_r - ry0) / r_h) * rh))))
        off = (iy * rw + ix) * 4
        r_v, g_v, b_v = bgra[off + 2], bgra[off + 1], bgra[off]
        if r_v > 200 and g_v > 195 and b_v > 182:
            w_hits += 1
            w_lums.append((r_v + g_v + b_v) // 3)
    if w_hits < 4:
        return False, w_hits
    avg_w = sum(w_lums) // len(w_lums)
    dark_ok = False
    for px_r, py_r in _SKIP_DARK_PTS:
        ix = max(0, min(rw - 1, int(round(((px_r - rx0) / r_w) * rw))))
        iy = max(0, min(rh - 1, int(round(((py_r - ry0) / r_h) * rh))))
        off = (iy * rw + ix) * 4
        d_lum = (bgra[off + 2] + bgra[off + 1] + bgra[off]) // 3
        if d_lum < 215 and (avg_w - d_lum) >= 38:
            dark_ok = True
            break
    return dark_ok, w_hits


def _skip_patch_counts(bgra, w, h, mode_kind):
    """Vectorized pixel counter for MCR Skip/Story/TutNext with pure-Python fallback."""
    if _np is not None and w > 0 and h > 0:
        arr = _np.frombuffer(bgra, dtype=_np.uint8).reshape(h, w, 4)
        b = arr[:, :, 0].astype(_np.int16)
        g = arr[:, :, 1].astype(_np.int16)
        r = arr[:, :, 2].astype(_np.int16)
        if mode_kind == "skip":
            return int(_np.count_nonzero((r > 198) & (g > 193) & (b > 180)))
        if mode_kind == "story":
            return 1 if _np.any((r > 205) & (g > 195) & (b > 165)) else 0
        if mode_kind == "tut_next":
            # Neutral dark circle + warm gold arrow (rejects indigo/blue menu bg and cool white text)
            dark = int(_np.count_nonzero((r >= 45) & (r <= 85) & (g >= 45) & (g <= 85) & (b >= 45) & (b <= 85) & (_np.abs(r - b) <= 18)))
            gold = int(_np.count_nonzero((r > 170) & (g > 165) & (b > 125) & ((r - b) >= 18)))
            return (dark, gold)
    if mode_kind == "skip":
        return sum(1 for i in range(0, len(bgra), 4) if bgra[i + 2] > 198 and bgra[i + 1] > 193 and bgra[i] > 180)
    if mode_kind == "story":
        return 1 if any(bgra[i + 2] > 205 and bgra[i + 1] > 195 and bgra[i] > 165 for i in range(0, len(bgra), 4)) else 0
    if mode_kind == "tut_next":
        dark = gold = 0
        for i in range(0, len(bgra), 4):
            b, g, r = bgra[i], bgra[i + 1], bgra[i + 2]
            if 45 <= r <= 85 and 45 <= g <= 85 and 45 <= b <= 85 and abs(r - b) <= 18:
                dark += 1
            if r > 170 and g > 165 and b > 125 and (r - b) >= 18:
                gold += 1
        return (dark, gold)
    return 0


def skip_thread():
    """Fast pixel-only MCR skipper (priority-first Top-Right Skip, dual-tier 1-scan/2-scan, anti-macro jitter)."""
    global cached_box, skip_scans_left, skip_wake_pending, inspect_requested
    streak = {"story": 0, "skip": 0}
    last_scan = last_keepawake = last_err = 0.0
    last_skip_lbl, last_skip_ts = "", 0.0
    last_fired_by_lbl = {}
    next_keepawake = human_delay(3.2, 4.2)
    last_mouse_active_ts = time.time()
    last_cursor_xy = None

    with mss.MSS() as _raw_sct:

        sct = _BgSctProxy(_raw_sct)
        while running:
            try:
                with lock:
                    _fast_poll = (skip_scans_left > 0) or any(v > 0 for v in streak.values())
                time.sleep(human_delay(0.006, 0.010) if _fast_poll else human_delay(0.010, 0.016))

                do_inspect = False
                with lock:
                    if inspect_requested:
                        inspect_requested = False
                        do_inspect = True
                if do_inspect:
                    _, ibox, ititle = query_game_win(require_target=False)
                    if ibox is not None:
                        igx, igy, iw, ih = ibox
                        pt = POINT()
                        u32.GetCursorPos(ctypes.byref(pt))
                        rgb = sct.grab({"left": pt.x, "top": pt.y, "width": 1, "height": 1}).pixel(0, 0)
                        print(f"[INSPECT {ititle!r}] {iw}x{ih} | Ratio: ({(pt.x-igx)/max(iw,1):.4f}, {(pt.y-igy)/max(ih,1):.4f}) | RGB: {rgb}", flush=True)

                if window_switch_yield():
                    continue

                with lock:
                    cur_mode, cur_skip, do_wake, scans = mode, skip_mode, skip_wake_pending, skip_scans_left

                in_combat = cur_mode in (1, 2, 3, 4)
                if cur_skip == 0 or (in_combat and not (cur_skip == 2 and scans > 0)):
                    streak = {k: 0 for k in streak}
                    continue

                game_hwnd, box, _ = query_game_win(require_target=True)
                with lock:
                    cached_box = box
                    if box is None:
                        skip_scans_left = 0
                        skip_wake_pending = False
                if box is None:
                    streak = {k: 0 for k in streak}
                    continue

                # Track real mouse movement so keepawake only fires after >3s of actual mouse idle
                if mouse_lock.acquire(blocking=False):
                    try:
                        _pt_idle = POINT()
                        if u32.GetCursorPos(ctypes.byref(_pt_idle)):
                            _cur_xy = (_pt_idle.x, _pt_idle.y)
                            if last_cursor_xy is not None and _cur_xy != last_cursor_xy:
                                last_mouse_active_ts = time.time()
                            last_cursor_xy = _cur_xy
                    finally:
                        mouse_lock.release()

                if do_wake and not in_combat:
                    with lock:
                        skip_wake_pending = False
                    wake_ui(fast=True, force=True, target_box=box)
                    time.sleep(0.095)
                    now_ka = time.time()
                    last_keepawake = now_ka
                    last_mouse_active_ts = now_ka
                elif do_wake and in_combat:
                    with lock:
                        skip_wake_pending = False
                elif (
                    ((cur_skip == 1) or (cur_skip == 2 and scans > 0))
                    and cur_mode == 0
                    and (not is_bg_routing())
                    and (u32.GetForegroundWindow() == game_hwnd)
                    and (time.time() - last_mouse_active_ts >= 3.15)
                    and (time.time() - last_keepawake >= next_keepawake)
                ):
                    with mouse_lock:
                        if not skip_aborted() and (not is_bg_routing()) and (u32.GetForegroundWindow() == game_hwnd):
                            pt = POINT()
                            u32.GetCursorPos(ctypes.byref(pt))
                            sx_k, sy_k = pt.x, pt.y
                            sdx = random.choice((-1, 1)) * random.randint(3, 5)
                            sdy = random.choice((-1, 1)) * random.randint(2, 4)
                            for ki in (1, 2):
                                if skip_aborted() or is_bg_routing() or (u32.GetForegroundWindow() != game_hwnd):
                                    break
                                send_mouse(0x0001, sdx, sdy)
                                if not _hm_ready:
                                    u32.SetCursorPos(sx_k + sdx * ki, sy_k + sdy * ki)
                                post_mouse_move(sx_k + sdx * ki, sy_k + sdy * ki)
                                time.sleep(human_delay(0.011, 0.016))
                            time.sleep(human_delay(0.012, 0.018))
                            for ki in (1, 0):
                                if skip_aborted() or is_bg_routing() or (u32.GetForegroundWindow() != game_hwnd):
                                    break
                                send_mouse(0x0001, -sdx, -sdy)
                                if not _hm_ready:
                                    u32.SetCursorPos(sx_k + sdx * ki, sy_k + sdy * ki)
                                post_mouse_move(sx_k + sdx * ki, sy_k + sdy * ki)
                                time.sleep(human_delay(0.010, 0.015))
                    now_ka = time.time()
                    last_keepawake = now_ka
                    last_mouse_active_ts = now_ka
                    next_keepawake = human_delay(3.2, 4.2)

                active = (cur_skip == 1) or (cur_skip == 2 and scans > 0)
                has_pending_streak = any(v > 0 for v in streak.values())
                scan_gap = human_delay(0.006, 0.010) if has_pending_streak else (human_delay(0.028, 0.042) if (cur_skip == 2 and scans > 0) else human_delay(0.012, 0.020))
                if not active or (time.time() - last_scan < scan_gap):
                    continue

                last_scan = time.time()
                if cur_skip == 2:
                    with lock:
                        if skip_scans_left > 0:
                            skip_scans_left -= 1

                gx, gy, w, h = box
                px = lambda rx, ry: sct.grab({"left": gx + int(w * rx), "top": gy + int(h * ry), "width": 1, "height": 1}).pixel(0, 0)

                def _skip_fire(cx, cy, lbl, rx_v, ry_v, pause_lo, pause_hi):
                    nonlocal last_skip_lbl, last_skip_ts
                    now_sf = time.time()
                    is_ghost_retry = (lbl == last_skip_lbl) and ((now_sf - last_skip_ts) < 1.8)
                    if in_combat:
                        _begin_combat_click_yield()
                    try:
                        human_click(
                            cx, cy, lbl,
                            rx=rx_v, ry=ry_v,
                            fast_click=False,
                            allow_combat=in_combat,
                            use_pointer=is_ghost_retry,
                            rel_hover_in=True,
                        )
                    finally:
                        if in_combat:
                            _end_combat_click_yield()
                    now_done = time.time()
                    last_skip_lbl, last_skip_ts = lbl, now_done
                    last_fired_by_lbl[lbl] = now_done
                    time.sleep(human_delay(pause_lo, pause_hi))

                # 1. Priority-First Top-Right Skip (>>): require structural 5-pt probe + contrast so X/sky never trigger
                rx0, ry0, rw_r, rh_r = _SKIP_ROI
                skip_box = sct.grab({
                    "left": gx + int(w * rx0),
                    "top": gy + int(h * ry0),
                    "width": max(24, int(w * rw_r)),
                    "height": max(18, int(h * rh_r)),
                })
                probe_ok, w5_hits = _skip_5pt_probe(skip_box.bgra, skip_box.width, skip_box.height)
                hits = _skip_patch_counts(skip_box.bgra, skip_box.width, skip_box.height, "skip")
                max_white = int(skip_box.width * skip_box.height * 0.70)
                skip_cd_ok = (time.time() - last_fired_by_lbl.get("Top-Right Skip", 0.0)) >= human_delay(1.05, 1.25)
                if probe_ok and 45 <= hits < max_white and skip_cd_ok:
                    _skip_fire(gx + w * 0.9596, gy + h * 0.0646, "Top-Right Skip", 7, 7, 0.22, 0.32)
                    streak["skip"] = 0
                    if cur_skip == 2:
                        with lock:
                            skip_scans_left = max(skip_scans_left, 60)
                    continue
                streak["skip"] = streak["skip"] + 1 if (probe_ok and 30 <= hits < max_white) else 0
                if streak["skip"] >= 2 and skip_cd_ok:
                    _skip_fire(gx + w * 0.9596, gy + h * 0.0646, "Top-Right Skip", 7, 7, 0.22, 0.32)
                    streak["skip"] = 0
                    if cur_skip == 2:
                        with lock:
                            skip_scans_left = max(skip_scans_left, 60)
                    continue

                # 2. Skip Story (confirmation popup)
                b_left, b_right = px(0.35, 0.75), px(0.65, 0.75)
                edge = sct.grab({"left": gx + int(w * 0.555), "top": gy + int(h * 0.725), "width": 36, "height": 36})
                cream_rim = bool(_skip_patch_counts(edge.bgra, edge.width, edge.height, "story"))
                streak["story"] = streak["story"] + 1 if (max(b_left) < 55 and max(b_right) < 55 and cream_rim) else 0
                if streak["story"] >= 2 and (time.time() - last_fired_by_lbl.get("Skip Story", 0.0)) >= 0.90:
                    _skip_fire(gx + w * 0.65, gy + h * 0.75, "Skip Story", 55, 10, 0.45, 0.65)
                    streak["story"] = 0
                    continue

                # (End Inspection, Tutorial Confirm, and Tutorial Next disabled per user request)

            except Exception as exc:
                now = time.time()
                if now - last_err >= 2.0:
                    last_err = now
                    print(f"[SKIP ERROR] {type(exc).__name__}: {exc}", flush=True)
                time.sleep(0.20)


def scene_thread():
    """Dedicated SceneFinder thread (NP9 / Space / F7 AUTO) + Quest & Non-Quest PAS."""
    global cached_box, scene_scans_left, scene_wake_pending
    global quest_idx, quest_chain_armed, _last_quest_eval
    last_scan = last_err = 0.0

    with mss.MSS() as _raw_sct:

        sct = _BgSctProxy(_raw_sct)
        while running:
            try:
                with lock:
                    _fast_sc = scene_scans_left > 0
                time.sleep(human_delay(0.006, 0.010) if _fast_sc else human_delay(0.018, 0.028))
                if window_switch_yield() or scnfndr_mod is None:
                    continue

                with lock:
                    cur_mode = mode
                    sc_scans = scene_scans_left
                    sc_auto = scene_auto_active
                    sc_wake = scene_wake_pending

                _, box, _ = query_game_win(require_target=True)
                with lock:
                    cached_box = box
                    if box is None:
                        scene_scans_left = 0
                        scene_wake_pending = False
                if box is None:
                    continue

                # 1. One-shot / F7 AUTO SceneFinder (also allows NP9/Space burst during combat without pausing attacks until matched)
                sc_in_combat = cur_mode in (1, 2, 3, 4)
                sc_active = (sc_scans > 0) or (sc_auto and not sc_in_combat)
                tick_roi_cache = {}
                if sc_active:
                    if sc_wake and not sc_in_combat:
                        with lock:
                            scene_wake_pending = False
                            _skip_will_wake = skip_wake_pending
                        if not _skip_will_wake and not _wake_in_progress:
                            wake_ui(allow_scnfndr=True, fast=True, force=True, target_box=box)
                    elif sc_wake and sc_in_combat:
                        with lock:
                            scene_wake_pending = False

                    # Wait for any active wake_ui() + 95ms UI fade-in settle before burning NP9/Space burst scans
                    if sc_scans > 0 and not sc_in_combat:
                        with lock:
                            _sw_pending = skip_wake_pending
                        if _sw_pending or _wake_in_progress or (time.time() - _wake_done_ts < 0.095):
                            continue

                    if time.time() - _last_skip_click_time >= 0.08:
                        sc_interval = 0.090 if sc_scans > 0 else 0.16
                        if time.time() - last_scan >= sc_interval:
                            last_scan = time.time()
                            try:
                                res = scnfndr_mod.find_best_scene(sct, box, shared_roi_cache=tick_roi_cache)
                            except TypeError:
                                res = scnfndr_mod.find_best_scene(sct, box)
                            if res is not None:
                                with lock:
                                    scene_scans_left = 0
                                if sc_in_combat:
                                    _begin_combat_click_yield()
                                try:
                                    execute_scene_action(res, box, source_tag="Scene", allow_combat=sc_in_combat)
                                finally:
                                    if sc_in_combat:
                                        _end_combat_click_yield()
                                time.sleep(human_delay(0.18, 0.28) if sc_auto else human_delay(0.10, 0.16))
                                continue
                            elif sc_scans > 0:
                                with lock:
                                    if scene_scans_left > 0:
                                        scene_scans_left -= 1
                                    rem = scene_scans_left
                                if rem == 0:
                                    print("[SCNFNDR] No matching scene found.", flush=True)

                # 2. Quest & Non-Quest Perma-Active Scenarios (PAS) — unified batch with Quest priority
                finder = scnfndr_mod.get_finder()
                quest_list, non_quest_list = finder.get_pas_lists()
                now = time.time()
                poll_now = time.monotonic()

                quest_due_rule = None
                with lock:
                    q_armed = quest_chain_armed
                    q_i = quest_idx
                if q_armed and cur_mode not in (1, 2, 3, 4) and 0 <= q_i < len(quest_list):
                    q_rule = quest_list[q_i]
                    if not q_rule.get("enabled", True):
                        with lock:
                            quest_idx += 1
                            if quest_idx < len(quest_list):
                                quest_expires[quest_idx] = now + int(quest_list[quest_idx].get("ttl_sec", 1200))
                    else:
                        exp = quest_expires.get(q_i)
                        if exp is not None and now >= exp:
                            with lock:
                                quest_status[q_i] = "EXPIRED"
                                quest_chain_armed = False
                            print(f"[PAS] Quest #{q_i + 1} ({q_rule.get('id')}) EXPIRED.", flush=True)
                        else:
                            q_int = max(0.10, float(q_rule.get("ocr_interval", 0.30)))
                            if poll_now - _last_quest_eval >= q_int:
                                _last_quest_eval = poll_now
                                quest_due_rule = q_rule

                due_rules = []
                for nq in non_quest_list:
                    if not nq.get("enabled", True):
                        continue
                    scope = (nq.get("scope") or "any").lower()
                    if scope == "combat" and cur_mode not in (2, 3):
                        continue
                    if scope == "idle" and cur_mode in (1, 2, 3, 4):
                        continue
                    nid = nq.get("id", "")
                    cd = float(nq.get("cooldown", 4.5))
                    if nid == "pas_hold_e" and (now - _last_holde_shared_time) < HOLD_COOLDOWN:
                        continue
                    if now - non_quest_cd.get(nid, 0.0) < cd:
                        continue
                    n_int = max(0.10, float(nq.get("ocr_interval", 0.25)))
                    if poll_now - non_quest_poll.get(nid, 0.0) >= n_int:
                        due_rules.append(nq)

                with lock:
                    combat_busy = (cur_mode in (2, 3)) and (syn_target_slot is not None or holde_triggered)
                if not combat_busy:
                    combined_rules = ([quest_due_rule] if quest_due_rule is not None else []) + due_rules
                    if combined_rules:
                        _poll_ts = poll_now
                        for _due in due_rules:
                            non_quest_poll[_due.get("id", "")] = _poll_ts
                        in_cb = cur_mode in (2, 3)
                        # Quest rule is first in combined_rules, so ordered early-exit
                        # preserves Quest priority while avoiding needless PAS OCR work.
                        use_early = not pas_debug_misses
                        try:
                            _pas_res = finder.evaluate_rules_live(
                                sct, box, combined_rules, use_mask_gate=True,
                                early_exit=use_early, shared_roi_cache=tick_roi_cache,
                            )
                        except TypeError:
                            _pas_res = finder.evaluate_rules_live(
                                sct, box, combined_rules, use_mask_gate=True, early_exit=use_early,
                            )

                        q_res = next((r for r in _pas_res if r.get("scenario") is quest_due_rule), None) if quest_due_rule is not None else None
                        if q_res is not None and q_res["passed"]:
                            if execute_scene_action(q_res, box, source_tag=f"Quest#{q_i + 1}"):
                                with lock:
                                    quest_status[q_i] = "DONE"
                                    quest_idx += 1
                                    if quest_idx < len(quest_list):
                                        nxt_ttl = int(quest_list[quest_idx].get("ttl_sec", 1200))
                                        quest_expires[quest_idx] = time.time() + nxt_ttl
                                    else:
                                        quest_chain_armed = False
                                continue

                        _pas_res = [r for r in _pas_res if r.get("scenario") is not quest_due_rule]
                        for n_res in _pas_res:
                            nid = n_res["id"]
                            if n_res["passed"]:
                                if in_cb:
                                    _begin_combat_click_yield()
                                try:
                                    ok_pas = execute_scene_action(n_res, box, source_tag="PAS", allow_combat=in_cb)
                                finally:
                                    if in_cb:
                                        _end_combat_click_yield()
                                if ok_pas:
                                    non_quest_cd[nid] = time.time()
                                    break
                            elif pas_debug_misses:
                                t_dbg = time.time()
                                if t_dbg - _pas_dbg_last.get(nid, 0.0) >= 3.0:
                                    _pas_dbg_last[nid] = t_dbg
                                    print(
                                        f"[PAS-DBG] {nid}: vis={n_res.get('visual_pass')} "
                                        f"(d={n_res.get('dhash_dist')}, e={n_res.get('edge_score')}) "
                                        f"| ocr={n_res.get('ocr_pass')} ({n_res.get('ocr_score')}, {n_res.get('ocr_raw')!r})",
                                        flush=True,
                                    )

            except Exception as exc:
                now = time.time()
                if now - last_err >= 2.0:
                    last_err = now
                    print(f"[SCNFNDR ERROR] {type(exc).__name__}: {exc}", flush=True)
                time.sleep(0.20)



def evid_thread():
    """Numpad *: thin host that delegates the full run to EvidenceCollector/v*-EvidColl.py."""
    global cached_box, evid_requested, evid_active, evid_abort_req
    last_err = 0.0

    def _ev_should_abort():
        if window_switch_yield():
            return True
        with lock:
            return not running or evid_abort_req or mode in (1, 2, 3, 4, 7)

    def _ev_get_box():
        global cached_box
        _, b, _ = query_game_win(require_target=True)
        with lock:
            cached_box = b
        return b

    def _ev_move_abs(x, y):
        bg_hwnd = is_bg_routing()
        if bg_hwnd:
            pt = POINT(int(round(x)), int(round(y)))
            if u32.ScreenToClient(bg_hwnd, ctypes.byref(pt)):
                u32.PostMessageW(bg_hwnd, 0x0200, 0, ((pt.y & 0xFFFF) << 16) | (pt.x & 0xFFFF))
            return
        with mouse_lock:
            send_mouse(0x8001, x, y)

    def _ev_click_at(x, y, label):
        human_click(x, y, label, rx=3, ry=3, allow_scnfndr=True, fast_click=True)

    with mss.MSS() as _raw_sct:

        sct = _BgSctProxy(_raw_sct)
        while running:
            try:
                time.sleep(0.030)
                do_evid = False
                with lock:
                    if evid_requested:
                        evid_requested = False
                        evid_abort_req = False
                        do_evid = True
                if not do_evid or evidcoll_mod is None:
                    continue
                if _ev_should_abort():
                    continue
                box = _ev_get_box()
                if box is None:
                    print("[EVIDCOLL] Game window not focused.", flush=True)
                    continue

                ocr_fn = scnfndr_mod.run_windows_ocr if (scnfndr_mod is not None and hasattr(scnfndr_mod, "run_windows_ocr")) else None
                if mode == 7 or walk_held:
                    set_mode(0)
                with lock:
                    evid_active = True
                try:
                    evidcoll_mod.run_evidence_session(
                        sct, box, send_key, _ev_move_abs, _ev_click_at,
                        _ev_get_box, _ev_should_abort, ocr_fn=ocr_fn,
                    )
                finally:
                    with lock:
                        evid_active = False
            except Exception as exc:
                now = time.time()
                if now - last_err >= 2.0:
                    last_err = now
                    print(f"[EVIDCOLL ERROR] {type(exc).__name__}: {exc}", flush=True)
                time.sleep(0.20)


# --- F6 PAS Dashboard UI (Separate Thread, X-Button Hides Instead of Exiting) ---
def pas_ui_thread():
    global pas_ui_toggle_req, quest_idx, quest_chain_armed
    try:
        import tkinter as tk
        from tkinter import ttk, messagebox
    except Exception as exc:
        print(f"[PAS UI] Tkinter unavailable: {exc}", flush=True)
        return

    root = tk.Tk()
    root.title(PAS_UI_TITLE)
    root.geometry("820x620")
    root.withdraw()
    visible = False

    def hide_ui():
        nonlocal visible
        visible = False
        root.withdraw()

    # Disable window X button from killing AAC — clicking X only hides the dashboard
    root.protocol("WM_DELETE_WINDOW", hide_ui)

    top = ttk.Frame(root, padding=8)
    top.pack(fill=tk.X)
    lbl_chain = ttk.Label(top, text="Quest Chain: WAITING", font=("Segoe UI", 10, "bold"))
    lbl_chain.pack(side=tk.LEFT)
    ttk.Button(top, text="Arm Now (Bypass)", command=lambda: (reset_quest_chain(arm=True), refresh_lists())).pack(side=tk.RIGHT, padx=3)
    ttk.Button(top, text="Reset Chain", command=lambda: (reset_quest_chain(arm=False), refresh_lists())).pack(side=tk.RIGHT, padx=3)
    ttk.Button(top, text="Hide (F6)", command=hide_ui).pack(side=tk.RIGHT, padx=3)

    mid = ttk.PanedWindow(root, orient=tk.HORIZONTAL)
    mid.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

    left = ttk.Frame(mid, padding=4)
    mid.add(left, weight=2)
    ttk.Label(left, text="Quest PAS (Sequential — 20m TTL)", font=("Segoe UI", 9, "bold")).pack(anchor=tk.W)
    lb_q = tk.Listbox(left, height=9, exportselection=False)
    lb_q.pack(fill=tk.BOTH, expand=True, pady=2)

    q_btns = ttk.Frame(left)
    q_btns.pack(fill=tk.X, pady=(0, 6))
    ttk.Button(q_btns, text="Jump Here", command=lambda: _jump_quest()).pack(side=tk.LEFT, padx=2)
    ttk.Button(q_btns, text="Next Quest", command=lambda: _next_quest()).pack(side=tk.LEFT, padx=2)
    ttk.Button(q_btns, text="Up", width=4, command=lambda: _move_quest(-1)).pack(side=tk.LEFT, padx=2)
    ttk.Button(q_btns, text="Down", width=5, command=lambda: _move_quest(1)).pack(side=tk.LEFT, padx=2)
    ttk.Button(q_btns, text="Toggle ON/OFF", command=lambda: _toggle_selected("quest")).pack(side=tk.RIGHT, padx=2)

    ttk.Label(left, text="Non-Quest PAS (Always-On Utilities)", font=("Segoe UI", 9, "bold")).pack(anchor=tk.W)
    lb_nq = tk.Listbox(left, height=7, exportselection=False)
    lb_nq.pack(fill=tk.BOTH, expand=True, pady=2)

    nq_btns = ttk.Frame(left)
    nq_btns.pack(fill=tk.X)
    ttk.Button(nq_btns, text="Toggle ON/OFF", command=lambda: _toggle_selected("non_quest")).pack(side=tk.LEFT, padx=2)
    v_dbg = tk.BooleanVar(value=pas_debug_misses)
    def _toggle_dbg():
        global pas_debug_misses
        pas_debug_misses = bool(v_dbg.get())
        print(f"[PAS-DBG] NQ PAS miss logging: {'ON' if pas_debug_misses else 'OFF'}", flush=True)
    ttk.Checkbutton(nq_btns, text="Debug Misses", variable=v_dbg, command=_toggle_dbg).pack(side=tk.LEFT, padx=6)
    ttk.Button(nq_btns, text="Test Live (Dry Run)", command=lambda: _test_live()).pack(side=tk.RIGHT, padx=2)

    right = ttk.LabelFrame(mid, text="Edit Selected PAS Settings & Boxes", padding=8)
    mid.add(right, weight=1)

    selected_cat = {"cat": None, "idx": None}
    v_id = tk.StringVar()
    v_lbl = tk.StringVar()
    v_ocr = tk.StringVar()
    v_ocr_roi = tk.StringVar()
    v_anc_roi = tk.StringVar()
    v_act = tk.StringVar()
    v_key = tk.StringVar()
    v_hold = tk.StringVar()
    v_cd = tk.StringVar()
    v_int = tk.StringVar()
    v_scope = tk.StringVar()
    v_ttl = tk.StringVar()
    v_ocr_thr = tk.StringVar()

    fields = [
        ("ID:", v_id, True),
        ("Label:", v_lbl, False),
        ("OCR Keywords:", v_ocr, False),
        ("OCR ROI [x,y,w,h]:", v_ocr_roi, False),
        ("Anchor ROI:", v_anc_roi, False),
        ("Action Type:", v_act, False),
        ("Key:", v_key, False),
        ("Hold (s):", v_hold, False),
        ("Cooldown (s):", v_cd, False),
        ("Interval (s):", v_int, False),
        ("Scope:", v_scope, False),
        ("TTL (min):", v_ttl, False),
        ("OCR Min:", v_ocr_thr, False),
    ]
    for r, (lbl, var, ro) in enumerate(fields):
        ttk.Label(right, text=lbl).grid(row=r, column=0, sticky=tk.W, pady=2)
        e = ttk.Entry(right, textvariable=var, width=24, state="readonly" if ro else "normal")
        e.grid(row=r, column=1, sticky=tk.EW, pady=2)
    right.columnconfigure(1, weight=1)

    lbl_test = ttk.Label(right, text="", foreground="#1565c0", wraplength=260)
    lbl_test.grid(row=len(fields), column=0, columnspan=2, sticky=tk.W, pady=4)

    def _fmt_roi(roi):
        return json.dumps([round(float(x), 5) for x in roi]) if roi else ""

    def _parse_roi(txt):
        t = txt.strip()
        if not t:
            return None
        val = json.loads(t)
        if isinstance(val, list) and len(val) == 4:
            return [round(float(v), 5) for v in val]
        raise ValueError("ROI must be 4 numbers: [x, y, w, h]")

    def _load_editor(cat, idx):
        if scnfndr_mod is None:
            return
        q_list, nq_list = scnfndr_mod.get_finder().get_pas_lists()
        lst = q_list if cat == "quest" else nq_list
        if idx < 0 or idx >= len(lst):
            return
        sc = lst[idx]
        selected_cat["cat"] = cat
        selected_cat["idx"] = idx
        v_id.set(sc.get("id", ""))
        v_lbl.set(sc.get("label", ""))
        v_ocr.set(sc.get("ocr_text", ""))
        v_ocr_roi.set(_fmt_roi(sc.get("ocr_roi")))
        v_anc_roi.set(_fmt_roi(sc.get("anchor_roi")))
        v_act.set(sc.get("action_type", "click"))
        v_key.set(sc.get("key", ""))
        v_hold.set(str(sc.get("hold_duration", 2.5)))
        v_cd.set(str(sc.get("cooldown", 4.5)))
        v_int.set(str(sc.get("ocr_interval", 0.30)))
        v_scope.set(sc.get("scope", "any"))
        v_ttl.set(str(round(sc.get("ttl_sec", 1200) / 60.0, 1)))
        v_ocr_thr.set(str(sc.get("ocr_threshold", 0.72)))

    def _save_editor():
        if scnfndr_mod is None or selected_cat["cat"] is None:
            return
        try:
            finder = scnfndr_mod.get_finder()
            q_list, nq_list = finder.get_pas_lists()
            lst = q_list if selected_cat["cat"] == "quest" else nq_list
            sc = lst[selected_cat["idx"]]
            sc["label"] = v_lbl.get().strip() or sc["id"]
            sc["ocr_text"] = v_ocr.get().strip()
            sc["ocr_roi"] = _parse_roi(v_ocr_roi.get())
            sc["anchor_roi"] = _parse_roi(v_anc_roi.get())
            sc["action_type"] = v_act.get().strip() or "click"
            sc["key"] = v_key.get().strip().lower()
            sc["hold_duration"] = float(v_hold.get() or 2.5)
            sc["cooldown"] = float(v_cd.get() or 4.5)
            sc["ocr_interval"] = float(v_int.get() or 0.30)
            sc["scope"] = v_scope.get().strip() or "any"
            sc["ttl_sec"] = int(float(v_ttl.get() or 20) * 60)
            sc["ocr_threshold"] = float(v_ocr_thr.get() or 0.72)
            finder.save_data(quest_pas=q_list, non_quest_pas=nq_list)
            refresh_lists()
            lbl_test.config(text=f"Saved {sc['id']}!")
        except Exception as exc:
            messagebox.showerror("Invalid Input", str(exc), parent=root)

    ttk.Button(right, text="Save PAS Changes", command=_save_editor).grid(row=len(fields) + 1, column=0, columnspan=2, sticky=tk.EW, pady=4)

    def _get_quest_sel():
        sel = lb_q.curselection()
        if sel:
            return int(sel[0])
        if selected_cat["cat"] == "quest" and selected_cat["idx"] is not None:
            return int(selected_cat["idx"])
        return None

    def _jump_quest():
        idx = _get_quest_sel()
        if idx is None:
            lbl_test.config(text="Select a Quest in the list first, then click Jump Here.")
            return
        set_quest_index(idx, arm=True)
        refresh_lists()
        if 0 <= idx < lb_q.size():
            lb_q.selection_clear(0, tk.END)
            lb_q.selection_set(idx)
            lb_q.see(idx)
        lbl_test.config(text=f"Jumped to Quest #{idx + 1} (ARMED).")

    def _next_quest():
        global quest_idx, quest_chain_armed
        if scnfndr_mod is None:
            return
        q_list, _ = scnfndr_mod.get_finder().get_pas_lists()
        if not q_list:
            lbl_test.config(text="No Quest PAS rules configured.")
            return
        with lock:
            cur_i = quest_idx
            was_armed = quest_chain_armed
            if was_armed and 0 <= cur_i < len(q_list):
                quest_status[cur_i] = "DONE"
                nxt = cur_i + 1
            else:
                nxt = 0
        if nxt < len(q_list):
            set_quest_index(nxt, arm=True)
            refresh_lists()
            if 0 <= nxt < lb_q.size():
                lb_q.selection_clear(0, tk.END)
                lb_q.selection_set(nxt)
                lb_q.see(nxt)
            lbl_test.config(text=f"Advanced to Quest #{nxt + 1} (ARMED).")
        else:
            with lock:
                quest_idx = len(q_list)
                quest_chain_armed = False
            refresh_lists()
            lbl_test.config(text="Quest Chain: COMPLETE.")

    def _move_quest(delta):
        sel = lb_q.curselection()
        if not sel or scnfndr_mod is None:
            return
        finder = scnfndr_mod.get_finder()
        q_list, nq_list = finder.get_pas_lists()
        i, j = sel[0], sel[0] + delta
        if 0 <= j < len(q_list):
            q_list[i], q_list[j] = q_list[j], q_list[i]
            finder.save_data(quest_pas=q_list, non_quest_pas=nq_list)
            refresh_lists()
            lb_q.selection_set(j)

    def _toggle_selected(cat):
        lb = lb_q if cat == "quest" else lb_nq
        sel = lb.curselection()
        if not sel or scnfndr_mod is None:
            return
        finder = scnfndr_mod.get_finder()
        q_list, nq_list = finder.get_pas_lists()
        lst = q_list if cat == "quest" else nq_list
        lst[sel[0]]["enabled"] = not lst[sel[0]].get("enabled", True)
        finder.save_data(quest_pas=q_list, non_quest_pas=nq_list)
        refresh_lists()

    def _test_live():
        if scnfndr_mod is None or selected_cat["cat"] is None:
            return
        with lock:
            box = cached_box
        if box is None:
            lbl_test.config(text="Game window not cached yet (focus game briefly).")
            return
        finder = scnfndr_mod.get_finder()
        q_list, nq_list = finder.get_pas_lists()
        lst = q_list if selected_cat["cat"] == "quest" else nq_list
        sc = lst[selected_cat["idx"]]
        with mss.MSS() as _raw_sct:
            sct = _BgSctProxy(_raw_sct)
            res = finder.evaluate_rule_live(sct, box, sc, use_mask_gate=False)
        lbl_test.config(text=f"Test {res['id']}: pass={res['passed']} | OCR={res['ocr_raw']!r} ({res['ocr_score']})")

    lb_q.bind("<<ListboxSelect>>", lambda _e: lb_q.curselection() and _load_editor("quest", lb_q.curselection()[0]))
    lb_nq.bind("<<ListboxSelect>>", lambda _e: lb_nq.curselection() and _load_editor("non_quest", lb_nq.curselection()[0]))

    def refresh_lists():
        if scnfndr_mod is None:
            lbl_chain.config(text="ScnFndr not loaded")
            return
        q_list, nq_list = scnfndr_mod.get_finder().get_pas_lists()
        now = time.time()
        with lock:
            armed, q_i = quest_chain_armed, quest_idx
            exp_map = dict(quest_expires)
            st_map = dict(quest_status)

        if armed and 0 <= q_i < len(q_list):
            rem = max(0, int((exp_map.get(q_i, now)) - now))
            lbl_chain.config(text=f"Quest Chain: ARMED (#{q_i + 1} | {rem // 60:02d}:{rem % 60:02d} left)")
        elif armed:
            lbl_chain.config(text="Quest Chain: COMPLETE")
        else:
            lbl_chain.config(text="Quest Chain: WAITING (2 Confirm / Citra)")

        q_rows = []
        for i, q in enumerate(q_list):
            st = st_map.get(i, "ACTIVE" if (armed and i == q_i) else "WAIT")
            if not q.get("enabled", True):
                st = "OFF"
            elif st == "ACTIVE" and i in exp_map:
                rem = max(0, int(exp_map[i] - now))
                st = f"{rem // 60:02d}:{rem % 60:02d}"
            q_rows.append(f"#{i + 1} [{st}] {q.get('id')} ({q.get('action_type', 'click')})")

        if list(lb_q.get(0, tk.END)) != q_rows:
            q_sel = lb_q.curselection()
            q_y = lb_q.yview()
            lb_q.delete(0, tk.END)
            for row in q_rows:
                lb_q.insert(tk.END, row)
            if q_sel and q_sel[0] < len(q_rows):
                lb_q.selection_set(q_sel[0])
                lb_q.activate(q_sel[0])
            if q_y:
                lb_q.yview_moveto(q_y[0])

        nq_rows = []
        for nq in nq_list:
            en = "ON" if nq.get("enabled", True) else "OFF"
            nq_rows.append(f"[{en}] {nq.get('id')} ({nq.get('scope', 'any')} | {nq.get('action_type', 'click')})")

        if list(lb_nq.get(0, tk.END)) != nq_rows:
            nq_sel = lb_nq.curselection()
            nq_y = lb_nq.yview()
            lb_nq.delete(0, tk.END)
            for row in nq_rows:
                lb_nq.insert(tk.END, row)
            if nq_sel and nq_sel[0] < len(nq_rows):
                lb_nq.selection_set(nq_sel[0])
                lb_nq.activate(nq_sel[0])
            if nq_y:
                lb_nq.yview_moveto(nq_y[0])

    def poll_ui():
        nonlocal visible
        global pas_ui_toggle_req
        if not running:
            root.quit()
            return
        if pas_ui_toggle_req:
            pas_ui_toggle_req = False
            visible = not visible
            if visible:
                refresh_lists()
                root.deiconify()
                root.attributes("-topmost", True)
                root.lift()
                root.focus_force()
                root.after(150, lambda: root.attributes("-topmost", False))
                print("[PAS UI] Opened.", flush=True)
            else:
                root.withdraw()
                print("[PAS UI] Hidden.", flush=True)
        elif visible:
            refresh_lists()
        root.after(250, poll_ui)

    root.after(250, poll_ui)
    root.mainloop()


# --- Humanized Combat Input ---
def get_run_state():
    with lock:
        return mode, mode_gen, cached_box


def aborted(gen):
    if window_switch_yield():
        return True
    cur_mode, cur_gen, box = get_run_state()
    return cur_mode == 0 or cur_gen != gen or box is None


def _bg_click_center():
    with lock:
        box = cached_box
    if box is None:
        return 0, 0
    gx, gy, w, h = box
    return gx + w // 2 + random.randint(-12, 12), gy + h // 2 + random.randint(-12, 12)


def tap_lmb(gen, hold=HUMAN_HOLD_RANGE, gap=HUMAN_GAP_RANGE):
    bg_hwnd = is_bg_routing()
    if bg_hwnd:
        if aborted(gen):
            return
        cx, cy = _bg_click_center()
        _post_mouse_event(bg_hwnd, cx, cy, button="left", down=True, move_first=False)
        try:
            time.sleep(human_delay(*hold))
        finally:
            _post_mouse_event(bg_hwnd, cx, cy, button="left", down=False, move_first=False)
        time.sleep(human_delay(*gap))
        return
    with mouse_lock:
        if aborted(gen):
            return
        send_mouse(0x0002)
        try:
            time.sleep(human_delay(*hold))
        finally:
            send_mouse(0x0004)
    time.sleep(human_delay(*gap))


def tap_mmb(gen, hold=HUMAN_HOLD_RANGE, gap=HUMAN_GAP_RANGE):
    bg_hwnd = is_bg_routing()
    if bg_hwnd:
        if aborted(gen):
            return
        cx, cy = _bg_click_center()
        _post_mouse_event(bg_hwnd, cx, cy, button="middle", down=True, move_first=False)
        try:
            time.sleep(human_delay(*hold))
        finally:
            _post_mouse_event(bg_hwnd, cx, cy, button="middle", down=False, move_first=False)
        time.sleep(human_delay(*gap))
        return
    with mouse_lock:
        if aborted(gen):
            return
        send_mouse(0x0020)
        try:
            time.sleep(human_delay(*hold))
        finally:
            send_mouse(0x0040)
    time.sleep(human_delay(*gap))


def tap_key(ch, gen, hold=HUMAN_HOLD_RANGE, gap=HUMAN_GAP_RANGE):
    if aborted(gen):
        return
    send_key(ch, True)
    try:
        time.sleep(human_delay(*hold))
    finally:
        send_key(ch, False)
    time.sleep(human_delay(*gap))


def burst_key(ch, count, gen, hold=HUMAN_HOLD_RANGE, gap=HUMAN_GAP_RANGE):
    for _ in range(count):
        if aborted(gen):
            break
        tap_key(ch, gen, hold, gap)


def spam_key_duration(ch, duration, gen):
    end_t = time.time() + duration
    while time.time() < end_t and not aborted(gen):
        tap_key(ch, gen)


def hold_e_active_combat(gen, t_q, cd_q, t_f, cd_f, q_taps, f_taps, duration):
    if aborted(gen):
        return t_q, cd_q, t_f, cd_f, q_taps, f_taps
    print("[COMBAT] Hold E Active -> Holding 'E' + Attack/Q/F", flush=True)
    send_key("e", True)
    end_t = time.time() + duration
    try:
        while time.time() < end_t and not aborted(gen):
            if (not is_bg_routing() and (u32.GetAsyncKeyState(0x02) & 0x8000) != 0) or combat_paused():
                time.sleep(0.012)
                continue
            tap_lmb(gen)
            now = time.time()
            if q_taps == 0 and now - t_q >= cd_q:
                q_taps, t_q, cd_q = random.choice((2, 3)), now, jitter(3.25, 5.25)
            if f_taps == 0 and now - t_f >= cd_f:
                f_taps, t_f, cd_f = random.choice((2, 3)), now, jitter(1.15, 2.25)
            if f_taps > 0:
                tap_key("f", gen)
                f_taps -= 1
            if q_taps > 0:
                tap_key("q", gen)
                q_taps -= 1
    finally:
        send_key("e", False)
    return t_q, cd_q, t_f, cd_f, q_taps, f_taps


def swap_slot_clean(slot, gen):
    if aborted(gen):
        return
    print(f"[COMBAT] Synergy Full -> Switching to Slot '{slot}'", flush=True)
    time.sleep(human_delay(0.032, 0.058))
    burst_key(slot, 5, gen, hold=(0.024, 0.036), gap=(0.018, 0.030))
    time.sleep(human_delay(0.025, 0.048))


def take_pending_triggers():
    global syn_target_slot, holde_triggered
    with lock:
        t, h = syn_target_slot, holde_triggered
        syn_target_slot = None
        holde_triggered = False
    return t, h


def run_combat_loop(gen):
    global _last_holde_shared_time
    with lock:
        if mode_gen != gen or mode not in (2, 3):
            return
    set_watcher(True)

    now = time.time()
    t_eburst = t_q = t_last_holde = now
    t_f = now - 0.80
    cd_eburst = jitter(0.95, 1.35)
    cd_q, cd_f = jitter(3.25, 5.25), jitter(1.15, 2.25)
    cd_bg_holde = jitter(*FALLBACK_TIMER_RANGE)
    q_taps = f_taps = attack_cycles = 0
    next_pause_at = random.randint(*MICRO_PAUSE_CYCLES)
    print("[COMBAT] Combat loop + Color-Invariant Vision active.", flush=True)

    try:
        while not aborted(gen):
            if (not is_bg_routing() and (u32.GetAsyncKeyState(0x02) & 0x8000) != 0) or combat_paused():
                time.sleep(0.012)
                continue

            target, hold_ready = take_pending_triggers()
            if target is not None:
                swap_slot_clean(target, gen)
                continue
            if hold_ready:
                t_q, cd_q, t_f, cd_f, q_taps, f_taps = hold_e_active_combat(
                    gen, t_q, cd_q, t_f, cd_f, q_taps, f_taps, human_delay(*HOLD_DURATION_RANGE)
                )
                t_last_holde = time.time()
                _last_holde_shared_time = t_last_holde
                attack_cycles = 0
                next_pause_at = random.randint(*MICRO_PAUSE_CYCLES)
                continue

            now = time.time()
            if FALLBACK_ENABLED and (
                (attack_cycles >= FALLBACK_ATTACK_CYCLES and (now - t_last_holde) >= FALLBACK_MIN_GAP)
                or ((now - t_last_holde) >= cd_bg_holde)
            ):
                print("[COMBAT] Layer 3 Fallback -> Triggering Hold E", flush=True)
                t_q, cd_q, t_f, cd_f, q_taps, f_taps = hold_e_active_combat(
                    gen, t_q, cd_q, t_f, cd_f, q_taps, f_taps, human_delay(*HOLD_DURATION_RANGE)
                )
                t_last_holde = time.time()
                _last_holde_shared_time = t_last_holde
                cd_bg_holde = jitter(*FALLBACK_TIMER_RANGE)
                attack_cycles = 0
                next_pause_at = random.randint(*MICRO_PAUSE_CYCLES)
                continue

            if q_taps == 0 and now - t_q >= cd_q:
                q_taps, t_q, cd_q = random.choice((2, 3)), now, jitter(3.25, 5.25)
            if f_taps == 0 and now - t_f >= cd_f:
                f_taps, t_f, cd_f = random.choice((2, 3)), now, jitter(1.15, 2.25)

            tap_lmb(gen)
            tap_key("e", gen)
            tap_lmb(gen)
            tap_key("e", gen)
            attack_cycles += 2

            if syn_target_slot is not None:
                continue

            if time.time() - t_eburst >= cd_eburst:
                for _ in range(random.choice((2, 3))):
                    if aborted(gen) or syn_target_slot is not None:
                        break
                    tap_key("e", gen)
                    tap_lmb(gen)
                    attack_cycles += 1
                t_eburst, cd_eburst = time.time(), jitter(0.95, 1.35)

            if syn_target_slot is not None:
                continue

            if f_taps > 0:
                tap_key("f", gen)
                f_taps -= 1
            if q_taps > 0:
                tap_key("q", gen)
                q_taps -= 1

            if attack_cycles >= next_pause_at:
                if syn_target_slot is None:
                    time.sleep(human_delay(*MICRO_PAUSE_RANGE))
                next_pause_at = attack_cycles + random.randint(*MICRO_PAUSE_CYCLES)
    finally:
        set_watcher(False)


# --- Main Controller ---
def main():
    global running, phase2_opened_generation, walk_held
    ensure_admin()
    if not init_hidmaestro_driver():
        init_interception_driver()
    try:
        winmm.timeBeginPeriod(1)
    except Exception:
        pass

    ev_mod, ev_name = load_latest_evidcoll()
    if ev_mod is not None:
        print(f"[EVIDCOLL] Loaded {ev_name}", flush=True)
    else:
        print("[EVIDCOLL] Not found in EvidenceCollector/ (Numpad * disabled)", flush=True)

    rot_mod, rot_name = load_latest_rotator()
    if rot_mod is not None:
        print(f"[ROTATION] Loaded {rot_name} (Numpad 4 ready | F4=Team Slots)", flush=True)
    else:
        print("[ROTATION] Not found in Rotation/ (Numpad 4 disabled)", flush=True)

    fp_mod, fp_name = load_latest_flash_parry()
    if fp_mod is not None:
        print(f"[FLASH PARRY] Loaded {fp_name} (Priority Watcher for NP1-4)", flush=True)

    mod, mod_name = load_latest_scnfndr()
    if mod is not None:
        print(f"[SCNFNDR] Loaded {mod_name} ({mod.scenario_count()} scenes | OCR: {mod.ocr_backend_name()})", flush=True)
    else:
        print("[SCNFNDR] Not found in SceneFinder/ (NP9 & PAS disabled)", flush=True)
    print(
        "[READY] Admin OK | Num 1=P1, 2=P2, 3=Loop, 4=TeamRot, 7=Sprint, 9=Scene, *=Evid, 0=Idle | "
        "F3=BG Mode, F4=Team Slots, F6=PAS UI, F7=Scene Mode, F8=Skip Mode, F9=Inspect",
        flush=True,
    )
    threading.Thread(target=hotkey_thread, name="InputHook", daemon=True).start()
    threading.Thread(target=vision_thread, name="HudWatch", daemon=True).start()
    threading.Thread(target=skip_thread, name="SkipWatch", daemon=True).start()
    threading.Thread(target=evid_thread, name="EvidWatch", daemon=True).start()
    threading.Thread(target=scene_thread, name="SceneWatch", daemon=True).start()
    threading.Thread(target=pas_ui_thread, name="PasDash", daemon=True).start()
    if fp_mod is not None and hasattr(fp_mod, "run_watcher_loop"):
        _fp_ctx = {
            "is_running": lambda: running,
            "get_mode": lambda: mode,
            "get_box": lambda: cached_box,
            "send_key": send_key,
            "send_mouse": send_mouse,
            "set_priority_pause": set_flash_parry_pause,
        }
        threading.Thread(target=fp_mod.run_watcher_loop, args=(_fp_ctx,), name="FlashParryWatch", daemon=True).start()

    def _get_rotator_box():
        with lock:
            return cached_box

    _rotator_ctx = {
        "send_key": send_key,
        "send_mouse": send_mouse,
        "tap_key": tap_key,
        "tap_lmb": tap_lmb,
        "aborted": aborted,
        "human_delay": human_delay,
        "jitter": jitter,
        "is_bg_routing": is_bg_routing,
        "get_box": _get_rotator_box,
        "combat_paused": combat_paused,
        "mouse_lock": mouse_lock,
        "lock": lock,
        "u32": u32,
    }

    try:
        while running:
            global rotator_ui_req
            if rotator_ui_req:
                rotator_ui_req = False
                if rotator_mod is not None and hasattr(rotator_mod, "prompt_team_ui"):
                    threading.Thread(target=rotator_mod.prompt_team_ui, name="RotTeamUI", daemon=True).start()
                else:
                    print("[ROTATION] No *-Rotator.py loaded from Rotation/", flush=True)

            if window_switch_yield():
                time.sleep(0.025)
                continue

            with lock:
                cur_mode, cur_gen, cur_start, cur_box = mode, mode_gen, mode_start, cached_box

            if cur_mode == 0 or cur_box is None:
                if walk_held:
                    release_all()
                time.sleep(jitter(0.014, 0.022))
                continue

            if cur_mode == 7:
                if evid_active or evid_requested:
                    if walk_held:
                        release_all()
                    time.sleep(jitter(0.014, 0.022))
                    continue
                if not walk_held and not aborted(cur_gen):
                    send_key("shift", True)
                    time.sleep(human_delay(0.024, 0.042))
                    send_key("w", True)
                    with lock:
                        walk_held = True
                time.sleep(jitter(0.014, 0.022))
                continue

            if cur_mode == 1:
                while not aborted(cur_gen):
                    if (not is_bg_routing() and (u32.GetAsyncKeyState(0x02) & 0x8000) != 0) or combat_paused():
                        time.sleep(0.012)
                        continue
                    elapsed = time.time() - cur_start
                    if elapsed < 2.0:
                        tap_mmb(cur_gen)
                    elif elapsed < 5.0:
                        tap_lmb(cur_gen)
                    elif elapsed < 8.0:
                        tap_lmb(cur_gen)
                        tap_key("f", cur_gen)
                    else:
                        tap_lmb(cur_gen)
                        tap_key("e", cur_gen)
                        tap_key("f", cur_gen)
                continue

            if cur_mode == 2:
                with lock:
                    opener_done = phase2_opened_generation == cur_gen
                if not opener_done:
                    opener_end = cur_start + 5.0
                    while time.time() < opener_end and not aborted(cur_gen):
                        tap_key("2", cur_gen, hold=(0.024, 0.038), gap=(0.015, 0.028))
                    if not aborted(cur_gen):
                        burst_key("q", 4, cur_gen)
                        spam_key_duration("shift", 2.25, cur_gen)
                    if not aborted(cur_gen):
                        with lock:
                            if mode_gen == cur_gen:
                                phase2_opened_generation = cur_gen
                        print("[COMBAT] Phase 2 Opener Complete -> Entering Combat Loop", flush=True)
                if not aborted(cur_gen):
                    run_combat_loop(cur_gen)
                continue

            if cur_mode == 3:
                run_combat_loop(cur_gen)
                continue

            if cur_mode == 4:
                if rotator_mod is not None and hasattr(rotator_mod, "run_np4_rotation"):
                    rotator_mod.run_np4_rotation(_rotator_ctx, cur_gen)
                else:
                    time.sleep(jitter(0.014, 0.022))
                continue

    except KeyboardInterrupt:
        print("[EXIT] Ctrl+C received -> stopping.", flush=True)
    finally:
        try:
            winmm.timeEndPeriod(1)
        except Exception:
            pass
        running = False
        set_watcher(False)
        release_all()
        shutdown_hidmaestro()
        if hook_thread_id:
            u32.PostThreadMessageW(hook_thread_id, 0x0012, 0, 0)
        print("[EXIT] Stopped. All injected inputs released.", flush=True)


if __name__ == "__main__":
    main()
