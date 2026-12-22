"""Local OCR engines for SnagCopy.

Two back-ends are supported, both running entirely on the local machine:

* **Windows OCR** - the OCR engine built into Windows 10/11, accessed through
  the modular ``winrt-*`` Python projection of WinRT (Python 3.13+).
* **Tesseract OCR** - used as a fallback when the Tesseract executable and
  ``pytesseract`` are installed.

``extract_text`` picks the engine according to the user's settings, prepares
the captured image (padding tight selections with their background colour,
upscaling small regions, inverting dark backgrounds), and returns plain text
with line breaks and paragraph gaps preserved.

Windows OCR is fed pixels directly through a ``SoftwareBitmap`` instead of an
encoded PNG. The OCR engine itself is created once and reused for every
capture. If the first pass returns no text, one retry is made at a different
scale.
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageOps

log = logging.getLogger(__name__)


class OcrError(RuntimeError):
    """A user-presentable OCR failure."""


@dataclass
class OcrResult:
    text: str
    engine: str
    prepare_ms: float = 0.0
    recognize_ms: float = 0.0
    attempts: int = 1
    notes: Tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Windows OCR (WinRT via the winrt-* packages)
# ---------------------------------------------------------------------------

_WINRT_CACHE: Optional[Dict[str, Any]] = None
_WINRT_TRIED = False
_WINRT_INIT_LOCK = threading.Lock()
_WINDOWS_OCR_LOCK = threading.Lock()
_WINDOWS_ENGINES: Dict[str, Any] = {}

# Small selections get a margin filled with their own background colour.
# OCR engines are trained on text that has some breathing room around it;
# tight crops (for example a single word highlighted right up to its edges)
# are otherwise easy to miss.
BORDER_MAX_SIDE = 700
BORDER_MAX_THICKNESS = 64
BORDER_PX = 12

#: Packages that provide the WinRT namespaces used below (for error messages).
WINRT_PACKAGES = (
    "winrt-runtime",
    "winrt-Windows.Foundation",
    "winrt-Windows.Foundation.Collections",
    "winrt-Windows.Globalization",
    "winrt-Windows.Graphics.Imaging",
    "winrt-Windows.Media.Ocr",
    "winrt-Windows.Security.Cryptography",
    "winrt-Windows.Storage.Streams",
)


def _winrt_api() -> Optional[Dict[str, Any]]:
    """Import the WinRT OCR namespaces from the modular ``winrt-*`` packages.

    Returns ``None`` when the packages are not installed.
    """
    global _WINRT_CACHE, _WINRT_TRIED
    if _WINRT_TRIED:
        return _WINRT_CACHE
    with _WINRT_INIT_LOCK:
        if _WINRT_TRIED:
            return _WINRT_CACHE
        _WINRT_TRIED = True
        try:
            from winrt.windows.globalization import Language
            from winrt.windows.graphics.imaging import (
                BitmapAlphaMode,
                BitmapPixelFormat,
                SoftwareBitmap,
            )
            from winrt.windows.media.ocr import OcrEngine
            from winrt.windows.security.cryptography import CryptographicBuffer

            _WINRT_CACHE = {
                "OcrEngine": OcrEngine,
                "Language": Language,
                "SoftwareBitmap": SoftwareBitmap,
                "BitmapPixelFormat": BitmapPixelFormat,
                "BitmapAlphaMode": BitmapAlphaMode,
                "CryptographicBuffer": CryptographicBuffer,
            }
            log.info("WinRT OCR projection loaded (winrt-* packages)")
        except Exception as exc:  # ImportError or a broken native module
            log.warning("WinRT OCR packages are unavailable: %s", exc)
            _WINRT_CACHE = None
        return _WINRT_CACHE


def reset_engine_cache() -> None:
    """Forget cached OCR engines (used by tests and after engine changes)."""
    _WINDOWS_ENGINES.clear()


def available_windows_languages() -> List[str]:
    """Language tags with an installed Windows OCR recognizer."""
    api = _winrt_api()
    if not api:
        return []
    try:
        return [language.language_tag for language in api["OcrEngine"].available_recognizer_languages]
    except Exception as exc:
        log.debug("Could not list Windows OCR languages: %s", exc)
        return []


def windows_ocr_available() -> Tuple[bool, str]:
    api = _winrt_api()
    if not api:
        return (
            False,
            "The Windows OCR runtime is not installed. Install the Python 3.13 "
            "'winrt-*' packages from requirements.txt (or reinstall SnagCopy).",
        )
    try:
        languages = available_windows_languages()
    except Exception as exc:
        return False, f"Windows OCR could not be initialised: {exc}"
    if not languages:
        return (
            False,
            "No Windows OCR language pack is installed. Add a language under "
            "Settings > Time & Language > Language & region.",
        )
    try:
        with _WINDOWS_OCR_LOCK:
            engine = _get_windows_engine(api, "")
    except Exception as exc:
        return False, f"Windows OCR failed to start: {exc}"
    if engine is None:
        return False, "Windows OCR has no recognizer for your account's languages."
    return True, f"ready ({', '.join(languages)})"


def _get_windows_engine(api: Dict[str, Any], language_tag: str):
    """Return a cached ``OcrEngine`` for ``language_tag`` ('' = profile)."""
    tag = (language_tag or "").strip()
    cached = _WINDOWS_ENGINES.get(tag)
    if cached is not None:
        return cached

    engine_cls = api["OcrEngine"]
    if tag:
        engine = engine_cls.try_create_from_language(api["Language"](tag))
        if engine is None:
            installed = ", ".join(available_windows_languages()) or "none"
            raise OcrError(
                f"The Windows OCR language '{tag}' is not installed "
                f"(installed: {installed}). Change it in Settings."
            )
    else:
        engine = engine_cls.try_create_from_user_profile_languages()
        if engine is None:
            for language in engine_cls.available_recognizer_languages:
                engine = engine_cls.try_create_from_language(language)
                if engine is not None:
                    break
        if engine is None:
            raise OcrError(
                "Windows OCR has no language pack for your account. Add a language "
                "in Windows Settings or choose Tesseract in SnagCopy Settings."
            )

    _WINDOWS_ENGINES[tag] = engine
    log.info("Created Windows OCR engine%s", f" ({tag})" if tag else "")
    return engine


def _make_software_bitmap(api: Dict[str, Any], image: Image.Image):
    """Copy an RGB image into a WinRT ``SoftwareBitmap`` without PNG encoding."""
    rgb = image if image.mode == "RGB" else image.convert("RGB")
    width, height = rgb.size
    # BGRX is exactly the BGRA8 byte layout Windows OCR expects; alpha is
    # ignored by the bitmap, so the X padding byte can stay zero.
    pixels = rgb.tobytes("raw", "BGRX")
    buffer = api["CryptographicBuffer"].create_from_byte_array(pixels)
    bitmap = api["SoftwareBitmap"](
        api["BitmapPixelFormat"].BGRA8, width, height, api["BitmapAlphaMode"].IGNORE
    )
    bitmap.copy_from_buffer(buffer)
    return bitmap


async def _recognize_async(engine, bitmap):
    # winrt returns an awaitable object rather than a coroutine; wrapping it
    # in an async function lets asyncio.run drive it.
    return await engine.recognize_async(bitmap)


def _run_windows_ocr_api(image: Image.Image, cfg: Dict[str, Any]) -> str:
    api = _winrt_api()
    if not api:
        raise OcrError(
            "The Windows OCR runtime ('winrt-*' packages) is not installed. "
            "Install the dependencies from requirements.txt."
        )
    try:
        max_dimension = int(api["OcrEngine"].max_image_dimension)
    except Exception:
        max_dimension = 10000

    working = image
    width, height = working.size
    longest = max(width, height)
    if max_dimension and longest > max_dimension:
        ratio = max_dimension / float(longest)
        working = working.resize(
            (max(1, int(width * ratio)), max(1, int(height * ratio))), Image.LANCZOS
        )

    language_tag = str(cfg.get("windows_ocr_language") or "").strip()
    with _WINDOWS_OCR_LOCK:
        engine = _get_windows_engine(api, language_tag)
        bitmap = _make_software_bitmap(api, working)
        try:
            result = asyncio.run(_recognize_async(engine, bitmap))
        finally:
            close = getattr(bitmap, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:
                    pass

    lines: List[str] = []
    boxes: List[Optional[Tuple[float, float, float, float]]] = []
    for line in result.lines:
        words = [word.text for word in line.words if word.text]
        if not words:
            continue
        joined = "".join(words)
        text = "".join(words) if _mostly_cjk(joined) else " ".join(words)
        lines.append(text)

        x1 = y1 = float("inf")
        x2 = y2 = float("-inf")
        try:
            for word in line.words:
                rect = word.bounding_rect
                x1 = min(x1, rect.x)
                y1 = min(y1, rect.y)
                x2 = max(x2, rect.x + rect.width)
                y2 = max(y2, rect.y + rect.height)
        except Exception:
            boxes.append(None)
            continue
        if x2 > x1 and y2 > y1:
            boxes.append((x1, y1, x2, y2))
        else:
            boxes.append(None)
    log.info("Windows OCR recognised %d line(s)", len(lines))
    return _assemble_lines(lines, boxes)


# ---------------------------------------------------------------------------
# Tesseract
# ---------------------------------------------------------------------------

_TESSERACT_CANDIDATES = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    r"%LOCALAPPDATA%\Programs\Tesseract-OCR\tesseract.exe",
    r"%LOCALAPPDATA%\Tesseract-OCR\tesseract.exe",
    r"%USERPROFILE%\scoop\shims\tesseract.exe",
)

_tesseract_module = None


def _import_pytesseract():
    global _tesseract_module
    if _tesseract_module is None:
        try:
            import pytesseract

            _tesseract_module = pytesseract
        except Exception as exc:
            log.debug("pytesseract unavailable: %s", exc)
            return None
    return _tesseract_module


def resolve_tesseract(cfg: Dict[str, Any]) -> Optional[str]:
    """Locate the Tesseract executable from settings, PATH or common folders."""
    configured = str(cfg.get("tesseract_cmd") or "").strip().strip('"')
    if configured:
        return configured if Path(configured).exists() else None
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in _TESSERACT_CANDIDATES:
        expanded = os.path.expandvars(candidate)
        if Path(expanded).exists():
            return expanded
    return None


def tesseract_available(cfg: Dict[str, Any]) -> Tuple[bool, str]:
    pytesseract = _import_pytesseract()
    if pytesseract is None:
        return False, "The 'pytesseract' package is not installed (pip install pytesseract)."
    configured = str(cfg.get("tesseract_cmd") or "").strip()
    executable = resolve_tesseract(cfg)
    if not executable:
        if configured:
            return False, f"The configured Tesseract path does not exist: {configured}"
        return (
            False,
            "Tesseract is not installed or was not found. Install it from "
            "https://github.com/UB-Mannheim/tesseract/wiki or set its path in Settings.",
        )
    try:
        pytesseract.pytesseract.tesseract_cmd = executable
        version = str(pytesseract.get_tesseract_version()).strip().splitlines()[0]
    except Exception as exc:
        return False, f"Tesseract could not be started at {executable}: {exc}"
    return True, f"ready ({version} at {executable})"


def _run_tesseract(image: Image.Image, cfg: Dict[str, Any]) -> str:
    pytesseract = _import_pytesseract()
    if pytesseract is None:
        raise OcrError("The 'pytesseract' package is not installed (pip install pytesseract).")
    executable = resolve_tesseract(cfg)
    if not executable:
        raise OcrError(
            "Tesseract OCR is not installed or its path is not configured. "
            "Install it or set the path in SnagCopy Settings."
        )
    pytesseract.pytesseract.tesseract_cmd = executable
    language = str(cfg.get("tesseract_lang") or "eng").strip() or "eng"
    try:
        raw = pytesseract.image_to_string(
            image, lang=language, config="--oem 3 --psm 3"
        )
    except pytesseract.TesseractNotFoundError as exc:
        raise OcrError(f"Tesseract could not be started at {executable}.") from exc
    except pytesseract.TesseractError as exc:
        message = str(exc)
        if "Failed loading language" in message or "Error opening data file" in message:
            raise OcrError(
                f"The Tesseract language '{language}' is not installed. "
                "Use 'eng' or a language pack you have downloaded."
            ) from exc
        last_line = message.strip().splitlines()[-1] if message.strip() else "unknown error"
        raise OcrError(f"Tesseract failed: {last_line}") from exc
    log.info("Tesseract recognised %d characters", len(raw))
    return raw


# ---------------------------------------------------------------------------
# Image preparation and text post-processing
# ---------------------------------------------------------------------------


def _mean_luminance(image: Image.Image) -> float:
    gray = image.convert("L").resize((64, 64))
    histogram = gray.histogram()
    total = sum(histogram) or 1
    return sum(index * count for index, count in enumerate(histogram)) / total


def _background_color(image: Image.Image) -> Tuple[int, int, int]:
    """Median colour of the image's outer edge (the likely background)."""
    width, height = image.size
    strips = [
        image.crop((0, 0, width, 1)),
        image.crop((0, height - 1, width, height)),
    ]
    if height > 2:
        strips.append(image.crop((0, 1, 1, height - 1)))
        strips.append(image.crop((width - 1, 1, width, height - 1)))
    channels: List[List[int]] = [[], [], []]
    for strip in strips:
        for pixel in strip.getdata():
            channels[0].append(int(pixel[0]))
            channels[1].append(int(pixel[1]))
            channels[2].append(int(pixel[2]))
    if not channels[0]:
        return (255, 255, 255)
    return (int(median(channels[0])), int(median(channels[1])), int(median(channels[2])))


