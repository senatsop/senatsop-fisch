"""Fullscreen area/point pickers and live status/tracking overlays."""

from __future__ import annotations

import tkinter as tk
from typing import Any, Callable, Optional

from PIL import Image, ImageDraw, ImageGrab, ImageTk


class DualAreaSelector:
    """Fullscreen overlay to drag/resize Fish Box and Shake Box with zoom preview."""

    def __init__(
        self,
        parent: tk.Misc,
        fish_box: dict[str, int],
        shake_box: dict[str, int],
        on_save: Callable[[dict[str, int], dict[str, int]], None],
        on_close: Optional[Callable[[], None]] = None,
    ) -> None:
        self.on_save = on_save
        self.on_close = on_close
        self.fish = dict(fish_box)
        self.shake = dict(shake_box)

        self.win = tk.Toplevel(parent)
        self.win.attributes("-fullscreen", True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.72)
        self.win.configure(bg="#020617", cursor="cross")

        self.sw = self.win.winfo_screenwidth()
        self.sh = self.win.winfo_screenheight()

        for b in (self.fish, self.shake):
            b["x1"] = max(0, min(max(0, self.sw - 21), int(b["x1"])))
            b["y1"] = max(0, min(max(0, self.sh - 11), int(b["y1"])))
            b["x2"] = max(min(self.sw - 1, b["x1"] + 20), min(self.sw - 1, int(b["x2"])))
            b["y2"] = max(min(self.sh - 1, b["y1"] + 10), min(self.sh - 1, int(b["y2"])))

        self.screenshot = ImageGrab.grab()
        self.photo = ImageTk.PhotoImage(self.screenshot)

        self.canvas = tk.Canvas(
            self.win, width=self.sw, height=self.sh, highlightthickness=0, bg="#020617"
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)

        # Banner instructions
        self.canvas.create_rectangle(
            self.sw // 2 - 290, 16, self.sw // 2 + 290, 56,
            fill="#0F172A", outline="#38BDF8", width=2,
        )
        self.canvas.create_text(
            self.sw // 2, 36,
            text="Drag or resize Fish Box (Cyan) & Shake Box (Coral)  |  ENTER = Save   ESC = Cancel",
            fill="#F8FAFC", font=("Segoe UI", 11, "bold"),
        )

        self.active_box: Optional[str] = None
        self.drag_mode: Optional[str] = None
        self.start_x = 0
        self.start_y = 0
        self.orig_box: dict[str, int] = {}
        self.zoom_photo = None

        self._draw_boxes()
        self.canvas.bind("<ButtonPress-1>", self._on_down)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_up)
        self.canvas.bind("<Motion>", self._on_move)
        self.win.bind("<Return>", lambda _e: self._finish(save=True))
        self.win.bind("<Escape>", lambda _e: self._finish(save=False))
        self.win.protocol("WM_DELETE_WINDOW", lambda: self._finish(save=False))
        self.win.focus_force()

    def _draw_boxes(self) -> None:
        self.canvas.delete("overlay_box")
        for name, box, color, label in [
            ("fish", self.fish, "#38BDF8", "FISH AREA"),
            ("shake", self.shake, "#F43F5E", "SHAKE AREA"),
        ]:
            x1, y1, x2, y2 = box["x1"], box["y1"], box["x2"], box["y2"]
            self.canvas.create_rectangle(
                x1, y1, x2, y2, outline=color, width=3, tags=("overlay_box", name)
            )
            self.canvas.create_text(
                x1 + 8, max(12, y1 - 14), text=label, anchor="w",
                fill=color, font=("Segoe UI", 10, "bold"), tags="overlay_box",
            )
            for cx, cy in [(x1, y1), (x2, y1), (x1, y2), (x2, y2)]:
                self.canvas.create_rectangle(
                    cx - 6, cy - 6, cx + 6, cy + 6,
                    fill=color, outline="#020617", width=1, tags="overlay_box",
                )

    def _hit_test(self, x: int, y: int) -> tuple[Optional[str], Optional[str]]:
        for name, box in [("fish", self.fish), ("shake", self.shake)]:
            corners = {
                "tl": (box["x1"], box["y1"]),
                "tr": (box["x2"], box["y1"]),
                "bl": (box["x1"], box["y2"]),
                "br": (box["x2"], box["y2"]),
            }
            for cname, (cx, cy) in corners.items():
                if abs(x - cx) <= 12 and abs(y - cy) <= 12:
                    return name, cname
            if box["x1"] <= x <= box["x2"] and box["y1"] <= y <= box["y2"]:
                return name, "move"
        return None, None

    def _on_down(self, event: tk.Event) -> None:
        name, mode = self._hit_test(event.x, event.y)
        if name:
            self.active_box = name
            self.drag_mode = mode
            self.start_x = event.x
            self.start_y = event.y
            self.orig_box = dict(self.fish if name == "fish" else self.shake)

    def _on_drag(self, event: tk.Event) -> None:
        if not self.active_box or not self.drag_mode:
            return
        dx = event.x - self.start_x
        dy = event.y - self.start_y
        b = dict(self.orig_box)
        if self.drag_mode == "move":
            b["x1"] += dx
            b["x2"] += dx
            b["y1"] += dy
            b["y2"] += dy
        else:
            if "l" in self.drag_mode:
                b["x1"] = min(b["x2"] - 20, b["x1"] + dx)
            if "r" in self.drag_mode:
                b["x2"] = max(b["x1"] + 20, b["x2"] + dx)
            if "t" in self.drag_mode:
                b["y1"] = min(b["y2"] - 10, b["y1"] + dy)
            if "b" in self.drag_mode:
                b["y2"] = max(b["y1"] + 10, b["y2"] + dy)
        if self.active_box == "fish":
            self.fish = b
        else:
            self.shake = b
        self._draw_boxes()
        self._draw_zoom(event.x, event.y)

    def _on_up(self, _event: tk.Event) -> None:
        self.active_box = None
        self.drag_mode = None

    def _on_move(self, event: tk.Event) -> None:
        self._draw_zoom(event.x, event.y)

    def _draw_zoom(self, x: int, y: int) -> None:
        self.canvas.delete("zoom_preview")
        r = 25
        crop = self.screenshot.crop(
            (max(0, x - r), max(0, y - r), min(self.sw, x + r), min(self.sh, y + r))
        ).resize((120, 120), Image.Resampling.NEAREST)
        draw = ImageDraw.Draw(crop)
        draw.line([(60, 0), (60, 120)], fill="#22C55E", width=1)
        draw.line([(0, 60), (120, 60)], fill="#22C55E", width=1)
        self.zoom_photo = ImageTk.PhotoImage(crop)
        zx = x + 24 if x + 160 < self.sw else x - 144
        zy = y + 24 if y + 160 < self.sh else y - 144
        self.canvas.create_rectangle(
            zx - 2, zy - 2, zx + 122, zy + 122,
            fill="#0F172A", outline="#38BDF8", width=2, tags="zoom_preview",
        )
        self.canvas.create_image(zx, zy, anchor="nw", image=self.zoom_photo, tags="zoom_preview")

    def _finish(self, save: bool) -> None:
        if save:
            for b in (self.fish, self.shake):
                b["x1"], b["x2"] = min(b["x1"], b["x2"]), max(b["x1"], b["x2"])
                b["y1"], b["y2"] = min(b["y1"], b["y2"]), max(b["y1"], b["y2"])
            self.on_save(self.fish, self.shake)
        self.win.destroy()
        if self.on_close:
            self.on_close()


