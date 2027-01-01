"""
v1.7-Rotator.py — Modular NP4 4-Character Team Rotation Engine
Fixes over v1.6:
  - Dedicated background vision thread (with its own mss instance, matching NP3) polling
    YellowOrbWatcher & HoldBarWatcher continuously so Yellow Orb "insta-next" triggers
    immediately between ANY inputs instead of waiting for weave_attack().
  - QTE guard is only armed inside Cynthia II's module *after* E is cast, preventing
    false pre-E stalls.
"""

import importlib.util
import json
import re
import sys
import threading
import time
from pathlib import Path
try:
    import mss
except Exception:
    mss = None

ROTATION_DIR = Path(__file__).resolve().parent
CHARS_DIR = ROTATION_DIR / "characters"
TEAM_FILE = ROTATION_DIR / "team.json"

if str(ROTATION_DIR) not in sys.path:
    sys.path.insert(0, str(ROTATION_DIR))
if str(ROTATION_DIR.parent) not in sys.path:
    sys.path.insert(0, str(ROTATION_DIR.parent))


def _parse_ver(name):
    head = Path(name).stem.split("-")[0].lstrip("vV")
    parts = re.findall(r"\d+", head)
    return tuple(int(p) for p in parts) if parts else (0,)


def _load_latest_helper(pattern, fallback_name, alias_names):
    cands = sorted(ROTATION_DIR.glob(pattern), key=lambda p: _parse_ver(p.name), reverse=True)
    if not cands:
        fb = ROTATION_DIR / fallback_name
        if fb.exists():
            cands = [fb]
    if not cands:
        raise FileNotFoundError(f"Missing {pattern} or {fallback_name} in {ROTATION_DIR}")
    target = cands[0]
    spec = importlib.util.spec_from_file_location(alias_names[0], str(target))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for alias in alias_names:
        sys.modules[alias] = mod
    print(f"[ROTATION] Loaded {target.name}", flush=True)
    return mod


input_router = _load_latest_helper("*-input_router.py", "input_router.py", ("input_router", "Rotation.input_router"))
hud_sensors = _load_latest_helper("*-hud_sensors.py", "hud_sensors.py", ("hud_sensors", "Rotation.hud_sensors"))
qte_wheel = _load_latest_helper("*-qte_wheel.py", "qte_wheel.py", ("qte_wheel", "Rotation.qte_wheel"))

ROLE_PRIORITY = {"sustain": 0, "amplify": 1, "breaker": 2, "dps": 3}
DEFAULT_REVISIT = {"sustain": 36.0, "amplify": 20.0, "breaker": 11.0, "dps": 0.0}

DEFAULT_TEAM = {
    "slots": {
        "1": "cinderella",
        "2": "captain_kaboom",
        "3": "cynthia_ii",
        "4": "firtho",
    },
    "cynthia_p2_skip_hold": False,
    "alf_overworld_mode": False,
}


def load_character_modules():
    """Dynamically loads all character modules from Rotation/characters/ (and Rotation/ fallback)."""
    registry = {}
    aliases = {}
    search_dirs = [CHARS_DIR, ROTATION_DIR]
    skip_suffixes = ("-Rotator.py", "-input_router.py", "-qte_wheel.py", "-hud_sensors.py")
    skip_names = {"input_router.py", "qte_wheel.py", "hud_sensors.py", "__init__.py"}

    for d in search_dirs:
        if not d.exists():
            continue
        py_files = sorted(d.glob("*.py"), key=lambda p: (_parse_ver(p.name), p.name), reverse=True)
        for py_path in py_files:
            if py_path.name in skip_names or py_path.name.endswith(skip_suffixes):
                continue
            mod_name = f"sp_char_{py_path.stem}"
            try:
                spec = importlib.util.spec_from_file_location(mod_name, str(py_path))
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                cid = getattr(mod, "ID", None)
                if cid and hasattr(mod, "run_turn"):
                    cid = str(cid).lower()
                    if cid not in registry:
                        registry[cid] = mod
                        aliases[cid] = cid
                        for al in getattr(mod, "ALIASES", ()):
                            aliases[str(al).strip().lower()] = cid
            except Exception as exc:
                print(f"[ROTATION ERROR] Failed to load character {py_path.name}: {exc}", flush=True)
    return registry, aliases


