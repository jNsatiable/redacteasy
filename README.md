# redacteasy

**Hide client names, emails, links, phone numbers and logos in a screenshot - before you share it.**
Open a picture, see what will be covered, click to adjust, export. It runs on your own computer:
your images are never uploaded.

## See it

**1. Review:** pink areas are what will be covered. Everything on the left is a setting you can change by hand.

![The Review view: pink boxes show what will be covered, with the settings panel on the left](docs/screenshot-review.png)

**2. Adjust:** click a pink area to leave it visible (it turns into a dashed outline), or drag to cover something
yourself (blue). Here the contact details were switched to a solid blue box.

![Adjusting: one area left visible, one drawn by hand, the look changed in the settings](docs/screenshot-adjust.png)

**3. Result:** the finished picture, ready to export.

![The Result view: names, links, emails, phone numbers and logos blurred](docs/screenshot-result.png)

*(These show a made-up board with fictional clients. It comes with the app: Help > Try the demo.)*

## Quick start (Windows)

1. On this page click the green **Code** button, then **Download ZIP**.
2. Right-click the ZIP file and choose **Extract All...** (don't run it from inside the ZIP).
3. Open the extracted folder and **double-click `Start redacteasy.bat`**.
4. **First time only:** a window asks to download a few free components (about 100 MB; it needs about
   300 MB of disk space). Click **Download and continue** and wait a few minutes. It happens once.
5. In the window that opens, click **Try the demo** to see how it works, or **Open images...** to use your own.

**You need Python 3.9 or newer.** If you don't have it, `Start redacteasy.bat` tells you and offers to open
the download page ([python.org](https://www.python.org/downloads/windows/)). Install it, leave **"py launcher"**
ticked, then double-click `Start redacteasy.bat` again.

> **"Windows protected your PC"?** Files downloaded from the internet often show this. Click
> **More info**, then **Run anyway**. `Start redacteasy.bat` is plain text; you can open it in Notepad and read it.
> Drag pictures onto `Start redacteasy.bat` to open them straight away.

**Rather not run a `.bat` file?** Double-click **`app\launcher.pyw`** instead. It does the same thing and needs the
same Python. (The `.bat` only adds two conveniences: it picks a suitable Python version, and it shows a friendly
message if Python is missing.)

**What does `Start redacteasy.bat` actually do?** It is about 40 lines of plain text; open it in Notepad and read
it before you run it. It only (1) looks for Python on your computer, (2) starts `app\launcher.pyw` with it, and
(3) if there is no Python, prints a message and offers to open python.org. It downloads nothing, installs
nothing, changes no settings, deletes nothing and does not need administrator rights. The one-time download of
components is done later by `launcher.pyw`, only after you click the button. Windows shows a warning for any script
you download from the internet; that is about where the file came from, not about this file, so run it only if
you trust this project, and read the source first (it is all here, plain text).

## How to use it

1. **Open images** (Ctrl+O) - PNG, JPG, WEBP or BMP.
2. **Names tab:** type the client names to hide, one per line (companies, brands, people, project names).
   Emails, links, phone numbers, @handles, QR codes and so on are found automatically.
3. **Review view:** pink areas will be covered.
   - **Click** a pink area to leave it visible (a wrong guess).
   - **Drag** on the picture to cover something yourself. **Right-click** your own area to remove it.
4. **Result view:** the finished picture. **Look at it closely** - automatic text reading can miss things.
5. **Export this image** (Ctrl+E). The picture is saved in `redacteasy-out` in your user folder
   (Help > Open the output folder). The original is never changed.
6. **Rules > Save rules** keeps your names and settings for next time; they load automatically.

Settings you can change (left panel): blur, pixelate or a solid **colour box**; blur strength; box colour;
what to look for; your own patterns; fixed areas that are always covered; logos to find.

## Is it private?

Yes. Everything happens on your computer. The OCR models are inside the downloaded package, so reading
text works offline. The one-time setup only downloads software from pypi.org; no image or setting is sent
anywhere. Exported pictures carry no hidden metadata (location, camera, etc.).

Your rules (they may contain real client names) are saved in `.redacteasy` in your user folder, never in
this app folder. If you export or save into a folder that syncs to the cloud (Google Drive, OneDrive,
Dropbox ...), redacteasy warns you first.

## When something goes wrong

| What you see | What to do |
|---|---|
| "Python was not found" | Install Python from python.org (leave "py launcher" ticked), then try again. |
| Setup says the secure download failed | An antivirus or company network is blocking it. Try another network, or ask IT to allow `pypi.org` and `files.pythonhosted.org`. |
| "Windows is missing a Microsoft component" | Click Yes to open the download page for the free *Visual C++ Redistributable*, install it, and start again. |
| "Your Python was installed without Tk" | Run the Python installer again, choose **Modify**, and tick **tcl/tk and IDLE**. |
| Some small text isn't found | Left panel > Look > raise **OCR scale** to 2.0, or drag a box over it yourself. |
| A real name wasn't covered | Add it in the **Names** tab. If the text is blurry or tiny, drag a box over it. |
| Something else | Details are saved in `%LOCALAPPDATA%\redacteasy\last-error.txt`. |

**It is not perfect.** Reading text from pictures can miss or misread things, so always check the Result view
before you share anything. A solid box is more foolproof than blur for tiny text (Look tab).

## Uninstall

Delete the redacteasy folder, then (optional) these three folders in your user area:
`%LOCALAPPDATA%\redacteasy` (the downloaded components), `%USERPROFILE%\.redacteasy` (your rules) and
`%USERPROFILE%\redacteasy-out` (exported pictures).

## License

[MIT](LICENSE) - free to use, copy and modify, provided "as is" with no warranty. That matters here: the tool can
miss sensitive text, so check every result yourself. The components that setup downloads are not part of this
project; they come from pypi.org and keep their own licences (MIT, BSD, Apache or MPL).

---

## For developers

Layout: `Start redacteasy.bat` -> `app/launcher.pyw` (checks/installs libraries into
`%LOCALAPPDATA%\redacteasy\libs-pyXY`, then runs `app/redacteasy_gui.py`). Core logic is in
`app/redacteasy.py`; the GUI reuses it, so the command line and the GUI always behave the same.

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
- **Tests:** `python app/launcher.pyw -c app/samples/sample_rules.yaml --selftest OUTDIR app/samples/kanban.png`
  drives the real GUI end to end and screenshots it. `python app/make_sample.py` rebuilds the fictional demo board.
- Tested on Windows 11 with Python 3.11. Newer Pythons should work (the libraries publish wheels for 3.12-3.14)
  but are untested.
