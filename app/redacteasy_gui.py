#!/usr/bin/env python3
"""redacteasy-gui - hide client details in screenshots, in one of two modes.

EASY mode: open or paste a screenshot and it is covered, saved and copied to the clipboard for you.
ADVANCED mode: every setting (shown only when it applies), live preview, click a detected area to
leave it visible, drag on the picture to cover something yourself, then export or copy.

Runs entirely on this machine. Rules are saved to ~/.redacteasy/ (never into the repo, never into a
synced folder without asking). The GUI itself never writes the unredacted-review files the command
line can.

    redacteasy-gui [images or folders...] [-c rules.yaml]
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import queue
import re
import sys
import threading
import time
import traceback
from pathlib import Path

import cv2
import numpy as np
import tkinter as tk
import yaml
from PIL import Image, ImageGrab, ImageTk
from tkinter import colorchooser, filedialog, messagebox, ttk

import redacteasy as R

STYLES = ["blur", "pixelate", "box"]
DETECTORS = [
    ("url", "URLs (http://..., www....)"),
    ("domain", "Domains with a known ending (.com, .io ...)"),
    ("domain_strict", "Any word.word (catches unusual endings)"),
    ("email", "Email addresses"),
    ("obfuscated", "Obfuscated emails (name (at) site (dot) com)"),
    ("phone", "Phone numbers"),
    ("ip", "IP addresses"),
    ("handle", "@handles"),
    ("messenger", "Messenger IDs (Skype:, WhatsApp:, Telegram: ...)"),
    ("qr", "QR codes"),
    ("pictures", "Embedded pictures / screenshots (any large image)"),
]
ZOOMS = ["Fit", "25%", "50%", "75%", "100%", "150%", "200%", "300%"]
MANAGED = {"action", "contact_action", "blur_strength", "box_color", "padding", "ocr_scale", "strict", "fuzzy",
           "detect", "terms", "patterns", "allow", "regions", "images"}
PINK, GREY, BLUE = "#ff2d78", "#8a8a8a", "#00a8ff"

QUICK_HELP = (
    "1.  Open images (Ctrl+O) or paste a screenshot (Ctrl+V). Or try Help > Try the demo.\n"
    "2.  Names tab: type the client names to hide, one per line.\n"
    "3.  Review view: pink areas will be covered. Click one to leave it visible; drag on the picture to "
    "cover something yourself; right-click your own area to remove it.\n"
    "4.  Result view shows the finished picture. Look closely: automatic text reading can miss things.\n"
    "5.  Export this image (Ctrl+E) or Copy to clipboard (Ctrl+Shift+C). Rules > Save rules keeps your names.\n\n"
    "Everything happens on this computer. Your images are never uploaded."
)

EASY_HELP = (
    "1.  Type the client names to hide (left), if there are any.\n"
    "2.  Click Open images - or take a screenshot (Windows key + Shift + S) and click Paste.\n"
    "3.  That's it: the picture is covered, saved and copied to your clipboard. Check it before you share it.\n\n"
    "Need more control? Switch to Advanced at the top.\n\n"
    "Everything happens on this computer. Your images are never uploaded."
)


# --------------------------------------------------------------------------- pure helpers

def hex_to_rgb(h: str) -> list:
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def rgb_to_hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb)


def lines_of(text: str) -> list:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def parse_patterns(text: str) -> list:
    out = []
    for n, line in enumerate(lines_of(text), 1):
        if line.startswith("#"):
            continue
        regex, scope = line, "match"
        if " => " in line:
            regex, scope = (p.strip() for p in line.rsplit(" => ", 1))
        if scope not in ("match", "line", "rest"):
            raise ValueError(f"Patterns line {n}: after '=>' use match, line or rest")
        try:
            re.compile(regex)
        except re.error as e:
            raise ValueError(f"Patterns line {n}: {e}")
        out.append(regex if scope == "match" else {"regex": regex, "scope": scope})
    return out


def format_patterns(items: list) -> str:
    rows = []
    for p in items:
        if isinstance(p, dict):
            rows.append(p["regex"] if p.get("scope", "match") == "match" else f"{p['regex']} => {p['scope']}")
        else:
            rows.append(str(p))
    return "\n".join(rows)


def parse_regions(text: str) -> list:
    def num(tok, n):
        try:
            return float(tok) if "." in tok else int(tok)
        except ValueError:
            raise ValueError(f"Areas line {n}: '{tok}' is not a number")
    out = []
    for n, line in enumerate(lines_of(text), 1):
        if line.startswith("#"):
            continue
        parts = line.split(None, 4)
        if len(parts) < 4:
            raise ValueError(f"Areas line {n}: need  x y w h [name]")
        x, y, w, h = (num(t, n) for t in parts[:4])
        out.append({"x": x, "y": y, "w": w, "h": h, "name": parts[4] if len(parts) > 4 else ""})
    return out


def format_regions(items: list) -> str:
    return "\n".join(f"{r['x']} {r['y']} {r['w']} {r['h']} {r.get('name', '')}".rstrip() for r in items)


def in_app_dir(p: Path) -> bool:
    try:
        Path(p).resolve().relative_to(R.APP_DIR)
        return True
    except ValueError:
        return False


def load_prefs(path: Path) -> dict:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_prefs(path: Path, prefs: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
    except OSError:
        pass


def copy_image_to_clipboard(img: Image.Image) -> None:
    """Put a picture on the Windows clipboard (as a DIB) so it can be pasted into chats, mail, Word, Paint..."""
    if os.name != "nt":
        raise RuntimeError("copying a picture to the clipboard is only supported on Windows for now")
    import ctypes
    import io
    from ctypes import wintypes
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "BMP")
    dib = buf.getvalue()[14:]                       # a clipboard DIB is a BMP file without its 14-byte header
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    k32.GlobalAlloc.argtypes, k32.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], ctypes.c_void_p
    k32.GlobalLock.argtypes, k32.GlobalLock.restype = [ctypes.c_void_p], ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    k32.GlobalFree.argtypes = [ctypes.c_void_p]
    u32.OpenClipboard.argtypes = [wintypes.HWND]
    u32.SetClipboardData.argtypes, u32.SetClipboardData.restype = [wintypes.UINT, ctypes.c_void_p], ctypes.c_void_p
    handle = k32.GlobalAlloc(0x0002, len(dib))      # GMEM_MOVEABLE
    if not handle:
        raise RuntimeError("not enough memory to copy the picture")
    ptr = k32.GlobalLock(handle)
    ctypes.memmove(ptr, dib, len(dib))
    k32.GlobalUnlock(handle)
    for _ in range(20):                             # another program may be holding the clipboard for a moment
        if u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        k32.GlobalFree(handle)
        raise RuntimeError("the clipboard is in use by another program - try again")
    try:
        u32.EmptyClipboard()
        if not u32.SetClipboardData(8, handle):     # CF_DIB; once accepted, Windows owns the memory
            k32.GlobalFree(handle)
            raise RuntimeError("Windows refused the picture")
    finally:
        u32.CloseClipboard()


class Cancelled(Exception):
    """The user cancelled an export."""


class ConflictDialog:
    """'A picture with that name already exists': replace it, save under another name, skip, or cancel."""

    def __init__(self, parent: tk.Misc, path: Path, batch: bool):
        self.choice = "cancel"
        top = self.top = tk.Toplevel(parent)
        top.title("This picture already exists")
        top.transient(parent)
        top.resizable(False, False)
        body = ttk.Frame(top, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"A picture named  {path.name}  already exists in:", wraplength=460,
                  justify="left").pack(anchor="w")
        ttk.Label(body, text=str(path.parent), foreground="#555", wraplength=460, justify="left").pack(
            anchor="w", pady=(2, 10))
        ttk.Label(body, text="What would you like to do?").pack(anchor="w")
        bar = ttk.Frame(body)
        bar.pack(fill="x", pady=(12, 0))

        def pick(c):
            self.choice = c
            top.destroy()
        ttk.Button(bar, text="Replace it", command=lambda: pick("replace")).pack(side="left")
        rename = ttk.Button(bar, text="Save with a different name...", command=lambda: pick("rename"))
        rename.pack(side="left", padx=6)
        if batch:
            ttk.Button(bar, text="Skip this one", command=lambda: pick("skip")).pack(side="left")
            ttk.Button(bar, text="Replace all", command=lambda: pick("replace_all")).pack(side="left", padx=6)
        ttk.Button(bar, text="Cancel", command=lambda: pick("cancel")).pack(side="right")
        top.protocol("WM_DELETE_WINDOW", lambda: pick("cancel"))
        top.bind("<Escape>", lambda e: pick("cancel"))
        top.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - top.winfo_width()) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - top.winfo_height()) // 3)
        top.geometry(f"+{x}+{y}")
        top.grab_set()
        rename.focus_set()

    def show(self) -> str:
        self.top.wait_window()
        return self.choice


class Doc:
    """One opened image plus the manual choices made on it."""

    def __init__(self, path, pil: Image.Image | None = None):
        self.path = Path(path)
        if pil is None:
            self.img = R.read_image(self.path)
            self.pil = Image.fromarray(cv2.cvtColor(self.img, cv2.COLOR_BGR2RGB))
        else:                                        # a picture pasted from the clipboard: no file behind it
            self.pil = pil.convert("RGB")
            self.img = cv2.cvtColor(np.array(self.pil), cv2.COLOR_RGB2BGR)
        self.lines = None            # OCR cache
        self.ocr_key = None
        self.excluded = []           # image points the user clicked to LEAVE visible
        self.manual = []             # rects the user dragged to cover


def finish(doc: Doc, cfg: dict, rects, acts, excluded, manual) -> dict:
    flags = [any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for x, y in excluded) for r in rects]
    m_style = R.rect_action({"manual"}, cfg, None)
    final_r = [r for r, f in zip(rects, flags) if not f] + [[*m, {"manual"}] for m in manual]
    final_a = [a for a, f in zip(acts, flags) if not f] + [m_style] * len(manual)
    result = R.apply_redaction(doc.img, final_r, final_a, cfg["box_color"], float(cfg["blur_strength"]))
    return {"rects": rects, "acts": acts, "flags": flags, "result": result,
            "n_low": sum(1 for ln in (doc.lines or []) if ln["score"] < R.LOW_CONF)}


def compute(engine, doc: Doc, cfg: dict, excluded, manual, plan=None, status=None) -> dict:
    key = (float(cfg["ocr_scale"]), float(cfg["ocr_min_score"]))
    if plan is None:
        if doc.lines is None or doc.ocr_key != key:
            if status:
                status("Reading text (OCR)...")
            doc.lines = R.run_ocr(engine, doc.img, cfg)
            doc.ocr_key = key
        if status:
            status("Finding sensitive details...")
        hits = R.detect_all(doc.img, doc.lines, cfg, R.build_rules(cfg), R.load_templates(cfg))
        H, W = doc.img.shape[:2]
        plan = R.plan_areas(hits, W, H, cfg)
    return finish(doc, cfg, plan[0], plan[1], excluded, manual)


# --------------------------------------------------------------------------- worker

class Worker(threading.Thread):
    def __init__(self, post):
        super().__init__(daemon=True)
        self.post = post
        self.q: queue.Queue = queue.Queue()
        self.lock = threading.Lock()      # one user of the OCR engine at a time (preview vs export)
        self.engine = None

    def run(self):
        try:
            self.engine = R.make_engine()
            self.post(("engine", None))
        except Exception as e:  # noqa: BLE001
            self.post(("fatal", f"Could not start the OCR engine: {e}"))
            return
        while True:
            job = self.q.get()
            try:                          # only the newest preview job matters
                while True:
                    job = self.q.get_nowait()
            except queue.Empty:
                pass
            try:
                with self.lock:
                    out = compute(self.engine, job["doc"], job["cfg"], job["excluded"], job["manual"],
                                  job.get("plan"), lambda m: self.post(("status", m)))
                self.post(("result", job, out))
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                self.post(("error", f"{type(e).__name__}: {e}", job["v"]))


# --------------------------------------------------------------------------- the app

class App:
    def __init__(self, root: tk.Tk, files=(), rules_path: Path | None = None, user_dir: Path | None = None):
        self.root = root
        self.user_dir = Path(user_dir) if user_dir else R.USER_DIR      # rules + preferences (never a synced folder)
        self.prefs_path = self.user_dir / "gui.json"
        self.prefs = load_prefs(self.prefs_path)
        self.mode = self.prefs.get("mode") if self.prefs.get("mode") in ("easy", "advanced") else "easy"
        self.docs: list[Doc] = []
        self.cur: Doc | None = None
        self.result: dict | None = None
        self.result_pil: Image.Image | None = None
        self.result_doc: Doc | None = None
        self.version = 0                  # bumped for every job; stale results are dropped
        self.cfg_version = 0              # bumped when a SETTING changes (detection must re-run)
        self.shown_cfg_version = -1
        self.done_v = 0                   # newest job version that has finished (result or error)
        self.upd_id = None
        self.fit_id = None
        self.loading = False
        self.dirty = False
        self.rules_path: Path | None = None
        self.rules_base: Path = R.USER_DIR
        self.extra: dict = {}             # rule keys the GUI doesn't edit (kept when saving)
        self.logos: list[dict] = []
        self.out_dir = R.DEFAULT_OUT
        self.res_q: queue.Queue = queue.Queue()
        self.photo = None
        self.zoom_cur = 1.0
        self.drag = None
        self.exporting = False
        self.exported = []
        self.empty_btns = []
        self.ui_ready = False
        self._sync_guard = False          # set while the Easy style radio is being updated from code
        self._mirroring = False           # set while the two 'Names' boxes are being synced
        self.opts = {}                    # Advanced option rows, so they can be shown/hidden by context
        self.color_buttons = []
        self.deferred = []                # actions waiting for the current picture to finish
        self.conflict_all = False         # "Replace all" was chosen for this batch
        self.synced_ok = set()            # synced output folders the user already OK'd
        self.easy_queue: list[Doc] = []
        self.easy_current: Doc | None = None
        self.easy_total = self.easy_done = 0
        self.autosave_id = None
        self.adv_view = "review"

        root.geometry("1400x880")
        root.minsize(1000, 640)
        self.build_vars()
        self.build_ui()
        self.ui_ready = True
        self.worker = Worker(self.res_q.put)
        self.worker.start()
        self.load_rules(rules_path or R.default_rules())
        self.set_mode(self.mode, save=False)
        self.add_files(files)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(60, self.poll)

    # ---- variables ---------------------------------------------------------------------
    def build_vars(self):
        self.v_action = tk.StringVar(value="blur")
        self.v_contact = tk.StringVar(value="blur")
        self.v_blur = tk.DoubleVar(value=0.5)
        self.v_color = tk.StringVar(value="#000000")
        self.v_pad = tk.IntVar(value=4)
        self.v_strict = tk.BooleanVar(value=True)
        self.v_ocr = tk.DoubleVar(value=1.0)
        self.v_fuzzy = tk.DoubleVar(value=0.85)
        self.v_det = {k: tk.BooleanVar(value=True) for k, _ in DETECTORS}
        self.v_view = tk.StringVar(value="review")
        self.v_zoom = tk.StringVar(value="Fit")
        self.v_status = tk.StringVar(value="Loading the OCR engine...")
        self.v_blur_lbl = tk.StringVar()
        self.v_fuzzy_lbl = tk.StringVar()
        self.v_logo_thr = tk.DoubleVar(value=0.8)
        self.v_mode = tk.StringVar(value=self.mode)
        self.v_mode_hint = tk.StringVar()
        self.v_easy_style = tk.StringVar(value="blur")
        self.v_easy_save = tk.BooleanVar(value=bool(self.prefs.get("easy_save", True)))
        self.v_easy_copy = tk.BooleanVar(value=bool(self.prefs.get("easy_copy", True)))
        self.v_easy_msg = tk.StringVar(value="")
        self.v_easy_note = tk.StringVar(value="")
        self.v_out_label = tk.StringVar(value="")
        for v in [self.v_action, self.v_contact, self.v_blur, self.v_color, self.v_pad, self.v_strict,
                  self.v_ocr, self.v_fuzzy, *self.v_det.values()]:
            v.trace_add("write", lambda *a: self.changed())
        self.v_blur.trace_add("write", lambda *a: self.v_blur_lbl.set(f"{self.v_blur.get():.2f}"))
        self.v_fuzzy.trace_add("write", lambda *a: self.v_fuzzy_lbl.set(f"{self.v_fuzzy.get():.2f}"))
        self.v_action.trace_add("write", lambda *a: self.on_style_var())
        self.v_contact.trace_add("write", lambda *a: self.on_style_var())
        self.v_easy_style.trace_add("write", lambda *a: self.on_easy_style())
        self.v_easy_save.trace_add("write", lambda *a: self.on_pref_change())
        self.v_easy_copy.trace_add("write", lambda *a: self.on_pref_change())

    def on_style_var(self):
        if self.ui_ready:
            self.sync_easy_style()
            self.update_visibility()

    def sync_easy_style(self):
        """Easy mode has one Blur / Solid box choice; show 'Custom' when Advanced has set something else."""
        a, c = self.v_action.get(), self.v_contact.get()
        val = a if (a == c and a in ("blur", "box")) else "mixed"
        if self.v_easy_style.get() != val:
            self._sync_guard = True
            try:
                self.v_easy_style.set(val)
            finally:
                self._sync_guard = False

    def on_easy_style(self):
        if self._sync_guard:
            return
        val = self.v_easy_style.get()
        if val in ("blur", "box"):
            self.v_action.set(val)
            self.v_contact.set(val)
        self.update_visibility()

    def on_pref_change(self):
        self.prefs["easy_save"] = bool(self.v_easy_save.get())
        self.prefs["easy_copy"] = bool(self.v_easy_copy.get())
        save_prefs(self.prefs_path, self.prefs)

    # ---- UI ---------------------------------------------------------------------------
    @staticmethod
    def show_grid(w, on: bool):
        if on:
            w.grid()
        else:
            w.grid_remove()

    @staticmethod
    def show_pack(w, on: bool, **opts):
        if on:
            if not w.winfo_manager():
                w.pack(**opts)
        else:
            w.pack_forget()

    def build_ui(self):
        root = self.root
        m = tk.Menu(root)
        f = tk.Menu(m, tearoff=0)
        f.add_command(label="Open images...", accelerator="Ctrl+O", command=self.open_images)
        f.add_command(label="Open folder...", command=self.open_folder)
        f.add_command(label="Paste a screenshot from the clipboard", accelerator="Ctrl+V", command=self.paste_image)
        f.add_separator()
        f.add_command(label="Export this image", accelerator="Ctrl+E", command=self.export_current)
        f.add_command(label="Export all images", command=self.export_all)
        f.add_command(label="Copy result to the clipboard", accelerator="Ctrl+Shift+C", command=self.copy_result)
        f.add_command(label="Set output folder...", command=self.set_out_dir)
        f.add_separator()
        f.add_command(label="Quit", command=self.on_close)
        m.add_cascade(label="File", menu=f)
        vw = tk.Menu(m, tearoff=0)
        vw.add_radiobutton(label="Easy mode", variable=self.v_mode, value="easy", command=lambda: self.set_mode("easy"))
        vw.add_radiobutton(label="Advanced mode", variable=self.v_mode, value="advanced",
                           command=lambda: self.set_mode("advanced"))
        m.add_cascade(label="View", menu=vw)
        r = tk.Menu(m, tearoff=0)
        r.add_command(label="Load rules...", command=self.load_rules_dialog)
        r.add_command(label="Save rules", accelerator="Ctrl+S", command=self.save_rules)
        r.add_command(label="Save rules as...", command=self.save_rules_as)
        r.add_separator()
        r.add_command(label="Reset to the bundled starter rules", command=lambda: self.load_rules(R.BUNDLED_RULES))
        m.add_cascade(label="Rules", menu=r)
        h = tk.Menu(m, tearoff=0)
        h.add_command(label="Quick help", command=lambda: messagebox.showinfo(
            "How to use redacteasy", EASY_HELP if self.mode == "easy" else QUICK_HELP))
        h.add_command(label="Try the demo (sample board)", command=self.load_demo)
        h.add_separator()
        h.add_command(label="Open the output folder", command=lambda: self.open_folder_in_explorer(self.out_dir))
        h.add_command(label="Open the rules folder", command=lambda: self.open_folder_in_explorer(R.USER_DIR))
        m.add_cascade(label="Help", menu=h)
        root.config(menu=m)
        root.bind("<Control-o>", lambda e: self.open_images())
        root.bind("<Control-s>", lambda e: self.save_rules())
        root.bind("<Control-e>", lambda e: self.export_current())
        root.bind("<Control-C>", lambda e: self.copy_result())
        root.bind("<Control-v>", self.on_ctrl_v)

        top = ttk.Frame(root)
        top.pack(fill="x", padx=8, pady=(8, 0))
        ttk.Label(top, text="Mode:").pack(side="left")
        ttk.Radiobutton(top, text="Easy", variable=self.v_mode, value="easy", style="Toolbutton",
                        command=lambda: self.set_mode("easy")).pack(side="left", padx=(6, 2))
        ttk.Radiobutton(top, text="Advanced", variable=self.v_mode, value="advanced", style="Toolbutton",
                        command=lambda: self.set_mode("advanced")).pack(side="left", padx=2)
        ttk.Label(top, textvariable=self.v_mode_hint, foreground="#666").pack(side="left", padx=12)

        paned = ttk.PanedWindow(root, orient="horizontal")
        paned.pack(fill="both", expand=True)
        left = ttk.Frame(paned, width=400)
        right = ttk.Frame(paned)
        paned.add(left, weight=0)
        paned.add(right, weight=1)

        # images list (shared by both modes)
        lf = ttk.LabelFrame(left, text="Images")
        lf.pack(fill="x", padx=6, pady=(6, 3))
        self.listbox = tk.Listbox(lf, height=3, exportselection=False, activestyle="none")
        self.listbox.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self.on_select())
        bf = ttk.Frame(lf)
        bf.pack(side="right", padx=4)
        ttk.Button(bf, text="Open...", command=self.open_images).pack(fill="x", pady=1)
        ttk.Button(bf, text="Paste", command=self.paste_image).pack(fill="x", pady=1)
        ttk.Button(bf, text="Remove", command=self.remove_doc).pack(fill="x", pady=1)

        self.easy_panel = ttk.Frame(left)
        self.adv_panel = ttk.Frame(left)
        self.build_easy(self.easy_panel)
        nb = self.nb = ttk.Notebook(self.adv_panel)
        nb.pack(fill="both", expand=True)
        self.build_look(nb)
        self.build_detect(nb)
        self.build_names(nb)
        self.build_patterns(nb)
        self.build_areas(nb)
        self.build_logos(nb)

        # advanced toolbar + hint (only shown in Advanced mode)
        self.adv_bar = tb = ttk.Frame(right)
        ttk.Radiobutton(tb, text="Review (see areas)", variable=self.v_view, value="review",
                        command=self.render).grid(row=0, column=0)
        ttk.Radiobutton(tb, text="Result", variable=self.v_view, value="result",
                        command=self.render).grid(row=0, column=1, padx=(8, 12))
        ttk.Label(tb, text="Zoom").grid(row=0, column=2)
        z = ttk.Combobox(tb, textvariable=self.v_zoom, values=ZOOMS, width=6, state="readonly")
        z.grid(row=0, column=3, padx=4)
        z.bind("<<ComboboxSelected>>", lambda e: self.render())
        self.btn_reset_clicks = ttk.Button(tb, text="Reset my clicks", command=self.reset_clicks)
        self.btn_reset_clicks.grid(row=0, column=4, padx=(12, 2))
        self.btn_clear_manual = ttk.Button(tb, text="Clear my areas", command=self.clear_manual)
        self.btn_clear_manual.grid(row=0, column=5, padx=2)
        tb.columnconfigure(6, weight=1)
        ttk.Button(tb, text="Copy to clipboard", command=self.copy_result).grid(row=0, column=7, padx=2)
        ttk.Button(tb, text="Export this image", command=self.export_current).grid(row=0, column=8, padx=(2, 0))
        self.adv_hint = ttk.Label(right, foreground="#555",
                                  text="Review: click a pink area to leave it visible  |  drag on the image to add your own area  |  "
                                       "right-click your own area to remove it  |  Ctrl+wheel zooms")

        self.canvas_frame = cf = ttk.Frame(right)
        cf.pack(fill="both", expand=True, padx=6, pady=4)
        self.canvas = tk.Canvas(cf, background="#2b2b2b", highlightthickness=0, cursor="crosshair")
        vs = ttk.Scrollbar(cf, orient="vertical", command=self.canvas.yview)
        hs = ttk.Scrollbar(cf, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=hs.set, yscrollcommand=vs.set)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        cf.rowconfigure(0, weight=1)
        cf.columnconfigure(0, weight=1)
        c = self.canvas
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Button-3>", self.on_right)
        c.bind("<Motion>", self.on_hover)
        c.bind("<MouseWheel>", self.on_wheel)
        c.bind("<Configure>", lambda e: self.refit())
        c.bind("<space>", lambda e: (self.v_view.set("result" if self.v_view.get() == "review" else "review"),
                                      self.render()) if self.mode == "advanced" else None)

        sb = ttk.Frame(root)
        sb.pack(fill="x", side="bottom")
        self.progress = ttk.Progressbar(sb, mode="indeterminate", length=90)
        self.progress.pack(side="right", padx=6, pady=2)
        ttk.Label(sb, textvariable=self.v_status, anchor="w").pack(side="left", fill="x", expand=True, padx=8)

    # ---- modes ------------------------------------------------------------------------
    def set_mode(self, mode: str, save: bool = True):
        if mode not in ("easy", "advanced"):
            return
        prev = self.mode
        self.mode = mode
        self.v_mode.set(mode)
        if mode == "easy":
            if prev == "advanced":
                self.adv_view = self.v_view.get()
            self.mirror_terms()
            self.sync_easy_style()
            self.adv_panel.pack_forget()
            self.easy_panel.pack(fill="both", expand=True, padx=6, pady=3)
            self.adv_bar.pack_forget()
            self.adv_hint.pack_forget()
            self.v_view.set("result")
            self.v_zoom.set("Fit")
            self.canvas.config(cursor="arrow")
            self.v_mode_hint.set("Open or paste a screenshot: it is covered, saved and copied for you.")
        else:
            self.easy_queue.clear()
            self.easy_current = None
            self.easy_panel.pack_forget()
            self.adv_panel.pack(fill="both", expand=True, padx=6, pady=3)
            self.adv_bar.pack(fill="x", padx=6, pady=(6, 2), before=self.canvas_frame)
            self.adv_hint.pack(fill="x", padx=8, before=self.canvas_frame)
            self.v_view.set(self.adv_view)
            self.canvas.config(cursor="crosshair")
            self.v_mode_hint.set("Every setting, with a live preview and manual control.")
        if save:
            self.prefs["mode"] = mode
            save_prefs(self.prefs_path, self.prefs)
        self.update_visibility()
        self.render()

    def update_visibility(self):
        """Show only the options that apply to what is currently chosen."""
        if not self.ui_ready:
            return
        used = {self.v_action.get(), self.v_contact.get()} | set((self.extra.get("actions") or {}).values())
        self.show_grid(self.opts["blur"], "blur" in used)          # blur strength: only if something is blurred
        self.show_grid(self.opts["color"], "box" in used)          # box colour: only if something is a solid box
        self.show_pack(self.opt_fuzzy, bool(lines_of(self.t_terms.get("1.0", "end"))), fill="x", padx=8, pady=(2, 8))
        self.show_pack(self.logo_thr_frame, bool(self.logos), fill="x", padx=8, pady=8)
        cur = self.cur
        self.show_pack(self.btn_areas, bool(cur and cur.manual), anchor="w", padx=8, pady=(0, 8))
        self.show_grid(self.btn_reset_clicks, bool(cur and cur.excluded))
        self.show_grid(self.btn_clear_manual, bool(cur and cur.manual))
        st = self.v_easy_style.get()
        self.show_grid(self.easy_color_row, st == "box")
        self.show_grid(self.easy_mixed, st == "mixed")
        self.show_grid(self.easy_bar, cur is not None)
        self.v_out_label.set(f"Saved in: {self.out_dir}")

    def build_easy(self, p):
        p.columnconfigure(0, weight=1)
        ttk.Label(p, text="Easy mode", font=("Segoe UI", 13, "bold")).grid(
            row=0, column=0, sticky="w", padx=10, pady=(10, 0))
        ttk.Label(p, foreground="#555", wraplength=370, justify="left",
                  text="Open or paste a screenshot. It is covered, saved and copied for you.").grid(
            row=1, column=0, sticky="w", padx=10, pady=(2, 6))
        nf = ttk.LabelFrame(p, text="Names to hide")
        nf.grid(row=2, column=0, sticky="ew", padx=10, pady=6)
        ttk.Label(nf, foreground="#666", wraplength=350, justify="left",
                  text="One per line: companies, brands, people. Emails, links, phone numbers and QR codes are "
                       "found automatically.").pack(anchor="w", padx=8, pady=(6, 0))
        t = self.t_terms_easy = tk.Text(nf, height=6, wrap="none", undo=True, font=("Consolas", 10))
        t.pack(fill="x", padx=8, pady=8)

        def on_mod(_e):
            if t.edit_modified():
                t.edit_modified(False)
                self.easy_terms_edited()
        t.bind("<<Modified>>", on_mod)

        lf = ttk.LabelFrame(p, text="Look")
        lf.grid(row=3, column=0, sticky="ew", padx=10, pady=6)
        rb = ttk.Frame(lf)
        rb.grid(row=0, column=0, sticky="w", padx=8, pady=(6, 2))
        ttk.Radiobutton(rb, text="Blur", variable=self.v_easy_style, value="blur").grid(row=0, column=0)
        ttk.Radiobutton(rb, text="Solid box", variable=self.v_easy_style, value="box").grid(row=0, column=1, padx=14)
        self.easy_mixed = ttk.Radiobutton(rb, text="Custom (set in Advanced)", variable=self.v_easy_style,
                                          value="mixed", state="disabled")
        self.easy_mixed.grid(row=0, column=2)
        self.easy_color_row = ttk.Frame(lf)
        self.easy_color_row.grid(row=1, column=0, sticky="w", padx=8, pady=(2, 8))
        ttk.Label(self.easy_color_row, text="Box colour").grid(row=0, column=0)
        b = tk.Button(self.easy_color_row, textvariable=self.v_color, width=12, command=self.pick_color, relief="groove")
        b.grid(row=0, column=1, padx=8)
        self.color_buttons.append(b)

        of = ttk.LabelFrame(p, text="When a picture is opened")
        of.grid(row=4, column=0, sticky="ew", padx=10, pady=6)
        ttk.Checkbutton(of, text="Save a picture", variable=self.v_easy_save).pack(anchor="w", padx=8, pady=(6, 0))
        ttk.Label(of, textvariable=self.v_out_label, foreground="#666", wraplength=330, justify="left").pack(
            anchor="w", padx=28)
        fb = ttk.Frame(of)
        fb.pack(anchor="w", padx=26, pady=(2, 4))
        ttk.Button(fb, text="Open folder", command=lambda: self.open_folder_in_explorer(self.out_dir)).pack(side="left")
        ttk.Button(fb, text="Change...", command=self.set_out_dir).pack(side="left", padx=6)
        ttk.Checkbutton(of, text="Copy it to the clipboard", variable=self.v_easy_copy).pack(
            anchor="w", padx=8, pady=(2, 8))

        ttk.Label(p, textvariable=self.v_easy_msg, wraplength=370, justify="left").grid(
            row=5, column=0, sticky="w", padx=10, pady=(6, 0))
        ttk.Label(p, textvariable=self.v_easy_note, foreground="#b45f06", wraplength=370, justify="left").grid(
            row=6, column=0, sticky="w", padx=10)
        self.easy_bar = ttk.Frame(p)
        self.easy_bar.grid(row=7, column=0, sticky="w", padx=10, pady=6)
        ttk.Button(self.easy_bar, text="Save + copy again", command=self.easy_redo).pack(side="left")
        ttk.Button(self.easy_bar, text="Adjust in Advanced mode", command=self.easy_adjust).pack(side="left", padx=8)
        ttk.Label(p, foreground="#8a4b00", wraplength=370, justify="left",
                  text="Always look at the picture before you share it. Automatic text reading can miss "
                       "things.").grid(row=8, column=0, sticky="w", padx=10, pady=(6, 10))

    def opt(self, parent, row, key, label, make, hint=None):
        """One labelled option row that can be shown or hidden as a unit."""
        f = ttk.Frame(parent)
        f.columnconfigure(1, weight=1)
        ttk.Label(f, text=label).grid(row=0, column=0, sticky="w", padx=8, pady=(8, 0))
        w = make(f)
        w.grid(row=0, column=1, sticky="ew", padx=8, pady=(8, 0))
        if hint:
            ttk.Label(f, text=hint, foreground="#666", wraplength=330, justify="left").grid(
                row=1, column=0, columnspan=2, sticky="w", padx=8)
        f.grid(row=row, column=0, sticky="ew")
        self.opts[key] = f
        return f

    def build_look(self, nb):
        p = ttk.Frame(nb)
        nb.add(p, text="Look")
        p.columnconfigure(0, weight=1)
        ttk.Label(p, text="How covered areas look", font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, sticky="w", padx=8, pady=(8, 0))
        self.opt(p, 1, "action", "Names, pictures, logos",
                 lambda f: ttk.Combobox(f, textvariable=self.v_action, values=STYLES, state="readonly"),
                 "blur  |  pixelate  |  box (a solid colour)")
        self.opt(p, 2, "contact", "Contact details",
                 lambda f: ttk.Combobox(f, textvariable=self.v_contact, values=STYLES, state="readonly"),
                 "emails, phones, URLs, @handles, QR codes. Box is the most foolproof for tiny text.")

        def blur_scale(f):
            bf = ttk.Frame(f)
            ttk.Scale(bf, from_=0.1, to=1.5, variable=self.v_blur, orient="horizontal").pack(
                side="left", fill="x", expand=True)
            ttk.Label(bf, textvariable=self.v_blur_lbl, width=5).pack(side="left", padx=(6, 0))
            return bf
        self.opt(p, 3, "blur", "Blur strength", blur_scale,
                 "1.0 = very heavy. Below about 0.4, small text starts to show letter shapes.")

        def color_btn(f):
            b = tk.Button(f, textvariable=self.v_color, width=12, command=self.pick_color, relief="groove")
            self.color_buttons.append(b)
            return b
        self.opt(p, 4, "color", "Box colour", color_btn, "The colour of solid boxes.")
        self.v_color.trace_add("write", lambda *a: self.paint_color())
        ttk.Separator(p).grid(row=5, column=0, sticky="ew", padx=8, pady=(12, 0))
        ttk.Label(p, text="Detection", font=("Segoe UI", 10, "bold")).grid(
            row=6, column=0, sticky="w", padx=8, pady=(8, 0))
        ttk.Checkbutton(p, text="Strict: also cover uncertain text that looks like contact info",
                        variable=self.v_strict).grid(row=7, column=0, sticky="w", padx=8, pady=(6, 0))
        self.opt(p, 8, "pad", "Padding (px)",
                 lambda f: ttk.Spinbox(f, from_=0, to=40, textvariable=self.v_pad, width=6),
                 "Extra margin around every covered area.")
        self.opt(p, 9, "ocr", "OCR scale",
                 lambda f: ttk.Combobox(f, textvariable=self.v_ocr, values=[1.0, 1.5, 2.0, 3.0], width=6),
                 "Raise (2.0) if small text is being missed. Slower.")
        self.v_blur_lbl.set(f"{self.v_blur.get():.2f}")
        self.v_fuzzy_lbl.set(f"{self.v_fuzzy.get():.2f}")

    def build_detect(self, nb):
        p = ttk.Frame(nb)
        nb.add(p, text="Detect")
        ttk.Label(p, text="What to look for", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=8, pady=(8, 2))
        for k, label in DETECTORS:
            ttk.Checkbutton(p, text=label, variable=self.v_det[k]).pack(anchor="w", padx=14, pady=1)
        ttk.Label(p, foreground="#666", wraplength=340, justify="left",
                  text="Pictures cover any large image block, sensitive or not. Turn a single wrong area off "
                       "by clicking it in the preview.").pack(anchor="w", padx=8, pady=8)

    def make_text(self, parent, title, hint, height=10, on_change=None):
        ttk.Label(parent, text=title, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=8, pady=(8, 0))
        ttk.Label(parent, text=hint, foreground="#666", wraplength=350, justify="left").pack(anchor="w", padx=8)
        t = tk.Text(parent, height=height, wrap="none", undo=True, font=("Consolas", 10))
        t.pack(fill="both", expand=True, padx=8, pady=6)

        def on_mod(_e, t=t):
            if t.edit_modified():
                t.edit_modified(False)
                self.changed()
                if on_change:
                    on_change()
        t.bind("<<Modified>>", on_mod)
        return t

    def build_names(self, nb):
        p = ttk.Frame(nb)
        nb.add(p, text="Names")
        self.t_terms = self.make_text(p, "Names to cover", "One per line: clients, brands, people, project names. "
                                      "Not case-sensitive; typos from OCR are tolerated.", 9,
                                      on_change=self.adv_terms_edited)
        self.t_allow = self.make_text(p, "Never cover", "One per line (wildcards ok, e.g. *.example.com). "
                                      "Anything listed stays VISIBLE.", 5)
        ff = self.opt_fuzzy = ttk.Frame(p)                   # only applies once there are names to match
        row = ttk.Frame(ff)
        row.pack(fill="x")
        ttk.Label(row, text="Name typo tolerance").pack(side="left")
        ttk.Scale(row, from_=0.6, to=1.0, variable=self.v_fuzzy, orient="horizontal").pack(
            side="left", fill="x", expand=True, padx=8)
        ttk.Label(row, textvariable=self.v_fuzzy_lbl, width=5).pack(side="left")
        ttk.Label(ff, text="How loosely names match OCR typos. 1.0 = exact only.", foreground="#666").pack(anchor="w")
        ff.pack(fill="x", padx=8, pady=(2, 8))

    def build_patterns(self, nb):
        p = ttk.Frame(nb)
        nb.add(p, text="Patterns")
        self.t_patterns = self.make_text(
            p, "Your own patterns (regular expressions)",
            "One per line, e.g.  INV-\\d{4,}\nAdd  => line  to cover the whole line, or  => rest  to cover from the "
            "match to the end of the line, e.g.  Client:.* => line", 16)

    def build_areas(self, nb):
        p = ttk.Frame(nb)
        nb.add(p, text="Areas")
        self.t_regions = self.make_text(
            p, "Fixed areas (covered on every image)",
            "One per line:  x y w h name.  Numbers with a decimal point and at most 1.0 are fractions of the image "
            "(0.5 = half); whole numbers are pixels.", 12)
        self.btn_areas = ttk.Button(p, text="Add my drawn areas from this image", command=self.areas_from_manual)
        self.btn_areas.pack(anchor="w", padx=8, pady=(0, 8))     # shown only while you have drawn areas

    def build_logos(self, nb):
        p = ttk.Frame(nb)
        nb.add(p, text="Logos")
        ttk.Label(p, text="Logos / avatars to find", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=8, pady=(8, 0))
        ttk.Label(p, foreground="#666", wraplength=350, justify="left",
                  text="Crop each logo straight out of a screenshot so it looks the way it does on screen. It is "
                       "found at 50% to 200% size.").pack(anchor="w", padx=8)
        self.logo_list = tk.Listbox(p, height=8, exportselection=False, activestyle="none")
        self.logo_list.pack(fill="both", expand=True, padx=8, pady=6)
        self.logo_list.bind("<<ListboxSelect>>", lambda e: self.on_logo_select())
        bf = ttk.Frame(p)
        bf.pack(fill="x", padx=8)
        ttk.Button(bf, text="Add logo...", command=self.add_logo).pack(side="left")
        ttk.Button(bf, text="Remove", command=self.remove_logo).pack(side="left", padx=6)
        tf = self.logo_thr_frame = ttk.Frame(p)               # only applies once there is a logo
        ttk.Label(tf, text="Match threshold").pack(side="left")
        sp = ttk.Spinbox(tf, from_=0.5, to=0.99, increment=0.01, textvariable=self.v_logo_thr, width=6,
                         command=self.on_logo_thr)
        sp.pack(side="left", padx=6)
        sp.bind("<KeyRelease>", lambda e: self.on_logo_thr())
        ttk.Label(tf, text="(lower finds more, but may over-match)", foreground="#666").pack(side="left")
        tf.pack(fill="x", padx=8, pady=8)

    # ---- settings <-> config -----------------------------------------------------------
    def gather_cfg(self) -> dict:
        try:
            return self._gather_cfg()
        except tk.TclError:
            raise ValueError("a number field is empty or not a number")

    def _gather_cfg(self) -> dict:
        cfg = copy.deepcopy(R.DEFAULTS)
        cfg.update(copy.deepcopy(self.extra))
        cfg.update(
            action=self.v_action.get(), contact_action=self.v_contact.get(),
            blur_strength=round(float(self.v_blur.get()), 2), box_color=hex_to_rgb(self.v_color.get()),
            padding=int(self.v_pad.get()), ocr_scale=float(self.v_ocr.get()), strict=bool(self.v_strict.get()),
            fuzzy=round(float(self.v_fuzzy.get()), 2),
            detect={k: bool(v.get()) for k, v in self.v_det.items()},
            terms=lines_of(self.t_terms.get("1.0", "end")), allow=lines_of(self.t_allow.get("1.0", "end")),
            patterns=parse_patterns(self.t_patterns.get("1.0", "end")),
            regions=parse_regions(self.t_regions.get("1.0", "end")),
            images=copy.deepcopy(self.logos),
        )
        cfg["_base"] = self.rules_base
        return cfg

    def apply_cfg(self, cfg: dict, raw: dict):
        self.loading = True
        try:
            self.v_action.set(cfg["action"])
            self.v_contact.set(cfg["contact_action"])
            self.v_blur.set(cfg["blur_strength"])
            self.v_color.set(rgb_to_hex(cfg["box_color"]))
            self.v_pad.set(cfg["padding"])
            self.v_ocr.set(cfg["ocr_scale"])
            self.v_strict.set(bool(cfg["strict"]))
            self.v_fuzzy.set(cfg["fuzzy"])
            for k, v in self.v_det.items():
                v.set(bool(cfg["detect"].get(k, False)))
            for t, s in ((self.t_terms, "\n".join(cfg["terms"])), (self.t_allow, "\n".join(cfg["allow"])),
                         (self.t_patterns, format_patterns(cfg["patterns"])),
                         (self.t_regions, format_regions(cfg["regions"]))):
                t.delete("1.0", "end")
                t.insert("1.0", s)
                t.edit_modified(False)
            self.mirror_terms()
            base = Path(cfg.get("_base") or R.USER_DIR)

            def absolute(p):                      # relative paths would break when the rules are saved elsewhere
                p = Path(p)
                return str(p if p.is_absolute() else (base / p).resolve())
            self.logos = [{"path": absolute(i["path"] if isinstance(i, dict) else i),
                           "threshold": float(i.get("threshold", 0.8)) if isinstance(i, dict) else 0.8}
                          for i in cfg["images"]]
            self.refresh_logos()
            self.extra = {k: v for k, v in cfg.items() if k not in MANAGED and not k.startswith("_")
                          and k in ("actions", "ocr_min_score", "image_dir")}
            if self.extra.get("image_dir"):
                self.extra["image_dir"] = absolute(self.extra["image_dir"])
            self.paint_color()
        finally:
            self.loading = False
        self.sync_easy_style()
        self.update_visibility()

    def paint_color(self):
        try:
            h = self.v_color.get()
            rgb = hex_to_rgb(h)
        except (ValueError, tk.TclError):
            return
        fg = "#000" if sum(rgb) > 380 else "#fff"
        for b in self.color_buttons:
            b.config(bg=h, fg=fg, activebackground=h)

    def pick_color(self):
        rgb, hx = colorchooser.askcolor(color=self.v_color.get(), title="Box colour")
        if hx:
            self.v_color.set(hx)

    # ---- rules files --------------------------------------------------------------------
    def load_rules(self, path: Path):
        path = Path(path)
        try:
            cfg = R.load_config(path)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Could not load rules", f"{path}\n\n{e}")
            return
        self.rules_path = path
        self.rules_base = path.parent
        self.apply_cfg(cfg, {})
        self.dirty = False
        self.update_title()
        self.v_status.set("Starter rules loaded. Add the names to hide in the Names tab, then Rules > Save rules."
                          if path == R.BUNDLED_RULES else f"Rules loaded: {path}")
        self.cfg_version += 1
        self.schedule_update()

    def load_rules_dialog(self):
        if not self.confirm_discard():
            return
        p = filedialog.askopenfilename(title="Load rules", initialdir=str(R.USER_DIR if R.USER_DIR.exists() else Path.home()),
                                       filetypes=[("YAML rules", "*.yaml *.yml"), ("All files", "*.*")])
        if p:
            self.load_rules(Path(p))

    def dump_rules(self, cfg: dict) -> str:
        out = {k: cfg[k] for k in ("action", "contact_action", "blur_strength", "box_color", "padding", "ocr_scale",
                                   "strict", "fuzzy", "detect", "terms", "patterns", "allow", "regions", "images")}
        out["actions"] = cfg.get("actions", {})
        out["ocr_min_score"] = cfg.get("ocr_min_score", 0.3)
        if cfg.get("image_dir"):
            out["image_dir"] = cfg["image_dir"]
        head = ("# redacteasy rules - saved from the GUI (comments are not kept).\n"
                "# Contains client names: keep this file OUT of git and cloud-synced folders.\n")
        return head + yaml.safe_dump(out, sort_keys=False, allow_unicode=True)

    def needs_save_as(self) -> bool:
        """The starter and demo rules live inside the app folder and are never overwritten."""
        return self.rules_path is None or in_app_dir(self.rules_path)

    def save_rules(self):
        if self.needs_save_as():
            return self.save_rules_as()
        return self.write_rules(self.rules_path)

    def save_rules_as(self):
        R.USER_DIR.mkdir(parents=True, exist_ok=True)
        p = filedialog.asksaveasfilename(title="Save rules", initialdir=str(R.USER_DIR), initialfile="rules.yaml",
                                         defaultextension=".yaml", filetypes=[("YAML rules", "*.yaml")])
        if p:
            return self.write_rules(Path(p))
        return False

    def write_rules(self, path: Path) -> bool:
        try:
            cfg = self.gather_cfg()
        except ValueError as e:
            messagebox.showerror("Rules problem", str(e))
            return False
        if in_app_dir(path):
            messagebox.showerror("Choose another folder", "Rules can't be saved inside the redacteasy app folder "
                                 "(it holds the starter and demo files, and your rules may name real clients).\n\n"
                                 f"Save them in {R.USER_DIR} instead.")
            return False
        sync = R.synced_folder(path)
        if sync and not messagebox.askyesno(
                "Cloud-synced folder", f"This path looks like it is inside a cloud-synced folder ('{sync}').\n\n"
                "Your rules contain client names, and they would upload.\n\nSave here anyway?", icon="warning"):
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.dump_rules(cfg), encoding="utf-8")
        self.rules_path, self.rules_base = path, path.parent
        self.dirty = False
        self.update_title()
        self.v_status.set(f"Rules saved: {path}")
        return True

    def confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        a = messagebox.askyesnocancel("Unsaved changes", "Save your changed rules first?")
        if a is None:
            return False
        return self.save_rules() if a else True

    def on_close(self):
        if self.confirm_discard():
            self.root.destroy()

    def update_title(self):
        name = self.rules_path.name if self.rules_path else "(no rules file)"
        self.root.title(f"redacteasy - {name}{' *' if self.dirty else ''}")

    # ---- images -------------------------------------------------------------------------
    def open_images(self):
        ps = filedialog.askopenfilenames(title="Open images", filetypes=[
            ("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        self.add_files(ps)

    def open_folder(self):
        d = filedialog.askdirectory(title="Open a folder of images")
        if d:
            self.add_files([d])

    def add_files(self, paths, auto: bool = True):
        docs = []
        for f in R.collect([str(p) for p in paths]):
            try:
                docs.append(Doc(f))
            except Exception as e:  # noqa: BLE001
                messagebox.showerror("Could not open", f"{f}\n\n{e}")
        self.add_docs(docs, auto)

    def add_docs(self, docs, auto: bool = True):
        """Add opened pictures. In Easy mode they are processed, saved and copied right away."""
        if not docs:
            return
        first = len(self.docs)
        for d in docs:
            self.docs.append(d)
            self.listbox.insert("end", d.path.name)
        if self.mode == "easy" and auto:
            self.easy_start(docs)
        else:
            self.select_index(first)

    def select_index(self, i: int):
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(i)
        self.listbox.see(i)
        self.on_select()

    def on_ctrl_v(self, _e):
        if isinstance(self.root.focus_get(), (tk.Text, tk.Entry, ttk.Entry)):
            return                                         # let text boxes paste text as usual
        self.paste_image()

    def paste_image(self):
        """Import whatever is on the clipboard: a screenshot (Win+Shift+S) or files copied in Explorer."""
        try:
            grabbed = ImageGrab.grabclipboard()
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Paste", f"Could not read the clipboard: {e}")
            return
        if isinstance(grabbed, Image.Image):
            self.add_docs([Doc("pasted-" + time.strftime("%Y%m%d-%H%M%S") + ".png", pil=grabbed)])
        elif isinstance(grabbed, list) and grabbed:
            self.add_files(grabbed)
        else:
            messagebox.showinfo("Paste", "There is no picture on the clipboard.\n\nTake a screenshot first "
                                "(Windows key + Shift + S), then press Paste.")

    def remove_doc(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        i = sel[0]
        self.listbox.delete(i)
        gone = self.docs.pop(i)
        if gone in self.easy_queue:
            self.easy_queue.remove(gone)
        if gone is self.easy_current:
            self.easy_current = None
        if gone is self.cur:
            self.cur = self.result = self.result_pil = None
            if self.docs:
                self.listbox.selection_set(min(i, len(self.docs) - 1))
                self.on_select()
            else:
                self.render()
        self.update_visibility()

    def on_select(self):
        sel = self.listbox.curselection()
        if not sel:
            return
        self.cur = self.docs[sel[0]]
        self.result = self.result_pil = None
        self.update_visibility()
        self.render()
        self.schedule_update(now=True)

    # ---- running the pipeline -----------------------------------------------------------
    def changed(self):
        if self.loading:
            return
        self.dirty = True
        self.update_title()
        self.cfg_version += 1
        if self.mode == "easy" and self.cur is not None and self.easy_current is None and self.v_easy_msg.get():
            self.v_easy_note.set("Settings changed. Press 'Save + copy again' to update the saved picture "
                                 "and the clipboard.")
        self.update_visibility()
        self.schedule_update()
        if self.mode == "easy":
            self.schedule_autosave()

    def schedule_update(self, now=False):
        if self.upd_id:
            self.root.after_cancel(self.upd_id)
        self.upd_id = self.root.after(0 if now else 350, self.start_job)

    def start_job(self):
        self.upd_id = None
        if not self.cur:
            return
        try:
            cfg = self.gather_cfg()
        except ValueError as e:
            self.v_status.set(f"Rules problem: {e}")
            return
        self.version += 1
        plan = None
        if (self.result and self.result_doc is self.cur and self.shown_cfg_version == self.cfg_version):
            plan = (self.result["rects"], self.result["acts"])    # only clicks/areas changed: skip detection
        job = {"v": self.version, "cv": self.cfg_version, "doc": self.cur, "cfg": cfg, "plan": plan,
               "excluded": list(self.cur.excluded), "manual": [list(m) for m in self.cur.manual]}
        self.progress.start(12)
        self.worker.q.put(job)

    def poll(self):
        try:
            while True:
                msg = self.res_q.get_nowait()
                kind = msg[0]
                if kind == "engine":
                    self.v_status.set("OCR ready. Open an image." if not self.docs else "OCR ready.")
                elif kind == "status":
                    self.v_status.set(msg[1])
                elif kind == "fatal":
                    messagebox.showerror("redacteasy", msg[1])
                elif kind == "error":
                    self.done_v = max(self.done_v, msg[2] if len(msg) > 2 else self.version)
                    self.stop_progress()
                    self.v_status.set(f"Error: {msg[1]}")
                    self.deferred.clear()
                    self.easy_queue.clear()
                    self.easy_current = None
                elif kind == "result":
                    self.done_v = max(self.done_v, msg[1]["v"])
                    self.stop_progress()
                    self.on_result(msg[1], msg[2])
                elif kind == "export_done":
                    self.exported = msg[1]
                    self.stop_progress()
        except queue.Empty:
            pass
        self.root.after(60, self.poll)

    def busy(self) -> bool:
        return self.done_v < self.version or self.exporting

    def stop_progress(self):
        if not self.busy():
            self.progress.stop()

    def on_result(self, job, out):
        if job["v"] != self.version or job["doc"] is not self.cur:
            return                                   # a newer job superseded this one
        self.result, self.result_doc, self.shown_cfg_version = out, job["doc"], job["cv"]
        self.result_pil = Image.fromarray(cv2.cvtColor(out["result"], cv2.COLOR_BGR2RGB))
        self.render()
        self.summary()
        self.run_deferred()
        if self.mode == "easy" and self.easy_current is job["doc"]:
            self.easy_finish(job["doc"])

    def summary(self):
        if not self.result:
            return
        n = len(self.result["rects"])
        skipped = sum(self.result["flags"])
        parts = [f"{n - skipped} area(s) covered"]
        if skipped:
            parts.append(f"{skipped} left visible by you")
        if self.cur.manual:
            parts.append(f"{len(self.cur.manual)} drawn by you")
        if self.result["n_low"]:
            parts.append(f"{self.result['n_low']} low-confidence text line(s) - look closely")
        self.v_status.set("  |  ".join(parts))

    # ---- preview -------------------------------------------------------------------------
    def current_zoom(self, w, h) -> float:
        z = self.v_zoom.get()
        if z != "Fit":
            return int(z.rstrip("%")) / 100
        cw, ch = max(self.canvas.winfo_width(), 50), max(self.canvas.winfo_height(), 50)
        return min((cw - 4) / w, (ch - 4) / h, 1.0)

    def refit(self):
        if self.v_zoom.get() != "Fit":
            return
        if self.fit_id:
            self.root.after_cancel(self.fit_id)
        self.fit_id = self.root.after(150, self.render)

    def render(self):
        c = self.canvas
        c.delete("all")
        doc = self.cur
        if not doc:
            easy = self.mode == "easy"
            c.create_text(40, 36, anchor="nw", fill="#ddd", font=("Segoe UI", 15, "bold"),
                          text="Open or paste a screenshot" if easy else "Open an image to begin")
            t = c.create_text(40, 76, anchor="nw", fill="#bbb", font=("Segoe UI", 11),
                              text=EASY_HELP if easy else QUICK_HELP, width=620)
            if not self.empty_btns:
                self.empty_btns = [ttk.Button(c, text="Open images...", command=self.open_images),
                                   ttk.Button(c, text="Paste screenshot", command=self.paste_image),
                                   ttk.Button(c, text="Try the demo", command=self.load_demo)]
            y = (c.bbox(t) or (0, 0, 0, 260))[3] + 24
            x = 40
            for b in self.empty_btns:
                c.create_window(x, y, anchor="nw", window=b)
                x += 150
            c.config(scrollregion=(0, 0, 10, 10))
            return
        review = self.v_view.get() == "review"
        if not review and self.mode == "easy" and (self.result_pil is None or self.result_doc is not doc):
            # never flash the unredacted picture while Easy mode is still working on it
            c.create_text(40, 40, anchor="nw", fill="#ddd", font=("Segoe UI", 14), text="Covering sensitive details...")
            c.config(scrollregion=(0, 0, 10, 10))
            return
        pil = doc.pil if (review or self.result_pil is None or self.result_doc is not doc) else self.result_pil
        w, h = pil.size
        z = self.current_zoom(w, h)
        disp = pil if abs(z - 1) < 1e-3 else pil.resize(
            (max(1, round(w * z)), max(1, round(h * z))), Image.LANCZOS if z < 1 else Image.BICUBIC)
        self.photo = ImageTk.PhotoImage(disp)
        c.create_image(0, 0, anchor="nw", image=self.photo)
        c.config(scrollregion=(0, 0, disp.width, disp.height))
        self.zoom_cur = z
        if review:
            self.draw_overlays()

    def refresh_flags(self):
        if self.result and self.result_doc is self.cur:
            ex = self.cur.excluded
            self.result["flags"] = [any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for x, y in ex)
                                    for r in self.result["rects"]]

    def draw_overlays(self):
        c, z, doc = self.canvas, self.zoom_cur, self.cur
        if self.result and self.result_doc is doc:
            for r, f in zip(self.result["rects"], self.result["flags"]):
                x0, y0, x1, y1 = (v * z for v in r[:4])
                if f:
                    c.create_rectangle(x0, y0, x1, y1, outline=GREY, dash=(4, 3), width=1)
                else:
                    c.create_rectangle(x0, y0, x1, y1, outline=PINK, width=2, fill=PINK, stipple="gray25")
        for m in doc.manual:
            x0, y0, x1, y1 = (v * z for v in m)
            c.create_rectangle(x0, y0, x1, y1, outline=BLUE, width=2, fill=BLUE, stipple="gray25")

    # ---- mouse ---------------------------------------------------------------------------
    def to_img(self, e):
        z = self.zoom_cur or 1
        return self.canvas.canvasx(e.x) / z, self.canvas.canvasy(e.y) / z

    def area_at(self, x, y):
        doc = self.cur
        if not doc:
            return None
        for i in range(len(doc.manual) - 1, -1, -1):
            m = doc.manual[i]
            if m[0] <= x <= m[2] and m[1] <= y <= m[3]:
                return ("manual", i)
        if self.result and self.result_doc is doc:
            for i, r in enumerate(self.result["rects"]):
                if r[0] <= x <= r[2] and r[1] <= y <= r[3]:
                    return ("auto", i)
        return None

    def on_press(self, e):
        self.canvas.focus_set()
        if self.v_view.get() != "review" or not self.cur:
            return
        self.drag = {"x": self.canvas.canvasx(e.x), "y": self.canvas.canvasy(e.y), "item": None, "moved": False}

    def on_drag(self, e):
        d = self.drag
        if not d:
            return
        x, y = self.canvas.canvasx(e.x), self.canvas.canvasy(e.y)
        if abs(x - d["x"]) + abs(y - d["y"]) > 6:
            d["moved"] = True
        if d["moved"]:
            if d["item"]:
                self.canvas.delete(d["item"])
            d["item"] = self.canvas.create_rectangle(d["x"], d["y"], x, y, outline=BLUE, width=2, dash=(5, 3))

    def on_release(self, e):
        d, self.drag = self.drag, None
        if not d or not self.cur:
            return
        z = self.zoom_cur or 1
        if d["moved"]:
            if d["item"]:
                self.canvas.delete(d["item"])
            x0, x1 = sorted((d["x"] / z, self.canvas.canvasx(e.x) / z))
            y0, y1 = sorted((d["y"] / z, self.canvas.canvasy(e.y) / z))
            H, W = self.cur.img.shape[:2]
            x0, y0, x1, y1 = max(0, int(x0)), max(0, int(y0)), min(W, int(x1)), min(H, int(y1))
            if x1 - x0 >= 6 and y1 - y0 >= 6:
                self.cur.manual.append([x0, y0, x1, y1])
                self.after_click_change()
            return
        x, y = self.to_img(e)
        hit = self.area_at(x, y)
        if hit and hit[0] == "auto":
            r = self.result["rects"][hit[1]]
            ex = self.cur.excluded
            inside = [p for p in ex if r[0] <= p[0] <= r[2] and r[1] <= p[1] <= r[3]]
            if inside:
                self.cur.excluded = [p for p in ex if p not in inside]       # cover it again
            else:
                self.cur.excluded.append((x, y))                              # leave it visible
            self.after_click_change()

    def on_right(self, e):
        if self.v_view.get() != "review":
            return
        x, y = self.to_img(e)
        hit = self.area_at(x, y)
        if hit and hit[0] == "manual":
            del self.cur.manual[hit[1]]
            self.after_click_change()

    def after_click_change(self):
        self.refresh_flags()
        self.update_visibility()
        self.render()
        self.summary()
        self.schedule_update(now=True)

    def on_hover(self, e):
        if self.v_view.get() != "review" or not self.cur or self.busy():
            return
        x, y = self.to_img(e)
        hit = self.area_at(x, y)
        if not hit:
            return
        if hit[0] == "manual":
            self.v_status.set("Your own area  |  right-click to remove")
        else:
            i = hit[1]
            rules = sorted({r.split(":")[0] if not r.startswith("term:") else r for r in self.result["rects"][i][4]})
            state = "LEFT VISIBLE (click to cover again)" if self.result["flags"][i] else \
                f"{self.result['acts'][i]} (click to leave visible)"
            self.v_status.set(f"{', '.join(rules)}  |  {state}")

    def on_wheel(self, e):
        step = -1 if e.delta > 0 else 1
        if e.state & 0x4:                              # Ctrl: zoom
            vals = [z for z in ZOOMS if z != "Fit"]
            cur = self.v_zoom.get()
            if cur == "Fit":
                cur = f"{round(self.zoom_cur * 100)}%"
                cur = min(vals, key=lambda v: abs(int(v[:-1]) - int(cur[:-1])))
            i = max(0, min(len(vals) - 1, vals.index(cur) - step))
            self.v_zoom.set(vals[i])
            self.render()
        elif e.state & 0x1:
            self.canvas.xview_scroll(step * 3, "units")
        else:
            self.canvas.yview_scroll(step * 3, "units")

    def reset_clicks(self):
        if self.cur:
            self.cur.excluded = []
            self.after_click_change()

    def clear_manual(self):
        if self.cur:
            self.cur.manual = []
            self.after_click_change()

    # ---- areas + logos ---------------------------------------------------------------------
    def areas_from_manual(self):
        if not self.cur or not self.cur.manual:
            messagebox.showinfo("Areas", "Drag on the image first to draw the areas you want, then use this.")
            return
        H, W = self.cur.img.shape[:2]
        rows = [f"{x0 / W:.4f} {y0 / H:.4f} {(x1 - x0) / W:.4f} {(y1 - y0) / H:.4f} drawn" for x0, y0, x1, y1 in self.cur.manual]
        cur = self.t_regions.get("1.0", "end").strip()
        self.t_regions.delete("1.0", "end")
        self.t_regions.insert("1.0", (cur + "\n" if cur else "") + "\n".join(rows))
        self.cur.manual = []
        self.after_click_change()

    def refresh_logos(self):
        self.logo_list.delete(0, "end")
        for it in self.logos:
            self.logo_list.insert("end", f"{Path(it['path']).name}   ({it['threshold']:.2f})")

    def add_logo(self):
        ps = filedialog.askopenfilenames(title="Pick logo image(s)", filetypes=[
            ("Images", "*.png *.jpg *.jpeg *.webp *.bmp"), ("All files", "*.*")])
        for p in ps:
            self.logos.append({"path": str(Path(p).resolve()), "threshold": 0.8})
        if ps:
            self.refresh_logos()
            self.changed()

    def remove_logo(self):
        sel = self.logo_list.curselection()
        if sel:
            del self.logos[sel[0]]
            self.refresh_logos()
            self.changed()

    def on_logo_select(self):
        sel = self.logo_list.curselection()
        if sel:
            self.v_logo_thr.set(self.logos[sel[0]]["threshold"])

    def on_logo_thr(self):
        sel = self.logo_list.curselection()
        if not sel:
            return
        try:
            self.logos[sel[0]]["threshold"] = round(float(self.v_logo_thr.get()), 2)
        except (ValueError, tk.TclError):
            return
        self.refresh_logos()
        self.logo_list.selection_set(sel[0])
        self.changed()

    # ---- demo + folders ---------------------------------------------------------------------
    def load_demo(self):
        demo, rules = R.APP_DIR / "samples" / "kanban.png", R.APP_DIR / "samples" / "sample_rules.yaml"
        if not demo.exists() or not rules.exists():
            messagebox.showinfo("Demo", "The demo files were not found next to the app.")
            return
        if not self.confirm_discard():
            return
        self.load_rules(rules)
        self.add_files([str(demo)], auto=False)
        self.v_status.set("Demo: a made-up board with fictional clients. Try clicking a pink area, or switch to Result.")

    def open_folder_in_explorer(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(folder))                         # Windows
        except AttributeError:
            messagebox.showinfo("Folder", str(folder))

    # ---- finishing a picture, clipboard ------------------------------------------------------
    def ready(self) -> bool:
        """True when the picture on screen is finished and matches the current settings."""
        return (self.cur is not None and self.result is not None and self.result_doc is self.cur
                and not self.busy() and self.upd_id is None)

    def when_ready(self, fn):
        if self.ready():
            fn()
        else:
            self.deferred.append(fn)
            self.v_status.set("Finishing the picture first...")

    def run_deferred(self):
        while self.deferred and self.ready():
            self.deferred.pop(0)()

    def copy_result(self):
        if not self.cur:
            messagebox.showinfo("Copy to clipboard", "Open an image first.")
            return
        self.when_ready(self._copy_now)

    def _copy_now(self):
        try:
            copy_image_to_clipboard(self.result_pil)
        except RuntimeError as e:
            messagebox.showerror("Could not copy", str(e))
            return
        self.v_status.set("Copied to the clipboard. Paste it into a chat, email or document.")

    # ---- export -------------------------------------------------------------------------
    def set_out_dir(self):
        d = filedialog.askdirectory(title="Output folder", initialdir=str(self.out_dir if self.out_dir.exists() else Path.home()))
        if d:
            self.out_dir = Path(d)
            self.update_visibility()
            self.v_status.set(f"Output folder: {self.out_dir}")

    def check_out_dir(self) -> bool:
        sync = R.synced_folder(self.out_dir)
        if not sync or str(self.out_dir) in self.synced_ok:
            return True
        ok = messagebox.askyesno(
            "Cloud-synced folder", f"The output folder ({self.out_dir}) looks cloud-synced ('{sync}'). "
            "The saved pictures would upload.\n\nSave here anyway?", icon="warning")
        if ok:
            self.synced_ok.add(str(self.out_dir))
        return ok

    def target_for(self, doc: Doc) -> Path:
        return self.out_dir / f"{doc.path.stem}_redacted.png"

    def ask_conflict(self, path: Path, batch: bool) -> str:
        return ConflictDialog(self.root, path, batch).show()

    def resolve_target(self, path: Path, batch: bool = False, claimed=()):
        """The file to write, after asking what to do if one with that name already exists.
        Returns None to skip this picture and raises Cancelled to stop. It never renames anything by itself."""
        if self.conflict_all:
            return path
        while path.exists() or path in claimed:
            choice = self.ask_conflict(path, batch)
            if choice == "replace":
                return path
            if choice == "replace_all":
                self.conflict_all = True
                return path
            if choice == "skip":
                return None
            if choice == "rename":
                p = filedialog.asksaveasfilename(
                    title="Save picture as", initialdir=str(path.parent), initialfile=path.name,
                    defaultextension=".png", filetypes=[("PNG picture", "*.png")])
                if p:
                    return Path(p)
                continue                                   # dialog closed without a name: ask again
            raise Cancelled()
        return path

    @staticmethod
    def save_png(img: Image.Image, path: Path) -> None:
        """Write a PNG without ever leaving a half-written file. Re-encoding from pixels drops all metadata."""
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        try:
            img.save(tmp, format="PNG")
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass

    def export_current(self):
        if not self.cur:
            return
        self.when_ready(self._export_current_now)

    def _export_current_now(self):
        if not self.check_out_dir():
            return
        self.conflict_all = False
        try:
            target = self.resolve_target(self.target_for(self.cur))
        except Cancelled:
            self.v_status.set("Export cancelled. Nothing was changed.")
            return
        if target is None:
            return
        try:
            self.save_png(self.result_pil, target)
        except OSError as e:
            messagebox.showerror("Could not save", f"{target}\n\n{e}\n\nIs the file open in another program?")
            return
        self.exported = [target]
        self.v_status.set(f"Saved: {target}")

    def export_all(self):
        if not self.docs:
            return
        try:
            cfg = self.gather_cfg()
        except ValueError as e:
            messagebox.showerror("Rules problem", str(e))
            return
        if not self.check_out_dir():
            return
        self.conflict_all = False
        targets, claimed = [], set()
        try:
            for d in self.docs:                            # ask about every clash BEFORE doing any work
                t = self.resolve_target(self.target_for(d), batch=len(self.docs) > 1, claimed=claimed)
                if t is not None:
                    targets.append((d, t))
                    claimed.add(t)
        except Cancelled:
            self.v_status.set("Export cancelled. Nothing was changed.")
            return
        if not targets:
            self.v_status.set("Nothing exported.")
            return
        self.exporting = True
        self.progress.start(12)
        threading.Thread(target=self._export_work, args=(targets, cfg), daemon=True).start()

    def _export_work(self, targets, cfg):
        done = []
        try:
            for i, (d, target) in enumerate(targets, 1):
                self.res_q.put(("status", f"Exporting {i}/{len(targets)}: {d.path.name}"))
                with self.worker.lock:
                    out = compute(self.worker.engine, d, cfg, list(d.excluded), [list(m) for m in d.manual])
                self.save_png(Image.fromarray(cv2.cvtColor(out["result"], cv2.COLOR_BGR2RGB)), target)
                done.append(target)
            self.res_q.put(("status", f"Exported {len(done)} image(s) to {self.out_dir}"))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.res_q.put(("error", f"Export failed: {e}"))
        finally:
            self.exporting = False
            self.res_q.put(("export_done", done))

    # ---- Easy mode ----------------------------------------------------------------------
    def set_text(self, widget, text: str):
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.edit_modified(False)

    def mirror_terms(self):
        """Keep the Easy and Advanced 'Names' boxes showing the same thing."""
        self._mirroring = True
        try:
            self.set_text(self.t_terms_easy, self.t_terms.get("1.0", "end-1c"))
        finally:
            self._mirroring = False

    def adv_terms_edited(self):
        if not self._mirroring:
            self.mirror_terms()

    def easy_terms_edited(self):
        if self._mirroring:
            return
        self._mirroring = True
        try:
            self.set_text(self.t_terms, self.t_terms_easy.get("1.0", "end-1c"))
        finally:
            self._mirroring = False
        self.changed()

    def easy_start(self, docs):
        if not self.easy_queue and self.easy_current is None:
            self.conflict_all = False
            self.easy_done = self.easy_total = 0
        self.easy_total += len(docs)
        self.easy_queue.extend(docs)
        if self.easy_current is None:
            self.easy_next()

    def easy_next(self):
        if not self.easy_queue:
            self.easy_current = None
            return
        doc = self.easy_queue.pop(0)
        self.easy_current = doc
        self.v_status.set(f"Covering sensitive details in {doc.path.name}...")
        self.select_index(self.docs.index(doc))

    def easy_apply(self, doc: Doc, batch: bool = False):
        """Save and/or copy the finished picture, as chosen. -> (messages, cancelled)"""
        msgs = []
        pil = self.result_pil
        if self.v_easy_save.get():
            if not self.check_out_dir():
                msgs.append("Not saved: you declined the cloud-synced folder.")
            else:
                try:
                    target = self.resolve_target(self.target_for(doc), batch)
                except Cancelled:
                    return ["Cancelled. Nothing was changed."], True
                if target is None:
                    msgs.append("Not saved (skipped).")
                else:
                    try:
                        self.save_png(pil, target)
                        self.exported.append(target)
                        msgs.append(f"Saved: {target}")
                    except OSError as e:
                        msgs.append(f"Could not save: {e}  (is the file open in another program?)")
        if self.v_easy_copy.get():
            try:
                copy_image_to_clipboard(pil)
                msgs.append("Copied to the clipboard.")
            except RuntimeError as e:
                msgs.append(f"Not copied: {e}")
        if not msgs:
            msgs.append("Nothing to do: both 'Save a picture' and 'Copy' are switched off.")
        return msgs, False

    def easy_finish(self, doc: Doc):
        self.easy_current = None
        msgs, cancelled = self.easy_apply(doc, batch=self.easy_total > 1)
        self.easy_done += 1
        head = f"({self.easy_done} of {self.easy_total})  {doc.path.name}\n" if self.easy_total > 1 else ""
        self.v_easy_msg.set(head + "\n".join(msgs))
        self.v_easy_note.set("")
        self.v_status.set("  |  ".join(msgs))
        if cancelled:
            self.easy_queue.clear()
            return
        self.easy_next()

    def easy_redo(self):
        if not self.cur:
            return

        def go():
            self.conflict_all = False
            msgs, _ = self.easy_apply(self.cur)
            self.v_easy_msg.set("\n".join(msgs))
            self.v_easy_note.set("")
            self.v_status.set("  |  ".join(msgs))
        self.when_ready(go)

    def easy_adjust(self):
        self.set_mode("advanced")
        self.v_view.set("review")
        self.render()

    def schedule_autosave(self):
        if self.autosave_id:
            self.root.after_cancel(self.autosave_id)
        self.autosave_id = self.root.after(1500, self.autosave)

    def autosave(self):
        """Easy mode has no Save button: keep the names in ~/.redacteasy/rules.yaml automatically.
        Only ever the user's own rules file; never the demo, and never a rules file chosen with -c."""
        self.autosave_id = None
        if self.mode != "easy" or not self.dirty:
            return
        target = self.user_dir / "rules.yaml"
        p = self.rules_path
        if not (p is None or p == R.BUNDLED_RULES or p == target):
            return
        if p != target and target.exists():
            self.v_status.set("Not saved automatically: a rules.yaml already exists. Use Rules > Save rules.")
            return
        if R.synced_folder(target):
            return
        try:
            cfg = self.gather_cfg()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(self.dump_rules(cfg), encoding="utf-8")
        except (ValueError, OSError):
            return
        self.rules_path, self.rules_base = target, target.parent
        self.dirty = False
        self.update_title()

    # ---- helpers used by the self-test ------------------------------------------------------
    def idle(self) -> bool:
        return (not self.busy() and self.upd_id is None and self.worker.engine is not None
                and not self.easy_queue and self.easy_current is None and not self.deferred
                and (self.cur is None or (self.result is not None and self.result_doc is self.cur)))