def resolve_char_id(raw_name, aliases):
    if not raw_name:
        return None
    key = str(raw_name).strip().lower()
    if key in aliases:
        return aliases[key]
    norm = key.replace("_", " ").replace("-", " ").strip()
    return aliases.get(norm)


def load_team_config():
    if TEAM_FILE.exists():
        try:
            data = json.loads(TEAM_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("slots"), dict):
                merged = dict(DEFAULT_TEAM)
                merged.update(data)
                return merged
        except Exception:
            pass
    return None


def save_team_config(cfg):
    ROTATION_DIR.mkdir(parents=True, exist_ok=True)
    TEAM_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def prompt_team_ui():
    """Quick 4-slot Tkinter prompt to pick who is in Slots 1–4 and save team.json."""
    registry, _ = load_character_modules()
    char_ids = sorted(registry.keys())
    if not char_ids:
        char_ids = ["cinderella", "captain_kaboom", "cynthia_ii", "firtho"]
    cur = load_team_config() or dict(DEFAULT_TEAM)
    slots = cur.get("slots", {})

    try:
        import tkinter as tk
        from tkinter import ttk
    except Exception:
        return prompt_team_console()

    result_cfg = [None]
    root = tk.Tk()
    root.title("NP4 Team Slots")
    root.attributes("-topmost", True)
    root.resizable(False, False)
    root.lift()
    root.focus_force()

    frm = ttk.Frame(root, padding=12)
    frm.pack(fill=tk.BOTH, expand=True)
    ttk.Label(frm, text="Select Character in Each Party Slot (1–4):", font=("Segoe UI", 9, "bold")).grid(
        row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 8)
    )

    vars_slot = {}
    for idx, s_key in enumerate(("1", "2", "3", "4"), start=1):
        ttk.Label(frm, text=f"Slot {s_key}:").grid(row=idx, column=0, sticky=tk.W, pady=3, padx=(0, 8))
        default_val = slots.get(s_key, DEFAULT_TEAM["slots"][s_key])
        v = tk.StringVar(value=default_val if default_val in char_ids else char_ids[0])
        cb = ttk.Combobox(frm, textvariable=v, values=char_ids, state="readonly", width=22)
        cb.grid(row=idx, column=1, sticky=tk.EW, pady=3)
        vars_slot[s_key] = v

    v_cyn_p2 = tk.BooleanVar(value=bool(cur.get("cynthia_p2_skip_hold", False)))
    v_alf_ow = tk.BooleanVar(value=bool(cur.get("alf_overworld_mode", False)))
    ttk.Checkbutton(frm, text="Cynthia II P2+ (skip Hold Basic)", variable=v_cyn_p2).grid(
        row=5, column=0, columnspan=2, sticky=tk.W, pady=(6, 2)
    )
    ttk.Checkbutton(frm, text="Alf Overworld Knockback Loop", variable=v_alf_ow).grid(
        row=6, column=0, columnspan=2, sticky=tk.W, pady=(0, 8)
    )

    def _on_save():
        cfg = {
            "slots": {k: vars_slot[k].get() for k in ("1", "2", "3", "4")},
            "cynthia_p2_skip_hold": bool(v_cyn_p2.get()),
            "alf_overworld_mode": bool(v_alf_ow.get()),
        }
        save_team_config(cfg)
        result_cfg[0] = cfg
        root.destroy()

    ttk.Button(frm, text="Save Team", command=_on_save).grid(row=7, column=0, columnspan=2, sticky=tk.EW)
    root.bind("<Return>", lambda _e: _on_save())
    root.mainloop()
    return result_cfg[0] or cur


