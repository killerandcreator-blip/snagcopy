"""Screen capture helper built on ``mss``.

One ``mss`` grabber is kept per thread and reused, so each capture only pays
for the actual desktop copy and the conversion to a Pillow image. A tiny
warm-up grab at startup moves the one-off initialisation cost out of the
first user capture.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Tuple

import mss
from PIL import Image

log = logging.getLogger(__name__)

# mss >= 10 exposes the ``MSS`` class and deprecates ``mss.mss()``; older
# releases only provide the factory function.
_MSS_FACTORY = getattr(mss, "MSS", None) or getattr(mss, "mss")
_local = threading.local()


def _new_grabber():
    return _MSS_FACTORY()


def _get_grabber():
    grabber = getattr(_local, "grabber", None)
    if grabber is None:
        grabber = _new_grabber()
        _local.grabber = grabber
    return grabber


def _drop_grabber() -> None:
    grabber, _local.grabber = getattr(_local, "grabber", None), None
    if grabber is not None:
        try:
            grabber.close()
        except Exception:
            log.debug("Could not close mss grabber", exc_info=True)


def grab_with_timing(region: Tuple[int, int, int, int]) -> Tuple[Image.Image, float]:
    """Capture ``(left, top, width, height)`` and return ``(image, milliseconds)``.

    All monitors are addressed through the virtual-screen coordinate space, so
    negative coordinates (monitors left of / above the primary one) work. The
    mouse cursor is not included in the capture.
    """
    left, top, width, height = (int(value) for value in region)
    if width <= 0 or height <= 0:
        raise ValueError("The capture region is empty.")
    started = time.perf_counter()
    target = {"left": left, "top": top, "width": width, "height": height}
    try:
        shot = _get_grabber().grab(target)
    except Exception:
        # A display change (monitor unplugged, resolution change) can leave a
        # long-lived grabber stale. Recreate it once and retry.
        _drop_grabber()
        shot = _get_grabber().grab(target)
    image = Image.frombytes("RGB", (shot.width, shot.height), shot.bgra, "raw", "BGRX")
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    log.debug("Captured %dx%d at (%d, %d) in %.1f ms", width, height, left, top, elapsed_ms)
    return image, elapsed_ms


def grab(region: Tuple[int, int, int, int]) -> Image.Image:
    """Capture ``(left, top, width, height)`` in physical pixels as an RGB image."""
    image, _elapsed_ms = grab_with_timing(region)
    return image


def warm_up() -> float:
    """Prime the per-thread grabber with a 1x1 capture; returns milliseconds."""
    try:
        _image, elapsed_ms = grab_with_timing((0, 0, 1, 1))
        log.info("Screen capture warmed up in %.1f ms", elapsed_ms)
        return elapsed_ms
    except Exception as exc:
        log.warning("Screen capture warm-up failed: %s", exc)
        return 0.0
