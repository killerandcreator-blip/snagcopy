# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for SnagCopy (one-folder build, Python 3.13 + winrt-*).

Build from the project folder:

    .venv\\Scripts\\python.exe -m PyInstaller --clean --noconfirm snagcopy.spec

Result: dist\\SnagCopy\\SnagCopy.exe with version resource and icon.
"""

import os
import sys

# Make the project importable so the icon and version can be prepared at build time.
PROJECT_DIR = os.path.abspath(SPECPATH)
if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)

# ---------------------------------------------------------------------------
# Build-time icon (multi-resolution .ico generated from snagcopy/icon.py)
# ---------------------------------------------------------------------------
icon_path = os.path.join(PROJECT_DIR, "snagcopy.ico")
try:
    from snagcopy.icon import save_ico

    save_ico(icon_path)
except Exception as exc:  # icon is optional; never fail the build over it
    print(f"[snagcopy.spec] Could not generate icon: {exc}")
    icon_path = None

version_path = os.path.join(PROJECT_DIR, "version_info.txt")

# ---------------------------------------------------------------------------
# Collect the modular WinRT projection (winrt-* packages on Python 3.13+).
# These packages load native .pyd files and submodules dynamically, so
# PyInstaller needs help finding all of them. No winsdk fallback is included.
# ---------------------------------------------------------------------------
datas = []
binaries = []
hiddenimports = []

try:
    from PyInstaller.utils.hooks import collect_all

    pkg_datas, pkg_binaries, pkg_hidden = collect_all("winrt")
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden
except Exception as exc:
    print(f"[snagcopy.spec] Could not collect winrt modules: {exc}")

hiddenimports += [
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageFont",
    "PIL.ImageOps",
    "PIL.ImageTk",
    "mss",
    "pystray",
    "pystray._win32",
    "pytesseract",
    "packaging",
    # WinRT namespaces used at runtime (make sure each winrt-* distribution
    # is present even if a lazy import is missed by static analysis).
    "winrt",
    "winrt.system",
    "winrt.runtime",
    "winrt.windows.applicationmodel",
    "winrt.windows.foundation",
    "winrt.windows.foundation.collections",
    "winrt.windows.globalization",
    "winrt.windows.graphics.imaging",
    "winrt.windows.media.ocr",
    "winrt.windows.security.cryptography",
    "winrt.windows.storage.streams",
]

a = Analysis(
    [os.path.join(PROJECT_DIR, "run_snagcopy.pyw")],
    pathex=[PROJECT_DIR],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "matplotlib",
        "numpy",
        "scipy",
        "pandas",
        "PyQt5",
        "PyQt6",
        "PySide2",
        "PySide6",
        "IPython",
        "pytest",
        "winsdk",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SnagCopy",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_path,
    version=version_path,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="SnagCopy",
)
