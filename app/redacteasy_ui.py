"""redacteasy look and feel: a mobile-style UI built with CustomTkinter.

Two things live here:
  * the small reusable widgets (cards, an iOS-style switch, collapsible sections, a popover menu, a status chip);
  * `UI`, a mixin that builds the Easy (phone-shaped) and Advanced (two-pane) screens.

It only creates widgets. All behaviour (OCR, rules, saving, the Easy flow) stays in redacteasy_gui.App,
which mixes this class in and supplies the handlers and variables used below.
"""
from __future__ import annotations

import ctypes
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

ASSETS = Path(__file__).resolve().parent / "assets"

# ---- palette (taken from the logo: navy + pink) ------------------------------------------------------
BG, CARD, BORDER = "#F3F4F8", "#FFFFFF", "#E7E9F0"
NAVY, MUTED, PINK, PINK_D, PINK_SOFT = "#1C2535", "#6B7280", "#FF2D78", "#E5206A", "#FFE3EC"
TRACK, FIELD, HOVER = "#D9DCE6", "#F6F7FB", "#EEF0F6"
GREEN, GREEN_SOFT = "#15803D", "#DCF5E4"
AMBER, AMBER_SOFT = "#B45309", "#FFF1D6"
RED, RED_SOFT = "#B91C1C", "#FDE4E4"
SEG_TRACK = "#E4E6EE"

_FAMILY = None


def family() -> str:
    """The nicest UI font this PC has (Windows 11's variable font, else Segoe UI)."""
    global _FAMILY
    if _FAMILY is None:
        have = set(tkfont.families())
        _FAMILY = next((f for f in ("Segoe UI Variable Text", "Segoe UI") if f in have), "Segoe UI")
    return _FAMILY


def font(size: int, weight: str = "normal") -> ctk.CTkFont:
    return ctk.CTkFont(family=family(), size=size, weight=weight)


def lines_of(text: str) -> list:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def load_logo() -> Image.Image | None:
    try:
        return Image.open(ASSETS / "redacteasy.ico").convert("RGBA")
    except (OSError, ValueError):
        return None


# ---- widgets ---------------------------------------------------------------------------------------

class Card(ctk.CTkFrame):
    """A white rounded card on the soft grey page."""

    def __init__(self, parent, **kw):
        kw.setdefault("corner_radius", 22)
        kw.setdefault("fg_color", CARD)
        kw.setdefault("border_width", 1)
        kw.setdefault("border_color", BORDER)
        super().__init__(parent, **kw)


def label(parent, text="", size=13, weight="normal", color=NAVY, **kw) -> ctk.CTkLabel:
    return ctk.CTkLabel(parent, text=text, font=font(size, weight), text_color=color, **kw)


def card_title(parent, row: int, text: str, sub: str | None = None):
    """A bold title (and optional muted line) at the top of a card, placed with grid."""
    f = ctk.CTkFrame(parent, fg_color="transparent")
    f.grid(row=row, column=0, sticky="ew", padx=18, pady=(16, 0))
    label(f, text, 15, "bold", anchor="w").pack(fill="x")
    if sub:
        label(f, sub, 12, color=MUTED, anchor="w", justify="left", wraplength=330).pack(fill="x", pady=(2, 0))
    return f


def pill(parent, text, kind="primary", small=False, **kw) -> ctk.CTkButton:
    """Rounded button. kind: primary (pink) | secondary (outlined) | ghost (text only)."""
    base = dict(height=36 if small else 52, corner_radius=12 if small else 18, font=font(13 if small else 15, "bold"))
    if kind == "primary":
        base.update(fg_color=PINK, hover_color=PINK_D, text_color="white")
    elif kind == "secondary":
        base.update(fg_color=CARD, hover_color=HOVER, text_color=NAVY, border_width=2, border_color=BORDER)
    else:
        base.update(fg_color="transparent", hover_color=HOVER, text_color=NAVY)
    base.update(kw)
    return ctk.CTkButton(parent, text=text, **base)


def segmented(parent, values, command=None, height=44, **kw) -> ctk.CTkSegmentedButton:
    """iOS-style segmented control: grey track, white selected pill, dark text on both."""
    return ctk.CTkSegmentedButton(
        parent, values=values, height=height, corner_radius=14, border_width=4, font=font(13, "bold"),
        fg_color=SEG_TRACK, selected_color="#FFFFFF", selected_hover_color="#FFFFFF", unselected_color=SEG_TRACK,
        unselected_hover_color=TRACK, text_color=NAVY, command=command, **kw)


def link_segmented(seg, var, labels: dict, then=None):
    """Keep a segmented control and a variable in step. labels maps variable value -> shown label."""
    rev = {v: k for k, v in labels.items()}

    def to_var(shown):
        var.set(rev[shown])
        if then:
            then()

    def to_seg(*_):
        seg.set(labels.get(var.get(), ""))          # an unknown value leaves nothing selected

    seg.configure(command=to_var)
    var.trace_add("write", to_seg)
    to_seg()


def textbox(parent, height=80, mono=False, **kw) -> ctk.CTkTextbox:
    f = ctk.CTkFont(family="Consolas", size=12) if mono else font(13)
    return ctk.CTkTextbox(parent, height=height, corner_radius=14, fg_color=FIELD, border_width=1, border_color=BORDER,
                          text_color=NAVY, font=f, scrollbar_button_color=TRACK, scrollbar_button_hover_color=MUTED, **kw)


