# SnagCopy — instant screen text extraction for Windows

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Windows 10/11 x64](https://img.shields.io/badge/Windows-10%20%7C%2011%20x64-0078D6?logo=windows&logoColor=white)](#requirements)
[![Latest release](https://img.shields.io/github/v/release/killerandcreator-blip/snagcopy?label=release&color=2563EB)](https://github.com/killerandcreator-blip/snagcopy/releases/tag/v1.1.0)
[![Local-only OCR](https://img.shields.io/badge/OCR-local--only-0F172A)](#privacy-and-license)

SnagCopy lives quietly in the Windows system tray. Press **Win + Shift + X**,
drag a rectangle over anything on your screen, and the text inside that rectangle
is recognised locally and copied to your clipboard automatically — ready to paste
with `Ctrl + V`.

It works like the Windows Snipping Tool, except the result is **text**, not an
image. Everything happens on your PC: no account, no cloud, no telemetry, and
screenshots are never written to disk.

**Version 1.1.0** · Windows 10 (1809+) / Windows 11, 64-bit · MIT License

## Download

[**Portable ZIP — Windows x64**](https://github.com/killerandcreator-blip/snagcopy/releases/download/v1.1.0/SnagCopy-1.1.0.0-win64.zip) · [MSIX test build](https://github.com/killerandcreator-blip/snagcopy/releases/download/v1.1.0/SnagCopy_1.1.0.0_x64.msix) · [SHA-256 checksums](https://github.com/killerandcreator-blip/snagcopy/releases/download/v1.1.0/SHA256SUMS.txt) · [Release notes](https://github.com/killerandcreator-blip/snagcopy/releases/tag/v1.1.0)

| Download | Size | Notes |
| --- | --- | --- |
| [SnagCopy-1.1.0.0-win64.zip](https://github.com/killerandcreator-blip/snagcopy/releases/download/v1.1.0/SnagCopy-1.1.0.0-win64.zip) | 19.3 MB | Portable one-folder build. Extract it and run `SnagCopy\SnagCopy.exe`; no Python or internet connection is required. Unsigned, so Windows SmartScreen may warn. |
| [SnagCopy_1.1.0.0_x64.msix](https://github.com/killerandcreator-blip/snagcopy/releases/download/v1.1.0/SnagCopy_1.1.0.0_x64.msix) | 20.6 MB | Test-signed MSIX with the `SnagCopyStartup` startup task. Requires trusting the dev certificate or sideloading/developer mode — see [MSIX packaging notes](#packaging-msix-for-the-microsoft-store). |

## Demo

![Animated demo of SnagCopy: press Win + Shift + X, drag over sample text, and the text is copied to the clipboard](docs/assets/snagcopy-demo.gif)

*Illustrative animation with synthetic sample text — not a capture of a real desktop. SnagCopy itself keeps everything on your PC and never writes screenshots to disk.*

**Three steps:** press `Win + Shift + X` → drag over the text you want → paste anywhere with `Ctrl + V`.

If SnagCopy saves you time, a ⭐ on GitHub helps other Windows users find it. You can also [☕ buy me a coffee](https://buymeacoffee.com/stevy_me) to support development.

---

## Features

- **Global hotkey** (`Win + Shift + X` by default, configurable) that works while
  SnagCopy is in the background.
- **Fullscreen selection overlay** across *all* monitors, with a darkened screen, a
  live selection rectangle, size indicator, `Esc` / right-click to cancel.
- **Local OCR** using the OCR engine built into Windows 10/11, with **Tesseract OCR**
  as an optional fallback you can install separately.
- **Automatic clipboard copy** of the recognised text, keeping line breaks and
  paragraph gaps; the copy is retried if the clipboard is briefly busy.
- **"Text copied!"** / **"No text detected"** toast notifications that never steal
  keyboard focus; focus returns to the application you were using so you can paste
  right away.
- **Local capture history** — last 20 extractions, searchable, copyable, clearable,
  and switchable off. Stored only in `%APPDATA%\SnagCopy\history.json`.
- **Tray menu**: Extract Text, History…, Settings…, Exit.
- **Settings**: hotkey (with a *Record…* button), OCR engine and languages, Tesseract
  path, upscaling, dark-background inversion, notification options, capture history
  on/off, *Start with Windows*.
- **Reliability**: watchdog with overlay/OCR timeouts, busy-state recovery and late
  result rejection; one automatic OCR retry at a different scale.
- **Low overhead**: no keyboard hook, no polling, no continuous screen capture; the
  hotkey uses `RegisterHotKey` and screenshots are taken only when you ask.

---

## What's new in 1.1.0

- **Python 3.13 + modular WinRT** — the old monolithic `winsdk` package is replaced
  by the `winrt-*` projection packages; the WinRT OcrEngine is created once and
  reused (cached per language) instead of on every extraction.
- **Faster OCR path** — prepared images are passed straight to the OCR engine as
  BGRA bitmaps instead of being PNG-encoded and decoded first.
- **Small-selection accuracy** — tight crops are padded with a thin border in the
  selection's own background colour (12 px by default) before upscaling. If a
  first recognition pass returns no text, SnagCopy retries once at a different
  upscale factor.
- **Stuck-operation recovery** — a watchdog on the UI thread enforces timeouts for
  the selection overlay (180 s) and OCR (20 s), cancels stuck work, clears the busy
  flag and window, and ignores late results from an abandoned extraction.
- **Capture history (local only)** — the last 20 non-empty extractions are stored
  on this PC, searchable from the tray's **History…** window. You can copy an old
  entry again, clear everything with one button, or switch recording off.
- **Clipboard retry** — the whole clipboard copy is retried up to three times with a
  short back-off when another application briefly holds the clipboard open.
- **Smoother selection overlay** — only the dimmed base layer is converted to a Tk
  image; the full-brightness selection is cropped from the same image.
- **Version details and icon embedded in `SnagCopy.exe`**; one-folder PyInstaller
  build; **MSIX package** for the Microsoft Store with a `StartupTask` that powers
  *Start with Windows*.
- **Measured performance and reliability tests** — see below.

---

## Requirements

| Item | Notes |
| --- | --- |
| Windows 10 (1809+) or Windows 11, x64 | Developed and tested on Windows 10 Pro 22H2 (build 19045), two monitors. |
| Python 3.13, 64-bit | Required to run from source or rebuild. Tested with **Python 3.13.14**. `requirements.txt` installs the `winrt-*` packages; `winsdk` is no longer used. |
| Windows OCR language pack | Ships with Windows for your display language. This machine reports `en-GB`, `en-US`. |
| Tesseract OCR (optional) | Only needed if you prefer Tesseract or your Windows install has no OCR language. Not bundled. |

Running the pre-built `SnagCopy.exe` or installing the MSIX package does not
require Python. No administrator rights are needed for the normal/EXE build.

---

## Measured performance

**Test setup.** Windows 10 Pro 22H2 (build 19045), 64-bit, two monitors
(1920×1080 + 1366×768, virtual desktop 3286×1080). "Before" is the original 1.0.0
source on Python 3.10.11 + `winsdk`; "After" is 1.1.0 on Python 3.13.14 + `winrt-*`.
Both were measured in the same session with the same generated test images. The
machine is a shared desktop, so absolute times vary with CPU load; the comparisons
below were re-run back to back.

### OCR per extraction (Windows OCR, warm)

Median of 13 warm calls after 3 warm-ups (16 calls per case). Every run of every
case returned the exact expected text (16/16 non-empty in both builds).

| Case | Before 1.0.0 | After 1.1.0 | Change |
| --- | ---: | ---: | ---: |
| Small UI text, 14 px, 520×34 | 22.1 ms | 17.9 ms | −19% |
| Dark mode text, two lines, 520×84 | 39.3 ms | 29.1 ms | −26% |
| One word, 170×48 | 15.6 ms | 12.5 ms | −20% |
| Large paragraph, 760×300 | 78.3 ms | 54.0 ms | −31% |
| Tight 13 px crop, 150×28 | 11.7 ms | 9.4 ms | −20% |

These times include `prepare_image` and the complete OCR round trip. The new
version's `prepare_image` is actually slower in isolation because it adds the
padding border and a larger canvas — that cost is more than recovered by the OCR
path:

| Component | Before 1.0.0 | After 1.1.0 |
| --- | --- | --- |
| Cold WinRT API import | 331–438 ms | 33–42 ms |
| First `OcrEngine` creation | 7.1–9.6 ms | 3.3–4.0 ms |
| Cached `OcrEngine` lookup | not cached (new engine per call) | 0.004–0.005 ms |
| `prepare_image` (460×40 sample) | 4.0–4.5 ms → 1380×120 | 8.8–8.9 ms → 1452×192 (border + scaling) |
| Image hand-off per OCR call | PNG encode **36.7–48.3 ms**, then stream + decoder | raw BGRA **3.2–3.8 ms** + `SoftwareBitmap` **14.7–18.7 ms** |
| Steady-state overlay create | 140–161 ms | 109–120 ms |
| Overlay create + first update | 186–206 ms | 148–167 ms |

Notes:

- **Overlay** times are for the full 3286×1080 virtual desktop using the same Tk
  root; steady-state create is about 20–26% faster.
- **Capture** showed no reliable speed-up in these runs (warm median 67.0 ms before
  vs 66.6 ms after in one run; 58.1 vs 65.7 ms in another). What 1.1.0 adds is a
  per-thread reused `mss` grabber and a startup warm-up so the first capture does
  not pay initialisation cost; the final build's two end-to-end runs logged
  `capture=127.7 ms` (first, cold) and `79.1 ms` (second, warm) on real extractions.
- **Clipboard** speed is not claimed to have improved: warm copies are typically
  0.2–2 ms in both builds. When another program briefly holds the clipboard, the
  new retry may add about 30 ms but the copy succeeds instead of failing.
- **End-to-end in the built EXE** (1.1.0, Windows OCR): startup to hotkey-ready
  1.5–2.2 s in the final build's two runs (0.7–2.1 s on earlier runs; warm vs cold
  file cache). A real 49-character, two-line extraction logged
  `capture=79.1 ms overlay=184.8 ms ocr_prepare=36.3 ms ocr_recognise=74.0 ms clipboard=3.1 ms`
  with `total=527.6 ms` of active work (752.1 ms on the first, cold run), plus the
  time spent dragging the selection (the measured hotkey-to-clipboard round trip
  was 787–855 ms). Timings are written to `snagcopy.log` on every extraction (never
  the recognised text).

### Reliability and accuracy checks

All of the following were executed against the 1.1.0 source or the built EXE with
the Windows OCR engine (Tesseract is not installed on this machine, so Tesseract
paths were exercised with mocks/error cases only).

- **Border padding on tight crops** — three single-line samples tightly cropped
  to the text pixels (16 px, 20 px and 14 px): at `border_px=0` all three were
  garbled or empty (e.g. `''`, `'The\n…'`, a wrongly split line); at 4, 8, 12 and
  20 px all three returned the exact text. A white border without inversion failed
  on dark/blue backgrounds in earlier experiments, which is why the border uses the
  selection's own detected background colour. Default `BORDER_PX = 12`.
- **Empty-result retry** — with a mocked first pass returning empty, the second
  pass at a different scale recovered the text (`attempts=2`, retry note logged);
  a truly blank image returned empty on both passes (`attempts=2`); the built EXE
  logged a blank selection as `0 characters, attempts=2` and left the clipboard
  untouched.
- **Watchdog / recovery** — abandoned overlay (alt-tabbed or hidden) is cancelled
  and reported; overlay timeout cancels the overlay and clears busy; OCR timeout
  with a blocked worker ignores the late result and a new extraction succeeds;
  blank, OCR-error, Esc-cancel, history-off, search, clear, Escape-close and
  timing-log paths all passed. Log hygiene was checked: no extracted text appears
  in the log.
- **History** — capacity of 20, newest first, non-empty only, search across text /
  engine / timestamp, clear deletes the file, off-switch stops recording, corrupt
  file tolerated; UI and tray tests passed.
- **Multi-monitor** — layout primary (0,0,1920,1080) + second (1920,0,3286,768):
  virtual capture 3286×1080, OCR succeeded, and a selection drag on the second
  monitor produced the correct overlay and size label.
- **Built EXE end-to-end** — hotkey registration, real screen selection, Windows
  OCR copying the expected text to the clipboard, blank selection leaving the
  clipboard alone and reporting 0 characters, app still running, clean log,
  `history.json` written with the extracted text, version resource and icon
  present.
- **MSIX** — package builds, signature verifies, contents unpack correctly
  (`SnagCopy.exe` hash matches the EXE build; manifest identity `SnagCopy`,
  version `1.1.0.0`, x64; `runFullTrust` only; startup task `SnagCopyStartup`
  present; six tile assets).

**Not verified live:** this machine does not have sideloading / developer mode
enabled and the assistant session is not elevated, so the MSIX could not be
installed with `Add-AppxPackage` (0x800B0109 for the CurrentUser-only test
certificate, then 0x80073CFF with sideloading disabled). The packaged
*Start with Windows* task and package identity therefore could not be exercised
inside a real installed package. The Python branches are covered with a mocked
`StartupTask` (11 checks passed), the real WinRT API surface was inspected, and
the package is ready to install once a signing certificate is trusted in
`LocalMachine\TrustedPeople` (via `install_msix_dev.ps1` from an elevated
prompt) or it is submitted through the Store.

---

## Project structure

```text
SnagCopy/
├── snagcopy/
│   ├── __init__.py       package metadata (__version__ = "1.1.0")
│   ├── __main__.py       `python -m snagcopy` entry point
│   ├── app.py            controller, extraction flow, watchdog/recovery, CLI
│   ├── capture.py        screen capture (mss) with reused grabber + warm-up
│   ├── clipboard.py      clipboard copy helper with whole-operation retry
│   ├── config.py         settings model, validation, JSON persistence, logging
│   ├── diagnostics.py    environment / OCR engine report (--diagnose)
│   ├── history.py        local history store (last 20 extractions)
│   ├── history_ui.py     History window (search, copy, clear, off switch)
│   ├── hotkey.py         hotkey parsing, RegisterHotKey listener, recorder
│   ├── icon.py           programmatically drawn tray/exe icon
│   ├── notify.py         non-activating toast notifications
│   ├── ocr.py            Windows OCR (winrt-*), image prep, border, retry
│   ├── overlay.py        fullscreen multi-monitor selection overlay
│   ├── settings_ui.py    settings dialog
│   ├── tray.py           system tray icon and menu (pystray)
│   └── winapi.py         DPI, clipboard, monitors, packaged startup task, Run key
├── packaging/
│   ├── generate_assets.py        draws MSIX tile PNGs
│   └── msix/
│       ├── AppxManifest.xml      package manifest (identity + startupTask)
│       └── Assets/               generated tile PNGs
├── run_snagcopy.pyw     double-click / pythonw launcher
├── requirements.txt      runtime dependencies (Pillow, mss, pystray, winrt-*)
├── snagcopy.spec        PyInstaller definition (one-folder + version + icon)
├── version_info.txt      Windows version resource for SnagCopy.exe
├── build.ps1             builds dist\SnagCopy\SnagCopy.exe
├── build_msix.ps1        builds/signs dist\SnagCopy_1.1.0.0_x64.msix
├── install_msix_dev.ps1  elevated helper: trust dev cert + install MSIX
├── LICENSE               MIT
├── PRIVACY.md            privacy policy
├── STORE_LISTING.md      Microsoft Store description and submission notes
└── README.md
```

Build outputs go to `dist/` and `build/`; local virtual environments are not
part of the source tree.

---

## Installation from source

Open **PowerShell** in the project folder:

```powershell
cd C:\path\to\SnagCopy

py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Verify that the OCR engine is available:

```powershell
.\.venv\Scripts\python.exe -m snagcopy --diagnose
```

Expected output (abridged):

```text
SnagCopy 1.1.0
Python 3.13.14 on Windows-10-10.0.19045-SP0
Windows build: 10.0.19045
Virtual screen: 3286x1080 at (0, 0)

Windows OCR: OK - ready (en-GB, en-US)
Tesseract:   UNAVAILABLE - Tesseract is not installed or was not found. ...
```

`Tesseract: UNAVAILABLE` is fine — SnagCopy uses Windows OCR by default.

### Optional: install Tesseract OCR

Only needed if you want Tesseract as the OCR engine. Not bundled with the EXE or
MSIX.

```powershell
winget install --id UB-Mannheim.TesseractOCR -e
```

If Tesseract is installed in a non-standard folder, set its path in
**Settings → Tesseract program** (SnagCopy also looks in `PATH`,
`C:\Program Files\Tesseract-OCR` and `%LOCALAPPDATA%\Programs\Tesseract-OCR`).

---

## Running SnagCopy

```powershell
.\.venv\Scripts\pythonw.exe .\run_snagcopy.pyw
```

`pythonw.exe` starts SnagCopy without a console window. Nothing appears on screen
except a blue icon in the **system tray** (bottom-right corner; on Windows 11 click
the `^` arrow to see hidden icons). You can also run:

```powershell
.\.venv\Scripts\python.exe -m snagcopy
```

**Starting with Windows:** open the tray menu → **Settings…** → tick **Start
SnagCopy when I sign in to Windows** → **Save**.

- For source / one-folder EXE builds, SnagCopy writes one value, `SnagCopy`,
  under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`.
- Inside the MSIX package it enables the package's own startup task
  (`SnagCopyStartup`), which also appears in Task Manager → Startup apps.

SnagCopy is single-instance: starting it again shows a short message telling you
it is already in the tray.

---

## Usage

1. Press **Win + Shift + X** (works from any application).
2. The screen is dimmed and frozen. **Click and drag** a rectangle around the text
   you want. A size label follows the selection.
3. Release the mouse button. The text is recognised locally, copied to the
   clipboard, and a notification appears:
   - **"Text copied!"** with the character/line count, engine and duration;
   - **"No text detected"** if the selection contained no readable text.
4. Paste anywhere with `Ctrl + V`.

**Cancel** a capture at any time with `Esc`, a right-click, or by clicking without
dragging. If OCR is still running when you cancel, its late result is ignored.

### Tray menu

| Item | Action |
| --- | --- |
| **Extract Text (hotkey)** | Same as pressing the global hotkey. Left-clicking the tray icon does the same. |
| **History…** | Opens the local capture history window. |
| **Settings…** | Opens the settings dialog. |
| **Exit** | Unregisters the hotkey and quits SnagCopy. |

### History window

Open **tray icon → History…**.

- Shows the last **20** non-empty extractions, newest first, with date/time,
  engine, character count and a text preview.
- **Search** filters by substring in the text, engine name or timestamp; **Clear
  search** resets it.
- Selecting an entry shows its full text; **Copy selected** puts it back on the
  clipboard.
- **Save capture history on this PC** switches recording on/off (same setting as
  in Settings). Turning it off stops new entries; existing entries stay until you
  clear them.
- **Clear history** asks for confirmation, then deletes `history.json` and every
  entry. It cannot be undone.

History is stored only in `%APPDATA%\SnagCopy\history.json`. Nothing is uploaded.

---

## Settings

Open **tray icon → Settings…**. Changes take effect when you click **Save**.

| Setting | Description |
| --- | --- |
| **Engine** | `Auto` tries Windows OCR first and falls back to Tesseract; or force one engine. |
| **Windows OCR language** | Language tag such as `en-US`, `de-DE`, `fr-FR`. Leave blank to use your Windows account languages. The dropdown lists the recognisers installed on your PC. |
| **Tesseract language** | Tesseract language code(s), e.g. `eng` (default), `deu`, or `eng+deu`. |
| **Tesseract program** | Path to `tesseract.exe`. Leave blank to auto-detect. |
| **Upscaling** | `Auto` enlarges small selections; you can also force 1×–4×. |
| **Invert dark captures** | Detects light text on a dark background and inverts the image before OCR. |
| **Trim trailing blank lines** | Removes trailing whitespace from the copied text. |
| **Global hotkey** | Type a combination (e.g. `Win+Shift+X`, `Ctrl+Alt+F9`) or click **Record…** and press it. The shortcut must include Ctrl, Alt or Win. |
| **Show a notification after each capture** | Enables/disables toast notifications. |
| **Notification time** | How long the toast stays visible (0.5–30 seconds). |
| **Start SnagCopy when I sign in to Windows** | Adds/removes the startup entry (registry value or MSIX startup task). |
| **Save capture history on this PC** | Stores the last 20 extractions locally; never uploaded. |
| **Check OCR engines** | Shows live diagnostics for the OCR back-ends inside the dialog. |

If the new hotkey cannot be registered, SnagCopy explains the problem, keeps the
previous hotkey active, and leaves the dialog open so you can pick another.

### Command-line options

| Command | Result |
| --- | --- |
| `python -m snagcopy` | Start SnagCopy (tray icon, hotkey). |
| `python -m snagcopy --diagnose` | Print environment, OCR engines, languages and file locations, then exit. |
| `python -m snagcopy --version` | Print the version and exit. |

### Files SnagCopy uses

Everything lives in `%APPDATA%\SnagCopy\` unless the `SNAGCOPY_DATA_DIR`
environment variable points elsewhere.

| Path | Purpose |
| --- | --- |
| `settings.json` | Your settings (created on first save). |
| `history.json` | Last 20 non-empty extracted texts (when history is enabled). |
| `snagcopy.log` | Rotating diagnostic log (max 512 KB × 3 files). Never contains recognised text or screenshots. |

No screenshots are ever stored. Delete `settings.json` to reset to defaults; use
**Clear history** (or delete `history.json`) to erase history.

---

## How it works

1. **Hotkey** — `RegisterHotKey(MOD_WIN | MOD_SHIFT, 'X')` runs on a dedicated
   thread with a Win32 message loop, so Windows posts `WM_HOTKEY` regardless of
   which application has focus. No keyboard hook, no polling, zero idle CPU.
2. **Capture & overlay** — one screenshot of the whole virtual desktop is taken
   with `mss` using a per-thread reused grabber (warmed up at startup). The
   overlay window covers every monitor; outside the selection the frozen image is
   dimmed (only that dimmed base is converted to a Tk `PhotoImage`), while the
   dragged rectangle shows the original pixels.
3. **OCR (background thread)** — the selected region is padded with a thin border
   in the median colour of its outer edge (tight crops only), optionally inverted
   for dark backgrounds, upscaled when small, and converted straight to a
   `SoftwareBitmap` (BGRA8) with pre-allocated buffers. The cached WinRT
   `OcrEngine` recognises it. If the first pass returns nothing, one retry runs at
   a different scale. Tesseract stays available as an optional engine.
4. **Clipboard & notification** — text is placed on the clipboard as
   `CF_UNICODETEXT`, retrying the whole operation up to 3 times if another app
   holds the clipboard open. A non-activating toast reports success, no text, or
   the error.
5. **History** — non-empty results are stored (if enabled) in `history.json`; the
   copy attempt does not depend on history and history never affects the clipboard.
6. **Focus** — SnagCopy gives focus back to the window that was active before the
   overlay opened, so `Ctrl + V` works immediately even while OCR is running.
7. **Watchdog** — every 500 ms the UI thread checks job age. A selection older
   than 180 s or OCR older than 20 s is cancelled, the overlay is closed, the busy
   state is cleared, and results from an abandoned generation are discarded. Busy
   state and overlay are always reset on errors.

All Tk widgets live on the main thread; the hotkey, tray and OCR worker each use
their own thread and communicate through thread-safe queues/events.

---

## Packaging: standalone EXE (PyInstaller, one-folder)

### Build

```powershell
# from the project folder, with .venv created from Python 3.13
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

`build.ps1` installs `requirements.txt` + PyInstaller into `.venv` and runs:

```powershell
.\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm snagcopy.spec
```

Result: **`dist\SnagCopy\SnagCopy.exe`** plus `dist\SnagCopy\_internal\`.
`snagcopy.spec`:

- collects the modular `winrt-*` projection (no `winsdk`);
- generates `snagcopy.ico` at build time and embeds it in the EXE;
- embeds `version_info.txt` (File/Product version **1.1.0.0**, product name
  `SnagCopy`, description "SnagCopy - instant screen text extraction",
  copyright "Copyright (c) 2026 SnagCopy contributors");
- builds in one-folder mode without a console window.

To distribute, share the whole `dist\SnagCopy` folder — the EXE needs
`_internal` next to it. SnagCopy.exe is not code-signed with a trusted
certificate, so Windows SmartScreen may warn on other PCs (**More info → Run
anyway**). Tesseract is not bundled.

---

## Packaging: MSIX for the Microsoft Store

### 1. Prerequisites

- The EXE build above (`dist\SnagCopy\SnagCopy.exe`).
- `makeappx.exe` and `signtool.exe` from the Windows SDK. If the SDK is not
  installed, download the NuGet package `Microsoft.Windows.SDK.BuildTools`
  (x64 tools live under `bin\<version>\x64`). Example:

  ```powershell
  $dir = "$env:TEMP\sdkbt"; New-Item -ItemType Directory -Force $dir | Out-Null
  $nupkg = Join-Path $dir "buildtools.nupkg"
  Invoke-WebRequest "https://api.nuget.org/v3-flatcontainer/microsoft.windows.sdk.buildtools/10.0.28000.3231/microsoft.windows.sdk.buildtools.10.0.28000.3231.nupkg" -OutFile $nupkg
  Expand-Archive $nupkg (Join-Path $dir "extracted") -Force
  # pass -BuildToolsDir (Join-Path $dir "extracted") to build_msix.ps1
  ```

- A code-signing certificate for local sideloading tests (the Store re-signs
  packages you submit). A self-signed `CN=SnagCopy` certificate in
  `Cert:\CurrentUser\My` works together with `install_msix_dev.ps1`.

### 2. Manifest and assets

`packaging\msix\AppxManifest.xml` defines:

- `Identity Name="SnagCopy"`, `Publisher="CN=SnagCopy"`, `Version="1.1.0.0"`,
  x64 — **replace Name, Publisher and PublisherDisplayName with the values from
  Partner Center → Product management → Product identity before submitting**;
- full-trust desktop application (`runFullTrust` only, no network capability);
- a `windows.startupTask` extension with `TaskId="SnagCopyStartup"`,
  `Enabled="false"`, `DisplayName="SnagCopy"` — this is what the *Start with
  Windows* checkbox enables inside the package;
- six logos in `packaging\msix\Assets`, generated by
  `python packaging\generate_assets.py` (already checked in).

The `is_packaged()` helper in `winapi.py` only treats a process as packaged when
its package family name starts with `SnagCopy_`; Python launched from a venv
(including Microsoft Store Python, which has its own package identity) is still
treated as unpackaged and uses the registry startup entry.

### 3. Build and sign

```powershell
$bt = "$env:TEMP\sdkbt\extracted"
powershell -ExecutionPolicy Bypass -File .\build_msix.ps1 -BuildToolsDir $bt `
  -CertPfx C:\path\SnagCopyDev.pfx -CertPassword "<password>"
```

Optional identity overrides for the Store:

```powershell
.\build_msix.ps1 -BuildToolsDir $bt -IdentityName "<PartnerCenterName>" `
  -Publisher "CN=<publisher>" -PublisherDisplayName "<display name>" -Version "1.1.0.0" `
  -CertPfx ... -CertPassword ...
```

Output: `dist\SnagCopy_1.1.0.0_x64.msix` (about 20.6 MB). The script copies
`SnagCopy.exe` and `_internal\` into the package, adds the manifest and assets,
packs with `makeappx`, and signs with `signtool` when `-CertPfx` is given. Without
a certificate the package is unsigned (for Store upload or later signing).

### 4. Local install (sideloading)

Windows only trusts a sideloaded MSIX signed by a certificate that is trusted in
the **Local Computer → Trusted People** store, and sideloading / developer mode
must be enabled. Both need administrator approval. From an **elevated** PowerShell
in the project folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\install_msix_dev.ps1 `
  -MsixPath .\dist\SnagCopy_1.1.0.0_x64.msix
```

The script extracts the signer certificate, imports it into
`Cert:\LocalMachine\TrustedPeople`, installs the package for the current user and
prints the launch command (`explorer.exe shell:AppsFolder\SnagCopy_<hash>!SnagCopy`).
The dev `.pfx` private key is for this machine only — never ship it. For local
testing without the script: `Import-Certificate` the `.cer` to
`Cert:\LocalMachine\TrustedPeople`, then `Add-AppxPackage .\dist\SnagCopy_1.1.0.0_x64.msix`.

On the build machine used for 1.1.0, sideloading was not enabled and the session
was not elevated: installing the signed package failed with `0x800B0109` (the
signer was not trusted in `LocalMachine\TrustedPeople`), and registering the loose
unpacked build failed with `0x80073CFF` (no developer licence / sideloading
policy). The signed package itself verifies and unpacks correctly; see the
verification notes above.

### Store submission checklist

- [ ] Set the Partner Center identity in `AppxManifest.xml` / `build_msix.ps1`.
- [ ] Rebuild the EXE, then the MSIX with `-Version`.
- [ ] Upload `dist\SnagCopy_1.1.0.0_x64.msix` (or submit the EXE as an unpackaged
      app; the MSIX adds the packaged startup task).
- [ ] Paste the Store listing from `STORE_LISTING.md`; host `PRIVACY.md` at a
      public HTTPS URL and give the support contact.
- [ ] Age rating, category (Productivity) and pricing are set in Partner Center.

---

## Troubleshooting

Run diagnostics first — they usually pinpoint the problem:

```powershell
.\.venv\Scripts\python.exe -m snagcopy --diagnose
```

The log `%APPDATA%\SnagCopy\snagcopy.log` records captures, OCR runs, timings
and errors (never recognised text or screenshots). To see Python tracebacks in a
terminal, run `.\.venv\Scripts\python.exe -m snagcopy` instead of `pythonw.exe`.

### The hotkey does nothing

- Make sure SnagCopy is running: look for the blue icon in the tray (click `^` on
  Windows 11).
- **Hotkey already used by another program.** SnagCopy shows a "Shortcut
  unavailable" notification at startup and logs it. Open **tray → Settings…**,
  click **Record…**, press another combination, **Save**. The tray menu still
  works even if the hotkey is unavailable.
- **An elevated window has focus.** Windows does not deliver a non-elevated
  program's global hotkey while an administrator window (or the UAC prompt) is in
  front. Click a normal window, or run SnagCopy as administrator.
- Check that the shortcut shown in the tray menu is the one you are pressing.

### The selection appears on the wrong monitor or is offset

- SnagCopy enables per-monitor DPI awareness before creating windows, so
  selection coordinates match physical pixels.
- On multi-monitor setups the overlay covers the entire virtual desktop,
  including monitors left of / above the primary. Selections are clamped to the
  screen edge.
- SnagCopy cannot show its overlay on the UAC secure desktop, the lock screen,
  or over exclusive-fullscreen games.

### "No text detected"

- Select the text with a little margin; SnagCopy adds up to 12 px of the local
  background colour around small selections before upscaling, and retries once at
  a different scale automatically.
- Very small fonts: keep **Upscaling = Auto** (or force 3×/4×).
- Light text on a dark background: keep **Invert dark captures** enabled.
- Avoid images with heavy transparency, blur, rotation or decorative fonts;
  Windows OCR performs best on horizontal, upright text.

### "Text extraction failed" / "No OCR engine could process the image"

- Read the detail line in the notification (full message in the log).
- **Windows OCR unavailable** — `winrt-*` packages are missing or broken:
  reinstall with
  `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`. This error
  should not occur in the bundled EXE/MSIX unless Windows OCR is missing.
- **No Windows OCR language pack** — install a language with OCR support:
  *Settings → Time & Language → Language & region → Add a language* (include
  "Optical character recognition"), or in an elevated PowerShell:
  `Add-WindowsCapability -Online -Name "Language.OCR~~~en-US~0.0.1.0"`. Then run
  `--diagnose` again.
- **Wrong Windows OCR language** — clear the language field in Settings to use
  your account languages, or pick one listed by `--diagnose`.
- **Tesseract** — make sure `tesseract.exe` is installed and its path is correct
  in Settings; check that the language code exists in the `tessdata` folder.
- If recognition times out (20 s) or the overlay has been open for 180 s, the
  watchdog cancels the job, clears the busy state and shows a message; the next
  capture works normally.

### "Could not copy to clipboard"

Another program was holding the clipboard open (clipboard managers, remote-desktop
tools, password managers). SnagCopy retries the whole copy up to three times; if
it still fails, wait a moment and capture again. Recognised text is never written
to the log, so retry the capture.

### The "Text copied!" notification does not appear

- Check **Settings → Show a notification after each capture**.
- Windows Focus assist / Do not disturb does not block SnagCopy's own toast
  windows, but toasts are skipped while the lock screen is active.

### The tray icon is missing

- On Windows 11 new tray icons are hidden by default: click `^` next to the clock,
  or drag the icon onto the taskbar.
- If SnagCopy is not running, start it with `pythonw run_snagcopy.pyw` or the EXE;
  running `python -m snagcopy` in a terminal shows any startup error.

### "SnagCopy is already running"

Only one copy runs at a time. Click **OK** and use the tray icon of the running
copy (**Exit** to stop it).

### Settings are not saved / *Start with Windows* fails

- `settings.json` could not be written (read-only profile, full disk, security
  software). SnagCopy reports this.
- In the source / EXE build, *Start with Windows* writes to
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`; if security software blocks
  registry writes the setting is refused with an explanation.
- In the MSIX package, *Start with Windows* uses the package's startup task. If
  Windows has disabled it in Task Manager → Startup apps (or by policy), re-enable
  it there; SnagCopy tells you when that is required.

### History questions

- History can be switched off in **Settings** or the **History** window; existing
  entries remain until you click **Clear history**.
- To remove everything by hand: **Exit** SnagCopy and delete
  `%APPDATA%\SnagCopy\history.json`.
- Delete `%APPDATA%\SnagCopy\settings.json` to reset all settings to defaults.

---

## Limitations

- **Protected / DRM video** (Netflix, Disney+, Prime Video, some players) is
  rendered with hardware protection; screen capture returns black there, so OCR
  finds nothing. This is enforced by Windows; SnagCopy does not bypass it.
- **Exclusive-fullscreen games, secure desktops and system UI** — the overlay and
  hotkey do not work on the UAC secure desktop, lock/sign-in screen, or in games
  using exclusive fullscreen. A non-elevated SnagCopy does not receive its hotkey
  while an administrator window has focus.
- **Remote sessions / HDR** — disconnected or minimised RDP sessions have no
  visible desktop to capture; HDR displays may capture brighter or shifted colours.
- **OCR accuracy** depends on the source: handwriting, stylised/logo fonts, very
  small or low-contrast text, rotated/curved text, busy backgrounds and unusual
  scripts are error-prone. Windows OCR supports languages installed in Windows;
  Tesseract supports whichever `tessdata` files you install.
- **Layouts** — line breaks are preserved, but multi-column pages are usually read
  line-by-line across columns, tables lose cell structure, and blank lines are
  inferred from vertical gaps. Emoji, icons and non-text symbols are ignored.
- **Clipboard** — plain text only (no fonts, colours, links or tables). Text with
  NUL characters is not supported.
- **Screen capture** — only the visible screen area can be captured. Regions larger
  than Windows OCR's maximum image dimension are downscaled before recognition.
- **Packaging** — the PyInstaller EXE is not code-signed with a trusted
  certificate, so SmartScreen may warn. Tesseract is an external dependency and is
  not bundled. The test-signed MSIX must be trusted/installed with administrator
  help unless it is distributed through the Store; the packaged startup task path
  has not been verified in an installed package on this machine.
- **History** — stored unencrypted as plain JSON under `%APPDATA%\SnagCopy`,
  readable by anyone who can access your Windows profile. Keep history off on
  shared accounts if you copy sensitive text.

---

## Privacy and license

SnagCopy performs OCR locally, writes text only to the clipboard and (when
enabled) to the local history file, and contains no networking code. Sending
recognised text to the clipboard means other applications can read it, as with any
copy operation. See [PRIVACY.md](PRIVACY.md) for the full policy and
[STORE_LISTING.md](STORE_LISTING.md) for the Store description.

SnagCopy is released under the **MIT License** — see [LICENSE](LICENSE).
Copyright (c) 2026 SnagCopy contributors.