def prompt_team_console():
    """Console fallback prompt to configure Slots 1–4."""
    registry, aliases = load_character_modules()
    cur = load_team_config() or dict(DEFAULT_TEAM)
    print(f"[ROTATION] Available characters: {', '.join(sorted(registry.keys()))}", flush=True)
    new_slots = {}
    for s_key in ("1", "2", "3", "4"):
        cur_val = cur["slots"].get(s_key, DEFAULT_TEAM["slots"][s_key])
        raw = input(f"Slot {s_key} [{cur_val}]: ").strip()
        resolved = resolve_char_id(raw, aliases) if raw else cur_val
        new_slots[s_key] = resolved or cur_val
    cur["slots"] = new_slots
    save_team_config(cur)
    print(f"[ROTATION] Saved team -> {TEAM_FILE.name}", flush=True)
    return cur


def build_role_order(slots_map, registry, aliases):
    """Orders the 4 party slots: Sustain -> Amplify -> Breaker -> Main DPS."""
    entries = []
    for slot_key in ("1", "2", "3", "4"):
        cid = resolve_char_id(slots_map.get(slot_key), aliases)
        mod = registry.get(cid) if cid else None
        role = getattr(mod, "ROLE", "dps") if mod else "dps"
        prio = ROLE_PRIORITY.get(role, 3)
        entries.append((prio, int(slot_key), slot_key, cid, mod))
    entries.sort(key=lambda item: (item[0], item[1]))
    return entries


def _generic_filler_turn(router, slot):
    router.weave_attack(slot, duration=1.4, allow_e=True, allow_f=True, allow_q=True, hold_bar_action="lmb")
    return {"swapped_to": None, "revisit_sec": 0.0}


def _find_idx_by_role(plan, role_name):
    for i, item in enumerate(plan):
        if getattr(item[4], "ROLE", "") == role_name:
            return i
    return None


def _is_slot_ready(entry, now_m, next_ready_map):
    _, _, slot, _, mod = entry
    role = getattr(mod, "ROLE", "dps") if mod else "dps"
    if role == "dps":
        return True
    return now_m >= next_ready_map.get(slot, 0.0)


