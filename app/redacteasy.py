#!/usr/bin/env python3
"""redacteasy - easy, rule-based auto-redaction for screenshots.

Runs entirely on this machine (RapidOCR on onnxruntime). Nothing is uploaded.

    redacteasy screenshot.png                         # redact one image
    redacteasy shots/ -o clean/ --review              # a folder, plus review images
    redacteasy shot.png --dump-text                   # show what OCR sees (to build rules)

(After `pip install -e . --no-deps`. Without installing: `python redacteasy.py ...`.)

Defaults keep sensitive material off cloud-synced folders: output goes to ~/redacteasy-out, and your
personal rules are read from ~/.redacteasy/rules.yaml (falling back to the bundled fictional sample).

What gets redacted is decided by rules.yaml: built-in detectors (URLs, domains,
emails, phones, IPs, @handles, messenger IDs, obfuscated emails, QR codes), your own
terms and regexes, fixed screen regions, logo/avatar images matched by template,
and (optionally) embedded photos/screenshots.

Look: `action` (default blur) is used for names, pictures, logos and regions;
`contact_action` (default blur) is used for contact details (emails, phones, URLs, handles, QR codes).
`--action blur` on the command line forces one style for everything.
"""
from __future__ import annotations

import argparse
import difflib
import fnmatch
import json
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageOps

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
LOW_CONF = 0.70

# Defaults live OFF cloud-synced folders: your rules name real clients, and --review output holds originals.
APP_DIR = Path(__file__).resolve().parent
BUNDLED_RULES = APP_DIR / "rules.yaml"                      # generic starter rules
USER_DIR = Path.home() / ".redacteasy"                      # put YOUR rules.yaml here
DEFAULT_OUT = Path.home() / "redacteasy-out"
SYNC_MARKERS = ("my drive", "google drive", "googledrive", "onedrive", "dropbox", "icloud", "pcloud")


def default_rules() -> Path:
    """Rules to use when -c is not given: $REDACTEASY_RULES, then ~/.redacteasy/rules.yaml, then the bundled sample."""
    env = os.environ.get("REDACTEASY_RULES")
    if env:
        return Path(env)
    mine = USER_DIR / "rules.yaml"
    return mine if mine.exists() else BUNDLED_RULES


def synced_folder(path: Path) -> str | None:
    """Name of the cloud-sync service this path appears to live in (by folder name), else None."""
    p = str(path.resolve()).lower()
    return next((m for m in SYNC_MARKERS if m in p), None)

