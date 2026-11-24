"""redacteasy launcher - this is what "Start redacteasy.bat" runs. No console window.

First run: checks that the OCR libraries are installed. If they are missing it asks ONCE, then downloads
them into a private folder (nothing else on the PC changes), and opens redacteasy.

    launcher.pyw [images...]      open the app (images are opened in it)
    launcher.pyw --check          print whether everything is ready
    launcher.pyw --install        install the libraries now, without asking (for scripts / testing)

Set REDACTEASY_HOME to keep the downloaded libraries somewhere else.
"""
from __future__ import annotations

import importlib
import os
import queue
import re
import ssl
import subprocess
import sys
import threading
import traceback
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGES = ["rapidocr", "onnxruntime", "pillow", "PyYAML", "customtkinter"]   # numpy, opencv ... come with these
MIN_PY = (3, 9)
VCREDIST = "https://aka.ms/vs/17/release/vc_redist.x64.exe"
PYTHON_DL = "https://www.python.org/downloads/windows/"
PY_TAG = f"{sys.version_info.major}{sys.version_info.minor}"


def data_dir() -> Path:
    env = os.environ.get("REDACTEASY_HOME")
    if env:
        return Path(env)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "redacteasy"
    return Path.home() / ".local" / "share" / "redacteasy"


LIBS = data_dir() / f"libs-py{PY_TAG}"          # one folder per Python version (compiled wheels differ)
LOG = data_dir() / "last-error.txt"
sys.path[:0] = [str(LIBS), str(HERE)]


# --------------------------------------------------------------------------- tiny helpers

def say(title: str, text: str, error: bool = False, ask: bool = False) -> bool:
    """A native message box (works even when Tk is missing). Returns True for 'Yes'."""
    if os.name == "nt":
        import ctypes
        flags = 0x24 if ask else (0x10 if error else 0x40)      # YesNo+? / Error / Information
        return ctypes.windll.user32.MessageBoxW(0, text, title, flags) == 6
    sys.stderr and print(f"{title}\n{text}", file=sys.stderr)
    return False


def write_log(text: str):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text(text, encoding="utf-8")
    except OSError:
        pass


def probe():
    """Can redacteasy start? -> (ok, kind, detail); kind is 'tk' | 'dll' | 'missing' | 'other'."""
    try:
        import tkinter  # noqa: F401
    except ImportError as e:
        return False, "tk", str(e)
    try:
        for m in ("numpy", "cv2", "PIL", "yaml", "onnxruntime", "customtkinter"):
            importlib.import_module(m)
        try:
            importlib.import_module("rapidocr")
        except ImportError:
            importlib.import_module("rapidocr_onnxruntime")
    except ImportError as e:
        return False, ("dll" if "DLL load failed" in str(e) else "missing"), str(e)
    except Exception as e:  # noqa: BLE001  (e.g. a library built for a different numpy)
        return False, "other", f"{type(e).__name__}: {e}"
    return True, "", ""


# --------------------------------------------------------------------------- installing

def python_for_pip() -> str:
    exe = Path(sys.executable)
    if exe.name.lower().startswith("pythonw"):
        cand = exe.with_name("python.exe")
        if cand.exists():
            return str(cand)
    return str(exe)


def system_ca_bundle() -> Path | None:
    """The computer's own trusted certificates as a PEM file. Fixes 'certificate verify failed' when an
    antivirus / company proxy re-signs HTTPS traffic with a certificate Windows trusts but pip doesn't."""
    try:
        certs = ssl.create_default_context().get_ca_certs(binary_form=True)
        if not certs:
            return None
        path = data_dir() / "system-ca-bundle.pem"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(ssl.DER_cert_to_PEM_cert(c) for c in certs), encoding="ascii")
        return path
    except Exception:  # noqa: BLE001
        return None


def run_pip(extra_env: dict, log) -> tuple[bool, str]:
    cmd = [python_for_pip(), "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--upgrade",
           "--target", str(LIBS), *PACKAGES]
    env = dict(os.environ, PYTHONIOENCODING="utf-8", **extra_env)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace", env=env, creationflags=0x08000000 if os.name == "nt" else 0)
    out = []
    for line in p.stdout:
        line = line.rstrip()
        out.append(line)
        log(line)
    return p.wait() == 0, "\n".join(out)


def install(log) -> tuple[bool, str]:
    LIBS.mkdir(parents=True, exist_ok=True)
    ok, out = run_pip({}, log)
    if not ok and re.search(r"SSL|CERTIFICATE_VERIFY|certificate", out, re.I):
        log("")
        log("The secure connection failed. Retrying with your computer's own list of trusted certificates...")
        pem = system_ca_bundle()
        if pem:
            ok, more = run_pip({"PIP_CERT": str(pem)}, log)
            out += "\n" + more
    return ok, out