def _auto_scale(width: int, height: int) -> float:
    longest = max(width, height)
    if longest < 1400:
        return min(3.0, 1400.0 / max(1, longest))
    return 1.0


def _primary_scale(image: Image.Image, cfg: Dict[str, Any]) -> float:
    width, height = image.size
    if cfg.get("auto_scale", True):
        scale = _auto_scale(width, height)
    else:
        try:
            scale = float(cfg.get("scale_factor", 2.0))
        except (TypeError, ValueError):
            scale = 1.0
    return max(1.0, min(4.0, scale))


def _alternate_scale(primary: float) -> float:
    """Pick a clearly different scale for the one empty-result retry."""
    if primary >= 2.4:
        alternate = 1.75
    elif primary >= 1.6:
        alternate = 3.0
    else:
        alternate = 2.0
    if abs(alternate - primary) < 0.05:
        alternate = 1.5 if primary > 2.0 else 2.5
    return max(1.0, min(4.0, alternate))


def prepare_image(
    image: Image.Image,
    cfg: Dict[str, Any],
    engine: str,
    *,
    scale_override: Optional[float] = None,
    border_px: Optional[int] = None,
) -> Tuple[Image.Image, List[str]]:
    """Prepare a captured region for OCR. Returns the image and a list of notes."""
    notes: List[str] = []
    working = image.convert("RGB")
    width, height = working.size

    # Invert dark captures before padding so the margin uses the (inverted)
    # background colour rather than a bright white frame.
    if cfg.get("invert_dark", True):
        if _mean_luminance(working) < 110:
            working = ImageOps.invert(working)
            notes.append("inverted dark background")

    # Add a background-coloured margin around small selections. This gives
    # OCR breathing room when the user cropped right against the letters.
    if border_px is None:
        small = (
            max(width, height) <= BORDER_MAX_SIDE
            or min(width, height) <= BORDER_MAX_THICKNESS
        )
        padding = BORDER_PX if small else 0
    else:
        padding = max(0, int(border_px))
    if padding and working.size[0] > 0 and working.size[1] > 0:
        background = _background_color(working)
        working = ImageOps.expand(working, border=padding, fill=background)
        notes.append(f"padded {padding}px background")

    if scale_override is not None:
        scale = max(1.0, min(4.0, float(scale_override)))
    else:
        scale = _primary_scale(image, cfg)

    if scale > 1.01:
        width, height = working.size
        new_width = min(9000, int(round(width * scale)))
        new_height = min(9000, int(round(height * scale)))
        if (new_width, new_height) != (width, height):
            working = working.resize((new_width, new_height), Image.LANCZOS)
            notes.append(f"upscaled x{scale:.2f}")

    if engine == "tesseract":
        working = ImageOps.grayscale(working)
        working = ImageOps.autocontrast(working, cutoff=1)
        notes.append("grayscale")

    log.debug(
        "Image prepared for %s: %s -> %s (%s)",
        engine,
        image.size,
        working.size,
        ", ".join(notes) or "no changes",
    )
    return working, notes