TLDS = (
    "com|net|org|io|co|dev|app|ai|biz|info|us|uk|ca|au|de|fr|ph|sg|nz|shop|store|"
    "site|online|tech|xyz|me|tv|cloud|agency|design|studio|edu|gov|ly|so|sh|"
    "ee|link|page|it|nl|es|in|jp|kr|cn|ru|br|mx|ch|se|be|ie|fm|cc|gg|im|tk|pl|za|id|vn|my|th|hk|tw"
)
# File extensions that look like domains ("logo.png", "app.js") - skipped by domain_strict.
FILE_EXT = (
    "png|jpe?g|gif|svg|webp|bmp|ico|pdf|docx?|xlsx?|pptx?|txt|md|csv|json|xml|ya?ml|js|jsx|ts|tsx|css|"
    "scss|html?|php|py|rb|sh|exe|dll|zip|rar|gz|tar|mp3|mp4|mov|wav|avi|mkv|psd|fig|log|bak|tmp|lock|cfg|ini|sql"
)
_AT_BRACKET = r"\s*[\[\(\{<]\s*at\s*[\]\)\}>]\s*"
_DOT_WORD = r"(?:\s*[\[\(\{<]\s*dot\s*[\]\)\}>]\s*|\s+dot\s+)"
BUILTIN = {
    "url": r"(?i)\b(?:https?://|www\.)[^\s<>\"')\]]+",
    "email": r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}",
    "domain": rf"(?i)\b(?:[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?\.)+(?:{TLDS})\b(?:/[^\s<>\"')\]]*)?",
    # Any word.word with a letters-only ending, except file names. Catches endings the list above misses.
    # The ending must be lowercase, so "things.Additionally" (a sentence with a lost space) is not a domain.
    "domain_strict": rf"(?<![\w@.\-])(?:(?i:[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?)\.)+(?!(?:{FILE_EXT})\b)[a-z]{{2,24}}\b(?:/[^\s<>\"')\]]*)?",
    "ip": r"\b(?:\d{1,3}\.){3}\d{1,3}\b",
    "phone": (r"(?<![\w.])(?:\+\d{1,3}[\s.\-]?)?(?:\(\d{2,4}\)[\s.\-]?|\d{2,4}[\s.\-])\d{3,4}[\s.\-]\d{3,4}(?!\w)"
              r"|(?<![\w.\-])\+?\d{10,13}(?!\w)"),
    "handle": r"(?<!\w)@[A-Za-z0-9_.]{3,}",
    # name (at) site (dot) com  /  name at site dot com  /  name@site dot com
    "obfuscated": (rf"(?i)[\w.+\-]+{_AT_BRACKET}[\w\-]+(?:(?:{_DOT_WORD}|\.)[\w\-]+)+"
                   rf"|[\w.+\-]+\s+at\s+[\w\-]+(?:{_DOT_WORD}[\w\-]+)+"
                   rf"|[\w.+\-]+@[\w\-]+(?:{_DOT_WORD}[\w\-]+)+"),
    # "Skype: live:name", "WhatsApp number: ...", "Telegram = ..."
    "messenger": (r"(?i)\b(?:skype|whatsapp|telegram|discord|signal|viber|we\s*chat|messenger|hangouts|kik|"
                  r"snapchat|instagram|facebook|linkedin|twitter|tiktok)\b\s*(?:id|handle|username|user|name|number|no\.?|#)?"
                  r"\s*[:=]\s*\S+"),
}
RULE_NAME = {"domain_strict": "domain"}   # detectors that report under another category name
# Categories that count as "contact details" and use `contact_action`.
CONTACT = {"url", "domain", "email", "obfuscated", "phone", "ip", "handle", "messenger", "qr", "uncertain"}
RANK = {"blur": 1, "pixelate": 2, "box": 3}  # when areas overlap, the strongest style wins
# Low-confidence OCR text that still looks like contact info (used by `strict`).
SUSPECT = re.compile(r"[A-Za-z0-9][.@][A-Za-z0-9]|\d{5,}|https?|www|/|@", re.I)

DEFAULTS = {
    "action": "blur",           # blur | pixelate | box - for names, pictures, logos, regions
    "contact_action": "blur",   # style for emails, phones, URLs, handles, QR codes
    "actions": {},              # per-category overrides, e.g. {picture: pixelate}
    "blur_strength": 0.5,       # 1.0 = very heavy, lower = lighter (below ~0.3 small text may become readable)
    "strict": True,             # also cover low-confidence OCR lines that look like contact info
    "box_color": [0, 0, 0],
    "padding": 4,
    "ocr_scale": 1.0,
    "ocr_min_score": 0.3,
    "fuzzy": 0.85,
    "detect": {"url": True, "domain": True, "domain_strict": True, "email": True, "obfuscated": True,
               "phone": True, "ip": True, "handle": True, "messenger": True, "qr": True, "pictures": False},
    "terms": [],
    "patterns": [],
    "allow": [],
    "regions": [],
    "images": [],
    "image_dir": None,
}


# --------------------------------------------------------------------------- config

def load_config(path: Path | None) -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    if path and path.exists():
        user = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            elif v is not None:
                cfg[k] = v
    cfg["_base"] = path.parent if path else Path.cwd()
    return cfg


@dataclass
class Rules:
    regexes: list = field(default_factory=list)   # (rule name, compiled, scope)
    terms: list = field(default_factory=list)     # (term, compiled exact, fuzzy_ok)
    allow: list = field(default_factory=list)
    fuzzy: float = 0.8