# --------------------------------------------------------------------------- self-test

def selftest(app: App, outdir: Path, image: str):
    """Drives the real GUI end to end and screenshots it. Used to verify the GUI without a human.
    It borrows the Windows clipboard while it runs and puts the text that was on it back at the end."""
    import shutil
    from PIL import ImageChops
    root = app.root
    outdir.mkdir(parents=True, exist_ok=True)
    log = []
    stem = Path(image).stem

    def check(cond, msg):
        log.append(("PASS" if cond else "FAIL") + "  " + msg)
        print(log[-1], flush=True)

    def grab(name):
        root.update()
        x, y, w, h = root.winfo_rootx(), root.winfo_rooty(), root.winfo_width(), root.winfo_height()
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(outdir / name)

    def click(ix, iy, button="<ButtonPress-1>", rel="<ButtonRelease-1>"):
        z = app.zoom_cur
        app.canvas.event_generate("<Motion>", x=int(ix * z), y=int(iy * z))
        app.canvas.event_generate(button, x=int(ix * z), y=int(iy * z))
        if rel:
            app.canvas.event_generate(rel, x=int(ix * z), y=int(iy * z))

    def drag(x0, y0, x1, y1):
        z = app.zoom_cur
        app.canvas.event_generate("<ButtonPress-1>", x=int(x0 * z), y=int(y0 * z))
        for t in (0.3, 0.6, 1.0):
            app.canvas.event_generate("<B1-Motion>", x=int((x0 + (x1 - x0) * t) * z), y=int((y0 + (y1 - y0) * t) * z))
        app.canvas.event_generate("<ButtonRelease-1>", x=int(x1 * z), y=int(y1 * z))

    def shown(w) -> bool:
        return w.winfo_manager() != ""

    def same_pixels(a, b) -> bool:
        return (isinstance(a, Image.Image) and isinstance(b, Image.Image) and a.size == b.size
                and ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox() is None)

    def answer(choice, asked):
        def f(path, batch):
            asked.append((path.name, batch))
            return choice
        return f

    try:
        saved_clip = root.clipboard_get()
    except tk.TclError:
        saved_clip = None
    state = {"i": 0, "t": 0, "hold": 0.0}
    first, ctx = {}, {}

    # ---- modes + first run -------------------------------------------------------------------
    def s1():
        check(app.mode == "easy", "a first-time user starts in Easy mode")
        check(app.cur is None and app.needs_save_as(), "starts empty on rules that can never be overwritten")
        check(shown(app.easy_panel) and not shown(app.adv_panel), "Easy mode shows the Easy panel and hides the Advanced one")
        check(in_app_dir(R.APP_DIR / "samples" / "x.yaml") and not in_app_dir(outdir / "x.yaml"),
              "rules may not be saved inside the app folder, but may be saved elsewhere")
        grab("0_easy_empty.png")
        app.set_mode("advanced")
        check(shown(app.adv_panel) and not shown(app.easy_panel) and shown(app.adv_bar),
              "Advanced mode shows the full settings and toolbar")
        check(json.loads(app.prefs_path.read_text(encoding="utf-8"))["mode"] == "advanced", "the chosen mode is remembered")
        app.load_demo()
        check(app.cur is not None and app.cur.path.name == "kanban.png" and app.rules_path.name == "sample_rules.yaml"
              and app.needs_save_as(), "Help > Try the demo opens the sample board with the demo rules")

    # ---- the Advanced mode behaviours from before -------------------------------------------------
    def s2():
        check(app.result is not None and len(app.result["rects"]) > 0, f"detected {len(app.result['rects'])} areas on the image")
        check("area" in app.v_status.get(), "status bar summarises: " + app.v_status.get())
        first["n"] = sum(1 for f in app.result["flags"] if not f)
        grab("1_review.png")
        app.v_view.set("result"); app.render()

    def s3():
        grab("2_result.png")
        app.v_view.set("review"); app.render()
        app.v_contact.set("box"); app.v_color.set("#1e90ff"); app.v_blur.set(0.9)

    def s4():
        check(app.dirty, "changing a setting marks the rules as modified (title has *): " + root.title())
        app.v_view.set("result"); app.render()

    def s5():
        grab("3_custom_look.png")
        styles = set(app.result["acts"])
        check("box" in styles and "blur" in styles, f"per-category styles in effect: {sorted(styles)}")
        app.v_view.set("review"); app.render()

    def s6():
        r = app.result["rects"][0]
        click((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
        check(len(app.cur.excluded) == 1 and app.result["flags"][0], "click on a detected area leaves it visible")
        check(shown(app.btn_reset_clicks), "...which reveals the 'Reset my clicks' button")

    def s7():
        n = sum(1 for f in app.result["flags"] if not f)
        check(n == first["n"] - 1, f"covered areas {first['n']} -> {n} after the click")
        drag(60, 600, 220, 640)

    def s8():
        check(len(app.cur.manual) == 1, "dragging adds a manual area")
        check(shown(app.btn_areas) and shown(app.btn_clear_manual),
              "...which reveals 'Clear my areas' and 'Add my drawn areas'")
        grab("4_clicked_and_drawn.png")
        r = app.result["rects"][0]
        click((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)             # cover it again
        m = app.cur.manual[0]
        click((m[0] + m[2]) / 2, (m[1] + m[3]) / 2, button="<Button-3>", rel=None)

    def s9():
        check(len(app.cur.excluded) == 0 and len(app.cur.manual) == 0, "second click re-covers; right-click removes my area")
        check(not shown(app.btn_areas) and not shown(app.btn_clear_manual) and not shown(app.btn_reset_clicks),
              "...and those three buttons disappear again, since nothing applies")
        app.v_status.set("")
        app.t_patterns.insert("end", "\n([unclosed")                  # bad regex must not crash anything

    def s10():
        check("Rules problem" in app.v_status.get(), "bad regex shows a message instead of crashing: " + app.v_status.get())
        app.t_patterns.delete("1.0", "end")
        app.t_patterns.insert("1.0", "INV-\\d{4,}\nClient:.* => line")

    def s11():
        app.out_dir = outdir
        app.export_current()

    def s12():
        files = sorted(outdir.glob("*_redacted*.png"))
        check(bool(files), f"export wrote {[f.name for f in files]}")
        if files:
            im = Image.open(files[0])
            check(im.size == app.cur.pil.size and not im.info.get("exif"), f"exported image {im.size}, no metadata")
        rules_out = outdir / "saved_rules.yaml"
        check(app.write_rules(rules_out), "rules saved")
        before = app.gather_cfg()
        app.load_rules(rules_out)
        after = app.gather_cfg()
        keys = ["action", "contact_action", "blur_strength", "box_color", "padding", "ocr_scale", "strict", "fuzzy",
                "detect", "terms", "patterns", "allow", "regions", "images"]
        check(all(before[k] == after[k] for k in keys), "save -> load round-trips every setting")

    # ---- NEW: only the options that apply are shown ---------------------------------------------------
    def v1():
        app.nb.select(0)
        app.v_action.set("blur"); app.v_contact.set("blur"); root.update()
        check(shown(app.opts["blur"]) and not shown(app.opts["color"]), "blur chosen: blur strength shown, box colour hidden")
        grab("7_advanced_blur_only.png")
        app.v_contact.set("box"); root.update()
        check(shown(app.opts["blur"]) and shown(app.opts["color"]), "blur for names + box for contacts: both shown")
        app.v_action.set("box"); root.update()
        check(not shown(app.opts["blur"]) and shown(app.opts["color"]), "only box chosen: colour shown, blur strength hidden")
        app.v_action.set("pixelate"); app.v_contact.set("pixelate"); root.update()
        check(not shown(app.opts["blur"]) and not shown(app.opts["color"]), "only pixelate chosen: neither is shown")
        app.v_action.set("blur"); app.v_contact.set("blur"); root.update()
        app.t_terms.delete("1.0", "end"); root.update()
        check(not shown(app.opt_fuzzy), "no names yet: 'name typo tolerance' is hidden")
        app.t_terms.insert("1.0", "Acme"); root.update()
        check(shown(app.opt_fuzzy), "a name typed: 'name typo tolerance' appears")
        check(shown(app.logo_thr_frame), "a logo is loaded: its match threshold is shown")
        app.logos.clear(); app.refresh_logos(); app.changed()
        check(not shown(app.logo_thr_frame), "no logos: the match threshold is hidden")

    # ---- NEW: copy to clipboard ------------------------------------------------------------------
    def v2():
        app.v_view.set("result"); app.render()
        app.copy_result()
        check(same_pixels(ImageGrab.grabclipboard(), app.result_pil),
              "Copy to clipboard puts the finished picture on the Windows clipboard (pixel-exact)")

    # ---- NEW: replace / rename instead of auto-numbering -------------------------------------------------
    def v3():
        out = outdir / "conflict"
        out.mkdir(exist_ok=True)
        app.out_dir = out
        target = out / f"{app.cur.path.stem}_redacted.png"
        target.write_bytes(b"OLD")
        asked = []
        app.ask_conflict = answer("cancel", asked)
        app.export_current()
        check(len(asked) == 1 and target.read_bytes() == b"OLD", "a name clash asks first; Cancel leaves the old file untouched")
        app.ask_conflict = answer("replace", asked)
        app.export_current()
        check(len(asked) == 2 and target.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "Replace overwrites the existing file")
        mine = out / "my_own_name.png"
        real = filedialog.asksaveasfilename
        filedialog.asksaveasfilename = lambda **kw: str(mine)
        app.ask_conflict = answer("rename", asked)
        app.export_current()
        filedialog.asksaveasfilename = real
        check(mine.exists() and mine.read_bytes()[:4] == b"\x89PNG", "Save with a different name writes exactly the name you chose")
        names = sorted(p.name for p in out.iterdir())
        check(names == sorted([target.name, mine.name]), f"no auto-numbered files are ever created: {names}")

    def v4():
        out = outdir / "batch"
        out.mkdir(exist_ok=True)
        app.out_dir = out
        second_dir = outdir / "second"
        second_dir.mkdir(exist_ok=True)
        second = second_dir / Path(image).name
        shutil.copy(image, second)
        app.add_files([str(second)], auto=False)               # same file name -> same target inside one batch
        ctx["asked"] = []
        app.ask_conflict = answer("skip", ctx["asked"])
        ctx["out"] = out
        app.export_all()

    def v5():
        files = sorted(p.name for p in ctx["out"].glob("*.png"))
        check(len(ctx["asked"]) == 1 and ctx["asked"][0][1] is True,
              "two pictures with the same name in one batch: asked once, with batch options")
        check(files == [f"{stem}_redacted.png"], f"'Skip this one' kept exactly one of them: {files}")

    # ---- NEW: Easy mode ------------------------------------------------------------------------------
    def e1():
        while app.docs:
            app.listbox.selection_clear(0, "end")
            app.listbox.selection_set(0)
            app.remove_doc()
        app.__dict__.pop("ask_conflict", None)                 # back to the real dialog
        app.load_rules(R.BUNDLED_RULES)                        # starter rules: auto-save is allowed
        app.set_mode("easy")
        app.out_dir = outdir / "easy"
        check(shown(app.easy_panel) and not shown(app.adv_panel) and not shown(app.adv_bar),
              "back in Easy mode: only the Easy panel is shown")
        check(app.v_view.get() == "result", "Easy mode always shows the finished picture, never the original")
        app.t_terms_easy.insert("1.0", "Acme Corp\nGlobex"); root.update()
        check(lines_of(app.t_terms.get("1.0", "end")) == ["Acme Corp", "Globex"],
              "names typed in Easy are the same names Advanced uses")
        state["hold"] = time.time() + 2.4                      # let the automatic save fire

    def e2():
        saved = app.user_dir / "rules.yaml"
        check(saved.exists() and "Acme Corp" in saved.read_text(encoding="utf-8"),
              "Easy mode saved the names automatically (there is no Save button)")
        check(app.rules_path == saved and not app.dirty, "...into the user's own rules file")
        app.add_files([image])

    def e3():
        target = app.out_dir / f"{stem}_redacted.png"
        check(target.exists(), "import in Easy mode saved the picture automatically")
        png = Image.open(target)
        check(same_pixels(ImageGrab.grabclipboard(), png), "...and copied the very same picture to the clipboard")
        msg = app.v_easy_msg.get()
        check("Saved" in msg and "Copied" in msg, "the Easy panel says what happened: " + msg.replace("\n", " / ")[-70:])
        check(len(list(app.out_dir.glob("*.png"))) == 1, "exactly one file in the output folder")
        grab("8_easy_mode_done.png")
        ctx["asked"] = []
        app.ask_conflict = answer("replace", ctx["asked"])
        ctx["target"] = target
        app.add_files([image])                                 # same picture again

    def e4():
        check(len(ctx["asked"]) == 1 and ctx["asked"][0][1] is False,
              "importing the same picture again asks before touching the saved one")
        app.ask_conflict = answer("cancel", ctx["asked"])
        ctx["mtime"] = ctx["target"].stat().st_mtime_ns
        app.add_files([image])

    def e5():
        check(ctx["target"].stat().st_mtime_ns == ctx["mtime"] and "Cancelled" in app.v_easy_msg.get(),
              "Cancel in Easy mode changes nothing")
        copy_image_to_clipboard(Image.open(image).convert("RGB").crop((0, 0, 600, 300)))
        app.ask_conflict = answer("replace", ctx["asked"])
        app.paste_image()

    def e6():
        pasted = sorted(p.name for p in app.out_dir.glob("pasted-*_redacted.png"))
        check(len(pasted) == 1, f"Paste imported the clipboard screenshot and Easy mode saved it: {pasted}")
        check(any(d.path.name.startswith("pasted-") for d in app.docs), "...and it appears in the image list")
        app.v_easy_style.set("box"); root.update()
        check(app.v_action.get() == "box" and app.v_contact.get() == "box" and shown(app.easy_color_row),
              "Easy 'Solid box' sets both styles and reveals the colour")
        app.v_easy_style.set("blur"); root.update()
        check(app.v_action.get() == "blur" and not shown(app.easy_color_row), "Easy 'Blur' hides the colour again")
        app.v_action.set("pixelate"); root.update()
        check(app.v_easy_style.get() == "mixed" and shown(app.easy_mixed), "a custom Advanced style shows as 'Custom' in Easy")
        app.v_action.set("blur"); root.update()
        check(app.v_easy_note.get() != "", "changing a setting after a result prompts 'Save + copy again'")

    def e7():
        app.easy_adjust()
        check(app.mode == "advanced" and app.v_view.get() == "review" and shown(app.adv_panel) and not shown(app.easy_panel),
              "'Adjust in Advanced mode' switches over and shows the review view")
        check(json.loads(app.prefs_path.read_text(encoding="utf-8"))["mode"] == "advanced", "...and remembers it")

    def done():
        grab("9_final.png")
        root.clipboard_clear()
        if saved_clip:
            root.clipboard_append(saved_clip)                   # leave the user's clipboard text as we found it
        n_fail = sum(1 for l in log if l.startswith("FAIL"))
        print(f"SELFTEST {'OK' if not n_fail else 'FAILED'}: {len(log) - n_fail}/{len(log)} checks passed", flush=True)
        root.after(100, root.destroy)

    steps = [s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, s12, v1, v2, v3, v4, v5, e1, e2, e3, e4, e5, e6, e7, done]

    def tick():
        state["t"] += 1
        if state["t"] > 900:
            print("SELFTEST TIMEOUT at step", state["i"] + 1, flush=True)
            root.destroy()
            return
        if time.time() < state["hold"]:
            root.after(250, tick)
            return
        if state["i"] < len(steps) and app.idle() and not app.exporting:
            try:
                steps[state["i"]]()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                check(False, f"step {state['i'] + 1} ({steps[state['i']].__name__}) crashed")
            state["i"] += 1
            root.after(500, tick)
            return
        root.after(250, tick)

    root.after(1500, tick)


# --------------------------------------------------------------------------- entry point

def main(argv=None) -> int:
    try:                                   # crisp text on high-DPI Windows screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(prog="redacteasy-gui", description="redacteasy with a settings panel and live preview.")
    ap.add_argument("inputs", nargs="*", help="images and/or folders to open")
    ap.add_argument("-c", "--config", type=Path, help="rules file to load (default: same as the command line)")
    ap.add_argument("--selftest", metavar="OUTDIR", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    root = tk.Tk()
    try:
        if args.selftest and not args.inputs:
            print("--selftest needs an image to open", file=sys.stderr)
            return 2
        app = App(root, [] if args.selftest else args.inputs, args.config or R.default_rules(),
                  user_dir=(Path(args.selftest) / "user") if args.selftest else None)
        if args.selftest:
            selftest(app, Path(args.selftest), args.inputs[0])
        root.mainloop()
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        try:
            messagebox.showerror("redacteasy", f"{type(e).__name__}: {e}")
        except Exception:  # noqa: BLE001
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
