"""Builds samples/kanban.png (a fake board with fictional clients) and samples/acme-logo.png."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

here = Path(__file__).parent
(here / "samples").mkdir(exist_ok=True)
F = lambda n, s: ImageFont.truetype(rf"C:\Windows\Fonts\{n}", s)
head, title, small = F("segoeuib.ttf", 22), F("segoeui.ttf", 18), F("segoeui.ttf", 15)

W, H = 1300, 700
im = Image.new("RGB", (W, H), (243, 244, 246))
d = ImageDraw.Draw(im)
d.rectangle([0, 0, W, 56], fill=(255, 255, 255))
d.text((24, 14), "Project Board", font=head, fill=(30, 30, 40))


def logo(draw, x, y, s=36):
    draw.ellipse([x, y, x + s, y + s], fill=(214, 40, 90))
    draw.polygon([(x + s * .3, y + s * .75), (x + s * .5, y + s * .22), (x + s * .7, y + s * .75)], fill=(255, 255, 255))


logo(d, W - 70, 10)
cols = {
    "To do": [
        ("Redesign homepage", "acmecorp.com/new-home", True),
        ("Send proposal to", "jane.doe@acmecorp.com", False),
        ("Write weekly report", "Internal - no client info", False),
    ],
    "In progress": [
        ("Fix staging login", "https://staging.globex-industries.io/login", False),
        ("Call Globex re: invoice", "INV-20481   Phone: +63 917 555 0142", True),
        ("Update meta titles", "Sprint 14 - SEO checklist", False),
    ],
    "Done": [
        ("Migrate DNS", "ns1.acmecorp.com  server 192.168.14.22", False),
        ("Team retro notes", "Due Friday - 5 tasks", False),
        ("Client: Acme Corp quarterly review", "Slides + recap", False),
    ],
}
cw, gap, x = 400, 30, 30
for name, cards in cols.items():
    d.rounded_rectangle([x, 80, x + cw, H - 30], 10, fill=(229, 231, 235))
    d.text((x + 16, 92), name, font=head, fill=(40, 40, 55))
    y = 135
    for t, sub, has_logo in cards:
        d.rounded_rectangle([x + 14, y, x + cw - 14, y + 150], 8, fill=(255, 255, 255))
        d.text((x + 30, y + 16), t, font=title, fill=(25, 25, 35))
        d.text((x + 30, y + 52), sub, font=small, fill=(37, 99, 235) if "." in sub and " " not in sub else (90, 90, 105))
        if has_logo:
            logo(d, x + cw - 70, y + 90)
        y += 165 if False else 180
    x += cw + gap
im.save(here / "samples" / "kanban.png")

# The logo template is cropped from the screenshot itself, the way a user would do it.
im.crop((W - 70, 10, W - 70 + 37, 10 + 37)).save(here / "samples" / "acme-logo.png")
print("wrote samples/kanban.png and samples/acme-logo.png")