def build_rules(cfg: dict) -> Rules:
    r = Rules(fuzzy=float(cfg["fuzzy"]))
    for name, on in cfg["detect"].items():
        if on and name in BUILTIN:
            r.regexes.append((RULE_NAME.get(name, name), re.compile(BUILTIN[name]), "match"))
    for p in cfg["patterns"]:
        if isinstance(p, str):
            p = {"regex": p}
        r.regexes.append(("pattern", re.compile(p["regex"], re.I if p.get("ignore_case", True) else 0),
                          p.get("scope", "match")))
    for t in cfg["terms"]:
        t = str(t).strip()
        if not t:
            continue
        body = r"\s*".join(re.escape(w) for w in t.split())
        if len(t) < 4:                      # short terms must be whole words ("Ace" != "Replace")
            body = rf"(?<!\w){body}(?!\w)"
        r.terms.append((t, re.compile(body, re.I), len(_norm(t)) >= 7))
    r.allow = [str(a).lower() for a in cfg["allow"]]
    return r


def _norm(s: str) -> str:
    return re.sub(r"[^\w ]", "", s.lower()).strip()


def _allowed(text: str, rules: Rules) -> bool:
    t = text.lower().strip(".,;:!?)('\"")
    return any(fnmatch.fnmatch(t, a) for a in rules.allow)


# --------------------------------------------------------------------------- text hits

def _runs(ink: np.ndarray, gap: int) -> list[tuple[int, int]]:
    runs, start, last = [], None, 0
    for x, v in enumerate(ink):
        if not v:
            continue
        if start is None:
            start = x
        elif x - last - 1 >= gap:
            runs.append((start, last + 1))
            start = x
        last = x
    if start is not None:
        runs.append((start, last + 1))
    return runs


def token_runs(img: np.ndarray, rect: tuple, ntokens: int):
    """Pixel x-extent of each word in an OCR line, found from whitespace gaps in the pixels.
    Returns None when the pixel gaps don't agree with the OCR word count."""
    x0, y0, x1, y1 = rect
    crop = img[y0:y1, x0:x1]
    if crop.size == 0 or ntokens == 0:
        return None
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    bg = int(np.bincount(gray.ravel(), minlength=256).argmax())
    ink = (np.abs(gray.astype(np.int16) - bg) > 48).any(axis=0)
    h = y1 - y0
    for frac in (0.14, 0.18, 0.22, 0.26, 0.30, 0.36):
        runs = _runs(ink, max(2, round(h * frac)))
        if len(runs) == ntokens:
            return [(x0 + a, x0 + b) for a, b in runs]
    return None


def find_spans(text: str, rules: Rules):
    """-> list of (start, end, rule, scope) over the OCR line text."""
    spans = []
    for name, rx, scope in rules.regexes:
        for m in rx.finditer(text):
            if m.end() > m.start() and not _allowed(m.group(), rules):
                spans.append((m.start(), m.end(), name, scope))
    toks = [(m.start(), m.end(), m.group()) for m in re.finditer(r"\S+", text)]
    for term, rx, fuzzy_ok in rules.terms:
        found = [(m.start(), m.end()) for m in rx.finditer(text)]
        if not found and fuzzy_ok and rules.fuzzy < 1.0:
            n, t = len(term.split()), _norm(term)
            for i in range(len(toks) - n + 1):
                win = toks[i:i + n]
                cand = _norm(" ".join(w[2] for w in win))
                if abs(len(cand) - len(t)) <= (2 if len(t) >= 10 else 1) and \
                        difflib.SequenceMatcher(None, cand, t).ratio() >= rules.fuzzy:
                    found.append((win[0][0], win[-1][1]))
        spans += [(s, e, f"term:{term}", "match") for s, e in found]
    return spans