def _mostly_cjk(text: str) -> bool:
    if not text:
        return False
    cjk = 0
    for char in text:
        code = ord(char)
        if (
            0x3040 <= code <= 0x30FF  # kana
            or 0x3400 <= code <= 0x4DBF
            or 0x4E00 <= code <= 0x9FFF  # CJK ideographs
            or 0xAC00 <= code <= 0xD7AF  # hangul
            or 0xF900 <= code <= 0xFAFF
        ):
            cjk += 1
    return cjk >= max(1, len(text) * 0.3)


def _assemble_lines(
    lines: Sequence[str],
    boxes: Sequence[Optional[Tuple[float, float, float, float]]],
) -> str:
    """Join OCR lines, inserting a blank line when the vertical gap is large.

    Windows OCR returns one entry per visual line without paragraph
    information. Comparing the gap between consecutive lines with the median
    line height restores blank lines between paragraphs in most documents.
    """
    if not lines:
        return ""
    heights = [box[3] - box[1] for box in boxes if box]
    median_height = sorted(heights)[len(heights) // 2] if heights else 0.0
    output: List[str] = [lines[0]]
    for index in range(1, len(lines)):
        previous_box = boxes[index - 1] if index - 1 < len(boxes) else None
        current_box = boxes[index] if index < len(boxes) else None
        gap = 0.0
        if previous_box and current_box and median_height > 0:
            gap = current_box[1] - previous_box[3]
        if gap > median_height * 1.15:
            output.append("")
        output.append(lines[index])
    return "\n".join(output)


def clean_text(text: str, trim_trailing_blank: bool = True) -> str:
    """Normalise newlines, tidy line endings and drop leading/trailing blanks."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    cleaned = "\n".join(lines)
    if trim_trailing_blank:
        cleaned = cleaned.rstrip()
    return cleaned


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


def _recognise(engine: str, prepared: Image.Image, cfg: Dict[str, Any]) -> Tuple[str, str]:
    """Run one OCR pass. Returns ``(raw_text, label)``."""
    if engine == "windows":
        language = str(cfg.get("windows_ocr_language") or "").strip()
        label = "Windows OCR" + (f" {language}" if language else "")
        return _run_windows_ocr_api(prepared, cfg), label
    label = f"Tesseract ({str(cfg.get('tesseract_lang') or 'eng')})"
    return _run_tesseract(prepared, cfg), label


def _run_engine(image: Image.Image, cfg: Dict[str, Any], engine: str) -> OcrResult:
    target_scale = _primary_scale(
        image.convert("RGB") if image.mode != "RGB" else image, cfg
    )
    try:
        trimmed = bool(cfg.get("trim_trailing_blank", True))
    except Exception:
        trimmed = True

    started = time.perf_counter()
    prepared, notes = prepare_image(image, cfg, engine, scale_override=target_scale)
    prepare_ms = (time.perf_counter() - started) * 1000.0
    recognize_started = time.perf_counter()
    text, label = _recognise(engine, prepared, cfg)
    recognize_ms = (time.perf_counter() - recognize_started) * 1000.0
    attempts = 1
    used_notes = list(notes)

    if not clean_text(text, trim_trailing_blank=False).strip():
        # One retry at a clearly different scale; some sizes (for example a
        # single tight word) only register at one resolution.
        retry_scale = _alternate_scale(target_scale)
        log.info(
            "First %s pass returned no text at x%.2f; retrying once at x%.2f",
            engine, target_scale, retry_scale,
        )
        started = time.perf_counter()
        retry_prepared, retry_notes = prepare_image(
            image, cfg, engine, scale_override=retry_scale
        )
        prepare_ms += (time.perf_counter() - started) * 1000.0
        recognize_started = time.perf_counter()
        retry_text, _ = _recognise(engine, retry_prepared, cfg)
        recognize_ms += (time.perf_counter() - recognize_started) * 1000.0
        attempts = 2
        used_notes.extend(
            f"retry x{retry_scale:.2f}: {note}" for note in retry_notes
        )
        if clean_text(retry_text, trim_trailing_blank=False).strip():
            text = retry_text

    cleaned = clean_text(text, trimmed)
    log.info(
        "OCR %s: %.1f ms prepare + %.1f ms recognise, attempts=%d, %d chars (%s)",
        label, prepare_ms, recognize_ms, attempts, len(cleaned),
        "; ".join(used_notes) or "no changes",
    )
    return OcrResult(
        text=cleaned,
        engine=label,
        prepare_ms=prepare_ms,
        recognize_ms=recognize_ms,
        attempts=attempts,
        notes=tuple(used_notes),
    )


def extract_text(image: Image.Image, cfg: Dict[str, Any]) -> OcrResult:
    """Recognise text in ``image`` using the configured engine.

    Raises :class:`OcrError` with a human-readable message on failure.
    """
    preference = str(cfg.get("ocr_engine") or "auto")
    if preference in ("windows", "tesseract"):
        return _run_engine(image, cfg, preference)

    # Auto: prefer the built-in Windows engine, fall back to Tesseract.
    problems: List[str] = []
    for engine in ("windows", "tesseract"):
        ok, reason = windows_ocr_available() if engine == "windows" else tesseract_available(cfg)
        if not ok:
            problems.append(f"{engine}: {reason}")
            continue
        try:
            return _run_engine(image, cfg, engine)
        except Exception as exc:
            log.warning("%s OCR failed: %s", engine, exc)
            problems.append(f"{engine}: {exc}")
    if not problems:
        problems.append("no OCR engine is installed")
    raise OcrError("No OCR engine could process the image. " + " | ".join(problems))


def diagnostics(cfg: Dict[str, Any]) -> str:
    """Human-readable status of every OCR back-end (for the UI and --diagnose)."""
    win_ok, win_msg = windows_ocr_available()
    tess_ok, tess_msg = tesseract_available(cfg)
    lines = [
        f"Windows OCR: {'OK' if win_ok else 'UNAVAILABLE'} - {win_msg}",
        f"Tesseract:   {'OK' if tess_ok else 'UNAVAILABLE'} - {tess_msg}",
        f"Windows OCR languages: {', '.join(available_windows_languages()) or 'none'}",
        f"Preferred engine: {cfg.get('ocr_engine', 'auto')}",
    ]
    return "\n".join(lines)
