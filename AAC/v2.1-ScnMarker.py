"""
v2.0-ScnMarker.py — Scenario & PAS Marker / Tester GUI for SceneFinder
Location: D:\\Silver Palace Test\\v2.0-ScnMarker.py

Built directly on Working ScnMarker with Deny / Restriction Clause support:
  - Green: Visual Anchor (cropped to AAC\\SceneFinder\\Scenes\\crops\\<id>.png)
  - Blue:  OCR Text Region (optional; Windows built-in OCR runs only if Green passes)
  - Red:   Click Target (computes center + safe scatter rx/ry for AAC human_click)
  - Deny Green / Deny Blue (optional Restriction): if enabled and matched, blocks the rule

Supports 3 categories in Scenes/scenarios.json:
  - Saved Scenarios (NP9 / Space / F7)
  - Quest PAS (Sequential Perma-Active with 20-min timestamp TTL)
  - Non-Quest PAS (Always-on Perma-Active, including pre-configured Hold E OCR Backup)
"""

import re
import time
import json
import ctypes
import ctypes.wintypes
import importlib.util
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image, ImageTk, ImageGrab

try:
    import mss
except ImportError:
    mss = None

SCRIPT_VERSION = "v2.0"


def resolve_scene_finder_dir():
    here = Path(__file__).resolve().parent
    cand1 = here / "AAC" / "SceneFinder"
    cand2 = here / "SceneFinder"
    if cand1.exists():
        return cand1
    if cand2.exists():
        return cand2
    cand1.mkdir(parents=True, exist_ok=True)
    return cand1


def parse_ver_tuple(filename):
    head = Path(filename).stem.split("-")[0].lstrip("vV")
    parts = re.findall(r"\d+", head)
    return tuple(int(p) for p in parts) if parts else (0,)


def load_latest_scnfndr(sf_dir):
    candidates = sorted(sf_dir.glob("*-ScnFndr.py"), key=lambda p: parse_ver_tuple(p.name), reverse=True)
    if not candidates:
        return None, None
    target = candidates[0]
    spec = importlib.util.spec_from_file_location("scnfndr_mod", str(target))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, target.name


def find_game_window_rect():
    """Finds visible non-minimized Silver Palace / UnrealWindow client rect (never ScnMarker itself)."""
    if not hasattr(ctypes, "windll"):
        return None
    u32 = ctypes.windll.user32
    found = []

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.wintypes.HANDLE, ctypes.wintypes.LPARAM)

    def _cb(hwnd, _lp):
        if not u32.IsWindowVisible(hwnd) or u32.IsIconic(hwnd):
            return True
        ln = u32.GetWindowTextLengthW(hwnd)
        title = ""
        if ln > 0:
            tb = ctypes.create_unicode_buffer(ln + 1)
            u32.GetWindowTextW(hwnd, tb, ln + 1)
            title = tb.value
        cb = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(hwnd, cb, 128)
        cls = cb.value
        if cls == "UnrealWindow" or ("silver palace" in title.lower() and "scnmarker" not in title.lower()):
            rect = ctypes.wintypes.RECT()
            pt = ctypes.wintypes.POINT(0, 0)
            if u32.GetClientRect(hwnd, ctypes.byref(rect)) and u32.ClientToScreen(hwnd, ctypes.byref(pt)):
                w, h = rect.right - rect.left, rect.bottom - rect.top
                if w >= 640 and h >= 400:
                    found.append((0 if cls == "UnrealWindow" else 1, hwnd, pt.x, pt.y, w, h, title))
        return True

    u32.EnumWindows(WNDENUMPROC(_cb), 0)
    if not found:
        return None
    found.sort(key=lambda item: item[0])
    _, hwnd, x, y, w, h, title = found[0]
    return hwnd, x, y, w, h, title


class ScnMarkerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"SceneFinder Marker ({SCRIPT_VERSION}-ScnMarker)")
        self.geometry("1380x880")
        self.minsize(1100, 740)

        self.sf_dir = resolve_scene_finder_dir()
        self.scenes_dir = self.sf_dir / "Scenes"
        self.crops_dir = self.scenes_dir / "crops"
        self.scenarios_file = self.scenes_dir / "scenarios.json"
        self.scenes_dir.mkdir(parents=True, exist_ok=True)
        self.crops_dir.mkdir(parents=True, exist_ok=True)

        self.scnfndr, self.scnfndr_name = load_latest_scnfndr(self.sf_dir)
        self.finder = self.scnfndr.SceneFinder(self.scenarios_file, self.crops_dir) if self.scnfndr else None

        self.pil_img = None
        self.tk_img = None
        self.scale = 1.0
        self.img_offset = (0, 0)

        self.boxes = {
            "anchor": None,
            "ocr": None,
            "click": None,
            "deny_anchor": None,
            "deny_ocr": None,
        }
        self.active_tool = tk.StringVar(value="anchor")
        self.active_cat = tk.StringVar(value="scenarios")
        self.drag_start = None
        self.drag_rect_id = None

        self.data = {"version": 2, "scenarios": [], "quest_pas": [], "non_quest_pas": []}
        self._load_scenarios()
        self._build_ui()
        self._refresh_list()
        self.bind_all("<Control-v>", self._on_paste_shortcut)

    def _cur_list(self):
        return self.data[self.active_cat.get()]

    def _load_scenarios(self):
        if self.scenarios_file.exists():
            try:
                raw = json.loads(self.scenarios_file.read_text(encoding="utf-8"))
                self.data["scenarios"] = raw.get("scenarios", [])
                self.data["quest_pas"] = raw.get("quest_pas", [])
                self.data["non_quest_pas"] = raw.get("non_quest_pas", [])
                return
            except Exception:
                pass
        self.data = {"version": 2, "scenarios": [], "quest_pas": [], "non_quest_pas": []}

    def _save_scenarios(self):
        if self.finder:
            self.finder.save_data(
                scenarios=self.data["scenarios"],
                quest_pas=self.data["quest_pas"],
                non_quest_pas=self.data["non_quest_pas"],
            )
        else:
            self.scenarios_file.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    def _build_ui(self):
        top = ttk.Frame(self, padding=6)
        top.pack(fill=tk.X)

        ttk.Button(top, text="Load Image...", command=self.load_image_dialog).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="Grab Game Window", command=self.grab_game_window).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="Paste Clipboard", command=self.paste_clipboard).pack(side=tk.LEFT, padx=3)

        ttk.Separator(top, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)

        for key, label in (
            ("anchor", "Green: Visual Anchor"),
            ("ocr", "Blue: OCR Text Box"),
            ("click", "Red: Click Target"),
            ("deny_anchor", "Deny Green"),
            ("deny_ocr", "Deny Blue"),
        ):
            ttk.Radiobutton(top, text=label, value=key, variable=self.active_tool).pack(side=tk.LEFT, padx=3)

        ttk.Separator(top, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Button(top, text="Test OCR Box", command=self.test_ocr_box).pack(side=tk.LEFT, padx=3)
        ttk.Button(top, text="Test All Rules", command=self.test_all_rules).pack(side=tk.LEFT, padx=3)

        mod_lbl = f"ScnFndr: {self.scnfndr_name or 'NOT FOUND'}"
        if self.scnfndr:
            mod_lbl += f" (OCR: {self.scnfndr.ocr_backend_name()})"
        ttk.Label(top, text=mod_lbl).pack(side=tk.RIGHT, padx=6)

        body = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=4)

        left = ttk.Frame(body)
        body.add(left, weight=3)
        self.canvas = tk.Canvas(left, bg="#1e1e1e", cursor="crosshair")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Configure>", lambda _e: self._redraw_canvas())
        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)

        right = ttk.Frame(body, width=430, padding=6)
        body.add(right, weight=1)

        cat_row = ttk.Frame(right)
        cat_row.pack(fill=tk.X, pady=(0, 4))
        for key, lbl in (("scenarios", "Saved Scenarios"), ("quest_pas", "Quest PAS"), ("non_quest_pas", "Non-Quest PAS")):
            ttk.Radiobutton(
                cat_row, text=lbl, value=key, variable=self.active_cat, command=self._on_switch_cat
            ).pack(side=tk.LEFT, padx=4)

        self.listbox = tk.Listbox(right, height=6)
        self.listbox.pack(fill=tk.X, pady=4)
        self.listbox.bind("<<ListboxSelect>>", self._on_select_scenario)

        btn_row = ttk.Frame(right)
        btn_row.pack(fill=tk.X, pady=(0, 4))
        ttk.Button(btn_row, text="New / Clear", command=self.clear_boxes).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="Up", width=4, command=lambda: self.move_selected(-1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="Down", width=5, command=lambda: self.move_selected(1)).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_row, text="Delete Selected", command=self.delete_selected).pack(side=tk.RIGHT, padx=2)

        clr_row = ttk.Frame(right)
        clr_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(clr_row, text="Clear Anchor", command=self.clear_saved_anchor).pack(side=tk.LEFT, padx=2)
        ttk.Button(clr_row, text="Clear OCR", command=self.clear_ocr_box).pack(side=tk.LEFT, padx=2)
        ttk.Button(clr_row, text="Clear Click", command=self.clear_click_box).pack(side=tk.LEFT, padx=2)

        form = ttk.LabelFrame(right, text="Rule Settings", padding=8)
        form.pack(fill=tk.X, pady=4)

        self.var_id = tk.StringVar()
        self.var_label = tk.StringVar()
        self.var_enabled = tk.BooleanVar(value=True)
        self.var_ocr = tk.StringVar()
        self.var_dhash = tk.StringVar(value="24")
        self.var_edge = tk.StringVar(value="0.52")
        self.var_ocr_thr = tk.StringVar(value="0.72")
        self.var_use_key = tk.BooleanVar(value=False)
        self.var_action = tk.StringVar(value="click")
        self.var_key = tk.StringVar(value="e")
        self.var_hold = tk.StringVar(value="2.5")
        self.var_cd = tk.StringVar(value="4.5")
        self.var_interval = tk.StringVar(value="0.85")
        self.var_scope = tk.StringVar(value="any")
        self.var_ttl = tk.StringVar(value="20")

        # Restriction / Deny clause variables
        self.var_deny_enabled = tk.BooleanVar(value=False)
        self.var_deny_ocr = tk.StringVar()
        self.var_deny_dhash = tk.StringVar(value="24")
        self.var_deny_edge = tk.StringVar(value="0.52")
        self.var_deny_ocr_thr = tk.StringVar(value="0.72")

        rows = [
            ("ID (filename):", self.var_id),
            ("Label:", self.var_label),
            ("OCR Keywords (|):", self.var_ocr),
            ("dHash Max Dist:", self.var_dhash),
            ("Edge NCC Min:", self.var_edge),
            ("OCR Fuzzy Min:", self.var_ocr_thr),
        ]
        for idx, (lbl, var) in enumerate(rows):
            ttk.Label(form, text=lbl).grid(row=idx, column=0, sticky=tk.W, pady=2)
            ttk.Entry(form, textvariable=var, width=26).grid(row=idx, column=1, sticky=tk.EW, pady=2)

        r_idx = len(rows)
        ttk.Checkbutton(form, text="Enabled", variable=self.var_enabled).grid(row=r_idx, column=0, sticky=tk.W, pady=2)
        ttk.Checkbutton(
            form, text="Use Keypress / Action (no click)", variable=self.var_use_key, command=self._on_toggle_key
        ).grid(row=r_idx, column=1, sticky=tk.W, pady=2)

        r_idx += 1
        ttk.Label(form, text="Action Type:").grid(row=r_idx, column=0, sticky=tk.W, pady=2)
        self.cmb_action = ttk.Combobox(
            form, textvariable=self.var_action, values=("click", "tap_key", "hold_key", "sprint_walk"), state="readonly"
        )
        self.cmb_action.grid(row=r_idx, column=1, sticky=tk.EW, pady=2)
        self.cmb_action.bind("<<ComboboxSelected>>", self._on_action_selected)

        r_idx += 1
        ttk.Label(form, text="Key / Hold (s):").grid(row=r_idx, column=0, sticky=tk.W, pady=2)
        kh = ttk.Frame(form)
        kh.grid(row=r_idx, column=1, sticky=tk.EW, pady=2)
        ttk.Entry(kh, textvariable=self.var_key, width=10).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(kh, text=" Hold:").pack(side=tk.LEFT)
        ttk.Entry(kh, textvariable=self.var_hold, width=6).pack(side=tk.LEFT)

        r_idx += 1
        ttk.Label(form, text="PAS Scope / CD / Int:").grid(row=r_idx, column=0, sticky=tk.W, pady=2)
        sci = ttk.Frame(form)
        sci.grid(row=r_idx, column=1, sticky=tk.EW, pady=2)
        ttk.Combobox(sci, textvariable=self.var_scope, values=("any", "idle", "combat"), width=7, state="readonly").pack(side=tk.LEFT)
        ttk.Entry(sci, textvariable=self.var_cd, width=5).pack(side=tk.LEFT, padx=2)
        ttk.Entry(sci, textvariable=self.var_interval, width=5).pack(side=tk.LEFT)
        ttk.Label(sci, text="TTL(m):").pack(side=tk.LEFT, padx=(4, 0))
        ttk.Entry(sci, textvariable=self.var_ttl, width=4).pack(side=tk.LEFT)

        form.columnconfigure(1, weight=1)

        # Restriction / Deny Clause toggle & collapsible panel
        deny_hdr = ttk.Frame(right)
        deny_hdr.pack(fill=tk.X, pady=(2, 0))
        ttk.Checkbutton(
            deny_hdr,
            text="Add Restriction (Deny Clause)",
            variable=self.var_deny_enabled,
            command=self._on_toggle_deny,
        ).pack(side=tk.LEFT)

        self.deny_frame = ttk.LabelFrame(right, text="Restriction / Deny (Blocks Rule if Matched)", padding=6)
        d_tools = ttk.Frame(self.deny_frame)
        d_tools.grid(row=0, column=0, columnspan=2, sticky=tk.EW, pady=(0, 3))
        ttk.Button(d_tools, text="Draw Deny Green", command=lambda: self.active_tool.set("deny_anchor")).pack(side=tk.LEFT, padx=2)
        ttk.Button(d_tools, text="Draw Deny Blue", command=lambda: self.active_tool.set("deny_ocr")).pack(side=tk.LEFT, padx=2)
        ttk.Button(d_tools, text="Test Deny OCR", command=self.test_deny_ocr_box).pack(side=tk.LEFT, padx=2)
        ttk.Button(d_tools, text="Clear Deny", command=self.clear_deny_boxes).pack(side=tk.RIGHT, padx=2)

        deny_rows = [
            ("Deny OCR (|):", self.var_deny_ocr),
            ("Deny dHash / Edge:", None),
            ("Deny OCR Fuzzy Min:", self.var_deny_ocr_thr),
        ]
        ttk.Label(self.deny_frame, text=deny_rows[0][0]).grid(row=1, column=0, sticky=tk.W, pady=1)
        ttk.Entry(self.deny_frame, textvariable=self.var_deny_ocr, width=26).grid(row=1, column=1, sticky=tk.EW, pady=1)

        ttk.Label(self.deny_frame, text=deny_rows[1][0]).grid(row=2, column=0, sticky=tk.W, pady=1)
        d_thr_row = ttk.Frame(self.deny_frame)
        d_thr_row.grid(row=2, column=1, sticky=tk.EW, pady=1)
        ttk.Entry(d_thr_row, textvariable=self.var_deny_dhash, width=6).pack(side=tk.LEFT)
        ttk.Label(d_thr_row, text=" Edge:").pack(side=tk.LEFT)
        ttk.Entry(d_thr_row, textvariable=self.var_deny_edge, width=6).pack(side=tk.LEFT)

        ttk.Label(self.deny_frame, text=deny_rows[2][0]).grid(row=3, column=0, sticky=tk.W, pady=1)
        ttk.Entry(self.deny_frame, textvariable=self.var_deny_ocr_thr, width=26).grid(row=3, column=1, sticky=tk.EW, pady=1)
        ttk.Button(
            self.deny_frame,
            text="Save Deny Only (Keep Normal Rule)",
            command=self.save_deny_only,
        ).grid(row=4, column=0, columnspan=2, sticky=tk.EW, pady=(4, 0))
        self.deny_frame.columnconfigure(1, weight=1)

        self.act_row = ttk.Frame(right)
        self.act_row.pack(fill=tk.X, pady=6)
        ttk.Button(self.act_row, text="Save / Update", command=self.save_scenario).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 3))
        ttk.Button(self.act_row, text="Restore Defaults", command=self.restore_default_settings).pack(side=tk.RIGHT, padx=(3, 0))

        ttk.Label(right, text="Diagnostics / Test Output", font=("Segoe UI", 9, "bold")).pack(anchor=tk.W)
        self.log_box = tk.Text(right, height=9, wrap=tk.WORD, font=("Consolas", 9))
        self.log_box.pack(fill=tk.BOTH, expand=True, pady=2)

    def _on_toggle_deny(self):
        if self.var_deny_enabled.get():
            self.deny_frame.pack(fill=tk.X, pady=4, before=self.act_row)
            if self.active_tool.get() not in ("deny_anchor", "deny_ocr"):
                self.active_tool.set("deny_anchor")
        else:
            self.deny_frame.pack_forget()
            if self.active_tool.get() in ("deny_anchor", "deny_ocr"):
                self.active_tool.set("anchor")
        self._redraw_canvas()

    def _on_toggle_key(self):
        if self.var_use_key.get():
            if self.var_action.get() == "click":
                self.var_action.set("tap_key")
        else:
            self.var_action.set("click")

    def _on_action_selected(self, _e):
        self.var_use_key.set(self.var_action.get() != "click")

    def _on_switch_cat(self):
        self._refresh_list()
        self.clear_boxes()

    def log(self, msg):
        self.log_box.insert(tk.END, msg + "\n")
        self.log_box.see(tk.END)

    def _refresh_list(self):
        self.listbox.delete(0, tk.END)
        for idx, sc in enumerate(self._cur_list(), start=1):
            mark = "ON" if sc.get("enabled", True) else "OFF"
            atype = sc.get("action_type", "click")
            act_tag = f" | {atype}:{sc.get('key', '')}" if atype != "click" else ""
            ocr_tag = f" | OCR:{sc.get('ocr_text')}" if sc.get("ocr_text") else ""
            deny_obj = sc.get("deny")
            deny_tag = " | [DENY]" if isinstance(deny_obj, dict) and deny_obj.get("enabled") else ""
            prefix = f"#{idx} " if self.active_cat.get() == "quest_pas" else ""
            self.listbox.insert(tk.END, f"{prefix}[{mark}] {sc.get('id')} ({sc.get('label')}){act_tag}{ocr_tag}{deny_tag}")

    def load_image_dialog(self):
        path = filedialog.askopenfilename(
            title="Select Screenshot",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp"), ("All Files", "*.*")],
        )
        if not path:
            return
        self.pil_img = Image.open(path).convert("RGB")
        self.log(f"Loaded image: {Path(path).name} ({self.pil_img.width}x{self.pil_img.height})")
        self._redraw_canvas()

    def _on_paste_shortcut(self, event):
        if isinstance(event.widget, (tk.Entry, ttk.Entry, tk.Text)):
            return
        self.paste_clipboard()

    def paste_clipboard(self):
        try:
            clip = ImageGrab.grabclipboard()
        except Exception as exc:
            messagebox.showerror("Clipboard Error", f"Could not read clipboard: {exc}")
            return
        if isinstance(clip, Image.Image):
            self.pil_img = clip.convert("RGB")
        elif isinstance(clip, list) and clip:
            try:
                self.pil_img = Image.open(clip[0]).convert("RGB")
            except Exception as exc:
                messagebox.showwarning("Invalid Image", f"Clipboard file is not a readable image: {exc}")
                return
        else:
            messagebox.showinfo("Clipboard Empty", "No image found in clipboard (use Win+Shift+S or PrintScreen first).")
            return
        self.log(f"Pasted clipboard image ({self.pil_img.width}x{self.pil_img.height})")
        self._redraw_canvas()

    def grab_game_window(self):
        if mss is None:
            messagebox.showerror("Missing mss", "Install mss (`pip install mss`) to grab the game window.")
            return
        rect = find_game_window_rect()
        if not rect:
            messagebox.showwarning("Game Not Found", "Could not find a visible non-minimized Silver Palace / UnrealWindow.")
            return
        hwnd, gx, gy, w, h, title = rect
        u32 = ctypes.windll.user32
        self.withdraw()
        self.update_idletasks()
        try:
            u32.SetForegroundWindow(hwnd)
            time.sleep(0.24)
            with mss.MSS() as sct:
                shot = sct.grab({"left": gx, "top": gy, "width": w, "height": h})
                self.pil_img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        finally:
            self.deiconify()
            self.lift()
            self.focus_force()
        self.log(f"Grabbed {title!r} ({w}x{h})")
        self._redraw_canvas()

    def _redraw_canvas(self):
        self.canvas.delete("all")
        if self.pil_img is None:
            self.canvas.create_text(
                self.canvas.winfo_width() // 2,
                self.canvas.winfo_height() // 2,
                text="Click 'Load Image...', 'Grab Game Window', or 'Paste Clipboard' (Ctrl+V)",
                fill="#aaaaaa",
                font=("Segoe UI", 12),
            )
            return

        cw = max(1, self.canvas.winfo_width())
        ch = max(1, self.canvas.winfo_height())
        iw, ih = self.pil_img.size
        self.scale = min(cw / iw, ch / ih)
        nw, nh = max(1, int(iw * self.scale)), max(1, int(ih * self.scale))
        ox, oy = (cw - nw) // 2, (ch - nh) // 2
        self.img_offset = (ox, oy)

        disp = self.pil_img.resize((nw, nh), Image.Resampling.BILINEAR)
        self.tk_img = ImageTk.PhotoImage(disp)
        self.canvas.create_image(ox, oy, anchor=tk.NW, image=self.tk_img)

        styles = {
            "anchor": ("#00e676", "ANCHOR", None),
            "ocr": ("#40c4ff", "OCR", None),
            "click": ("#ff5252", "CLICK", None),
            "deny_anchor": ("#00c853", "DENY GREEN", (5, 3)),
            "deny_ocr": ("#00b0ff", "DENY BLUE", (5, 3)),
        }
        for key, roi in self.boxes.items():
            if not roi:
                continue
            color, lbl, dash_pat = styles[key]
            rx, ry, rw, rh = roi
            x1, y1 = ox + rx * nw, oy + ry * nh
            x2, y2 = ox + (rx + rw) * nw, oy + (ry + rh) * nh
            kw = {"outline": color, "width": 2}
            if dash_pat:
                kw["dash"] = dash_pat
            self.canvas.create_rectangle(x1, y1, x2, y2, **kw)
            self.canvas.create_text(x1 + 4, y1 + 10, text=lbl, anchor=tk.W, fill=color, font=("Segoe UI", 9, "bold"))

    def _canvas_to_ratio(self, cx, cy):
        if self.pil_img is None:
            return None
        ox, oy = self.img_offset
        nw, nh = self.pil_img.width * self.scale, self.pil_img.height * self.scale
        return max(0.0, min(1.0, (cx - ox) / max(1.0, nw))), max(0.0, min(1.0, (cy - oy) / max(1.0, nh)))

    def _on_mouse_down(self, event):
        if self.pil_img is None:
            return
        self.drag_start = (event.x, event.y)
        if self.drag_rect_id:
            self.canvas.delete(self.drag_rect_id)
            self.drag_rect_id = None

    def _on_mouse_drag(self, event):
        if not self.drag_start:
            return
        x0, y0 = self.drag_start
        colors = {
            "anchor": "#00e676",
            "ocr": "#40c4ff",
            "click": "#ff5252",
            "deny_anchor": "#00c853",
            "deny_ocr": "#00b0ff",
        }
        if self.drag_rect_id:
            self.canvas.delete(self.drag_rect_id)
        self.drag_rect_id = self.canvas.create_rectangle(
            x0, y0, event.x, event.y, outline=colors[self.active_tool.get()], width=2, dash=(4, 2)
        )

    def _on_mouse_up(self, event):
        if not self.drag_start or self.pil_img is None:
            return
        p1, p2 = self._canvas_to_ratio(*self.drag_start), self._canvas_to_ratio(event.x, event.y)
        self.drag_start = None
        if self.drag_rect_id:
            self.canvas.delete(self.drag_rect_id)
            self.drag_rect_id = None
        if not p1 or not p2:
            return
        x1, y1 = min(p1[0], p2[0]), min(p1[1], p2[1])
        x2, y2 = max(p1[0], p2[0]), max(p1[1], p2[1])
        if (x2 - x1) < 0.004 or (y2 - y1) < 0.004:
            return
        self.boxes[self.active_tool.get()] = [round(x1, 5), round(y1, 5), round(x2 - x1, 5), round(y2 - y1, 5)]
        self._redraw_canvas()

    def clear_boxes(self):
        self.boxes = {"anchor": None, "ocr": None, "click": None, "deny_anchor": None, "deny_ocr": None}
        self.var_id.set("")
        self.var_label.set("")
        self.var_ocr.set("")
        self.restore_default_settings(log_it=False)
        self._redraw_canvas()

    def restore_default_settings(self, log_it=True):
        self.var_dhash.set("24")
        self.var_edge.set("0.52")
        self.var_ocr_thr.set("0.72")
        self.var_enabled.set(True)
        self.var_use_key.set(False)
        self.var_action.set("click")
        self.var_key.set("e")
        self.var_hold.set("2.5")
        self.var_cd.set("4.5")
        self.var_interval.set("0.85")
        self.var_scope.set("any")
        self.var_ttl.set("20")
        self.var_deny_enabled.set(False)
        self.var_deny_ocr.set("")
        self.var_deny_dhash.set("24")
        self.var_deny_edge.set("0.52")
        self.var_deny_ocr_thr.set("0.72")
        self.deny_frame.pack_forget()
        if log_it:
            self.log("Restored default rule settings.")

    def clear_saved_anchor(self):
        sid = re.sub(r"[^a-zA-Z0-9_-]", "_", self.var_id.get().strip())
        if not self.boxes["anchor"] and not sid:
            return
        if not messagebox.askyesno("Clear Anchor (1/2)", "Clear the Green Visual Anchor from this rule?"):
            return
        if not messagebox.askyesno(
            "Confirm Clear Anchor (2/2)",
            "Are you sure? This will also remove any saved anchor crop PNG for this rule.",
        ):
            return
        self.boxes["anchor"] = None
        if sid:
            for sc in self._cur_list():
                if sc.get("id") == sid:
                    crop_name = sc.get("crop_file")
                    if crop_name:
                        cp = self.crops_dir / Path(crop_name).name
                        if cp.exists():
                            cp.unlink()
                    sc["anchor_roi"] = None
                    sc["crop_file"] = ""
                    sc["dhash"] = None
                    self._save_scenarios()
                    self._refresh_list()
                    break
        self._redraw_canvas()
        self.log(f"Cleared visual anchor for '{sid or 'current boxes'}'.")

    def clear_ocr_box(self):
        if not self.boxes["ocr"]:
            return
        if not messagebox.askyesno("Clear OCR Box", "Remove the Blue OCR box from this rule?"):
            return
        self.boxes["ocr"] = None
        self._redraw_canvas()
        self.log("Cleared Blue OCR box (click Save / Update to persist).")

    def clear_click_box(self):
        if not self.boxes["click"]:
            return
        if not messagebox.askyesno("Clear Click Box", "Remove the Red Click Target box from this rule?"):
            return
        self.boxes["click"] = None
        self._redraw_canvas()
        self.log("Cleared Red Click Target box (click Save / Update to persist).")

    def clear_deny_boxes(self):
        self.boxes["deny_anchor"] = None
        self.boxes["deny_ocr"] = None
        self.var_deny_ocr.set("")
        sid = re.sub(r"[^a-zA-Z0-9_-]", "_", self.var_id.get().strip())
        if sid:
            dp = self.crops_dir / f"{sid}_deny.png"
            if dp.exists():
                dp.unlink()
        self._redraw_canvas()
        self.log("Cleared Deny boxes (click Save / Update to persist).")

    def move_selected(self, delta):
        sel = self.listbox.curselection()
        if not sel:
            return
        lst = self._cur_list()
        i = sel[0]
        j = i + delta
        if j < 0 or j >= len(lst):
            return
        lst[i], lst[j] = lst[j], lst[i]
        self._save_scenarios()
        self._refresh_list()
        self.listbox.selection_set(j)

    def _on_select_scenario(self, _event):
        sel = self.listbox.curselection()
        if not sel:
            return
        sc = self._cur_list()[sel[0]]
        self.var_id.set(sc.get("id", ""))
        self.var_label.set(sc.get("label", ""))
        self.var_enabled.set(sc.get("enabled", True))
        self.var_ocr.set(sc.get("ocr_text", ""))
        self.var_dhash.set(str(sc.get("dhash_max_dist", 24)))
        self.var_edge.set(str(sc.get("edge_threshold", 0.52)))
        self.var_ocr_thr.set(str(sc.get("ocr_threshold", 0.72)))

        atype = sc.get("action_type", "click")
        self.var_action.set(atype)
        self.var_use_key.set(atype != "click")
        self.var_key.set(sc.get("key", "e"))
        self.var_hold.set(str(sc.get("hold_duration", 2.5)))
        self.var_cd.set(str(sc.get("cooldown", 4.5)))
        self.var_interval.set(str(sc.get("ocr_interval", 0.85)))
        self.var_scope.set(sc.get("scope", "any"))
        self.var_ttl.set(str(round(sc.get("ttl_sec", 1200) / 60.0, 1)))

        c = sc.get("click")
        click_roi = None
        if c:
            rx, ry = max(0.005, c.get("rx", 0.01)), max(0.005, c.get("ry", 0.01))
            click_roi = [c["x"] - rx * 1.4, c["y"] - ry * 1.4, rx * 2.8, ry * 2.8]

        deny = sc.get("deny") if isinstance(sc.get("deny"), dict) else {}
        self.var_deny_enabled.set(bool(deny.get("enabled", False)))
        self.var_deny_ocr.set(deny.get("ocr_text", ""))
        self.var_deny_dhash.set(str(deny.get("dhash_max_dist", 24)))
        self.var_deny_edge.set(str(deny.get("edge_threshold", 0.52)))
        self.var_deny_ocr_thr.set(str(deny.get("ocr_threshold", 0.72)))
        if self.var_deny_enabled.get():
            self.deny_frame.pack(fill=tk.X, pady=4, before=self.act_row)
        else:
            self.deny_frame.pack_forget()

        self.boxes = {
            "anchor": sc.get("anchor_roi"),
            "ocr": sc.get("ocr_roi"),
            "click": click_roi,
            "deny_anchor": deny.get("anchor_roi"),
            "deny_ocr": deny.get("ocr_roi"),
        }
        self._redraw_canvas()

    def delete_selected(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        lst = self._cur_list()
        sc = lst[sel[0]]
        if not messagebox.askyesno("Confirm Delete", f"Delete '{sc.get('id')}'?"):
            return
        lst.pop(sel[0])
        for crop_name in (sc.get("crop_file"), (sc.get("deny") or {}).get("crop_file") if isinstance(sc.get("deny"), dict) else None):
            if crop_name:
                cp = self.crops_dir / Path(crop_name).name
                if cp.exists():
                    cp.unlink()
        self._save_scenarios()
        self._refresh_list()
        self.clear_boxes()
        self.log(f"Deleted: {sc.get('id')}")

    def save_deny_only(self):
        sid = re.sub(r"[^a-zA-Z0-9_-]", "_", self.var_id.get().strip())
        if not sid:
            messagebox.showwarning("Missing ID", "Select an existing rule first.")
            return
        lst = self._cur_list()
        existing = next((i for i, s in enumerate(lst) if s.get("id") == sid), None)
        if existing is None:
            messagebox.showwarning("Rule Not Found", f"Rule '{sid}' is not saved yet. Save the base rule first.")
            return

        deny_on = bool(self.var_deny_enabled.get())
        if deny_on and not self.boxes["deny_anchor"] and not self.var_deny_ocr.get().strip():
            messagebox.showwarning("Missing Deny Gate", "Draw a Deny Green box or enter Deny OCR Keywords (or uncheck Add Restriction).")
            return

        old_rule = lst[existing]
        old_deny = old_rule.get("deny") if isinstance(old_rule.get("deny"), dict) else {}
        deny_crop_file = ""
        deny_dhash_val = None
        if self.boxes["deny_anchor"]:
            deny_crop_file = f"{sid}_deny.png"
            if self.pil_img is not None and self.scnfndr:
                dcrop_img = self.scnfndr._crop_ratio_pil(self.pil_img, self.boxes["deny_anchor"])
                if dcrop_img is not None:
                    dcrop_img.save(self.crops_dir / deny_crop_file)
                    deny_dhash_val = self.scnfndr.compute_dhash(dcrop_img)
            else:
                deny_crop_file = old_deny.get("crop_file", deny_crop_file)
                deny_dhash_val = old_deny.get("dhash")

        if deny_on or self.boxes["deny_anchor"] or self.boxes["deny_ocr"] or self.var_deny_ocr.get().strip():
            old_rule["deny"] = {
                "enabled": deny_on,
                "anchor_roi": self.boxes["deny_anchor"],
                "crop_file": deny_crop_file,
                "dhash": deny_dhash_val,
                "dhash_max_dist": int(self.var_deny_dhash.get() or 24),
                "edge_threshold": float(self.var_deny_edge.get() or 0.52),
                "ocr_roi": self.boxes["deny_ocr"],
                "ocr_text": self.var_deny_ocr.get().strip(),
                "ocr_threshold": float(self.var_deny_ocr_thr.get() or 0.72),
            }
        else:
            old_rule.pop("deny", None)
            dp = self.crops_dir / f"{sid}_deny.png"
            if dp.exists():
                dp.unlink()

        self._save_scenarios()
        self._refresh_list()
        self.log(f"[DENY SAVED] Updated restriction on '{sid}' (normal detection untouched).")

    def save_scenario(self):
        sid = re.sub(r"[^a-zA-Z0-9_-]", "_", self.var_id.get().strip())
        if not sid:
            messagebox.showwarning("Missing ID", "Enter an ID (e.g. tut_equip) before saving.")
            return
        atype = self.var_action.get() if self.var_use_key.get() else "click"
        if atype == "click" and not self.boxes["click"]:
            messagebox.showwarning("Missing Red Box", "Draw a Red Click Target box (or enable Use Keypress / Action).")
            return
        if atype in ("tap_key", "hold_key") and not self.var_key.get().strip():
            messagebox.showwarning("Missing Key", "Enter a key to press/hold (e.g. e, f, space).")
            return
        if not self.boxes["anchor"] and not self.var_ocr.get().strip():
            messagebox.showwarning("Missing Gate", "Draw a Green Visual Anchor box or enter OCR Keywords.")
            return
        if self.var_deny_enabled.get() and not self.boxes["deny_anchor"] and not self.var_deny_ocr.get().strip():
            messagebox.showwarning("Missing Deny Gate", "Draw a Deny Green box or enter Deny OCR Keywords (or uncheck Add Restriction).")
            return

        lst = self._cur_list()
        existing = next((i for i, s in enumerate(lst) if s.get("id") == sid), None)
        if existing is not None:
            if not messagebox.askyesno("Confirm Overwrite", f"Rule '{sid}' already exists. Overwrite it?"):
                return

        click_data = None
        if self.boxes["click"]:
            cx, cy, cw, ch = self.boxes["click"]
            click_data = {
                "x": round(cx + cw * 0.5, 5),
                "y": round(cy + ch * 0.5, 5),
                "rx": round(max(0.002, cw * 0.35), 5),
                "ry": round(max(0.002, ch * 0.35), 5),
            }

        crop_file = ""
        dhash_val = None
        if self.boxes["anchor"]:
            crop_file = f"{sid}.png"
            if self.pil_img is not None and self.scnfndr:
                crop_img = self.scnfndr._crop_ratio_pil(self.pil_img, self.boxes["anchor"])
                if crop_img is not None:
                    crop_img.save(self.crops_dir / crop_file)
                    dhash_val = self.scnfndr.compute_dhash(crop_img)

        deny_crop_file = ""
        deny_dhash_val = None
        if self.boxes["deny_anchor"]:
            deny_crop_file = f"{sid}_deny.png"
            if self.pil_img is not None and self.scnfndr:
                dcrop_img = self.scnfndr._crop_ratio_pil(self.pil_img, self.boxes["deny_anchor"])
                if dcrop_img is not None:
                    dcrop_img.save(self.crops_dir / deny_crop_file)
                    deny_dhash_val = self.scnfndr.compute_dhash(dcrop_img)

        old_deny = (lst[existing].get("deny") or {}) if (existing is not None and isinstance(lst[existing].get("deny"), dict)) else {}
        if self.boxes["deny_anchor"]:
            if not deny_crop_file and old_deny.get("crop_file"):
                deny_crop_file = old_deny["crop_file"]
            if deny_dhash_val is None:
                deny_dhash_val = old_deny.get("dhash")

        deny_entry = None
        if self.var_deny_enabled.get() or self.boxes["deny_anchor"] or self.boxes["deny_ocr"] or self.var_deny_ocr.get().strip():
            deny_entry = {
                "enabled": bool(self.var_deny_enabled.get()),
                "anchor_roi": self.boxes["deny_anchor"],
                "crop_file": deny_crop_file,
                "dhash": deny_dhash_val,
                "dhash_max_dist": int(self.var_deny_dhash.get() or 24),
                "edge_threshold": float(self.var_deny_edge.get() or 0.52),
                "ocr_roi": self.boxes["deny_ocr"],
                "ocr_text": self.var_deny_ocr.get().strip(),
                "ocr_threshold": float(self.var_deny_ocr_thr.get() or 0.72),
            }

        entry = {
            "id": sid,
            "label": self.var_label.get().strip() or sid,
            "enabled": bool(self.var_enabled.get()),
            "anchor_roi": self.boxes["anchor"],
            "crop_file": crop_file,
            "dhash": dhash_val,
            "dhash_max_dist": int(self.var_dhash.get() or 24),
            "edge_threshold": float(self.var_edge.get() or 0.52),
            "ocr_roi": self.boxes["ocr"],
            "ocr_text": self.var_ocr.get().strip(),
            "ocr_threshold": float(self.var_ocr_thr.get() or 0.72),
            "action_type": atype,
            "key": self.var_key.get().strip().lower(),
            "hold_duration": float(self.var_hold.get() or 2.5),
            "cooldown": float(self.var_cd.get() or 4.5),
            "ocr_interval": float(self.var_interval.get() or 0.85),
            "scope": self.var_scope.get() or "any",
            "ttl_sec": int(float(self.var_ttl.get() or 20) * 60),
            "click": click_data,
        }
        if deny_entry is not None:
            entry["deny"] = deny_entry

        if existing is not None:
            if entry["anchor_roi"] and not entry["crop_file"] and lst[existing].get("crop_file"):
                entry["crop_file"] = lst[existing]["crop_file"]
            if entry["anchor_roi"] and entry["dhash"] is None:
                entry["dhash"] = lst[existing].get("dhash")
            lst[existing] = entry
        else:
            lst.append(entry)

        self._save_scenarios()
        self._refresh_list()
        self.log(f"Saved [{self.active_cat.get()}] '{sid}' -> {self.scenarios_file.name}")

    def test_ocr_box(self):
        if not self.scnfndr:
            messagebox.showerror("Missing ScnFndr", "No *-ScnFndr.py found in SceneFinder.")
            return
        if self.pil_img is None:
            messagebox.showwarning("No Image", "Load, grab, or paste an image first.")
            return
        roi = self.boxes["ocr"] or self.boxes["anchor"]
        if not roi:
            messagebox.showwarning("No OCR Box", "Draw a Blue OCR box (or Green box) first.")
            return
        crop = self.scnfndr._crop_ratio_pil(self.pil_img, roi)
        txt = self.scnfndr.run_windows_ocr(crop)
        self.log(f"[OCR TEST] Read: {txt!r}")

    def test_deny_ocr_box(self):
        if not self.scnfndr:
            messagebox.showerror("Missing ScnFndr", "No *-ScnFndr.py found in SceneFinder.")
            return
        if self.pil_img is None:
            messagebox.showwarning("No Image", "Load, grab, or paste an image first.")
            return
        roi = self.boxes["deny_ocr"] or self.boxes["deny_anchor"]
        if not roi:
            messagebox.showwarning("No Deny Box", "Draw a Deny Blue OCR box (or Deny Green box) first.")
            return
        crop = self.scnfndr._crop_ratio_pil(self.pil_img, roi)
        txt = self.scnfndr.run_windows_ocr(crop)
        self.log(f"[DENY OCR TEST] Read: {txt!r}")

    def test_all_rules(self):
        if not self.finder:
            messagebox.showerror("Missing ScnFndr", "No *-ScnFndr.py found in SceneFinder.")
            return
        if self.pil_img is None:
            messagebox.showwarning("No Image", "Load, grab, or paste an image first.")
            return

        self.finder.reload_if_changed(force=True)
        cat = self.active_cat.get()
        if cat == "scenarios":
            results = self.finder.test_pil_image(self.pil_img)
        else:
            rules = [r for r in self._cur_list() if r.get("enabled", True)]
            results = [
                self.finder._eval_one(r, lambda roi: self.scnfndr._crop_ratio_pil(self.pil_img, roi), self.scnfndr.run_windows_ocr, {})
                for r in rules
            ]

        self.log(f"--- Test All ({cat}) ---")
        if not results:
            self.log("No enabled rules in this tab.")
            return
        for r in results:
            if r.get("denied"):
                tag = "DENIED"
            else:
                tag = "PASS" if r["passed"] else "FAIL"
            dh = r["dhash_dist"] if r["dhash_dist"] is not None else "-"
            ed = f"{r['edge_score']:.2f}" if r["edge_score"] is not None else "-"
            oc = f"{r['ocr_score']:.2f} ({r['ocr_raw']!r})" if r["ocr_score"] is not None else "-"
            deny_info = ""
            if r.get("denied"):
                de = f"{r['deny_edge_score']:.2f}" if r.get("deny_edge_score") is not None else "-"
                doc = f"{r['deny_ocr_score']:.2f} ({r['deny_ocr_raw']!r})" if r.get("deny_ocr_score") is not None else "-"
                deny_info = f" | DENY(Edge={de}, OCR={doc})"
            self.log(f"[{tag}] {r['id']} | dHash={dh} | Edge={ed} | OCR={oc}{deny_info}")


if __name__ == "__main__":
    app = ScnMarkerApp()
    app.mainloop()