def spans_to_rects(spans, text, rect, img, pad, chars=None):
    x0, y0, x1, y1 = rect
    h = y1 - y0
    exact = bool(chars) and len(chars) == len(text)      # engine gave one box per character
    toks = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    runs = None if exact else token_runs(img, rect, len(toks))
    slack = 0 if (exact or runs) else h * 0.3            # be generous when we can't pin words down

    def xpos(pos, is_end):
        if exact:
            return chars[pos - 1][1] if is_end else chars[pos][0]
        if runs:
            for (ts, te), (ra, rb) in zip(toks, runs):
                if (ts < pos <= te) if is_end else (ts <= pos < te):
                    return ra + (pos - ts) / max(1, te - ts) * (rb - ra)
        return x0 + pos / max(1, len(text)) * (x1 - x0)

    out = []
    for s, e, rule, scope in spans:
        if scope == "line":
            xa, xb = x0, x1
        elif scope == "rest":
            xa, xb = xpos(s, False), x1
        else:
            xa, xb = xpos(s, False) - slack, xpos(e, True) + slack
        py = max(1, pad // 3)               # keep vertical padding small: wrapped text is tightly stacked
        out.append(Hit((int(xa - pad), int(y0 - py), int(xb + pad), int(y1 + py)), rule, text[s:e]))
    return out


def wrapped_url_hits(start: dict, lines: list, pad: int) -> list:
    """A long URL wraps onto the lines below it. Follow it: cover each following line while it
    is left-aligned with the previous one and is a single unbroken word (no spaces)."""
    hits, cur = [], start
    for _ in range(40):
        x0, y0, x1, y1 = cur["rect"]
        h = y1 - y0
        nxt = [l for l in lines if l is not cur and abs(l["rect"][0] - x0) <= max(6, h * 0.6)
               and -h * 0.5 <= l["rect"][1] - y1 <= h * 0.7]
        if not nxt:
            break
        nxt = min(nxt, key=lambda l: l["rect"][1])
        if len(nxt["text"].split()) != 1:
            break
        r = nxt["rect"]
        hits.append(Hit((r[0] - pad, r[1] - 1, r[2] + pad, r[3] + 1), "url", nxt["text"]))
        cur = nxt
    return hits


def find_qr(img: np.ndarray) -> list:
    """QR codes can carry contact details and OCR can't read them. Try normal and inverted (dark mode)."""
    hits = []
    det = cv2.QRCodeDetector()
    for variant in (img, cv2.bitwise_not(img)):
        try:
            ok, pts = det.detectMulti(variant)
        except cv2.error:
            continue
        if not ok or pts is None:
            continue
        for quad in pts:
            x0, y0 = quad[:, 0].min(), quad[:, 1].min()
            x1, y1 = quad[:, 0].max(), quad[:, 1].max()
            m = int(0.12 * max(x1 - x0, y1 - y0)) + 4          # include the quiet zone around the code
            hits.append(Hit((int(x0 - m), int(y0 - m), int(x1 + m), int(y1 + m)), "qr", "QR code"))
    return hits


def uncertain_hits(lines: list, pad: int) -> list:
    """Fail closed: text OCR was unsure about that still looks like contact info gets covered too."""
    hits = []
    for ln in lines:
        if ln["score"] < LOW_CONF and SUSPECT.search(ln["text"]):
            r = ln["rect"]
            hits.append(Hit((r[0] - pad, r[1] - 1, r[2] + pad, r[3] + 1), "uncertain", ln["text"]))
    return hits


def find_pictures(img: np.ndarray, lines: list, min_w: int = 48, min_h: int = 20) -> list:
    """Heuristic for photos / embedded screenshots: big blocks that are NOT the UI's flat background
    colours and NOT text OCR already read. Misses solid-colour images; may catch big icons or charts."""
    H, W = img.shape[:2]
    q = (img // 8).astype(np.int32)
    key = q[..., 0] * 1024 + q[..., 1] * 32 + q[..., 2]
    vals, counts = np.unique(key, return_counts=True)
    chrome = vals[counts >= 0.02 * H * W]               # colours covering >=2% of the image = UI chrome
    mask = (~np.isin(key, chrome)).astype(np.uint8)
    for ln in lines:                                    # text OCR is sure about is not a picture
        if ln["score"] >= LOW_CONF:
            x0, y0, x1, y1 = ln["rect"]
            mask[max(0, y0 - 2): y1 + 3, max(0, x0 - 2): x1 + 3] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))   # drop strokes, borders, icons
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    hits = []
    for x, y, w, h, area in stats[1:]:
        if w >= min_w and h >= min_h and area / (w * h) >= 0.55 and w * h < 0.4 * H * W:
            hits.append(Hit((int(x), int(y), int(x + w), int(y + h)), "picture", f"{w}x{h}"))
    return hits


