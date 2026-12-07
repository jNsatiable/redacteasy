<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.png">
    <img src="docs/logo.png" alt="redacteasy - free screenshot redaction tool" width="440">
  </picture>
</h1>

<p align="center"><strong>Blur or redact client names, emails, phone numbers, links and logos in screenshots - automatically, offline, in one click.</strong></p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue"></a>
  <img alt="Platform: Windows" src="https://img.shields.io/badge/platform-Windows-0078D6">
  <img alt="Python 3.9 or newer" src="https://img.shields.io/badge/python-3.9%2B-3776AB">
  <img alt="Works offline, nothing is uploaded" src="https://img.shields.io/badge/offline-nothing%20uploaded-FF2D78">
</p>

**redacteasy** is a free, open-source **screenshot redaction tool for Windows**. Open or paste a screenshot, and it
finds the sensitive details with OCR, **blurs them or covers them with a solid colour box**, and copies the safe picture
to your clipboard. Everything runs **on your own computer, offline**: your screenshots are never uploaded, and
there is no account, no subscription and no API key.

**Jump to:** [Quick start](#quick-start-windows) | [How to use it](#how-to-use-it) | [FAQ](#faq) | [Is it private?](#is-it-private) | [Troubleshooting](#troubleshooting) | [Credits](#credits) | [License](#license)

## What it hides

- **Client, company and people names** - you list them once, and they are remembered.
- **Email addresses**, including disguised ones like `name (at) site (dot) com`.
- **Phone numbers**, **web links and domains**, **IP addresses** and **@handles**.
- **Messenger IDs** (Skype, WhatsApp, Telegram and similar).
- **QR codes**, **logos** (you show it a logo once) and **pictures embedded inside** the screenshot.
- **Anything else you can describe** with your own patterns, plus fixed areas you can cover on every image.

## Who it's for

Anyone who shares screenshots and needs to **hide private or client information first**:

- Freelancers, designers and agencies showing work or progress to one client without revealing another.
- Portfolio pages, case studies and work samples where the client must stay anonymous.
- Support, QA and development teams writing bug reports and tickets without leaking customer data.
- Documentation, tutorials, training material and forum or social posts.
- Freelance platforms and marketplaces that ask you to keep contact details private until a contract starts.

## Why use redacteasy

- **Automatic.** It finds names, emails, phone numbers, links and more for you instead of you drawing boxes by hand.
- **Two modes.** **Easy** is "open or paste, and it's done". **Advanced** gives you every setting, a live preview, and
  full manual control.
- **You choose the look.** Blur, pixelate, or a solid box in any colour.
- **Private by design.** Offline, no uploads, no tracking. Exported pictures carry no hidden metadata.
- **It tells you what it did.** The Review view shows exactly what will be covered; click to keep something visible
  or drag to cover something yourself.
- **Free and open source** under the MIT licence.

## See it

**Easy mode:** open or paste a screenshot, and it is covered, saved and copied to your clipboard. It looks like a
phone app, and it is the default.

<p align="center">
  <img src="docs/screenshot-easy.png" alt="Easy mode: the covered screenshot, a green 'Saved, copied to the clipboard' message, and big Open and Paste buttons" width="300">
</p>

**Advanced mode:** every setting, with a live preview.

**1. Review:** pink areas are what will be covered. The settings are in the sections on the left.

![Advanced mode, Review: pink boxes show what will be covered in the screenshot, with the settings on the left](docs/screenshot-review.png)

**2. Adjust:** click a pink area to leave it visible (it turns into a dashed outline), or drag to cover something
yourself (blue). Here the contact details were switched to a solid blue box, which is why the **Box colour**
setting appeared. (Settings only show when they apply.)

![Adjusting the redaction: one area left visible, one drawn by hand, the look changed in the settings](docs/screenshot-adjust.png)

**3. Result:** the finished picture, ready to export or copy.

![Advanced mode, Result: names, links, emails, phone numbers and logos blurred in the screenshot](docs/screenshot-result.png)

*(These show a made-up board with fictional clients. It comes with the app: ⋯ menu > Try the demo.)*

## Quick start (Windows)

1. On this page click the green **Code** button, then **Download ZIP**.
2. Right-click the ZIP file and choose **Extract All...** (don't run it from inside the ZIP).
3. Open the extracted folder and **double-click `Start redacteasy.bat`**.
4. **First time only:** a window asks to download a few free components (about 100 MB; it needs about
   300 MB of disk space). Click **Download and continue** and wait a few minutes. It happens once.
5. The window opens in **Easy mode**. Type the client names to hide (if any), then click **Open images...** or
   take a screenshot (Windows key + Shift + S) and click **Paste**. The picture is covered, saved and copied to
   your clipboard for you. **Try the demo** (in the ⋯ menu) shows it on a made-up board first.

**You need Python 3.9 or newer.** If you don't have it, `Start redacteasy.bat` tells you and offers to open
the download page ([python.org](https://www.python.org/downloads/windows/)). Install it, leave **"py launcher"**
ticked, then double-click `Start redacteasy.bat` again.

> **"Windows protected your PC"?** Files downloaded from the internet often show this. Click
> **More info**, then **Run anyway**. `Start redacteasy.bat` is plain text; you can open it in Notepad and read it.
> Drag pictures onto `Start redacteasy.bat` to open them straight away.

<details>
<summary><strong>Rather not run a .bat file? And what does it actually do?</strong></summary>

**Rather not run a `.bat` file?** Double-click **`app\launcher.pyw`** instead. It does the same thing and needs the
same Python. (The `.bat` only adds two conveniences: it picks a suitable Python version, and it shows a friendly
message if Python is missing.)

**What does `Start redacteasy.bat` actually do?** It is under 50 lines of plain text; open it in Notepad and read
it before you run it. It only (1) looks for Python on your computer, (2) starts `app\launcher.pyw` with it, and
(3) if there is no Python, prints a message and offers to open python.org. It downloads nothing, installs
nothing, changes no settings, deletes nothing and does not need administrator rights. The one-time download of
components is done later by `launcher.pyw`, only after you click the button. Windows shows a warning for any script
you download from the internet; that is about where the file came from, not about this file, so run it only if
you trust this project, and read the source first (it is all here, plain text).

</details>

## How to use it

There are two modes. Switch with **Easy / Advanced** at the top of the window; redacteasy remembers your choice.

### Easy mode (the default): open it, and it's done
1. Type the **client names** to hide, one per line (companies, brands, people). Emails, links, phone numbers,
   @handles, QR codes and pictures inside the screenshot are found automatically. Your names are saved by
   themselves.
2. **Open images** (Ctrl+O), or take a screenshot with Windows key + Shift + S and click **Paste** (Ctrl+V).
3. That's it: the picture is covered, **saved** to `redacteasy-out` in your user folder, and **copied to your
   clipboard**, ready to paste into a chat, email or document. Look at the picture before you share it.

The only other options: **Blur** or **Solid box** (and a colour for the box), and two tick boxes to save a picture
and/or copy it. If the picture is wrong, **Adjust in Advanced mode** opens it there. Changed a setting afterwards?
Press **Save + copy again**.

### Advanced mode: every setting, and you stay in control
1. **Open images** (Ctrl+O) or **Paste** (Ctrl+V). PNG, JPG, WEBP or BMP.
2. **Review view:** pink areas will be covered.
   - **Click** a pink area to leave it visible (a wrong guess).
   - **Drag** on the picture to cover something yourself. **Right-click** your own area to remove it.
3. **Result view:** the finished picture. **Look at it closely** - automatic text reading can miss things.
4. **Export this image** (Ctrl+E) saves it; **Copy to clipboard** (Ctrl+Shift+C) copies it.
5. **⋯ menu > Save rules** keeps your names and settings for next time; they load automatically.

The settings are in sections on the left (tap a title to open it): how things look (blur, pixelate, or a solid colour box), what to look for,
your names, your own patterns, fixed areas, and logos. **Only the settings that apply are shown**: for example the
box colour appears only when something is set to a solid box, and blur strength only when something is blurred.

### Saving never renames behind your back
If a picture with that name already exists, redacteasy asks: **Replace it**, **Save with a different name...**, or
**Cancel** (when saving several: also **Skip this one** and **Replace all**). It never adds numbers to your file
names by itself.

## FAQ

**How do I blur client names or emails in a screenshot?**
Open the screenshot in redacteasy, type the client names once (emails, phone numbers and links are found for you),
and it blurs or boxes them. See [How to use it](#how-to-use-it).

**Is my screenshot uploaded anywhere?**
No. Everything runs on your computer. The only download is the one-time setup of the software itself. See
[Is it private?](#is-it-private).

**Does it work offline?**
Yes, once the one-time setup has finished. The text-recognition models are inside the downloaded package.

**Is it free?**
Yes. It is open source under the [MIT licence](LICENSE). No account, subscription or API key.

**Does it work on Mac or Linux?**
It is built and tested for **Windows**. The launcher is a Windows batch file, and copying to the clipboard is
Windows-only. The Python code may run elsewhere, but that is untested.

**Which files does it open?**
Images: PNG, JPG, WEBP and BMP. It does not redact PDFs or video.

**How does it find sensitive text?**
It reads the text in the picture with OCR (the [RapidOCR](https://github.com/RapidAI/RapidOCR) engine), then matches
it against patterns for emails, phone numbers, links and so on, and against the names you give it.

**Can it miss something?**
Yes. Text recognition is not perfect, so always check the Result view before you share a picture. A solid box is more
foolproof than blur for tiny text.

**Is blur safe, or can it be undone?**
A strong blur of normal-sized text cannot be read back, but a light blur on tiny text can leave letter shapes.
redacteasy's default is fairly strong; for the most sensitive details choose a solid box or raise the blur strength
in Advanced mode (Look section).

**Does it remove hidden metadata (location, camera)?**
Exported pictures are re-encoded from the pixels, so no metadata is carried over.

**Which languages can it read?**
It is tested on English text. Other languages are untested.

## Is it private?

Yes. Everything happens on your computer. The OCR models are inside the downloaded package, so reading
text works offline. The one-time setup only downloads software from pypi.org; no image or setting is sent
anywhere. Exported pictures carry no hidden metadata (location, camera, etc.).

Two things worth knowing about the clipboard: a screenshot you take sits on the Windows clipboard (and in
clipboard history, Win+V, if you switched it on) until something replaces it, and the finished picture is put there
when you copy it. Clear the history if the original must not linger.

Your rules (they may contain real client names) are saved in `.redacteasy` in your user folder, never in
this app folder. If you export or save into a folder that syncs to the cloud (Google Drive, OneDrive,
Dropbox ...), redacteasy warns you first.

## Troubleshooting

| What you see | What to do |
|---|---|
| "Python was not found" | Install Python from python.org (leave "py launcher" ticked), then try again. |
| Setup says the secure download failed | An antivirus or company network is blocking it. Try another network, or ask IT to allow `pypi.org` and `files.pythonhosted.org`. |
| "Windows is missing a Microsoft component" | Click Yes to open the download page for the free *Visual C++ Redistributable*, install it, and start again. |
| "Your Python was installed without Tk" | Run the Python installer again, choose **Modify**, and tick **tcl/tk and IDLE**. |
| Some small text isn't found | Left panel > Look > raise **OCR scale** to 2.0, or drag a box over it yourself. |
| A real name wasn't covered | Add it in the **Names** box (Easy) or section (Advanced). If the text is blurry or tiny, drag a box over it. |
| Something else | Details are saved in `%LOCALAPPDATA%\redacteasy\last-error.txt`. |

**It is not perfect.** Reading text from pictures can miss or misread things, so always check the Result view
before you share anything. A solid box is more foolproof than blur for tiny text (the Look section in Advanced mode).

## Reporting a problem

Found a bug, or a kind of text it misses? Please [open an issue](https://github.com/jNsatiable/redacteasy/issues).
**Do not attach a screenshot that still shows real client or personal information** - this is a public page. Redact
it first (with redacteasy), or describe what is on it ("a phone number in a table cell, small grey text"). Security
problems: see [SECURITY.md](SECURITY.md).

## Uninstall

Delete the redacteasy folder, then (optional) these three folders in your user area:
`%LOCALAPPDATA%\redacteasy` (the downloaded components), `%USERPROFILE%\.redacteasy` (your rules) and
`%USERPROFILE%\redacteasy-out` (exported pictures).

## Credits

Created by [Joefer Traya](https://github.com/jNsatiable) and built with [Claude Code](https://claude.com/claude-code),
Anthropic's AI coding assistant.

## License

[MIT](LICENSE) - free to use, copy and modify, provided "as is" with no warranty. That matters here: the tool can
miss sensitive text, so check every result yourself. The components that setup downloads are not part of this
project; they come from pypi.org and keep their own licences (MIT, BSD, Apache or MPL).

---

## For developers

Layout: `Start redacteasy.bat` -> `app/launcher.pyw` (checks/installs libraries into
`%LOCALAPPDATA%\redacteasy\libs-pyXY`, then runs `app/redacteasy_gui.py`). Core logic is in
`app/redacteasy.py`; the GUI reuses it, so the command line and the GUI always behave the same. See
[CONTRIBUTING.md](CONTRIBUTING.md) to help.

```powershell
pip install -r requirements.txt
pip install -e . --no-deps          # adds the `redacteasy` and `redacteasy-gui` commands
```

```powershell
redacteasy shot.png --review                # -> ~\redacteasy-out (+ ORIGINAL-containing review files)
redacteasy shots\ -o D:\clean\              # a folder
redacteasy shot.png --dump-text             # what the OCR reads (to build your terms)
redacteasy shot.png --blur-strength 0.4 --action box
```

- **OCR engine:** `rapidocr` 3.x (any Python 3.9+), falling back to `rapidocr_onnxruntime` 1.x (Python < 3.13) if
  that is what's installed. Both ship their models in the pip package.
- **Rules lookup:** `-c FILE`, else `$REDACTEASY_RULES`, else `~/.redacteasy/rules.yaml`, else `app/rules.yaml`.
- **`--review`** writes your ORIGINAL screenshots next to the output, so the command line refuses to do it
  inside a cloud-synced folder (`--allow-synced` overrides). The GUI never writes them.
- **Look and feel:** `app/redacteasy_ui.py` (CustomTkinter: rounded cards, an iOS-style switch, the popover menu).
  The behaviour lives in `app/redacteasy_gui.py`; the UI module only builds widgets.
- **Tests:** `python app/launcher.pyw -c app/samples/sample_rules.yaml --selftest OUTDIR app/samples/kanban.png`
  drives the real GUI end to end and screenshots it. `python app/make_sample.py` rebuilds the fictional demo board.
- Tested on Windows 11 with Python 3.11. Newer Pythons should work (the libraries publish wheels for 3.12-3.14)
  but are untested.