def run_np4_rotation(ctx, gen):
    """Main NP4 entry point called by AAC when cur_mode == 4."""
    registry, aliases = load_character_modules()
    cfg = load_team_config()
    if cfg is None:
        cfg = prompt_team_ui()
    if ctx["aborted"](gen):
        return

    slots_map = cfg.get("slots", DEFAULT_TEAM["slots"])
    src_tag = "team.json" if TEAM_FILE.exists() else "DEFAULT_TEAM"
    print(
        f"[NP4] Loaded {src_tag} (1={slots_map.get('1')}, 2={slots_map.get('2')}, "
        f"3={slots_map.get('3')}, 4={slots_map.get('4')}) | Press F4 to change",
        flush=True,
    )
    plan = build_role_order(slots_map, registry, aliases)
    order_str = " -> ".join(f"Slot {s} ({cid or 'generic'}:{getattr(m, 'ROLE', '?')})" for _, _, s, cid, m in plan)
    print(f"[NP4 ROTATION] Active Order: {order_str}", flush=True)

    dps_idx = _find_idx_by_role(plan, "dps")
    amp_idx = _find_idx_by_role(plan, "amplify")
    dps_slot = plan[dps_idx][2] if dps_idx is not None else plan[-1][2]

    orb_watcher = hud_sensors.YellowOrbWatcher()
    hold_watcher = hud_sensors.HoldBarWatcher()
    vision_stop = threading.Event()

    with mss.MSS() as sct:
        def _qte_visible_now():
            box_now = ctx["get_box"]()
            return False if box_now is None else qte_wheel.is_wheel_visible(sct, box_now)

        router = input_router.InputRouter(ctx, gen, qte_check_fn=_qte_visible_now)

        def _bg_vision_worker():
            with mss.MSS() as bg_sct:
                while not vision_stop.is_set() and not router.aborted():
                    try:
                        if ctx["combat_paused"]():
                            time.sleep(0.08)
                            continue
                        box_now = ctx["get_box"]()
                        if box_now is None:
                            time.sleep(0.08)
                            continue
                        if not router.is_qte_active():
                            if orb_watcher.poll(bg_sct, box_now):
                                if not router.orb_triggered:
                                    print("[NP4 SYNERGY] Yellow Orb Ready -> Insta-Next", flush=True)
                                router.orb_triggered = True
                            if hold_watcher.poll(bg_sct, box_now):
                                router.hold_bar_ready = True
                    except Exception:
                        pass
                    time.sleep(0.08)

        threading.Thread(target=_bg_vision_worker, name="NP4Vision", daemon=True).start()

        state = {
            "cynthia_p2_skip_hold": bool(cfg.get("cynthia_p2_skip_hold", False)),
            "alf_overworld_mode": bool(cfg.get("alf_overworld_mode", False)),
            "dps_slot": dps_slot,
            "next_ready": {},
        }

        active_slot = None
        step_idx = 0

        try:
            while not router.aborted():
                if router.wait_if_paused():
                    break

                box = ctx["get_box"]()
                if box is None:
                    time.sleep(0.030)
                    continue

                now_m = time.monotonic()

                # Stun / Execution prompt -> fast-track immediately to Main DPS
                stun_ready, _ = hud_sensors.detect_stun_prompt(sct, box)
                if stun_ready and dps_idx is not None and step_idx != dps_idx:
                    step_idx = dps_idx

                _, _, slot, cid, mod = plan[step_idx % len(plan)]
                role = getattr(mod, "ROLE", "dps") if mod else "dps"

                if not _is_slot_ready(plan[step_idx % len(plan)], now_m, state["next_ready"]):
                    step_idx = (step_idx + 1) % len(plan)
                    continue

                next_slot = dps_slot if role == "breaker" else plan[(step_idx + 1) % len(plan)][2]

                if active_slot != slot:
                    if not router.swap_to(slot):
                        break
                    active_slot = slot
                    hold_watcher.reset()
                    router.hold_bar_ready = False

                router.orb_triggered = False
                router.qte_guard_enabled = False
                router.orb_interrupt_enabled = True
                print(f"[NP4] Executing Slot {slot}: {getattr(mod, 'NAME', cid or 'Generic')}", flush=True)
                if mod is not None:
                    res = mod.run_turn(router, state, slot, next_slot, sct, box) or {}
                else:
                    res = _generic_filler_turn(router, slot)

                revisit = float(res.get("revisit_sec", res.get("buff_duration", DEFAULT_REVISIT.get(role, 0.0))) or 0.0)
                if role != "dps" and revisit > 0.0:
                    state["next_ready"][slot] = time.monotonic() + revisit

                # Wait out any active QTE wheel before swapping (only for QTE characters)
                if getattr(mod, "HAS_QTE_WHEEL", False) and qte_wheel.is_wheel_visible(sct, box):
                    qte_wheel.wait_while_wheel_visible(router, sct, box, appear_wait_sec=0.0, clear_streak=4)

                swapped_to = res.get("swapped_to")
                if swapped_to:
                    active_slot = str(swapped_to)
                    match_idx = next((i for i, it in enumerate(plan) if it[2] == active_slot), None)
                    step_idx = match_idx if match_idx is not None else ((step_idx + 1) % len(plan))
                    continue

                if router.orb_triggered:
                    router.orb_triggered = False
                    now_after = time.monotonic()
                    if role != "dps":
                        if amp_idx is not None and role == "sustain" and _is_slot_ready(plan[amp_idx], now_after, state["next_ready"]):
                            print("[NP4] Yellow Orb -> Advancing to Amplify (Cynthia II)", flush=True)
                            step_idx = amp_idx
                        elif dps_idx is not None:
                            print(f"[NP4] Yellow Orb -> Snapping to Main DPS (Slot {dps_slot})", flush=True)
                            step_idx = dps_idx
                        else:
                            step_idx = (step_idx + 1) % len(plan)
                    else:
                        ready_idx = next(
                            (i for i, it in enumerate(plan) if getattr(it[4], "ROLE", "") != "dps" and _is_slot_ready(it, now_after, state["next_ready"])),
                            None,
                        )
                        step_idx = ready_idx if ready_idx is not None else step_idx
                    continue

                step_idx = (step_idx + 1) % len(plan)
        finally:
            vision_stop.set()
            router.release_all()


if __name__ == "__main__":
    prompt_team_console()
