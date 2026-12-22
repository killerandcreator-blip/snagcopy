# SnagCopy - Microsoft Store listing

## App name

SnagCopy

## Store listing title

SnagCopy – Screen Text OCR

## Short description (about 100 characters)

Select text on your screen and copy it instantly with local OCR. No internet needed.

## Description

**Copy any text you can see - without retyping it.**

SnagCopy lives in your system tray and turns any part of your screen into copyable text. Press **Win + Shift + X**, drag a box around text in a picture, video, PDF, game, chat or error message, and SnagCopy recognises it and copies it to your clipboard automatically.

Everything happens **locally on your PC**. No account, no upload, no internet connection, no telemetry.

**Why you'll like it**

- **One shortcut, any text.** Works with tiny interface labels, single words, dark-mode apps, paragraphs and multi-monitor desktops.
- **Instant results.** Built on the Windows OCR engine that is already part of Windows, with an OCR pipeline tuned for speed: reused recognition engine, direct bitmap hand-off and background recognition while you keep typing.
- **Smart selection preview.** The screen dims, the selected area stays at full brightness, and you see the exact pixel size while dragging. Esc or right-click cancels.
- **Small-text friendly.** Tightly cropped words get a small margin of their own background colour before recognition, so small and dark-mode text is not missed.
- **Local capture history.** The last 20 extractions are saved only on this PC. Open **History** from the tray menu to search them, read the full text, copy any entry again, or clear everything with one button. You can also switch history off completely in Settings or from the History window.
- **Reliable by design.** If a selection or recognition job stalls, SnagCopy's built-in watchdog cancels it and gets back to ready; it also retries once at a different scale when the first pass finds no text.
- **Stays out of your way.** Runs in the tray, starts with Windows if you want, shows a short notification when the text is copied, and lets you change the global shortcut, OCR options, upscaling, dark-text handling and notification duration.
- **Multi-monitor ready.** The selection overlay spans all monitors, including monitors left of or above the main display.

**Privacy first**

- Screenshots are never saved to disk - they live in memory only during recognition.
- Recognised text never leaves your PC. History (last 20 texts) and logs are stored locally in `%APPDATA%\SnagCopy`.
- No advertising, no analytics, no third-party tracking, no network access.
- Turn history off or clear it at any time.

**How it works**

1. Start SnagCopy - it sits in the notification area next to the clock.
2. Press **Win + Shift + X** (or choose **Extract Text** from the tray icon).
3. Drag a rectangle around the text you want. Release the mouse button.
4. SnagCopy recognises the text and puts it on your clipboard. Paste it anywhere with Ctrl + V.

**Requirements**

Windows 10 version 1809 or later / Windows 11 (64-bit). Recognises text in the languages installed for Windows OCR. No internet connection is needed.

## What's new in version 1.1.0

- Faster text recognition with the Windows OCR engine cached and images passed directly as bitmaps.
- Better accuracy on small and tightly cropped selections, with background-coloured padding and an automatic one-time retry at a different scale.
- Stuck-operation recovery: timeouts for selection and recognition, overlay recovery, and cancelled jobs no longer affect later extractions.
- New local **History** window: last 20 extractions, searchable and copyable, with a clear button and an on/off switch.
- Faster, smoother selection overlay.
- Updated to Python 3.13 and the modular WinRT packages.
- Version details and icon embedded in the executable; MSIX package with a Startup task for "Start with Windows".

## Keywords (up to 7)

OCR, screen capture, text recognition, copy text, clipboard, productivity, accessibility

## Category

Productivity (Utilities & tools)

## Support and privacy

- Privacy policy: `PRIVACY.md` in the SnagCopy distribution (host it at a public URL for the Store listing).
- Support: use the support contact shown on the Microsoft Store product page.

## Notes for the Store submission

- In `packaging\msix\AppxManifest.xml`, replace `Identity/@Name`, `Identity/@Publisher` and `PublisherDisplayName` with the exact values from Partner Center > Product management > Product identity before building the package for submission. The `build_msix.ps1` script accepts `-IdentityName`, `-Publisher`, `-PublisherDisplayName` and `-Version` for this.
- Package capabilities: only `runFullTrust` (required by desktop bridge apps). No network capability is requested.
- The app has no in-app purchases, ads or accounts.
- Provide an HTTPS URL for the privacy policy in the Partner Center listing; the text in `PRIVACY.md` is ready to publish.
- The Microsoft Store re-signs submitted packages with its own certificate.