class PointPickerOverlay:
    """Single-click fullscreen coordinate picker with zoom preview (for Aquarium/Totem UI)."""

    def __init__(
        self,
        parent: tk.Misc,
        prompt_text: str,
        on_pick: Callable[[dict[str, int]], None],
        on_cancel: Optional[Callable[[], None]] = None,
    ) -> None:
        self.on_pick = on_pick
        self.on_cancel = on_cancel
        self.win = tk.Toplevel(parent)
        self.win.attributes("-fullscreen", True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg="#020617", cursor="cross")

        self.sw = self.win.winfo_screenwidth()
        self.sh = self.win.winfo_screenheight()
        self.screenshot = ImageGrab.grab()
        self.photo = ImageTk.PhotoImage(self.screenshot)
        self.zoom_photo = None

        self.canvas = tk.Canvas(self.win, width=self.sw, height=self.sh, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, anchor="nw", image=self.photo)
        self.canvas.create_rectangle(
            self.sw // 2 - 260, 16, self.sw // 2 + 260, 56,
            fill="#0F172A", outline="#22C55E", width=2,
        )
        self.canvas.create_text(
            self.sw // 2, 36,
            text=f"Click on: {prompt_text}   (ESC to cancel)",
            fill="#F8FAFC", font=("Segoe UI", 11, "bold"),
        )
        self.canvas.bind("<Button-1>", self._pick)
        self.canvas.bind("<Motion>", self._move)
        self.win.bind("<Escape>", lambda _e: self._cancel())
        self.win.protocol("WM_DELETE_WINDOW", self._cancel)
        self.win.focus_force()

    def _cancel(self) -> None:
        self.win.destroy()
        if self.on_cancel:
            self.on_cancel()

    def _move(self, event: tk.Event) -> None:
        self.canvas.delete("zoom_preview")
        r = 20
        crop = self.screenshot.crop(
            (max(0, event.x - r), max(0, event.y - r), min(self.sw, event.x + r), min(self.sh, event.y + r))
        ).resize((110, 110), Image.Resampling.NEAREST)
        draw = ImageDraw.Draw(crop)
        draw.line([(55, 0), (55, 110)], fill="#22C55E", width=1)
        draw.line([(0, 55), (110, 55)], fill="#22C55E", width=1)
        self.zoom_photo = ImageTk.PhotoImage(crop)
        zx = event.x + 20 if event.x + 140 < self.sw else event.x - 130
        zy = event.y + 20 if event.y + 140 < self.sh else event.y - 130
        self.canvas.create_rectangle(
            zx - 2, zy - 2, zx + 112, zy + 112,
            outline="#22C55E", width=2, tags="zoom_preview",
        )
        self.canvas.create_image(zx, zy, anchor="nw", image=self.zoom_photo, tags="zoom_preview")

    def _pick(self, event: tk.Event) -> None:
        pos = {"x": int(event.x), "y": int(event.y)}
        self.win.destroy()
        self.on_pick(pos)


