# SnagCopy Privacy Policy

**Effective date:** December 22, 2026
**Applies to:** SnagCopy 1.1.0 and later (Windows desktop application, one-folder executable and MSIX package)

SnagCopy is a local screen text extraction tool for Windows. It is designed to work without an internet connection and without collecting personal information.

## Summary

- **No network access.** SnagCopy contains no networking code, no telemetry, no analytics, no ads, and no crash reporting. Nothing you select, scan, or copy is sent anywhere.
- **Screenshots are never saved.** A screenshot exists only in memory while you drag a selection; it is discarded as soon as recognition finishes or you cancel.
- **Recognition is local.** Text is recognised on your PC by OCR engines already on the device: the built-in Windows OCR engine, or Tesseract if you install it yourself and select it.
- **History stays on this PC.** When enabled (the default), SnagCopy stores the text of the last 20 successful extractions in a local file so you can search and copy it again. You can switch history off at any time, and **Clear history** deletes everything immediately.

## What SnagCopy stores on your PC

SnagCopy stores only these files, in `%APPDATA%\SnagCopy\` (or in the folder named by the `SNAGCOPY_DATA_DIR` environment variable if you set it):

| File | Contents | How to remove |
| --- | --- | --- |
| `settings.json` | Your preferences: global shortcut, OCR engine and options, notification duration, startup and history switches. Does not contain recognized text. | Delete the file (preferences return to defaults). |
| `history.json` | Only when **Save capture history on this PC** is on: the last 20 non-empty recognised texts, each with its local date/time, OCR engine name and processing time. | Turn history off to stop new entries; use **Clear history** in the History window to delete the file and all entries. |
| `snagcopy.log` | Rotating diagnostic log (three files, up to 512 KB each): start-up, hotkey, capture/OCR/clipboard timings, errors. It does **not** contain recognised text or screenshots. | Delete the files. |

The Windows clipboard receives the recognised text so you can paste it into other programs. The clipboard is managed by Windows; other applications you use may read or keep clipboard history according to their own settings.

SnagCopy does not store screenshots on disk and does not record audio, video, keystrokes outside its own shortcut recorder, or any other screen content.

## What SnagCopy does not collect

SnagCopy does not collect, transmit, sell, share or rent:

- recognised text or screenshots;
- names, email addresses, account details or contact information;
- location, device identifiers, advertising identifiers or usage statistics;
- crash dumps or diagnostics sent off the device.

There is no account, no sign-in and no SnagCopy server. The app does not request the `internetClient` capability in its MSIX manifest.

## History controls

- **Settings > Save capture history on this PC** or the checkbox in the **History** window turns recording on or off. When it is off, new extractions are not stored; existing entries remain until you clear them.
- **History > Clear history** deletes `history.json` and removes every entry from the History window. It cannot be undone.
- Recognising an empty selection does not add anything to history.

## Startup setting

- In the one-folder executable, **Start with Windows** writes a single value, `SnagCopy`, under `HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run`. Turning it off removes that value.
- In the MSIX package, **Start with Windows** controls the package's own Windows startup task (`SnagCopyStartup`). Windows manages the task and lists SnagCopy in Task Manager > Startup apps, where you can review or disable it.

## Third-party components

SnagCopy is built with open-source libraries that run locally on your PC (Python runtime, Pillow, mss, pystray, pytesseract and the WinRT projection packages). None of them is configured by SnagCopy to send data over the network. Tesseract is optional and is not bundled; if you choose to use it, it runs locally from a folder you provide. The Microsoft Store distributes the app and has its own privacy statement for Store services.

## Children's privacy

SnagCopy is a general-purpose productivity tool and is not directed to children. SnagCopy does not knowingly collect information from anyone, including children.

## Changes to this policy

If a future version of SnagCopy changes how data is handled, this policy will be updated before that version is released, with a new effective date. The policy shipped with SnagCopy 1.1.0 describes the app as distributed in its one-folder and MSIX builds.

## Contact

For privacy questions or support, use the support contact shown on the SnagCopy product page in the Microsoft Store or the contact details provided with the SnagCopy distribution you received.