def advice(out: str) -> str:
    ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    if re.search(r"No matching distribution|Could not find a version|requires a different Python", out, re.I):
        return (f"These components may not be available for your Python ({ver}), or you are offline.\n"
                "Python 3.11 or 3.12 from python.org is the safest choice (it can be installed next to your "
                "current one).")
    if re.search(r"SSL|CERTIFICATE_VERIFY|certificate", out, re.I):
        return ("Your network is blocking the secure download (an antivirus or a company proxy?).\n"
                "Try another network, or ask your IT team to allow pypi.org and files.pythonhosted.org.")
    if re.search(r"Connection|Temporary failure|getaddrinfo|timed out|Max retries", out, re.I):
        return "The download could not reach the internet. Check your connection and try again."
    return "Something went wrong during the download. The details below can be sent to whoever helps you."


# --------------------------------------------------------------------------- first-run window

def setup_window() -> bool:
    """Ask once, then download. Returns True if the libraries were installed.
    Plain Tk on purpose (the prettier toolkit is one of the things being installed), in the app's colours."""
    import tkinter as tk
    from tkinter import ttk
    BG, CARD, NAVY, MUTED = "#F3F4F8", "#FFFFFF", "#1C2535", "#6B7280"
    PINK, PINK_D, FIELD, TRACK, BORDER = "#FF2D78", "#E5206A", "#F6F7FB", "#D9DCE6", "#E7E9F0"
    root = tk.Tk()
    root.title("redacteasy - one-time setup")
    root.configure(bg=BG)
    root.geometry("780x680")
    root.resizable(False, False)
    try:
        root.iconbitmap(default=str(HERE / "assets" / "redacteasy.ico"))
    except Exception:  # noqa: BLE001
        pass
    state = {"ok": False, "out": ""}
    q: queue.Queue = queue.Queue()
    face = "Segoe UI"

    card = tk.Frame(root, bg=CARD, highlightthickness=1, highlightbackground=BORDER)
    card.pack(fill="both", expand=True, padx=18, pady=18)
    tk.Label(card, text="One-time setup", font=(face, 18, "bold"), bg=CARD, fg=NAVY).pack(anchor="w", padx=24, pady=(22, 4))
    tk.Label(card, bg=CARD, fg=MUTED, font=(face, 10), wraplength=640, justify="left", text=(
        "redacteasy reads the text in your screenshots with a free OCR engine. It needs to download a few "
        "components from the Python Package Index (pypi.org): a download of about 100 MB, which takes about "
        "300 MB on disk. This happens once.\n\n"
        f"  \u2022  They are saved in a private folder:\n      {LIBS}\n"
        "  \u2022  Nothing else on your computer is changed.\n"
        "  \u2022  Your images are never uploaded - this only downloads software.\n\n"
        "It takes a few minutes. Press the button to continue.")).pack(anchor="w", padx=24)

    box = tk.Frame(card, bg=FIELD, highlightthickness=1, highlightbackground=BORDER)
    log = tk.Text(box, height=8, wrap="word", font=("Consolas", 9), state="disabled", bg=FIELD, fg=NAVY, relief="flat",
                  bd=0, highlightthickness=0)
    sb = tk.Scrollbar(box, command=log.yview)
    log.configure(yscrollcommand=sb.set)
    log.pack(side="left", fill="both", expand=True, padx=8, pady=6)
    sb.pack(side="right", fill="y")
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure("Pink.Horizontal.TProgressbar", troughcolor=TRACK, background=PINK, bordercolor=CARD,
                    lightcolor=PINK, darkcolor=PINK, thickness=6)
    prog = ttk.Progressbar(card, mode="indeterminate", style="Pink.Horizontal.TProgressbar")
    status = tk.Label(card, text="", bg=CARD, fg=NAVY, font=(face, 10), wraplength=640, justify="left")
    bar = tk.Frame(card, bg=CARD)
    bar.pack(side="bottom", fill="x", padx=22, pady=(8, 20))

    def button(parent, text, kind):
        primary = kind == "primary"
        b = tk.Button(parent, text=text, font=(face, 11, "bold"), relief="flat", bd=0, cursor="hand2", padx=18, pady=10,
                      bg=PINK if primary else CARD, fg="white" if primary else NAVY,
                      activebackground=PINK_D if primary else "#EEF0F6", activeforeground="white" if primary else NAVY,
                      highlightthickness=0 if primary else 1, highlightbackground=BORDER)
        b.bind("<Enter>", lambda e: b.configure(bg=PINK_D if primary else "#EEF0F6") if str(b["state"]) == "normal" else None)
        b.bind("<Leave>", lambda e: b.configure(bg=PINK if primary else CARD))
        return b

    def append(line):
        log.configure(state="normal")
        log.insert("end", line + "\n")
        log.see("end")
        log.configure(state="disabled")

    def poll():
        try:
            while True:
                kind, val = q.get_nowait()
                if kind == "line":
                    append(val)
                elif kind == "done":
                    finish()
                    return
        except queue.Empty:
            pass
        root.after(120, poll)

    def finish():
        prog.stop()
        prog.pack_forget()
        if state["ok"]:
            status.configure(text="Done! Starting redacteasy...", fg="#15803D")
            root.after(900, root.destroy)
        else:
            write_log(state["out"])
            status.configure(text=advice(state["out"]) + f"\n\n(Full details were saved to {LOG})", fg="#B91C1C")
            btn_start.configure(text="Try again", state="normal")
            btn_close.configure(text="Close", state="normal")

    def start():
        btn_start.configure(state="disabled")
        btn_close.configure(state="disabled")
        box.pack(fill="both", expand=True, padx=24, pady=(12, 6))
        prog.pack(fill="x", padx=24, pady=(2, 4))
        status.pack(anchor="w", padx=24)
        status.configure(text="Downloading... (you can leave this window open and wait)", fg=NAVY)
        prog.start(14)
        append("Installing into " + str(LIBS))

        def work():
            try:
                state["ok"], state["out"] = install(lambda l: q.put(("line", l)))
            except Exception:  # noqa: BLE001
                state["ok"], state["out"] = False, traceback.format_exc()
            q.put(("done", None))
        threading.Thread(target=work, daemon=True).start()
        root.after(120, poll)

    btn_start = button(bar, "Download and continue", "primary")
    btn_start.configure(command=start)
    btn_start.pack(side="right")
    btn_close = button(bar, "Cancel", "secondary")
    btn_close.configure(command=root.destroy)
    btn_close.pack(side="right", padx=10)
    root.mainloop()
    return state["ok"]


