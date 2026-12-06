"""Screen capture abstraction supporting MSS (default) and optional DXCam."""

from __future__ import annotations

from typing import Optional

import cv2
import mss
import numpy as np

try:
    import dxcam  # type: ignore

    DXCAM_AVAILABLE = True
except ImportError:
    dxcam = None
    DXCAM_AVAILABLE = False


class ScreenCapture:
    """Fast BGR frame grabber for a screen region {'left','top','width','height'}."""

    def __init__(self, mode: str = "MSS") -> None:
        self.requested_mode = (mode or "MSS").upper()
        self.active_mode = "MSS"
        self._sct: Optional[mss.mss] = None
        self._cam = None

    def __enter__(self) -> "ScreenCapture":
        if self.requested_mode == "DXCAM" and DXCAM_AVAILABLE:
            try:
                self._cam = dxcam.create(output_idx=0, output_color="BGR")
                if self._cam is not None:
                    self.active_mode = "DXCAM"
                    return self
            except Exception:
                self._cam = None
        self._sct = mss.mss()
        self.active_mode = "MSS"
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        if self._cam is not None:
            try:
                self._cam.release()
            except Exception:
                pass
            self._cam = None
        if self._sct is not None:
            try:
                self._sct.close()
            except Exception:
                pass
            self._sct = None

    def grab(self, region: dict[str, int]) -> Optional[np.ndarray]:
        """Return a BGR uint8 numpy array for region, or None on transient failure."""
        if self.active_mode == "DXCAM" and self._cam is not None:
            left = region["left"]
            top = region["top"]
            right = left + region["width"]
            bottom = top + region["height"]
            try:
                frame = self._cam.grab(region=(left, top, right, bottom))
                return frame
            except Exception:
                return None

        try:
            if self._sct is None:
                self._sct = mss.mss()
            raw = np.array(self._sct.grab(region))
            return cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)
        except Exception:
            return None
