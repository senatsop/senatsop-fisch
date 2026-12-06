"""Computer-vision detectors for Cast, Shake, and Fish minigame stages."""

from __future__ import annotations

from typing import Optional

import cv2
import numpy as np

# Exact IRUS Comet reference BGR colors
GREEN_BGR = np.array([76, 160, 100], dtype=np.float32)
WHITE_BGR = np.array([223, 234, 234], dtype=np.float32)
WHITE_POSITION_HISTORY_SIZE = 5


def hex_to_bgr(hex_color: str) -> Optional[tuple[int, int, int]]:
    """Convert '#RRGGBB' to (B, G, R) tuple; returns None for 'None' or invalid."""
    if not hex_color or str(hex_color).strip().lower() == "none":
        return None
    clean = str(hex_color).strip().lstrip("#")
    if len(clean) != 6:
        return None
    try:
        r = int(clean[0:2], 16)
        g = int(clean[2:4], 16)
        b = int(clean[4:6], 16)
        return (b, g, r)
    except ValueError:
        return None


def compute_white_mask(
    img: np.ndarray,
    white_bgr: np.ndarray = WHITE_BGR,
    tolerance: int = 10,
) -> np.ndarray:
    """Return boolean 2D mask of pixels within tolerance of white_bgr."""
    diff = np.abs(img.astype(np.int16) - white_bgr.astype(np.int16))
    return np.max(diff, axis=2) <= tolerance


def find_green_full_scan(
    img: np.ndarray,
    green_bgr: np.ndarray = GREEN_BGR,
    tolerance: int = 10,
) -> tuple[Optional[int], Optional[int], Optional[tuple[int, int, int, int]]]:
    """Coarse 5px stride scan + +/-15px fine window for the green perfect-cast bar.

    Returns (local_midpoint_x, local_green_y, (x1, y1, x2, y2)) or (None, None, None).
    """
    h, w = img.shape[:2]
    if h == 0 or w == 0:
        return None, None, None

    coarse = img[::5, ::5]
    diff = np.abs(coarse.astype(np.int16) - green_bgr.astype(np.int16))
    mask = np.max(diff, axis=2) <= tolerance
    if not np.any(mask):
        return None, None, None

    ys, xs = np.where(mask)
    cy = int(ys[0]) * 5
    cx = int(xs[0]) * 5

    y1 = max(0, cy - 15)
    y2 = min(h, cy + 15)
    x1 = max(0, cx - 15)
    x2 = min(w, cx + 15)

    patch = img[y1:y2, x1:x2]
    pdiff = np.abs(patch.astype(np.int16) - green_bgr.astype(np.int16))
    pmask = np.max(pdiff, axis=2) <= tolerance
    if not np.any(pmask):
        return None, None, None

    pys, pxs = np.where(pmask)
    min_x = int(np.min(pxs)) + x1
    max_x = int(np.max(pxs)) + x1
    top_y = int(pys[int(np.argmin(pys))]) + y1
    midpoint_x = (min_x + max_x) // 2
    return midpoint_x, top_y, (min_x, top_y, max_x, int(np.max(pys)) + y1)


def find_green_tracking_box(
    img: np.ndarray,
    last_x: int,
    last_y: int,
    green_bgr: np.ndarray = GREEN_BGR,
    tolerance: int = 10,
    box_size: int = 20,
    width_multiplier: float = 2.0,
) -> tuple[Optional[int], Optional[int], Optional[tuple[int, int, int, int]]]:
    """Fast local search around last known green bar position."""
    h, w = img.shape[:2]
    half_w = int(box_size * width_multiplier)
    half_h = int(box_size)
    x1 = max(0, int(last_x) - half_w)
    x2 = min(w, int(last_x) + half_w)
    y1 = max(0, int(last_y) - half_h)
    y2 = min(h, int(last_y) + half_h)
    if x2 <= x1 or y2 <= y1:
        return None, None, None

    patch = img[y1:y2, x1:x2]
    diff = np.abs(patch.astype(np.int16) - green_bgr.astype(np.int16))
    pmask = np.max(diff, axis=2) <= tolerance
    if not np.any(pmask):
        return None, None, None

    pys, pxs = np.where(pmask)
    min_x = int(np.min(pxs)) + x1
    max_x = int(np.max(pxs)) + x1
    top_y = int(pys[int(np.argmin(pys))]) + y1
    midpoint_x = (min_x + max_x) // 2
    return midpoint_x, top_y, (min_x, top_y, max_x, int(np.max(pys)) + y1)