# --------------------------------------------------------------------------- image hits

def load_templates(cfg: dict):
    base: Path = cfg["_base"]
    items = [i if isinstance(i, dict) else {"path": i} for i in cfg["images"]]
    if cfg.get("image_dir"):
        d = (base / cfg["image_dir"])
        items += [{"path": str(p)} for p in sorted(d.iterdir()) if p.suffix.lower() in IMG_EXT]
    out = []
    for it in items:
        p = Path(it["path"])
        p = p if p.is_absolute() else base / p
        im = Image.open(p).convert("RGBA")
        flat = Image.new("RGBA", im.size, (255, 255, 255, 255))
        gray = cv2.cvtColor(np.array(Image.alpha_composite(flat, im).convert("RGB")), cv2.COLOR_RGB2GRAY)
        if gray.std() < 5:
            print(f"  ! template {p.name} is a flat colour - skipped", file=sys.stderr)
            continue
        out.append({
            "name": p.name, "gray": gray, "thr": float(it.get("threshold", 0.80)),
            "scales": it.get("scales", [0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3, 1.5, 1.75, 2.0]),
        })
    return out


def find_templates(img: np.ndarray, templates: list) -> list:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape
    hits = []
    for t in templates:
        th0, tw0 = t["gray"].shape
        for s in t["scales"]:
            tw, th = int(tw0 * s), int(th0 * s)
            if tw < 12 or th < 12 or tw >= W or th >= H:
                continue
            interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
            res = np.nan_to_num(cv2.matchTemplate(gray, cv2.resize(t["gray"], (tw, th), interpolation=interp),
                                                  cv2.TM_CCOEFF_NORMED))
            for _ in range(50):
                _, mx, _, (x, y) = cv2.minMaxLoc(res)
                if mx < t["thr"]:
                    break
                hits.append(Hit((x, y, x + tw, y + th), f"image:{t['name']}", f"score {mx:.2f}"))
                res[max(0, y - th // 2): y + th // 2 + 1, max(0, x - tw // 2): x + tw // 2 + 1] = -1
    return hits


def region_hits(cfg: dict, W: int, H: int) -> list:
    def px(v, total):
        return int(round(v * total)) if isinstance(v, float) and v <= 1.0 else int(v)
    hits = []
    for r in cfg["regions"]:
        x, y = px(r["x"], W), px(r["y"], H)
        hits.append(Hit((x, y, x + px(r["w"], W), y + px(r["h"], H)), "region", r.get("name", "")))
    return hits


# --------------------------------------------------------------------------- render

@dataclass
class Hit:
    rect: tuple
    rule: str
    text: str = ""


def merge(hits: list, W: int, H: int, gap: int) -> list:
    rects = [[max(0, h.rect[0]), max(0, h.rect[1]), min(W, h.rect[2]), min(H, h.rect[3]), {h.rule}]
             for h in hits if h.rect[2] > h.rect[0] and h.rect[3] > h.rect[1]]
    changed = True
    while changed:
        changed = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                a, b = rects[i], rects[j]
                if a[0] <= b[2] + gap and b[0] <= a[2] + gap and a[1] <= b[3] + gap and b[1] <= a[3] + gap:
                    a[:4] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    a[4] |= b[4]
                    del rects[j]
                    changed = True
                    break
            if changed:
                break
    return rects


def rect_action(rules: set, cfg: dict, forced: str | None) -> str:
    """Style for one covered area. Overlapping rules: the strongest style wins (box > pixelate > blur)."""
    if forced:
        return forced
    acts = []
    for r in rules:
        cat = r.split(":")[0]
        acts.append(cfg["actions"].get(cat) or (cfg["contact_action"] if cat in CONTACT else cfg["action"]))
    return max(acts, key=lambda a: RANK[a])


def apply_redaction(img: np.ndarray, rects: list, acts: list, color, strength: float = 1.0) -> np.ndarray:
    out = img.copy()
    bgr = (int(color[2]), int(color[1]), int(color[0]))
    for (x0, y0, x1, y1, _), action in zip(rects, acts):
        if action == "box":
            out[y0:y1, x0:x1] = bgr
            continue
        crop = out[y0:y1, x0:x1]
        h, w = crop.shape[:2]
        if action == "blur":
            # strength 1.0 = blur radius of ~0.7x the area's height (very heavy); lower = lighter.
            sigma = min(max(3.0, 0.7 * h * strength), 70.0)
            out[y0:y1, x0:x1] = cv2.GaussianBlur(crop, (0, 0), sigma)
        elif action == "pixelate":
            b = max(6, h // 2)
            small = cv2.resize(crop, (max(1, w // b), max(1, h // b)), interpolation=cv2.INTER_LINEAR)
            out[y0:y1, x0:x1] = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
    return out


def review_image(img: np.ndarray, rects: list) -> Image.Image:
    base = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).convert("RGBA")
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for x0, y0, x1, y1, rules in rects:
        d.rectangle([x0, y0, x1, y1], fill=(255, 0, 80, 70), outline=(255, 0, 80, 255), width=2)
        d.text((x0 + 2, max(0, y0 - 11)), ", ".join(sorted(r.split(":")[0] for r in rules)), fill=(255, 0, 80, 255))
    return Image.alpha_composite(base, layer).convert("RGB")


# --------------------------------------------------------------------------- pipeline

def read_image(path: Path) -> np.ndarray:
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return cv2.cvtColor(np.array(im), cv2.COLOR_RGB2BGR)


class OcrEngine:
    """One wrapper over both RapidOCR generations, so nothing else cares which is installed.

    rapidocr 3.x (any Python 3.8+) is preferred; rapidocr_onnxruntime 1.x (Python < 3.13) is the fallback.
    Both ship their OCR models inside the pip package, so recognition is fully offline.
    read() -> [(quad, text, score, chars)] where chars = one (x0, x1) per character of `text`, or None.
    """

    def __init__(self):
        self.kind = None
        try:
            import logging
            from rapidocr import RapidOCR as V3
            self.eng, self.kind = V3(), "rapidocr 3"
            lg = logging.getLogger("RapidOCR")                    # it logs every model load otherwise
            lg.setLevel(logging.ERROR)
            for h in lg.handlers:
                h.setLevel(logging.ERROR)
        except ImportError:
            from rapidocr_onnxruntime import RapidOCR as V1
            self.eng, self.kind = V1(), "rapidocr_onnxruntime 1"

    def read(self, img: np.ndarray, min_score: float) -> list:
        out = []
        if self.kind == "rapidocr 3":
            r = self.eng(img, return_word_box=True, return_single_char_box=True, text_score=min_score)
            if r.txts is None:
                return out
            for quad, text, score, wr in zip(r.boxes, r.txts, r.scores, r.word_results):
                out.append((quad, text, float(score), self._v3_chars(text, wr)))
        else:
            result, _ = self.eng(img, text_score=min_score, return_word_box=True)
            for item in result or []:
                chars = None
                if len(item) > 3 and item[3] and len(item[3]) == len(item[1]):
                    chars = [(min(p[0] for p in b), max(p[0] for p in b)) for b in item[3]]
                out.append((item[0], item[1], float(item[2]), chars))
        return out

    @staticmethod
    def _v3_chars(text: str, wr) -> list | None:
        """v3 gives one box per NON-space character. Rebuild a full per-character list, putting each
        space in the gap between its neighbours, so positions line up with `text` index for index."""
        boxes = [(min(p[0] for p in w[2]), max(p[0] for p in w[2])) for w in wr]
        if len(boxes) != len(text.replace(" ", "")):
            return None
        chars, it, prev_end = [], iter(boxes), None
        pending_spaces = 0
        for ch in text:
            if ch == " ":
                pending_spaces += 1
                chars.append(None)
                continue
            x0, x1 = next(it)
            if pending_spaces:                       # spread the gap over the spaces just passed
                lo = prev_end if prev_end is not None else x0
                for k in range(1, pending_spaces + 1):
                    idx = len(chars) - pending_spaces + k - 1
                    chars[idx] = (lo, x0)
                pending_spaces = 0
            chars.append((x0, x1))
            prev_end = x1
        if pending_spaces:                           # trailing spaces
            for k in range(1, pending_spaces + 1):
                chars[len(chars) - pending_spaces + k - 1] = (prev_end, prev_end)
        return chars


def make_engine() -> OcrEngine:
    return OcrEngine()


def run_ocr(engine: OcrEngine, img: np.ndarray, cfg: dict) -> list:
    s = float(cfg["ocr_scale"])
    src = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC) if s != 1 else img
    lines = []
    for quad, text, score, chars in engine.read(src, float(cfg["ocr_min_score"])):
        xs, ys = [p[0] / s for p in quad], [p[1] / s for p in quad]
        rect = (max(0, int(min(xs))), max(0, int(min(ys))), int(max(xs)) + 1, int(max(ys)) + 1)
        if chars:
            chars = [(int(a / s), int(b / s) + 1) for a, b in chars]
        lines.append({"text": text, "score": score, "rect": rect, "chars": chars})
    return lines


def detect_all(img: np.ndarray, lines: list, cfg: dict, rules: Rules, templates: list) -> list:
    """Every raw hit for one image, given its OCR lines. No file I/O (the GUI reuses this)."""
    H, W = img.shape[:2]
    pad = int(cfg["padding"])
    hits = []
    for ln in lines:
        spans = find_spans(ln["text"], rules)
        if spans:
            hits += spans_to_rects(spans, ln["text"], ln["rect"], img, pad, ln.get("chars"))
            end = len(ln["text"].rstrip())
            if any(rule == "url" and e >= end for _, e, rule, _ in spans):
                hits += wrapped_url_hits(ln, lines, pad)
    hits += find_templates(img, templates) + region_hits(cfg, W, H)
    if cfg["detect"].get("pictures"):
        hits += find_pictures(img, lines)
    if cfg["detect"].get("qr"):
        hits += find_qr(img)
    if cfg.get("strict"):
        hits += uncertain_hits(lines, pad)
    return hits


def plan_areas(hits: list, W: int, H: int, cfg: dict, forced: str | None = None):
    """Merge hits into covered areas and pick a style for each -> (rects, styles)."""
    rects = merge(hits, W, H, gap=max(2, int(cfg["padding"])))
    return rects, [rect_action(r[4], cfg, forced) for r in rects]


def process(path: Path, cfg: dict, rules: Rules, templates: list, engine, out_dir: Path,
            review: bool, forced: str | None, dump: bool) -> dict | None:
    img = read_image(path)
    H, W = img.shape[:2]
    lines = run_ocr(engine, img, cfg)
    if dump:
        print(f"\n{path.name}  ({len(lines)} text lines)")
        for ln in lines:
            print(f"  {ln['score']:.2f}  {ln['rect']}  {ln['text']}")
        return None

    pad = int(cfg["padding"])
    hits = detect_all(img, lines, cfg, rules, templates)
    rects, acts = plan_areas(hits, W, H, cfg, forced)

    out_dir.mkdir(parents=True, exist_ok=True)
    result = apply_redaction(img, rects, acts, cfg["box_color"], float(cfg["blur_strength"]))
    out_path = out_dir / f"{path.stem}_redacted.png"
    # Re-encoding from raw pixels also drops EXIF/GPS and any other embedded metadata.
    Image.fromarray(cv2.cvtColor(result, cv2.COLOR_BGR2RGB)).save(out_path)

    low = [ln for ln in lines if ln["score"] < LOW_CONF]
    if review:
        rdir = out_dir / "_review_UNREDACTED"
        rdir.mkdir(exist_ok=True)
        (rdir / "README.txt").write_text(
            "These files contain the ORIGINAL, unredacted content. Do not share this folder.\n")
        review_image(img, rects).save(rdir / f"{path.stem}_review.png")
        report = {
            "image": path.name,
            "redacted": [{"rect": r[:4], "rules": sorted(r[4]), "style": a} for r, a in zip(rects, acts)],
            "hits": [{"rule": h.rule, "text": h.text, "rect": h.rect} for h in hits],
            "low_confidence_lines": [{"text": ln["text"], "score": round(ln["score"], 2), "rect": ln["rect"]} for ln in low],
        }
        (rdir / f"{path.stem}_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    kinds = Counter(c for r in rects for c in {x.split(":")[0] for x in r[4]})
    summary = ", ".join(f"{k} x{v}" for k, v in sorted(kinds.items())) or "nothing found"
    styles = Counter(acts)
    print(f"{path.name} -> {out_path}\n    {len(rects)} area(s): {summary}"
          f"\n    styles: {', '.join(f'{k} {v}' for k, v in sorted(styles.items())) or '-'}")
    if low:
        print(f"    ! {len(low)} line(s) had low OCR confidence - check them in the review image")
    return {"areas": len(rects)}


def collect(inputs: list[str]) -> list[Path]:
    files = []
    for i in inputs:
        p = Path(i)
        if p.is_dir():
            files += sorted(f for f in p.iterdir()
                            if f.suffix.lower() in IMG_EXT and not f.stem.endswith("_redacted"))
        elif p.exists():
            files.append(p)
        else:
            print(f"  ! not found: {i}", file=sys.stderr)
    return files


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="redacteasy", description="Easy, rule-based, fully local screenshot redaction.")
    ap.add_argument("inputs", nargs="+", help="image files and/or folders")
    ap.add_argument("-c", "--config", type=Path,
                    help="rules file (default: $REDACTEASY_RULES, else ~/.redacteasy/rules.yaml, else the bundled sample)")
    ap.add_argument("-o", "--out", type=Path, help=f"output folder (default: {DEFAULT_OUT})")
    ap.add_argument("--allow-synced", action="store_true",
                    help="allow --review files (ORIGINAL screenshots) inside a cloud-synced folder")
    ap.add_argument("--action", choices=["box", "blur", "pixelate"],
                    help="force ONE style for everything (ignores action / contact_action / actions in the rules)")
    ap.add_argument("--blur-strength", type=float, help="override blur_strength (1.0 = heavy, lower = lighter)")
    ap.add_argument("--strict", action=argparse.BooleanOptionalAction, default=None,
                    help="cover low-confidence OCR lines that look like contact info (default: on)")
    ap.add_argument("--review", action="store_true", help="also write review images + JSON report (UNREDACTED)")
    ap.add_argument("--dump-text", action="store_true", help="print what OCR reads and exit")
    args = ap.parse_args()

    files = collect(args.inputs)
    if not files:
        print("No images to process.", file=sys.stderr)
        return 1
    out_dir = args.out or DEFAULT_OUT
    cfg_path = args.config or default_rules()
    if not args.dump_text:
        sync = synced_folder(out_dir)
        if sync and args.review and not args.allow_synced:
            print("Refusing: --review would write your ORIGINAL, unredacted screenshots into a cloud-synced folder\n"
                  f"  ({out_dir.resolve()}, matches '{sync}'). Pick another -o folder, or pass --allow-synced.",
                  file=sys.stderr)
            return 2
        if sync:
            print(f"  ! warning: output folder looks cloud-synced ('{sync}'): redacted images will upload.", file=sys.stderr)
    print(f"rules: {cfg_path}")
    cfg = load_config(cfg_path)
    if args.strict is not None:
        cfg["strict"] = args.strict
    if args.blur_strength is not None:
        cfg["blur_strength"] = args.blur_strength
    rules, templates = build_rules(cfg), load_templates(cfg)
    engine = make_engine()
    for f in files:
        try:
            process(f, cfg, rules, templates, engine, out_dir, args.review, args.action, args.dump_text)
        except Exception as e:  # keep going on a batch; never leave a half-written output
            print(f"  ! {f.name}: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