def _switch_image(on: bool) -> Image.Image:
    S, w, h = 4, 52 * 4, 30 * 4                      # drawn 4x bigger, then shrunk by CTkImage: smooth edges
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=h // 2, fill=PINK if on else TRACK)
    r = h // 2 - 3 * S
    cx = w - h // 2 if on else h // 2
    d.ellipse([cx - r, h // 2 - r + S, cx + r, h // 2 + r + S], fill=(0, 0, 0, 38))      # soft shadow
    d.ellipse([cx - r, h // 2 - r, cx + r, h // 2 + r], fill="white")
    return im


class Toggle(ctk.CTkLabel):
    """An iOS-style on/off switch bound to a BooleanVar (CustomTkinter's own switch hides its knob on white)."""
    _imgs: dict | None = None

    def __init__(self, parent, variable: tk.BooleanVar, command=None):
        if Toggle._imgs is None:
            Toggle._imgs = {b: ctk.CTkImage(_switch_image(b), size=(52, 30)) for b in (True, False)}
        super().__init__(parent, text="", image=Toggle._imgs[bool(variable.get())], width=52, height=30,
                         fg_color="transparent", cursor="hand2")
        self.var, self.command = variable, command
        self.bind("<Button-1>", self._click)
        variable.trace_add("write", lambda *a: self._sync())

    def _click(self, _e=None):
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def _sync(self):
        try:
            self.configure(image=Toggle._imgs[bool(self.var.get())])
        except (tk.TclError, ValueError):
            pass


def switch_row(parent, row, text, var, sub=None, sub_var=None, command=None):
    """label (+ optional muted line) on the left, a Toggle on the right."""
    f = ctk.CTkFrame(parent, fg_color="transparent")
    f.grid(row=row, column=0, sticky="ew", padx=18, pady=6)
    f.grid_columnconfigure(0, weight=1)
    box = ctk.CTkFrame(f, fg_color="transparent")
    box.grid(row=0, column=0, sticky="ew")
    label(box, text, 14, "bold", anchor="w").pack(fill="x")
    if sub or sub_var is not None:
        lb = label(box, sub or "", 11, color=MUTED, anchor="w", justify="left", wraplength=250)
        if sub_var is not None:
            lb.configure(textvariable=sub_var)
        lb.pack(fill="x")
    Toggle(f, var, command).grid(row=0, column=1, padx=(10, 0))
    return f


class Section(Card):
    """A card with a tappable header that folds its content away (the Advanced settings use these)."""

    def __init__(self, parent, title: str, open_: bool = False):
        super().__init__(parent)
        head = ctk.CTkFrame(self, fg_color="transparent", cursor="hand2")
        head.pack(fill="x", padx=18, pady=14)
        self.chev = label(head, "›", 22, "bold", MUTED)
        self.chev.pack(side="right")
        self.title = label(head, title, 15, "bold")
        self.title.pack(side="left")
        for w in (head, self.chev, self.title):
            w.bind("<Button-1>", lambda e: self.set_open(not self.is_open))
        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.grid_columnconfigure(0, weight=1)
        self.is_open = False
        self.set_open(open_)

    def set_open(self, on: bool):
        self.is_open = on
        if on:
            self.body.pack(fill="x", padx=4, pady=(0, 14))
            self.chev.configure(text="▾")
        else:
            self.body.pack_forget()
            self.chev.configure(text="›")


class StatusChip(ctk.CTkFrame):
    KINDS = {"info": (FIELD, MUTED), "success": (GREEN_SOFT, GREEN), "warn": (AMBER_SOFT, AMBER), "error": (RED_SOFT, RED)}

    def __init__(self, parent):
        super().__init__(parent, corner_radius=14, fg_color=FIELD)
        self.label = label(self, "", 13, "bold", MUTED, wraplength=380, justify="center")
        self.label.pack(padx=12, pady=10)

    def show(self, kind: str, text: str):
        bg, fg = self.KINDS[kind]
        self.configure(fg_color=bg)
        self.label.configure(text=text, text_color=fg)


class Popover:
    """A rounded menu that opens under a button. It replaces the Windows menu bar."""

    def __init__(self, root, anchor, items):
        self.root, self.anchor, self.items, self.frame = root, anchor, items, None
        root.bind("<Button-1>", self._outside, add="+")
        root.bind("<Escape>", lambda e: self.close(), add="+")

    def toggle(self):
        self.close() if self.frame else self.open()

    def open(self):
        f = ctk.CTkFrame(self.root, corner_radius=16, fg_color=CARD, border_width=1, border_color=BORDER)
        for it in self.items:
            if it is None:
                ctk.CTkFrame(f, height=1, fg_color=BORDER).pack(fill="x", padx=14, pady=5)
                continue
            text, cmd = it
            ctk.CTkButton(f, text=text, anchor="w", width=250, height=36, corner_radius=10, fg_color="transparent",
                          hover_color=PINK_SOFT, text_color=NAVY, font=font(13),
                          command=lambda c=cmd: (self.close(), self.root.after(30, c))).pack(fill="x", padx=6, pady=1)
        ctk.CTkFrame(f, height=6, fg_color="transparent").pack()
        f.update_idletasks()
        x = self.anchor.winfo_rootx() - self.root.winfo_rootx() + self.anchor.winfo_width() - f.winfo_reqwidth()
        y = self.anchor.winfo_rooty() - self.root.winfo_rooty() + self.anchor.winfo_height() + 4
        f.place(x=max(8, x), y=y)
        f.lift()
        self.frame = f

    def close(self):
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None

    def _outside(self, e):
        if self.frame is None:
            return
        w = str(e.widget)
        if w.startswith(str(self.frame)) or w.startswith(str(self.anchor)):
            return
        self.close()


class ConflictDialog:
    """'A picture with that name already exists': replace it, save under another name, skip, or cancel."""

    def __init__(self, parent, path: Path, batch: bool):
        self.choice = "cancel"
        top = self.top = ctk.CTkToplevel(parent, fg_color=BG)
        top.title("This picture already exists")
        top.resizable(False, False)
        top.transient(parent)
        card = Card(top)
        card.pack(padx=16, pady=16)
        label(card, f"A picture named  {path.name}  already exists in:", 14, "bold", anchor="w", justify="left",
              wraplength=440).pack(fill="x", padx=20, pady=(18, 0))
        label(card, str(path.parent), 12, color=MUTED, anchor="w", justify="left", wraplength=440).pack(
            fill="x", padx=20, pady=(2, 10))
        label(card, "What would you like to do?", 13, color=NAVY, anchor="w").pack(fill="x", padx=20)
        bar = ctk.CTkFrame(card, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=(12, 18))

        def pick(c):
            self.choice = c
            top.destroy()
        pill(bar, "Replace it", "primary", small=True, command=lambda: pick("replace")).pack(side="left", padx=4)
        rename = pill(bar, "Save with a different name...", "secondary", small=True, command=lambda: pick("rename"))
        rename.pack(side="left", padx=4)
        if batch:
            pill(bar, "Skip this one", "secondary", small=True, command=lambda: pick("skip")).pack(side="left", padx=4)
            pill(bar, "Replace all", "secondary", small=True, command=lambda: pick("replace_all")).pack(side="left", padx=4)
        pill(bar, "Cancel", "ghost", small=True, command=lambda: pick("cancel")).pack(side="right", padx=4)
        top.protocol("WM_DELETE_WINDOW", lambda: pick("cancel"))
        top.bind("<Escape>", lambda e: pick("cancel"))
        top.after(300, lambda: self._icon(top))          # CustomTkinter sets its own icon after ~200 ms
        top.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - top.winfo_width()) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - top.winfo_height()) // 3)
        top.geometry(f"+{x}+{y}")
        try:
            top.wait_visibility()
            top.grab_set()
        except tk.TclError:
            pass
        rename.focus_set()

    @staticmethod
    def _icon(top):
        try:
            top.iconbitmap(str(ASSETS / "redacteasy.ico"))
        except tk.TclError:
            pass

    def show(self) -> str:
        self.top.wait_window()
        return self.choice


# ---- the screens -----------------------------------------------------------------------------------

class UI:
    """Builds the window. Mixed into redacteasy_gui.App, which owns the variables and handlers used here."""

    # ---- tiny layout helpers ----
    @staticmethod
    def show_grid(w, on: bool):
        if on:
            w.grid()
        else:
            w.grid_remove()

    def opt(self, parent, row, key, text, make, hint=None):
        """One option: a small caption above its control. Rows can be hidden and shown by context."""
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.grid_columnconfigure(0, weight=1)
        label(f, text, 12, "bold", MUTED, anchor="w").grid(row=0, column=0, sticky="w", padx=18, pady=(12, 2))
        w = make(f)
        w.grid(row=1, column=0, sticky="ew", padx=14)
        if hint:
            label(f, hint, 11, color=MUTED, anchor="w", justify="left", wraplength=320).grid(
                row=2, column=0, sticky="w", padx=18, pady=(2, 0))
        f.grid(row=row, column=0, sticky="ew")
        self.opts[key] = f
        return f

    def make_text(self, parent, row, title, hint, height, on_change=None, mono=False):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.grid(row=row, column=0, sticky="ew")
        f.grid_columnconfigure(0, weight=1)
        label(f, title, 12, "bold", MUTED, anchor="w").grid(row=0, column=0, sticky="w", padx=18, pady=(12, 0))
        if hint:
            label(f, hint, 11, color=MUTED, anchor="w", justify="left", wraplength=320).grid(
                row=1, column=0, sticky="w", padx=18)
        t = textbox(f, height, mono)
        t.grid(row=2, column=0, sticky="ew", padx=14, pady=(6, 4))

        def on_mod(_e, t=t):
            if t.edit_modified():
                t.edit_modified(False)
                self.changed()
                if on_change:
                    on_change()
        t.bind("<<Modified>>", on_mod)
        return t

    # ---- the whole window ----
    def build_ui(self):
        root = self.root
        ctk.set_appearance_mode("light")
        root.configure(fg_color=BG)
        root.title("redacteasy")
        root.bind("<Control-o>", lambda e: self.open_images())
        root.bind("<Control-s>", lambda e: self.save_rules())
        root.bind("<Control-e>", lambda e: self.export_current())
        root.bind("<Control-C>", lambda e: self.copy_result())
        root.bind("<Control-v>", self.on_ctrl_v)
        self.v_pager = tk.StringVar()
        self._empty_photo, self._empty_btns, self._prog_on = None, [], False
        logo = load_logo()
        self.logo_icon = ctk.CTkImage(logo, size=(38, 38)) if logo else None
        self._logo_pil = logo

        self.page = ctk.CTkFrame(root, fg_color="transparent")
        self.page.pack(fill="both", expand=True, padx=16, pady=(6, 14))
        self.build_header(self.page)
        self.easy_panel = ctk.CTkFrame(self.page, fg_color="transparent")
        self.adv_panel = ctk.CTkFrame(self.page, fg_color="transparent")
        self.build_easy(self.easy_panel)
        self.build_advanced(self.adv_panel)
        self.canvas = self.canvas_easy
        for v in (self.v_status, self.v_easy_msg, self.v_easy_note):
            v.trace_add("write", lambda *a: self.refresh_easy_chip())

    def build_header(self, parent):
        head = self.header = ctk.CTkFrame(parent, fg_color="transparent")
        head.pack(fill="x")
        bar = self.header_bar = ctk.CTkFrame(head, fg_color="transparent")
        bar.pack(fill="x")
        if self.logo_icon:
            ctk.CTkLabel(bar, image=self.logo_icon, text="").pack(side="left", padx=(2, 8))
        label(bar, "redact", 20, "bold").pack(side="left")
        label(bar, "easy", 20, "bold", PINK).pack(side="left")
        self.btn_menu = ctk.CTkButton(bar, text="⋯", width=42, height=42, corner_radius=21, fg_color="transparent",
                                      hover_color="#E4E6EE", text_color=NAVY, font=font(22, "bold"))
        self.btn_menu.pack(side="right")
        self.menu = Popover(self.root, self.btn_menu, self.menu_items())
        self.btn_menu.configure(command=self.menu.toggle)
        self.mode_seg = segmented(head, ["Easy", "Advanced"])
        self.mode_seg.pack(fill="x", pady=(10, 0))
        link_segmented(self.mode_seg, self.v_mode, {"easy": "Easy", "advanced": "Advanced"},
                       then=lambda: self.set_mode(self.v_mode.get()))
        self.progress = ctk.CTkProgressBar(head, height=4, corner_radius=2, progress_color=BG, fg_color=BG)
        self.progress.set(0)
        self.progress.pack(fill="x", pady=(8, 0))

    def menu_items(self):
        return [("Open images...", self.open_images), ("Open folder...", self.open_folder),
                ("Paste from the clipboard", self.paste_image), None,
                ("Export this image", self.export_current), ("Export all images", self.export_all),
                ("Copy result to the clipboard", self.copy_result), ("Set output folder...", self.set_out_dir), None,
                ("Load rules...", self.load_rules_dialog), ("Save rules", self.save_rules),
                ("Save rules as...", self.save_rules_as),
                ("Reset to the starter rules", lambda: self.load_rules(self.R.BUNDLED_RULES)), None,
                ("Quick help", self.show_help), ("Try the demo", self.load_demo),
                ("Open the output folder", lambda: self.open_folder_in_explorer(self.out_dir)),
                ("Open the rules folder", lambda: self.open_folder_in_explorer(self.R.USER_DIR)), None,
                ("Quit", self.on_close)]

    def progress_on(self):
        if not self._prog_on:
            self.progress.configure(mode="indeterminate", fg_color=TRACK, progress_color=PINK)
            self.progress.start()
            self._prog_on = True

    def progress_off(self):
        if self._prog_on:
            self.progress.stop()
            self.progress.configure(mode="determinate", fg_color=BG, progress_color=BG)
            self.progress.set(0)
            self._prog_on = False

    # ---- Easy: the phone-shaped screen ----
    def build_easy(self, p):
        p.grid_columnconfigure(0, weight=1)
        p.grid_rowconfigure(0, weight=3, minsize=170)
        p.grid_rowconfigure(3, weight=2)
        pv = Card(p)
        pv.grid(row=0, column=0, sticky="nsew", pady=(12, 10))
        pv.grid_columnconfigure(0, weight=1)
        pv.grid_rowconfigure(1, weight=1)
        self.easy_pager = pg = ctk.CTkFrame(pv, fg_color="transparent")
        pg.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 0))
        pg.grid_columnconfigure(1, weight=1)
        pill(pg, "‹", "ghost", small=True, width=40, command=lambda: self.step_image(-1)).grid(row=0, column=0)
        label(pg, "", 12, "bold", MUTED, textvariable=self.v_pager).grid(row=0, column=1)
        pill(pg, "›", "ghost", small=True, width=40, command=lambda: self.step_image(1)).grid(row=0, column=2)
        self.canvas_easy = tk.Canvas(pv, bg=FIELD, highlightthickness=0, cursor="arrow")
        self.canvas_easy.grid(row=1, column=0, sticky="nsew", padx=12, pady=12)
        self.bind_canvas(self.canvas_easy)

        ctl = ctk.CTkScrollableFrame(p, fg_color="transparent", corner_radius=0, height=120,
                                     scrollbar_button_color=TRACK, scrollbar_button_hover_color=MUTED)
        ctl.grid(row=3, column=0, sticky="nsew")

        nm = Card(ctl)
        nm.pack(fill="x", pady=(0, 10), padx=(0, 4))
        nm.grid_columnconfigure(0, weight=1)
        card_title(nm, 0, "Names to hide", "One per line. Emails, links, phone numbers, QR codes and pictures "
                                           "inside the screenshot are found for you.")
        t = self.t_terms_easy = textbox(nm, 64)
        t.grid(row=1, column=0, sticky="ew", padx=14, pady=(8, 14))

        def on_mod(_e):
            if t.edit_modified():
                t.edit_modified(False)
                self.easy_terms_edited()
        t.bind("<<Modified>>", on_mod)

        lk = Card(ctl)
        lk.pack(fill="x", pady=(0, 10), padx=(0, 4))
        lk.grid_columnconfigure(0, weight=1)
        card_title(lk, 0, "Look")
        self.easy_seg = segmented(lk, ["Blur", "Solid box"],
                                  command=lambda s: self.v_easy_style.set("box" if s == "Solid box" else "blur"))
        self.easy_seg.grid(row=1, column=0, sticky="ew", padx=14, pady=(8, 12))
        self.easy_mixed = label(lk, "Custom look (set in Advanced mode)", 12, color=MUTED, anchor="w")
        self.easy_mixed.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 12))
        self.easy_color_row = ctk.CTkFrame(lk, fg_color="transparent")
        self.easy_color_row.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 14))
        label(self.easy_color_row, "Box colour", 13, "bold").pack(side="left")
        self.color_buttons.append(pill(self.easy_color_row, "", "primary", small=True, width=110,
                                       command=self.pick_color))
        self.color_buttons[-1].pack(side="right")
        self.v_easy_style.trace_add("write", lambda *a: self.easy_seg.set(
            {"blur": "Blur", "box": "Solid box"}.get(self.v_easy_style.get(), "")))

        op = Card(ctl)
        op.pack(fill="x", pady=(0, 10), padx=(0, 4))
        op.grid_columnconfigure(0, weight=1)
        switch_row(op, 0, "Save a picture", self.v_easy_save, sub_var=self.v_out_label).grid_configure(pady=(14, 0))
        links = ctk.CTkFrame(op, fg_color="transparent")
        links.grid(row=1, column=0, sticky="w", padx=14)
        pill(links, "Open folder", "ghost", small=True, command=lambda: self.open_folder_in_explorer(self.out_dir)).pack(side="left")
        pill(links, "Change...", "ghost", small=True, command=self.set_out_dir).pack(side="left")
        switch_row(op, 2, "Copy to the clipboard", self.v_easy_copy).grid_configure(pady=(4, 14))

        self.easy_chip = StatusChip(p)
        self.easy_chip.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.easy_bar = ctk.CTkFrame(p, fg_color="transparent")
        self.easy_bar.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.easy_bar.grid_columnconfigure((0, 1), weight=1)
        pill(self.easy_bar, "Save + copy again", "secondary", small=True, command=self.easy_redo).grid(
            row=0, column=0, sticky="ew", padx=(0, 4))
        pill(self.easy_bar, "Adjust in Advanced", "secondary", small=True, command=self.easy_adjust).grid(
            row=0, column=1, sticky="ew", padx=(4, 0))
        label(ctl, "Always look at the picture before you share it. Automatic text reading can miss things.", 11,
              color=MUTED, anchor="w", justify="left", wraplength=400).pack(fill="x", padx=4, pady=(0, 6))

        acts = ctk.CTkFrame(p, fg_color="transparent")
        acts.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        acts.grid_columnconfigure((0, 1), weight=1)
        pill(acts, "Open image", "primary", command=self.open_images).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        pill(acts, "Paste", "secondary", command=self.paste_image).grid(row=0, column=1, sticky="ew", padx=(6, 0))

    # ---- Advanced: the two-pane screen ----
    def build_advanced(self, p):
        p.grid_columnconfigure(1, weight=1)
        p.grid_rowconfigure(0, weight=1)
        side = ctk.CTkScrollableFrame(p, width=370, fg_color="transparent", corner_radius=0,
                                      scrollbar_button_color=TRACK, scrollbar_button_hover_color=MUTED)
        side.grid(row=0, column=0, sticky="ns", padx=(0, 10), pady=(12, 0))

        ic = Card(side)
        ic.pack(fill="x", pady=(0, 10), padx=(0, 4))
        ic.grid_columnconfigure(0, weight=1)
        card_title(ic, 0, "Images")
        box = ctk.CTkFrame(ic, fg_color=FIELD, corner_radius=14)
        box.grid(row=1, column=0, sticky="ew", padx=14, pady=(8, 6))
        self.listbox = tk.Listbox(box, height=3, exportselection=False, activestyle="none", relief="flat", bd=0,
                                  highlightthickness=0, bg=FIELD, fg=NAVY, selectbackground=PINK_SOFT,
                                  selectforeground=NAVY, font=(family(), 11))
        self.listbox.pack(fill="x", padx=10, pady=8)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self.on_select())
        bt = ctk.CTkFrame(ic, fg_color="transparent")
        bt.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 12))
        bt.grid_columnconfigure((0, 1, 2), weight=1)
        for col, (txt, fn) in enumerate((("Open...", self.open_images), ("Paste", self.paste_image),
                                         ("Remove", self.remove_doc))):
            pill(bt, txt, "ghost", small=True, command=fn, width=80).grid(row=0, column=col, sticky="ew")

        self.sections = {}
        for key, title in (("look", "Look"), ("detect", "What to look for"), ("names", "Names"),
                           ("patterns", "Patterns"), ("areas", "Fixed areas"), ("logos", "Logos")):
            sec = Section(side, title, open_=(key == "look"))
            sec.pack(fill="x", pady=(0, 10), padx=(0, 4))
            self.sections[key] = sec
        self.fill_look(self.sections["look"].body)
        self.fill_detect(self.sections["detect"].body)
        self.fill_names(self.sections["names"].body)
        self.fill_patterns(self.sections["patterns"].body)
        self.fill_areas(self.sections["areas"].body)
        self.fill_logos(self.sections["logos"].body)

        main = ctk.CTkFrame(p, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew", pady=(12, 0))
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(1, weight=1)
        self.adv_bar = tb = ctk.CTkFrame(main, fg_color="transparent")
        tb.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        tb.grid_columnconfigure(4, weight=1)
        self.view_seg = segmented(tb, ["Review", "Result"], width=220)
        self.view_seg.grid(row=0, column=0)
        link_segmented(self.view_seg, self.v_view, {"review": "Review", "result": "Result"}, then=self.render)
        ctk.CTkOptionMenu(tb, values=ZOOMS_UI, variable=self.v_zoom, width=100, height=42, corner_radius=14,
                          fg_color=CARD, button_color=CARD, button_hover_color=HOVER, text_color=NAVY,
                          dropdown_fg_color=CARD, dropdown_hover_color=PINK_SOFT, dropdown_text_color=NAVY,
                          font=font(13, "bold"), dropdown_font=font(13), command=lambda v: self.render()).grid(
            row=0, column=1, padx=10)
        self.btn_reset_clicks = pill(tb, "Reset my clicks", "ghost", small=True, command=self.reset_clicks)
        self.btn_reset_clicks.grid(row=0, column=2)
        self.btn_clear_manual = pill(tb, "Clear my areas", "ghost", small=True, command=self.clear_manual)
        self.btn_clear_manual.grid(row=0, column=3)
        pill(tb, "Copy", "secondary", small=True, width=96, command=self.copy_result).grid(row=0, column=5, padx=6)
        pill(tb, "Export", "primary", small=True, width=110, command=self.export_current).grid(row=0, column=6)

        pv = Card(main)
        pv.grid(row=1, column=0, sticky="nsew")
        pv.grid_columnconfigure(0, weight=1)
        pv.grid_rowconfigure(1, weight=1)
        label(pv, "Click a pink area to leave it visible  ·  drag to cover something yourself  ·  "
                  "right-click your own area to remove it  ·  Ctrl+wheel zooms", 11, color=MUTED, anchor="w").grid(
            row=0, column=0, columnspan=2, sticky="w", padx=16, pady=(12, 0))
        self.canvas_adv = tk.Canvas(pv, bg=FIELD, highlightthickness=0, cursor="crosshair")
        vs = ctk.CTkScrollbar(pv, orientation="vertical", command=self.canvas_adv.yview, button_color=TRACK,
                              button_hover_color=MUTED)
        hs = ctk.CTkScrollbar(pv, orientation="horizontal", command=self.canvas_adv.xview, button_color=TRACK,
                              button_hover_color=MUTED)
        self.canvas_adv.configure(xscrollcommand=hs.set, yscrollcommand=vs.set)
        self.canvas_adv.grid(row=1, column=0, sticky="nsew", padx=(12, 0), pady=(8, 0))
        vs.grid(row=1, column=1, sticky="ns", padx=(0, 6), pady=(8, 0))
        hs.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 6))
        self.bind_canvas(self.canvas_adv)
        label(main, "", 12, color=MUTED, anchor="w", textvariable=self.v_status).grid(row=2, column=0, sticky="ew",
                                                                                     padx=6, pady=(8, 0))

    def bind_canvas(self, c):
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Button-3>", self.on_right)
        c.bind("<Motion>", self.on_hover)
        c.bind("<MouseWheel>", self.on_wheel)
        c.bind("<Configure>", lambda e, c=c: self.refit() if c is self.canvas else None)
        c.bind("<space>", lambda e: (self.v_view.set("result" if self.v_view.get() == "review" else "review"),
                                      self.render()) if self.mode == "advanced" else None)

    # ---- Advanced sections ----
    def fill_look(self, b):
        labels = {"blur": "Blur", "pixelate": "Pixelate", "box": "Box"}
        for row, (key, text, var) in enumerate((("action", "Names, pictures, logos", self.v_action),
                                                ("contact", "Contact details", self.v_contact))):
            def make(f, var=var):
                s = segmented(f, list(labels.values()), height=40)
                link_segmented(s, var, labels)
                return s
            self.opt(b, row, key, text, make)

        def blur_scale(f):
            bf = ctk.CTkFrame(f, fg_color="transparent")
            ctk.CTkSlider(bf, from_=0.1, to=1.5, variable=self.v_blur, progress_color=PINK, button_color=PINK,
                          button_hover_color=PINK_D, fg_color=TRACK).pack(side="left", fill="x", expand=True, padx=4)
            label(bf, "", 13, "bold", textvariable=self.v_blur_lbl, width=44).pack(side="left")
            return bf
        self.opt(b, 2, "blur", "Blur strength", blur_scale, "1.0 = very heavy. Below about 0.4, small text starts to "
                                                            "show letter shapes.")

        def color_btn(f):
            btn = pill(f, "", "primary", small=True, command=self.pick_color, width=130)
            self.color_buttons.append(btn)
            return btn
        self.opt(b, 3, "color", "Box colour", color_btn)
        self.v_color.trace_add("write", lambda *a: self.paint_color())
        switch_row(b, 4, "Strict mode", self.v_strict, "Also cover uncertain text that looks like contact info")

        def pad_entry(f):
            return ctk.CTkEntry(f, textvariable=self.v_pad, width=80, height=40, corner_radius=12, fg_color=FIELD,
                                border_color=BORDER, text_color=NAVY, justify="center", font=font(13))
        self.opt(b, 5, "pad", "Padding around covered areas (px)", pad_entry)
        scales = {1.0: "1x", 1.5: "1.5x", 2.0: "2x", 3.0: "3x"}

        def ocr_seg(f):
            s = segmented(f, list(scales.values()), height=40)
            link_segmented(s, self.v_ocr, scales)
            return s
        self.opt(b, 6, "ocr", "Reading size (raise it if small text is missed)", ocr_seg)
        self.v_blur_lbl.set(f"{self.v_blur.get():.2f}")
        self.v_fuzzy_lbl.set(f"{self.v_fuzzy.get():.2f}")

    def fill_detect(self, b):
        for i, (k, text) in enumerate(self.DETECTORS):
            switch_row(b, i, text, self.v_det[k])

    def fill_names(self, b):
        self.t_terms = self.make_text(b, 0, "Names to cover", "One per line: clients, brands, people, project names. "
                                      "Not case-sensitive; typos from OCR are tolerated.", 110,
                                      on_change=self.adv_terms_edited)
        self.t_allow = self.make_text(b, 1, "Never cover", "One per line (wildcards ok, e.g. *.example.com). "
                                      "Anything listed stays VISIBLE.", 70)

        def fuzz(f):
            bf = ctk.CTkFrame(f, fg_color="transparent")
            ctk.CTkSlider(bf, from_=0.6, to=1.0, variable=self.v_fuzzy, progress_color=PINK, button_color=PINK,
                          button_hover_color=PINK_D, fg_color=TRACK).pack(side="left", fill="x", expand=True, padx=4)
            label(bf, "", 13, "bold", textvariable=self.v_fuzzy_lbl, width=44).pack(side="left")
            return bf
        self.opt_fuzzy = self.opt(b, 2, "fuzzy", "Name typo tolerance", fuzz,
                                  "How loosely names match OCR typos. 1.0 = exact only.")

    def fill_patterns(self, b):
        self.t_patterns = self.make_text(
            b, 0, "Your own patterns (regular expressions)",
            "One per line, e.g.  INV-\\d{4,}\nAdd  => line  to cover the whole line, or  => rest  to cover from the "
            "match to the end, e.g.  Client:.* => line", 150, mono=True)

    def fill_areas(self, b):
        self.t_regions = self.make_text(
            b, 0, "Fixed areas (covered on every image)",
            "One per line:  x y w h name.  Numbers with a decimal point and at most 1.0 are fractions of the image "
            "(0.5 = half); whole numbers are pixels.", 110, mono=True)
        self.btn_areas = pill(b, "Add my drawn areas from this image", "secondary", small=True,
                              command=self.areas_from_manual)
        self.btn_areas.grid(row=1, column=0, sticky="w", padx=14, pady=(4, 6))

    def fill_logos(self, b):
        label(b, "Crop each logo straight out of a screenshot so it looks the way it does on screen. It is found at "
                 "50% to 200% size.", 11, color=MUTED, anchor="w", justify="left", wraplength=320).grid(
            row=0, column=0, sticky="w", padx=18, pady=(8, 0))
        box = ctk.CTkFrame(b, fg_color=FIELD, corner_radius=14)
        box.grid(row=1, column=0, sticky="ew", padx=14, pady=8)
        self.logo_list = tk.Listbox(box, height=5, exportselection=False, activestyle="none", relief="flat", bd=0,
                                    highlightthickness=0, bg=FIELD, fg=NAVY, selectbackground=PINK_SOFT,
                                    selectforeground=NAVY, font=(family(), 11))
        self.logo_list.pack(fill="x", padx=10, pady=8)
        self.logo_list.bind("<<ListboxSelect>>", lambda e: self.on_logo_select())
        bt = ctk.CTkFrame(b, fg_color="transparent")
        bt.grid(row=2, column=0, sticky="w", padx=10)
        pill(bt, "Add logo...", "secondary", small=True, command=self.add_logo).pack(side="left", padx=4)
        pill(bt, "Remove", "ghost", small=True, command=self.remove_logo).pack(side="left")
        tf = self.logo_thr_frame = ctk.CTkFrame(b, fg_color="transparent")
        tf.grid(row=3, column=0, sticky="ew", padx=18, pady=(10, 4))
        label(tf, "Match threshold", 12, "bold", MUTED).pack(side="left")
        e = ctk.CTkEntry(tf, textvariable=self.v_logo_thr, width=70, height=36, corner_radius=12, fg_color=FIELD,
                         border_color=BORDER, text_color=NAVY, justify="center", font=font(13))
        e.pack(side="left", padx=10)
        e.bind("<KeyRelease>", lambda ev: self.on_logo_thr())
        label(tf, "lower finds more, but may over-match", 11, color=MUTED).pack(side="left")

    # ---- Easy: status chip + pager ----
    def step_image(self, delta: int):
        if self.cur in self.docs and len(self.docs) > 1:
            self.select_index((self.docs.index(self.cur) + delta) % len(self.docs))

    def refresh_easy_chip(self):
        if not hasattr(self, "easy_chip"):
            return
        note, msg, status = self.v_easy_note.get(), self.v_easy_msg.get(), self.v_status.get()
        if note:
            self.easy_chip.show("warn", "Settings changed. Press “Save + copy again” to update.")
        elif msg and self.easy_current is None and not self.busy():
            parts = [ln.split(":")[0].strip().rstrip(".") for ln in msg.splitlines() if not ln.startswith("(")]
            bad = ("Could not", "Not copied", "Cancelled")
            kind = ("error" if any(p.startswith(bad) for p in parts)
                    else "warn" if any(p.startswith(("Not saved", "Nothing")) for p in parts) else "success")
            self.easy_chip.show(kind, "  ·  ".join(parts))
        else:
            self.easy_chip.show("info", status or " ")

    # ---- window: modes, size, icon, title bar ----
    def set_mode(self, mode: str, save: bool = True):
        if mode not in ("easy", "advanced"):
            return
        prev = self.mode
        self.mode = mode
        if self.v_mode.get() != mode:
            self.v_mode.set(mode)
        if mode == "easy":
            if prev == "advanced":
                self.adv_view = self.v_view.get()
            self.mirror_terms()
            self.sync_easy_style()
            self.adv_panel.pack_forget()
            self.easy_panel.pack(fill="both", expand=True)
            self.canvas = self.canvas_easy
            self.mode_seg.pack_forget()
            self.mode_seg.configure(width=200)
            self.mode_seg.pack(in_=self.header, after=self.header_bar, fill="x", pady=(10, 0))
            self.v_view.set("result")
            self.v_zoom.set("Fit")
            self.v_mode_hint.set("Open or paste a screenshot: it is covered, saved and copied for you.")
        else:
            self.easy_queue.clear()
            self.easy_current = None
            self.easy_panel.pack_forget()
            self.adv_panel.pack(fill="both", expand=True)
            self.canvas = self.canvas_adv
            self.mode_seg.pack_forget()
            self.mode_seg.configure(width=250)
            self.mode_seg.pack(in_=self.header_bar, side="right", padx=(0, 8))
            self.v_view.set(self.adv_view)
            self.v_mode_hint.set("Every setting, with a live preview and manual control.")
        self.apply_window_size()
        if save:
            self.prefs["mode"] = mode
            self.save_prefs(self.prefs_path, self.prefs)
        self.update_visibility()
        self.render()

    def apply_window_size(self):
        root = self.root
        try:
            scale = root._get_window_scaling()
        except Exception:  # noqa: BLE001
            scale = 1.0
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        if self.mode == "easy":
            w, h = 470, max(640, min(960, int(sh / scale) - 120))
            root.minsize(430, 600)
        else:
            w, h = min(1320, int(sw / scale) - 60), max(640, min(880, int(sh / scale) - 120))
            root.minsize(1000, 640)
        x, y = max(0, (sw - int(w * scale)) // 2), max(0, (sh - int(h * scale)) // 3)
        root.geometry(f"{w}x{h}+{x}+{y}")

    def set_window_icon(self) -> bool:
        ok = (ASSETS / "redacteasy.ico").exists()
        self.root.after(500, self.polish_window)        # CustomTkinter sets its own icon/title bar first
        return ok

    def polish_window(self):
        """Our icon, and a title bar painted the app's colour (Windows 11), so the frame melts into the app."""
        try:
            self.root.iconbitmap(str(ASSETS / "redacteasy.ico"))
        except tk.TclError:
            pass
        try:
            from ctypes import wintypes
            dwm = ctypes.windll.dwmapi
            dwm.DwmSetWindowAttribute.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            dwm.DwmSetWindowAttribute.restype = ctypes.c_long
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())

            def bgr(h):
                h = h.lstrip("#")
                return int(h[4:6] + h[2:4] + h[0:2], 16)
            for attr, col in ((35, bgr(BG)), (36, bgr(NAVY)), (34, bgr(BG))):    # caption, caption text, border
                c = ctypes.c_int(col)
                dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(c), 4)
        except Exception:  # noqa: BLE001  (older Windows / other OS: the normal title bar is fine)
            pass

    # ---- what shows, by context ----
    def update_visibility(self):
        """Show only the options that apply to what is currently chosen."""
        if not self.ui_ready:
            return
        used = {self.v_action.get(), self.v_contact.get()} | set((self.extra.get("actions") or {}).values())
        self.show_grid(self.opts["blur"], "blur" in used)           # blur strength: only if something is blurred
        self.show_grid(self.opts["color"], "box" in used)           # box colour: only if something is a solid box
        self.show_grid(self.opt_fuzzy, bool(lines_of(self.t_terms.get("1.0", "end"))))
        self.show_grid(self.logo_thr_frame, bool(self.logos))
        cur = self.cur
        self.show_grid(self.btn_areas, bool(cur and cur.manual))
        self.show_grid(self.btn_reset_clicks, bool(cur and cur.excluded))
        self.show_grid(self.btn_clear_manual, bool(cur and cur.manual))
        st = self.v_easy_style.get()
        self.show_grid(self.easy_color_row, st == "box")
        self.show_grid(self.easy_mixed, st == "mixed")
        self.show_grid(self.easy_bar, cur is not None)
        n = len(self.docs)
        self.show_grid(self.easy_pager, n > 1)
        if n > 1 and cur in self.docs:
            self.v_pager.set(f"{self.docs.index(cur) + 1} of {n}  ·  {cur.path.name}")
        self.v_out_label.set(f"Saved in: {self.out_dir}")
        self.refresh_easy_chip()

    # ---- the preview when nothing is open ----
    def draw_empty(self):
        c = self.canvas
        c.delete("all")
        w, h = max(c.winfo_width(), 120), max(c.winfo_height(), 120)
        easy = self.mode == "easy"
        if self._logo_pil is not None and self._empty_photo is None:
            self._empty_photo = ImageTk.PhotoImage(self._logo_pil.resize((84, 84), Image.LANCZOS))
        top = max(24, h // 2 - (70 if not easy else 60))
        if self._empty_photo is not None:
            c.create_image(w // 2, top, image=self._empty_photo)
        c.create_text(w // 2, top + 72, text="Drop in a screenshot", fill=NAVY, font=(family(), 15, "bold"))
        c.create_text(w // 2, top + 102, fill=MUTED, font=(family(), 11), width=max(120, w - 40), justify="center",
                      text="Open or paste one below." if easy else "Open or paste a screenshot, or try the demo.")
        if not easy:
            if not self._empty_btns:
                self._empty_btns = [pill(c, "Open image", "primary", small=True, width=110, command=self.open_images),
                                    pill(c, "Paste", "secondary", small=True, width=80, command=self.paste_image),
                                    pill(c, "Try the demo", "secondary", small=True, width=110, command=self.load_demo)]
            x = w // 2 - 160
            for b in self._empty_btns:
                c.create_window(x, top + 150, anchor="w", window=b)
                x += (b.cget("width") + 12)
        c.config(scrollregion=(0, 0, w, h))


ZOOMS_UI = ["Fit", "25%", "50%", "75%", "100%", "150%", "200%", "300%"]