class StatusOverlay:
    """Compact top-left click-through status pill shown while bot is active."""

    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self.win: Optional[tk.Toplevel] = None
        self.label: Optional[tk.Label] = None

    def show(self, stage: str, detail: str, tone: str = "info") -> None:
        color_map = {
            "active": "#38BDF8",
            "success": "#22C55E",
            "warn": "#F59E0B",
            "idle": "#94A3B8",
            "info": "#F8FAFC",
        }
        fg = color_map.get(tone, "#F8FAFC")
        if self.win is None or not self.win.winfo_exists():
            self.win = tk.Toplevel(self.root)
            self.win.overrideredirect(True)
            self.win.attributes("-topmost", True)
            self.win.attributes("-alpha", 0.85)
            self.win.configure(bg="#0F172A")
            self.win.geometry("+14+14")
            self.label = tk.Label(
                self.win,
                text="",
                bg="#0F172A",
                fg=fg,
                font=("Consolas", 10, "bold"),
                padx=12,
                pady=6,
                justify="left",
            )
            self.label.pack()
        if self.label is not None:
            self.label.configure(text=f"SENATSOP FISCH | {stage}: {detail}", fg=fg)

    def hide(self) -> None:
        if self.win is not None:
            try:
                if self.win.winfo_exists():
                    self.win.destroy()
            except Exception:
                pass
            self.win = None
            self.label = None