# --------------------------------------------------------------------------- entry point

def main(argv: list[str]) -> int:
    try:                                     # crisp windows on high-DPI screens
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass
    try:                                   # own taskbar identity, so the taskbar shows OUR icon (not python's)
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("redacteasy.app")
    except Exception:  # noqa: BLE001
        pass
    if argv[:1] == ["--install"]:
        ok, _ = install(lambda l: print(l, flush=True))
        print("INSTALL OK" if ok else "INSTALL FAILED")
        return 0 if ok else 1
    if argv[:1] == ["--check"]:
        ok, kind, detail = probe()
        print("READY" if ok else f"NOT READY ({kind}): {detail}")
        return 0 if ok else 1
    if sys.version_info < MIN_PY:
        say("redacteasy", f"This needs Python {MIN_PY[0]}.{MIN_PY[1]} or newer (you have "
            f"{sys.version_info.major}.{sys.version_info.minor}).\nGet it from {PYTHON_DL}", error=True)
        return 1

    ok, kind, detail = probe()
    if not ok:
        if kind == "tk":
            say("redacteasy", "Your Python was installed without Tk, the toolkit used for windows.\n\n"
                "Re-run the Python installer, choose Modify, and tick 'tcl/tk and IDLE'.\n\n" + detail, error=True)
            return 1
        if kind == "dll":
            if say("redacteasy", "Windows is missing a free Microsoft component ('Visual C++ Redistributable') that "
                   "the OCR engine needs.\n\nOpen the download page now? Install it, then start redacteasy again.\n\n"
                   + detail, ask=True):
                webbrowser.open(VCREDIST)
            return 1
        if os.environ.get("REDACTEASY_JUST_INSTALLED"):
            write_log(detail)
            say("redacteasy", "The components were downloaded but still can't be loaded:\n\n" + detail +
                f"\n\n(Saved to {LOG})", error=True)
            return 1
        if not setup_window():
            return 1
        os.environ["REDACTEASY_JUST_INSTALLED"] = "1"     # a fresh process avoids half-imported modules
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), *argv], env=os.environ.copy())
        return 0

    import redacteasy_gui
    return redacteasy_gui.main(argv)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        text = traceback.format_exc()
        write_log(text)
        say("redacteasy - something went wrong", text[-1200:] + f"\n\n(Saved to {LOG})", error=True)
        sys.exit(1)
