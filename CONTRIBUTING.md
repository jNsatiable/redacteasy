# Contributing

Thanks for helping. redacteasy is a small, local-only Windows tool; the goal is that a non-coder can download it
and use it right away.

## Ground rules

- **Stay local.** No telemetry, no uploads, no network code beyond the one-time setup of libraries.
- **No real data in the repo.** Sample images and rules must use fictional names (see `app/samples/`).
  Never attach a screenshot containing real client or personal information to an issue or pull request.
- Keep Easy mode simple; new options belong in Advanced mode and should show only when they apply.

## Setup

```powershell
pip install -r requirements.txt
pip install -e . --no-deps
```

The core logic is `app/redacteasy.py`, the GUI behaviour is `app/redacteasy_gui.py`, and the widgets are
`app/redacteasy_ui.py`. See "For developers" in the [README](README.md).

## Before you open a pull request

Run the GUI self-test, which drives the real window end to end and screenshots it:

```powershell
python app/launcher.pyw -c app/samples/sample_rules.yaml --selftest OUTDIR app/samples/kanban.png
```

Replace `OUTDIR` with a folder outside any cloud-synced directory. Describe what you changed and how you checked it.