def find_white_below_green(
    img: np.ndarray,
    green_x: Optional[int],
    green_y: int,
    white_bgr: np.ndarray = WHITE_BGR,
    tolerance: int = 10,
    band_half_width: Optional[int] = 30,
    static_mask: Optional[np.ndarray] = None,
) -> Optional[tuple[int, int]]:
    """Scan below green_y for the moving white cast bar.

    Fixes IRUS Comet's white-hair bug by:
      1. Restricting the horizontal scan to [green_x - band_half_width, green_x + band_half_width]
         when green_x and band_half_width are provided, instead of scanning the entire shake_box.
      2. Subtracting frame-1 static_mask pixels so stationary white hair directly under the bobber
         never hijacks local_white_y.
    """
    h, w = img.shape[:2]
    y0 = max(0, int(green_y))
    if y0 >= h or w == 0:
        return None

    if green_x is not None and band_half_width is not None and band_half_width > 0:
        x0 = max(0, int(green_x) - int(band_half_width))
        x1 = min(w, int(green_x) + int(band_half_width) + 1)
    else:
        x0, x1 = 0, w

    if x1 <= x0:
        return None

    region = img[y0:h, x0:x1]
    diff = np.abs(region.astype(np.int16) - white_bgr.astype(np.int16))
    mask = np.max(diff, axis=2) <= tolerance

    if static_mask is not None and static_mask.shape[:2] == (h, w):
        mask = mask & (~static_mask[y0:h, x0:x1])

    row_hits = np.any(mask, axis=1)
    if not np.any(row_hits):
        return None

    rel_y = int(np.argmax(row_hits))
    col_hits = np.where(mask[rel_y])[0]
    rel_x = int(col_hits[len(col_hits) // 2]) if len(col_hits) > 0 else 0
    return x0 + rel_x, y0 + rel_y


def calculate_speed_and_predict(
    white_positions: list[float],
    timestamps: list[float],
) -> Optional[float]:
    """Linear regression on recent white Y positions to estimate upward speed (px/s)."""
    n = min(len(white_positions), len(timestamps))
    if n < 2:
        return None
    xs = timestamps[-n:]
    ys = white_positions[-n:]
    t0 = xs[0]
    dt = [t - t0 for t in xs]
    mean_t = sum(dt) / n
    mean_y = sum(ys) / n
    denom = sum((t - mean_t) ** 2 for t in dt)
    if denom < 0.0001:
        return None
    slope = sum((t - mean_t) * (y - mean_y) for t, y in zip(dt, ys)) / denom
    # Positive velocity means moving upward toward green (decreasing Y)
    return -slope


def detect_circle_in_frame(
    frame: np.ndarray,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
) -> Optional[tuple[int, int, int]]:
    """Detect shake circles using HoughCircles, returning largest (cx, cy, radius)."""
    if frame is None or frame.size == 0:
        return None
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 1.5)
    scale = (scale_x + scale_y) / 2.0
    min_dist = max(10, int(150 * scale))
    min_r = max(5, int(50 * scale))
    max_r = max(min_r + 10, int(120 * scale))

    circles = cv2.HoughCircles(
        gray,
        cv2.HOUGH_GRADIENT,
        dp=1,
        minDist=min_dist,
        param1=300,
        param2=50,
        minRadius=min_r,
        maxRadius=max_r,
    )
    if circles is None:
        return None
    rounded = np.round(circles[0, :]).astype(int)
    good = [tuple(map(int, c)) for c in rounded if min_r <= c[2] <= max_r]
    if not good:
        return None
    return max(good, key=lambda c: c[2])


def find_white_pixel(frame: np.ndarray, tolerance: int = 0) -> Optional[tuple[int, int]]:
    """Find first near-pure white pixel (255,255,255) in shake_box."""
    if frame is None or frame.size == 0:
        return None
    low = 255 - max(0, int(tolerance))
    mask = np.all(frame >= low, axis=2)
    if not np.any(mask):
        return None
    ys, xs = np.where(mask)
    return int(xs[0]), int(ys[0])


def detect_lines_in_frame(frame: np.ndarray, min_density: float = 0.8) -> list[int]:
    """Detect vertical fish-minigame lines via full-frame 517x22 resize + Laplacian edge density."""
    if frame is None or frame.size == 0:
        return []
    orig_w = frame.shape[1]
    resized = cv2.resize(frame, (517, 22), interpolation=cv2.INTER_LINEAR)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    lap = cv2.Laplacian(gray, cv2.CV_8U)
    col_counts = np.sum(lap > 10, axis=0)
    cols = np.where(col_counts >= 22 * float(min_density))[0].tolist()
    if not cols:
        return []

    merged: list[int] = []
    group_start = cols[0]
    group_end = cols[0]
    for c in cols[1:]:
        if c - group_end <= 2:
            group_end = c
        else:
            merged.append((group_start + group_end) // 2)
            group_start = c
            group_end = c
    merged.append((group_start + group_end) // 2)

    width_scale = orig_w / 517.0
    return [int(round(x * width_scale)) for x in merged]


def detect_color_x(
    frame: np.ndarray,
    bgr: Optional[tuple[int, int, int]],
    tolerance: int,
) -> Optional[int]:
    """Return median X coordinate of pixels matching bgr within tolerance, or None."""
    if frame is None or frame.size == 0 or bgr is None:
        return None
    target = np.array(bgr, dtype=np.int16)
    diff = np.abs(frame.astype(np.int16) - target)
    mask = np.max(diff, axis=2) <= int(tolerance)
    if not np.any(mask):
        return None
    _, xs = np.where(mask)
    return int(np.median(xs))


def detect_fish_colors_in_frame(
    frame: np.ndarray,
    target_bgr: Optional[tuple[int, int, int]],
    left_bgr: Optional[tuple[int, int, int]],
    right_bgr: Optional[tuple[int, int, int]],
    arrow_bgr: Optional[tuple[int, int, int]],
    tol_target: int,
    tol_left: int,
    tol_right: int,
    tol_arrow: int,
    skip_arrow: bool = False,
) -> dict[str, Optional[int]]:
    """Detect target line, left/right bar edges, and optional arrow X coordinates."""
    return {
        "target_x": detect_color_x(frame, target_bgr, tol_target),
        "left_x": detect_color_x(frame, left_bgr, tol_left),
        "right_x": detect_color_x(frame, right_bgr, tol_right),
        "arrow_x": None if skip_arrow else detect_color_x(frame, arrow_bgr, tol_arrow),
    }