class PerfectCastOverlay:
    """Original IRUS-style red U-shape indicators for green bobber, white bar, and release info."""

    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self._green_win: Optional[tk.Toplevel] = None
        self._green_canvas: Optional[tk.Canvas] = None
        self._white_win: Optional[tk.Toplevel] = None
        self._white_canvas: Optional[tk.Canvas] = None
        self._info_win: Optional[tk.Toplevel] = None
        self._info_label: Optional[tk.Label] = None

    def _ensure_transparent_box(
        self,
        win: Optional[tk.Toplevel],
        canvas: Optional[tk.Canvas],
        title: str,
        w: int,
        h: int,
        x: int,
        y: int,
    ) -> tuple[tk.Toplevel, tk.Canvas]:
        if win is None or not win.winfo_exists() or canvas is None:
            win = tk.Toplevel(self.root)
            win.title(title)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.attributes("-transparentcolor", "#00FF00")
            canvas = tk.Canvas(win, width=w, height=h, bg="#00FF00", highlightthickness=0)
            canvas.pack(fill="both", expand=True)
        win.geometry(f"{w}x{h}+{x}+{y}")
        canvas.configure(width=w, height=h)
        canvas.delete("all")
        return win, canvas

    def update_state(self, payload: Optional[dict[str, Any]]) -> None:
        if not payload:
            self.hide()
            return

        gb = payload.get("green_box")
        gx_bottom_right: tuple[int, int] = (0, 0)
        if gb is not None:
            x1, y1, x2, y2 = int(gb[0]), int(gb[1]), int(gb[2]), int(gb[3])
            pad = 14
            bx = max(0, x1 - pad)
            by = max(0, y1 - pad)
            bw = max(24, (x2 - x1) + pad * 2)
            bh = max(18, (y2 - y1) + pad * 2)
            self._green_win, self._green_canvas = self._ensure_transparent_box(
                self._green_win, self._green_canvas, "Green Detection", bw, bh, bx, by
            )
            # U-shape (top, left, right - open bottom) in #FF0000 width=4
            c = self._green_canvas
            c.create_line(2, 2, bw - 2, 2, fill="#FF0000", width=4)
            c.create_line(2, 2, 2, bh - 2, fill="#FF0000", width=4)
            c.create_line(bw - 2, 2, bw - 2, bh - 2, fill="#FF0000", width=4)
            gx_bottom_right = (bx + bw, by)

        wb = payload.get("white_box")
        wp = payload.get("white_point")
        if wb is None and wp is not None:
            wx, wy = int(wp[0]), int(wp[1])
            wb = (wx - 22, wy - 8, wx + 22, wy + 8)
        if wb is not None:
            wx1, wy1, wx2, wy2 = int(wb[0]), int(wb[1]), int(wb[2]), int(wb[3])
            pad = 12
            bx = max(0, wx1 - pad)
            by = max(0, wy1 - pad)
            bw = max(24, (wx2 - wx1) + pad * 2)
            bh = max(14, (wy2 - wy1) + pad * 2)
            self._white_win, self._white_canvas = self._ensure_transparent_box(
                self._white_win, self._white_canvas, "White Detection", bw, bh, bx, by
            )
            # Inverted U-shape (bottom, left, right - open top) in #FF0000 width=4
            c = self._white_canvas
            c.create_line(2, bh - 2, bw - 2, bh - 2, fill="#FF0000", width=4)
            c.create_line(2, 2, 2, bh - 2, fill="#FF0000", width=4)
            c.create_line(bw - 2, 2, bw - 2, bh - 2, fill="#FF0000", width=4)
            if gx_bottom_right == (0, 0):
                gx_bottom_right = (bx + bw, by)

        info_text = payload.get("info")
        if not info_text:
            dist = payload.get("distance")
            vel = payload.get("velocity")
            tti = payload.get("tti")
            rt = payload.get("release_timing")
            rtype = payload.get("release_type") or ("RELEASE" if payload.get("released") else "TRACKING")
            lines = [f"{rtype}"]
            if dist is not None:
                lines.append(f"Distance: {float(dist):.1f}px")
            if vel is not None:
                lines.append(f"Velocity: {float(vel):.0f}px/s")
            if tti is not None:
                lines.append(f"TTI: {float(tti):.3f}s")
            if rt is not None:
                lines.append(f"Threshold: {float(rt):.3f}s")
            info_text = "\n".join(lines)

        if info_text:
            if self._info_win is None or not self._info_win.winfo_exists() or self._info_label is None:
                self._info_win = tk.Toplevel(self.root)
                self._info_win.title("Release Info")
                self._info_win.overrideredirect(True)
                self._info_win.attributes("-topmost", True)
                self._info_win.attributes("-alpha", 0.9)
                self._info_label = tk.Label(
                    self._info_win,
                    text="",
                    font=("Consolas", 10, "bold"),
                    fg="#00FF00",
                    bg="#1a1a1a",
                    justify="left",
                    padx=10,
                    pady=8,
                )
                self._info_label.pack()

            shake_box = payload.get("shake_box")
            if payload.get("released") and shake_box is not None:
                ix = int(shake_box["left"] + shake_box["width"] + 12)
                iy = int(shake_box["top"] + 12)
            else:
                ix = gx_bottom_right[0] + 12 if gx_bottom_right[0] > 0 else 20
                iy = max(10, gx_bottom_right[1])
            self._info_label.configure(text=info_text)
            self._info_win.update_idletasks()
            iw = max(180, self._info_win.winfo_reqwidth())
            ih = max(60, self._info_win.winfo_reqheight())
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            ix = max(10, min(max(10, sw - iw - 12), ix))
            iy = max(10, min(max(10, sh - ih - 12), iy))
            self._info_win.geometry(f"+{ix}+{iy}")

    def hide(self) -> None:
        for attr_win, attr_sub in (
            ("_green_win", "_green_canvas"),
            ("_white_win", "_white_canvas"),
            ("_info_win", "_info_label"),
        ):
            win = getattr(self, attr_win, None)
            if win is not None:
                try:
                    if win.winfo_exists():
                        win.destroy()
                except Exception:
                    pass
                setattr(self, attr_win, None)
                setattr(self, attr_sub, None)


class FishDebugOverlay:
    """Original IRUS-style labeled debug indicator strip drawn above fish_box."""

    def __init__(self, root: tk.Misc) -> None:
        self.root = root
        self.win: Optional[tk.Toplevel] = None
        self.canvas: Optional[tk.Canvas] = None

    def update_state(self, payload: Optional[dict[str, Any]]) -> None:
        if not payload:
            self.hide()
            return
        box = payload["box"]
        w = max(50, int(box["width"]))
        h = 140
        x = int(box["left"])
        y = max(0, int(box["top"]) - h - 4)

        if self.win is None or not self.win.winfo_exists():
            self.win = tk.Toplevel(self.root)
            self.win.title("Fish Debug")
            self.win.overrideredirect(True)
            self.win.attributes("-topmost", True)
            self.win.attributes("-alpha", 0.7)
            self.win.configure(bg="black")
            self.canvas = tk.Canvas(self.win, width=w, height=h, bg="black", highlightthickness=0)
            self.canvas.pack()
        assert self.canvas is not None
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.canvas.configure(width=w, height=h)
        self.canvas.delete("all")

        self.canvas.create_text(
            10,
            10,
            text="TL/TR=Target  TM=Target Mid  BL/BR=Bars  BM=Bar Mid",
            fill="white",
            anchor="w",
            font=("Arial", 8),
        )

        tl = payload.get("tl")
        tr = payload.get("tr")
        tm = payload.get("tm")
        bl = payload.get("bl")
        br = payload.get("br")
        bm = payload.get("bm")
        arrow = payload.get("arrow")

        markers: list[tuple[Optional[Any], str, str, int]] = [
            (tl, "TL", "#FF0000", 25),
            (tr, "TR", "#FF0000", 43),
            (tm, "TM", "#FFA500", 61),
            (bl, "BL", "#00FF00", 79),
            (br, "BR", "#0000FF", 97),
            (bm, "BM", "#00FFFF", 115),
            (arrow, "A", "#FF00FF", 130),
        ]
        for xpos, tag, color, ty in markers:
            if xpos is None:
                continue
            ix = max(0, min(w - 1, int(round(float(xpos)))))
            self.canvas.create_line(ix, 20, ix, h - 2, fill=color, width=2)
            lx = ix + 10 if ix + 24 < w else max(8, ix - 12)
            self.canvas.create_text(
                lx, ty, text=tag, fill=color, font=("Arial", 10, "bold")
            )

    def hide(self) -> None:
        if self.win is not None:
            try:
                if self.win.winfo_exists():
                    self.win.destroy()
            except Exception:
                pass
            self.win = None
            self.canvas = None
