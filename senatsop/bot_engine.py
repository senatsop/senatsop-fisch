"""Core automation engine for Senatsop Fisch (Cast, Shake, Fish, Auto Totem, Auto Aquarium)."""

from __future__ import annotations

import contextlib
import io
import json
import random
import threading
import time
import urllib.request
import uuid
from typing import Any, Callable, Optional

from PIL import Image

from . import capture as capture_mod
from . import input_win32 as inp
from . import vision
from .config import ConfigManager

# Velocity-band predictive release lead times (seconds) from IRUS Comet
VELOCITY_BASE_TIMINGS: list[tuple[int, str, float]] = [
    (700, "perfect_cast_timing_700", 0.060),
    (800, "perfect_cast_timing_800", 0.058),
    (900, "perfect_cast_timing_900", 0.057),
    (1000, "perfect_cast_timing_1000", 0.056),
    (1100, "perfect_cast_timing_1100", 0.055),
    (1200, "perfect_cast_timing_1200", 0.050),
    (1300, "perfect_cast_timing_1300", 0.048),
    (1400, "perfect_cast_timing_1400", 0.047),
    (1500, "perfect_cast_timing_1500", 0.046),
    (1600, "perfect_cast_timing_1600", 0.050),
]
VELOCITY_MAX_KEY = ("perfect_cast_timing_1600plus", 0.049)


class BotEngine:
    """Background macro worker with clean start/stop lifecycle and UI callbacks."""

    def __init__(
        self,
        config: ConfigManager,
        on_log: Optional[Callable[[str], None]] = None,
        on_status: Optional[Callable[[str, str, str], None]] = None,
        on_stats: Optional[Callable[[dict[str, Any]], None]] = None,
        on_cast_overlay: Optional[Callable[[Optional[dict[str, Any]]], None]] = None,
        on_fish_overlay: Optional[Callable[[Optional[dict[str, Any]]], None]] = None,
        capture_cls: Any = capture_mod.ScreenCapture,
        input_api: Any = inp,
    ) -> None:
        self.config = config
        self.on_log = on_log
        self.on_status = on_status
        self.on_stats = on_stats
        self.on_cast_overlay = on_cast_overlay
        self.on_fish_overlay = on_fish_overlay
        self.capture_cls = capture_cls
        self.inp = input_api

        self._running = False
        self._quitting = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # Telemetry & automation timers
        self.catches = 0
        self.cycles = 0
        self.start_time: Optional[float] = None
        self.last_totem_time: float = 0.0
        self.catches_since_totem: int = 0
        self.last_aquarium_time: float = 0.0
        self.catches_since_aquarium: int = 0

        # Fish stage tracking memory
        self._last_bar_left_x: Optional[int] = None
        self._last_bar_right_x: Optional[int] = None
        self._last_bar_box_size: Optional[int] = None
        self._last_bar_center_x: Optional[int] = None
        self._last_fish_bar_velocity: Optional[float] = None
        self._last_fish_toggle_time: float = 0.0

    @property
    def is_running(self) -> bool:
        return self._running

    def _stop_check(self) -> bool:
        return (not self._running) or self._quitting

    def log(self, msg: str) -> None:
        if self.on_log:
            try:
                self.on_log(msg)
            except Exception:
                pass

    def update_status(self, stage: str, detail: str, tone: str = "info") -> None:
        if self.on_status:
            try:
                self.on_status(stage, detail, tone)
            except Exception:
                pass

    def emit_stats(self) -> None:
        if not self.on_stats:
            return
        now = time.time()
        s = self.config.settings
        totem_due_in = None
        totem_text = "Off"
        if s.get("auto_totem_enabled"):
            if s.get("auto_totem_trigger_mode") == "Timer":
                interval = float(s.get("auto_totem_interval_seconds", 65))
                totem_due_in = max(0, int(round((self.last_totem_time + interval) - now))) if self.last_totem_time else 0
                totem_text = "Ready" if (totem_due_in == 0 and not self.last_totem_time) else f"{totem_due_in}s"
            else:
                every = max(1, int(s.get("auto_totem_every_catches", 10)))
                totem_text = f"{self.catches_since_totem}/{every} catches"

        aqua_due_in = None
        aqua_text = "Off"
        if s.get("auto_aquarium_enabled"):
            if s.get("auto_aquarium_trigger_mode") == "Timer":
                interval_s = float(s.get("auto_aquarium_interval_minutes", 60)) * 60.0
                aqua_due_in = max(0, int(round((self.last_aquarium_time + interval_s) - now))) if self.last_aquarium_time else 0
                if aqua_due_in == 0 and not self.last_aquarium_time:
                    aqua_text = "Ready"
                else:
                    m, sec = divmod(aqua_due_in, 60)
                    aqua_text = f"{m}m {sec:02d}s"
            else:
                every_a = max(1, int(s.get("auto_aquarium_every_catches", 50)))
                aqua_text = f"{self.catches_since_aquarium}/{every_a} catches"

        try:
            self.on_stats(
                {
                    "running": self._running,
                    "catches": self.catches,
                    "cycles": self.cycles,
                    "elapsed": int(now - self.start_time) if self.start_time else 0,
                    "totem_due_in": totem_due_in,
                    "aqua_due_in": aqua_due_in,
                    "totem_text": totem_text,
                    "aqua_text": aqua_text,
                }
            )
        except Exception:
            pass

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
            self.start_time = time.time()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
        self.log("Macro started.")
        self.update_status("Running", "Starting fishing cycle...", "active")
        self.emit_stats()

    def stop(self) -> None:
        with self._lock:
            if not self._running:
                return
            self._running = False
        try:
            self.inp.mouse_left_up()
        except Exception:
            pass
        self._clear_overlays()
        self.log("Macro stopped.")
        self.update_status("Idle", "Stopped by user", "idle")
        self.emit_stats()

    def shutdown(self) -> None:
        self._quitting = True
        self.stop()

    def _clear_overlays(self) -> None:
        if self.on_cast_overlay:
            try:
                self.on_cast_overlay(None)
            except Exception:
                pass
        if self.on_fish_overlay:
            try:
                self.on_fish_overlay(None)
            except Exception:
                pass

    def get_scaled_box(self, key: str) -> dict[str, int]:
        box = self.config.data.get(key, {})
        x1 = int(box.get("x1", 0))
        y1 = int(box.get("y1", 0))
        x2 = int(box.get("x2", 100))
        y2 = int(box.get("y2", 100))
        left, right = min(x1, x2), max(x1, x2)
        top, bottom = min(y1, y2), max(y1, y2)
        return {
            "left": left,
            "top": top,
            "width": max(1, right - left),
            "height": max(1, bottom - top),
        }

    def _focus_game(self) -> None:
        focus_fn = getattr(self.inp, "focus_roblox_window", None)
        if callable(focus_fn):
            try:
                focus_fn()
            except Exception:
                pass

    def _run_loop(self) -> None:
        if self.config.settings.get("discord_enabled"):
            self._send_discord_text("**Senatsop Fisch** macro started.")

        self._focus_game()
        if self.config.settings.get("auto_equip_rod_on_start", True):
            rod_key = str(self.config.settings.get("hotbar_fishing_rod", "1"))
            self.inp.send_key_press(rod_key)
            self.inp.interruptible_sleep(0.25, self._stop_check)
            self.log(f"Auto-equipped fishing rod (slot {rod_key})")

        while self._running and not self._quitting:
            try:
                self.cycles += 1
                self.emit_stats()
                blocks = self.config.block_states

                if blocks.get("Misc", True):
                    if not self._execute_misc_block():
                        continue

                if self._stop_check():
                    break

                # Timed/catch-triggered Auto Totem & Auto Aquarium run cleanly between casts
                if self._is_totem_due():
                    self.run_auto_totem(force=False)
                    if self._stop_check():
                        break

                if self._is_aquarium_due():
                    self.run_auto_aquarium(force=False)
                    if self._stop_check():
                        break

                if blocks.get("Cast", True):
                    if not self._execute_cast_block():
                        continue

                if self._stop_check():
                    break

                shake_result = "no_fish"
                if blocks.get("Shake", True):
                    shake_result = self._execute_shake_block()
                    if shake_result == "restart":
                        continue

                if self._stop_check():
                    break

                if blocks.get("Fish", True):
                    if shake_result == "fish_stage":
                        self._execute_fish_stage()
                    else:
                        self._execute_fish_block_scan()
                elif shake_result == "fish_stage":
                    # Manual fish mode: wait for fish minigame to disappear
                    self._wait_manual_fish_end()

                self._send_periodic_discord()
            except Exception as exc:
                self.log(f"Cycle error: {exc}")
                try:
                    self.inp.mouse_left_up()
                except Exception:
                    pass
                self.inp.interruptible_sleep(0.25, self._stop_check)

        try:
            self.inp.mouse_left_up()
        except Exception:
            pass
        self._clear_overlays()

    # ------------------------------------------------------------------
    # Misc / Auto Select Rod
    # ------------------------------------------------------------------
    def _execute_misc_block(self) -> bool:
        s = self.config.settings
        if not s.get("auto_select_rod_enabled", False):
            return True

        self.update_status("Misc", "Auto-selecting fishing rod...", "active")
        d1 = float(s.get("auto_select_rod_delay1", 0.0))
        d2 = float(s.get("auto_select_rod_delay2", 0.5))
        d3 = float(s.get("auto_select_rod_delay3", 0.0))
        equip_key = str(s.get("hotbar_equipment_bag", "2"))
        rod_key = str(s.get("hotbar_fishing_rod", "1"))

        if not self.inp.interruptible_sleep(d1, self._stop_check):
            return False
        self.inp.send_key_press(equip_key)
        if not self.inp.interruptible_sleep(d2, self._stop_check):
            return False
        self.inp.send_key_press(rod_key)
        if not self.inp.interruptible_sleep(d3, self._stop_check):
            return False
        return True

    # ------------------------------------------------------------------
    # Auto Totem
    # ------------------------------------------------------------------
    def _is_totem_due(self) -> bool:
        s = self.config.settings
        if not s.get("auto_totem_enabled", False):
            return False
        if s.get("auto_totem_trigger_mode", "Timer") == "Catches":
            every = max(1, int(s.get("auto_totem_every_catches", 8)))
            return self.catches_since_totem >= every
        interval = max(10.0, float(s.get("auto_totem_interval_seconds", 65)))
        return (time.time() - self.last_totem_time) >= interval

    def run_auto_totem(self, force: bool = False) -> bool:
        """Activate configured totem (Sundial/Aurora/etc.), then re-equip fishing rod."""
        s = self.config.settings
        stop_fn = (lambda: False) if force else self._stop_check
        mode = s.get("auto_totem_mode", "Hotbar")
        rod_key = str(s.get("hotbar_fishing_rod", "1"))
        use_delay = float(s.get("auto_totem_use_delay", 1.0))
        click_count = max(1, int(s.get("auto_totem_click_count", 2)))
        humanize = bool(s.get("auto_totem_humanize", True))

        def jitter(base: float) -> float:
            return max(0.05, base + (random.uniform(-0.08, 0.12) if humanize else 0.0))

        self.update_status("Auto Totem", f"Using totem ({mode})...", "active")
        self.log(f"Auto Totem: activating via {mode}")

        self._focus_game()
        if not self.inp.interruptible_sleep(0.2, stop_fn):
            return False

        shake_box = self.get_scaled_box("shake_box")
        cx = shake_box["left"] + shake_box["width"] // 2
        cy = shake_box["top"] + shake_box["height"] // 2

        if mode == "Inventory Search":
            inv_key = str(s.get("auto_totem_inventory_key", "g"))
            search_pos = s.get("auto_totem_search_box_pos")
            item_pos = s.get("auto_totem_first_item_pos")
            totem_name = str(s.get("auto_totem_search_name", "Sundial Totem")).strip()
            if not search_pos or not item_pos:
                self.log("Auto Totem (Inventory Search): pick Search Box and First Item points first.")
                if not force:
                    self.last_totem_time = time.time()
                return False

            self.inp.send_key_press(inv_key)
            if not self.inp.interruptible_sleep(jitter(0.5), stop_fn):
                return False
            self.inp.click_at(search_pos["x"], search_pos["y"], click_count=1)
            if not self.inp.interruptible_sleep(jitter(0.25), stop_fn):
                return False

            combo_fn = getattr(self.inp, "send_key_combo", None)
            if callable(combo_fn):
                combo_fn("ctrl", "a")
                self.inp.send_key_press("backspace")
                if not self.inp.interruptible_sleep(0.08, stop_fn):
                    return False

            if totem_name:
                self.inp.type_text(totem_name)
                if not self.inp.interruptible_sleep(jitter(0.45), stop_fn):
                    return False
            self.inp.click_at(item_pos["x"], item_pos["y"], click_count=1)
            if not self.inp.interruptible_sleep(jitter(0.35), stop_fn):
                return False
            # Close inventory & click world to activate totem
            self.inp.send_key_press(inv_key)
            if not self.inp.interruptible_sleep(jitter(0.4), stop_fn):
                return False
            self.inp.click_at(cx, cy, click_count=click_count)
        else:
            slot = str(s.get("auto_totem_hotbar_slot", "3"))
            self.inp.send_key_press(slot)
            if not self.inp.interruptible_sleep(jitter(0.5), stop_fn):
                return False
            self.inp.click_at(cx, cy, click_count=click_count)

        if not self.inp.interruptible_sleep(jitter(use_delay), stop_fn):
            return False

        self.inp.send_key_press(rod_key)
        self.inp.interruptible_sleep(jitter(0.35), stop_fn)

        self.last_totem_time = time.time()
        self.catches_since_totem = 0
        self.emit_stats()
        self.log("Auto Totem: sequence completed.")
        return True

    # ------------------------------------------------------------------
    # Auto Aquarium
    # ------------------------------------------------------------------
    def _is_aquarium_due(self) -> bool:
        s = self.config.settings
        if not s.get("auto_aquarium_enabled", False):
            return False
        if s.get("auto_aquarium_trigger_mode", "Timer") == "Catches":
            every = max(1, int(s.get("auto_aquarium_every_catches", 50)))
            return self.catches_since_aquarium >= every
        interval_s = max(1.0, float(s.get("auto_aquarium_interval_minutes", 60))) * 60.0
        return (time.time() - self.last_aquarium_time) >= interval_s

    def run_auto_aquarium(self, force: bool = False) -> bool:
        """Open Personal Aquarium UI, optionally claim rewards, buy/feed Fish Food across scrollbar slides, and close."""
        s = self.config.settings
        stop_fn = (lambda: False) if force else self._stop_check

        open_pos = s.get("auto_aquarium_open_pos")
        claim_pos = s.get("auto_aquarium_claim_pos")
        food_pos = s.get("auto_aquarium_food_pos")
        food_pos_2 = s.get("auto_aquarium_food_pos_2")
        slide_enabled = bool(s.get("auto_aquarium_slide_enabled", False))
        slide_start = s.get("auto_aquarium_slide_start_pos")
        slide_end = s.get("auto_aquarium_slide_end_pos")
        slide_steps = max(1, int(s.get("auto_aquarium_slide_steps", 3)))
        close_pos = s.get("auto_aquarium_close_pos") or open_pos
        step_delay = max(0.15, float(s.get("auto_aquarium_step_delay", 0.8)))
        food_clicks = max(1, int(s.get("auto_aquarium_food_clicks", 3)))
        rod_key = str(s.get("hotbar_fishing_rod", "1"))

        if not open_pos:
            self.log("Auto Aquarium: 'Aquarium Button' position is not set.")
            if not force:
                self.last_aquarium_time = time.time()
            return False

        self.update_status("Auto Aquarium", "Managing Personal Aquarium...", "active")
        self.log("Auto Aquarium: opening Aquarium menu")

        self._focus_game()
        if not self.inp.interruptible_sleep(0.2, stop_fn):
            return False

        if s.get("auto_aquarium_press_inventory_first", False):
            inv_key = str(s.get("auto_aquarium_inventory_key", "g"))
            self.inp.send_key_press(inv_key)
            if not self.inp.interruptible_sleep(step_delay, stop_fn):
                return False

        self.inp.click_at(open_pos["x"], open_pos["y"], click_count=1)
        if not self.inp.interruptible_sleep(step_delay * 1.2, stop_fn):
            return False

        if claim_pos:
            self.inp.click_at(claim_pos["x"], claim_pos["y"], click_count=1)
            if not self.inp.interruptible_sleep(step_delay, stop_fn):
                return False

        def _click_food_cards() -> bool:
            for pos in (food_pos, food_pos_2):
                if not pos:
                    continue
                for _ in range(food_clicks):
                    if stop_fn():
                        return False
                    self.inp.click_at(pos["x"], pos["y"], click_count=1)
                    if not self.inp.interruptible_sleep(0.35, stop_fn):
                        return False
            return True

        if food_pos or food_pos_2:
            if not _click_food_cards():
                return False
            if not self.inp.interruptible_sleep(step_delay, stop_fn):
                return False

            if slide_enabled and slide_start and slide_end:
                drag_fn = getattr(self.inp, "drag_mouse", None)
                if callable(drag_fn):
                    x_start, y_start = int(slide_start["x"]), int(slide_start["y"])
                    x_end, y_end = int(slide_end["x"]), int(slide_end["y"])
                    for step_idx in range(1, slide_steps + 1):
                        if stop_fn():
                            return False
                        t0 = (step_idx - 1) / slide_steps
                        t1 = step_idx / slide_steps
                        sx = int(round(x_start + (x_end - x_start) * t0))
                        sy = int(round(y_start + (y_end - y_start) * t0))
                        ex = int(round(x_start + (x_end - x_start) * t1))
                        ey = int(round(y_start + (y_end - y_start) * t1))
                        if not drag_fn(sx, sy, ex, ey, duration=0.35, steps=20, stop_check=stop_fn):
                            return False
                        if not self.inp.interruptible_sleep(step_delay * 0.7, stop_fn):
                            return False
                        if not _click_food_cards():
                            return False
                        if not self.inp.interruptible_sleep(step_delay * 0.5, stop_fn):
                            return False
                    if bool(s.get("auto_aquarium_slide_back", True)):
                        if not drag_fn(
                            x_end, y_end, x_start, y_start, duration=0.45, steps=24, stop_check=stop_fn
                        ):
                            return False
                        if not self.inp.interruptible_sleep(step_delay * 0.5, stop_fn):
                            return False

        if close_pos:
            self.inp.click_at(close_pos["x"], close_pos["y"], click_count=1)
            if not self.inp.interruptible_sleep(step_delay, stop_fn):
                return False

        if s.get("auto_aquarium_press_inventory_first", False):
            inv_key = str(s.get("auto_aquarium_inventory_key", "g"))
            self.inp.send_key_press(inv_key)
            if not self.inp.interruptible_sleep(0.3, stop_fn):
                return False

        self.inp.send_key_press(rod_key)
        self.inp.interruptible_sleep(0.35, stop_fn)

        self.last_aquarium_time = time.time()
        self.catches_since_aquarium = 0
        self.emit_stats()
        self.log("Auto Aquarium: sequence completed.")
        return True

    # ------------------------------------------------------------------
    # Cast Block (Normal & Perfect)
    # ------------------------------------------------------------------
    def _execute_cast_block(self) -> bool:
        mode = self.config.settings.get("cast_mode", "Perfect")
        if mode == "Normal":
            return self._execute_cast_normal_flow()
        if mode == "Perfect":
            return self._execute_cast_perfect_flow()
        self.log(f"Unknown cast mode: {mode}")
        return False

    def _execute_cast_normal_flow(self) -> bool:
        s = self.config.settings
        self.update_status("Cast", "Normal casting...", "active")
        d1 = float(s.get("cast_delay1", 0.0))
        d2 = float(s.get("cast_delay2", 0.5))
        d3 = float(s.get("cast_delay3", 1.0))

        if not self.inp.interruptible_sleep(d1, self._stop_check):
            return False
        self.inp.mouse_left_down()
        if not self.inp.interruptible_sleep(d2, self._stop_check):
            self.inp.mouse_left_up()
            return False
        self.inp.mouse_left_up()
        if not self.inp.interruptible_sleep(d3, self._stop_check):
            return False
        return True

    def _execute_cast_perfect_flow(self) -> bool:
        s = self.config.settings
        self.update_status("Cast", "Perfect casting...", "active")
        shake_box = self.get_scaled_box("shake_box")
        cx = shake_box["left"] + shake_box["width"] // 2
        cy = shake_box["top"] + shake_box["height"] // 2

        if not self.inp.interruptible_sleep(float(s.get("perfect_delay1", 0.0)), self._stop_check):
            return False
        if not self.inp.scroll_zoom(int(s.get("zoom_out", 13)), "down", self._stop_check):
            return False
        if not self.inp.interruptible_sleep(float(s.get("perfect_delay2", 0.0)), self._stop_check):
            return False
        if not self.inp.scroll_zoom(int(s.get("zoom_in", 6)), "up", self._stop_check):
            return False
        if not self.inp.interruptible_sleep(float(s.get("perfect_delay3", 0.0)), self._stop_check):
            return False
        if not self.inp.look_action(cx, cy, int(s.get("look_down", 2000)), "down", self._stop_check):
            return False
        if not self.inp.interruptible_sleep(float(s.get("perfect_delay4", 0.2)), self._stop_check):
            return False
        if not self.inp.look_action(cx, cy, int(s.get("look_up", 200)), "up", self._stop_check):
            return False
        if not self.inp.interruptible_sleep(float(s.get("perfect_delay5", 0.2)), self._stop_check):
            return False

        pre_cast_static_mask = None
        if bool(s.get("perfect_cast_ignore_static_white", True)):
            white_tol = int(s.get("perfect_cast_white_color_tolerance", 10))
            cap_mode = s.get("capture_mode", "MSS")
            try:
                with self.capture_cls(cap_mode) as cap:
                    bg_frame = cap.grab(shake_box)
                if bg_frame is not None:
                    pre_cast_static_mask = vision.compute_white_mask(
                        bg_frame, vision.WHITE_BGR, white_tol
                    )
            except Exception:
                pre_cast_static_mask = None

        self.inp.mouse_left_down()
        try:
            if not self.inp.interruptible_sleep(float(s.get("perfect_delay6", 0.0)), self._stop_check):
                self.inp.mouse_left_up()
                return False
            self._perform_perfect_cast_release(pre_cast_static_mask=pre_cast_static_mask)
        finally:
            self.inp.mouse_left_up()

        if self._stop_check():
            return False
        if not self.inp.interruptible_sleep(float(s.get("perfect_delay8", 0.0)), self._stop_check):
            return False
        if not self.inp.scroll_zoom(int(s.get("final_zoom_in", 1)), "up", self._stop_check):
            return False
        if not self.inp.interruptible_sleep(float(s.get("perfect_delay9", 0.0)), self._stop_check):
            return False
        if not self.inp.look_action(cx, cy, int(s.get("final_look_up", 100)), "up", self._stop_check):
            return False
        if not self.inp.interruptible_sleep(float(s.get("perfect_delay10", 0.2)), self._stop_check):
            return False
        return True

    def _get_velocity_release_timing(self, velocity: float, res_scale: float = 1.0) -> float:
        s = self.config.settings
        global_offset_ms = float(s.get("perfect_cast_timing_offset_ms", 0))
        scale = res_scale if res_scale > 0 else 1.0
        for vmax, key, base in VELOCITY_BASE_TIMINGS:
            if velocity < vmax * scale:
                adj_ms = float(s.get(key, 0))
                return max(0.0, base + (adj_ms + global_offset_ms) / 1000.0)
        key, base = VELOCITY_MAX_KEY
        return max(0.0, base + (float(s.get(key, 0)) + global_offset_ms) / 1000.0)

    def _perform_perfect_cast_release(self, pre_cast_static_mask: Any = None) -> None:
        s = self.config.settings
        region = self.get_scaled_box("shake_box")
        ref_h = max(1.0, float(s.get("perfect_cast_reference_height", 1440)))
        _, screen_h = self.inp.get_screen_size()
        res_scale = screen_h / ref_h if screen_h > 0 else 1.0

        green_tol = int(s.get("perfect_cast_green_color_tolerance", 10))
        white_tol = int(s.get("perfect_cast_white_color_tolerance", 10))
        timeout = float(s.get("perfect_cast_fail_scan_timeout", 3.0))
        fps = max(1.0, float(s.get("perfect_cast_scan_fps", 200)))
        frame_delay = min(0.001, 1.0 / fps)
        min_distance = float(s.get("perfect_cast_minimum_distance", 25)) * res_scale
        min_speed_threshold = 200.0 * res_scale
        bounce_threshold = 40.0 * res_scale
        slow_speed_threshold = min_distance * 0.8
        emergency_distance = min_distance * 0.5
        tracking_box_size = max(10, int(60 * res_scale))
        band_half_width = max(8, int(float(s.get("perfect_cast_white_band_width", 30)) * res_scale))
        ignore_static_white = bool(s.get("perfect_cast_ignore_static_white", True))

        is_tracking = False
        last_midpoint_x: Optional[int] = None
        last_green_y: Optional[int] = None
        frames_since_lost = 0
        static_white_mask = pre_cast_static_mask if ignore_static_white else None
        white_positions: list[float] = []
        timestamps: list[float] = []
        recent_distances: list[float] = []
        last_tti: Optional[float] = None
        last_overlay_update = 0.0
        show_overlay = bool(self.config.gui_settings.get("Show Perfect Cast Overlay", True))

        scan_start = time.perf_counter()
        cap_mode = s.get("capture_mode", "MSS")
        timer_ctx = getattr(self.inp, "high_resolution_timer", contextlib.nullcontext)

        with timer_ctx(), self.capture_cls(cap_mode) as cap:
            while not self._stop_check():
                loop_t0 = time.perf_counter()
                if (loop_t0 - scan_start) >= timeout:
                    self.inp.mouse_left_up()
                    self.update_status("Perfect Cast", "Timeout reached", "warn")
                    self.log(f"Perfect Cast timeout ({timeout:.1f}s)")
                    return

                frame = cap.grab(region)
                if frame is None:
                    time.sleep(0.001)
                    continue

                gbox = None
                if is_tracking and last_midpoint_x is not None and last_green_y is not None:
                    gx, gy, gbox = vision.find_green_tracking_box(
                        frame,
                        last_midpoint_x,
                        last_green_y,
                        vision.GREEN_BGR,
                        green_tol,
                        tracking_box_size,
                        2.0,
                    )
                    if gx is None or gy is None:
                        frames_since_lost += 1
                        if frames_since_lost >= 3:
                            is_tracking = False
                        rem = frame_delay - (time.perf_counter() - loop_t0)
                        if rem > 0:
                            time.sleep(rem)
                        continue
                    frames_since_lost = 0
                    local_midpoint_x, local_green_y = gx, gy
                else:
                    gx, gy, gbox = vision.find_green_full_scan(
                        frame, vision.GREEN_BGR, green_tol
                    )
                    if gx is None or gy is None:
                        rem = frame_delay - (time.perf_counter() - loop_t0)
                        if rem > 0:
                            time.sleep(rem)
                        continue
                    is_tracking = True
                    frames_since_lost = 0
                    local_midpoint_x, local_green_y = gx, gy

                last_midpoint_x = local_midpoint_x
                last_green_y = local_green_y

                white_hit = vision.find_white_below_green(
                    frame,
                    green_x=local_midpoint_x,
                    green_y=local_green_y,
                    white_bgr=vision.WHITE_BGR,
                    tolerance=white_tol,
                    band_half_width=band_half_width,
                    static_mask=static_white_mask,
                )

                if white_hit is None:
                    rem = frame_delay - (time.perf_counter() - loop_t0)
                    if rem > 0:
                        time.sleep(rem)
                    continue

                now = time.perf_counter()
                local_white_x, local_white_y = white_hit
                distance = float(local_white_y - local_green_y)
                white_positions.append(float(local_white_y))
                timestamps.append(now)
                recent_distances.append(distance)
                if len(white_positions) > vision.WHITE_POSITION_HISTORY_SIZE:
                    white_positions.pop(0)
                    timestamps.pop(0)
                if len(recent_distances) > vision.WHITE_POSITION_HISTORY_SIZE:
                    recent_distances.pop(0)

                velocity = vision.calculate_speed_and_predict(white_positions, timestamps)
                released = False
                release_type = ""
                tti: Optional[float] = None
                release_timing: Optional[float] = None

                if velocity is not None and velocity >= min_speed_threshold:
                    tti = distance / velocity
                    release_timing = self._get_velocity_release_timing(velocity, res_scale)

                    if (
                        last_tti is not None
                        and len(white_positions) >= 3
                        and distance < bounce_threshold
                        and tti > last_tti * 1.3
                    ):
                        self.inp.mouse_left_up()
                        released = True
                        release_type = "MISSED APPROACH"
                    elif tti <= release_timing:
                        self.inp.mouse_left_up()
                        released = True
                        release_type = "PREDICTIVE"
                    last_tti = tti
                elif (
                    len(recent_distances) >= 3
                    and distance <= slow_speed_threshold
                    and recent_distances[-1] <= recent_distances[-3]
                ):
                    self.inp.mouse_left_up()
                    released = True
                    release_type = "SLOW SPEED"

                if not released and len(white_positions) >= 2 and distance <= emergency_distance:
                    self.inp.mouse_left_up()
                    released = True
                    release_type = "EMERGENCY"

                green_rect = (
                    region["left"] + (gbox[0] if gbox else local_midpoint_x - 12),
                    region["top"] + (gbox[1] if gbox else local_green_y),
                    region["left"] + (gbox[2] if gbox else local_midpoint_x + 12),
                    region["top"] + (gbox[3] if gbox else local_green_y + 12),
                )
                white_rect = (
                    region["left"] + local_white_x - 22,
                    region["top"] + local_white_y - 8,
                    region["left"] + local_white_x + 22,
                    region["top"] + local_white_y + 8,
                )

                if released:
                    self.update_status("Perfect Cast", f"Released ({release_type})", "success")
                    self.log(
                        f"Perfect Cast {release_type}: dist={distance:.1f}px"
                        + (f", vel={velocity:.0f}px/s" if velocity else "")
                    )
                    if show_overlay and self.on_cast_overlay:
                        self.on_cast_overlay(
                            {
                                "green_box": green_rect,
                                "white_box": white_rect,
                                "white_point": (
                                    region["left"] + local_white_x,
                                    region["top"] + local_white_y,
                                ),
                                "shake_box": region,
                                "distance": distance,
                                "velocity": velocity,
                                "tti": tti,
                                "release_timing": release_timing,
                                "release_type": f"{release_type} RELEASE",
                                "released": True,
                            }
                        )
                    return

                if show_overlay and self.on_cast_overlay and (now - last_overlay_update) >= 0.05:
                    last_overlay_update = now
                    self.on_cast_overlay(
                        {
                            "green_box": green_rect,
                            "white_box": white_rect,
                            "white_point": (
                                region["left"] + local_white_x,
                                region["top"] + local_white_y,
                            ),
                            "shake_box": region,
                            "distance": distance,
                            "velocity": velocity,
                            "tti": tti,
                            "release_timing": release_timing,
                            "release_type": "PERFECT CAST TRACKING",
                            "released": False,
                        }
                    )

                rem = frame_delay - (time.perf_counter() - loop_t0)
                if rem > 0:
                    time.sleep(rem)

    # ------------------------------------------------------------------
    # Shake Block
    # ------------------------------------------------------------------
    def _check_shake_exit_condition(self, cap: Any) -> bool:
        """Return True if the fishing minigame UI has already appeared in fish_box."""
        blocks = self.config.block_states
        if not blocks.get("Fish", True):
            return False
        s = self.config.settings
        fish_region = self.get_scaled_box("fish_box")
        frame = cap.grab(fish_region)
        if frame is None:
            return False

        if s.get("fish_track_style", "Line") == "Line":
            lines = vision.detect_lines_in_frame(frame, float(s.get("fish_line_min_density", 0.8)))
            return len(lines) >= 4

        rod = s.get("fish_rod_type", "Default")
        tbgr = vision.hex_to_bgr(self.config.get_rod_setting("fish_target_line_color", rod, "#434b5b"))
        ttol = int(self.config.get_rod_setting("fish_target_line_tolerance", rod, 2))
        return vision.detect_color_x(frame, tbgr, ttol) is not None

    def _execute_shake_block(self) -> str:
        s = self.config.settings
        style = s.get("shake_style", "Circle")
        self.update_status("Shake", f"Scanning ({style})...", "active")

        if style == "Navigation":
            return self._execute_shake_navigation_mode()
        if style == "Pixel":
            return self._execute_shake_pixel_mode()
        return self._execute_shake_circle_mode()

    def _execute_shake_navigation_mode(self) -> str:
        s = self.config.settings
        region = self.get_scaled_box("shake_box")
        nav_key = str(s.get("nav_key", "\\"))
        nav_tol = int(s.get("nav_color_tolerance", 0))
        fps = max(1.0, float(s.get("nav_scan_fps", 200)))
        timeout = float(s.get("nav_fail_cast_timeout", 3.0))
        cap_mode = s.get("shake_capture_mode", "MSS")

        self.inp.send_key_press(nav_key)
        last_found = time.perf_counter()
        with self.capture_cls(cap_mode) as cap:
            while not self._stop_check():
                if self._check_shake_exit_condition(cap):
                    return "fish_stage"
                now = time.perf_counter()
                frame = cap.grab(region)
                hit = vision.find_white_pixel(frame, nav_tol) if frame is not None else None
                if hit is not None:
                    last_found = now
                    self.inp.send_key_press("enter")
                elif now - last_found >= timeout:
                    self.log("Shake (Navigation) timeout -> restarting cycle")
                    return "restart"
                time.sleep(1.0 / fps)
        return "stopped"

    def _execute_shake_pixel_mode(self) -> str:
        s = self.config.settings
        region = self.get_scaled_box("shake_box")
        tol = int(s.get("shake_color_tolerance", 0))
        dist_tol = float(s.get("shake_pixel_distance_tolerance", 10))
        fps = max(1.0, float(s.get("shake_scan_fps", 1000)))
        clicks = int(s.get("shake_click_count", 1))
        dup_timeout = float(s.get("shake_duplicate_timeout", 1.0))
        fail_timeout = float(s.get("shake_fail_cast_timeout", 3.0))
        cap_mode = s.get("shake_capture_mode", "MSS")

        last_pos: Optional[tuple[int, int]] = None
        last_new_click = time.perf_counter()
        last_found = time.perf_counter()

        with self.capture_cls(cap_mode) as cap:
            while not self._stop_check():
                if self._check_shake_exit_condition(cap):
                    return "fish_stage"
                now = time.perf_counter()
                frame = cap.grab(region)
                hit = vision.find_white_pixel(frame, tol) if frame is not None else None
                if hit is not None:
                    last_found = now
                    sx = region["left"] + hit[0]
                    sy = region["top"] + hit[1]
                    is_dup = (
                        last_pos is not None
                        and abs(sx - last_pos[0]) <= dist_tol
                        and abs(sy - last_pos[1]) <= dist_tol
                    )
                    if not is_dup or (now - last_new_click) >= dup_timeout:
                        self.inp.click_at(sx, sy, click_count=clicks)
                        last_pos = (sx, sy)
                        last_new_click = now
                elif (now - last_found) >= fail_timeout:
                    self.log("Shake (Pixel) timeout -> restarting cycle")
                    return "restart"
                time.sleep(1.0 / fps)
        return "stopped"

    def _execute_shake_circle_mode(self) -> str:
        s = self.config.settings
        region = self.get_scaled_box("shake_box")
        dist_tol = float(s.get("circle_pixel_distance_tolerance", 10))
        fps = max(1.0, float(s.get("circle_scan_fps", 1000)))
        clicks = int(s.get("circle_click_count", 1))
        dup_timeout = float(s.get("circle_duplicate_timeout", 1.0))
        fail_timeout = float(s.get("circle_fail_cast_timeout", 3.0))
        cap_mode = s.get("shake_capture_mode", "MSS")

        _, sh = self.inp.get_screen_size()
        scale = (sh / 1440.0) if sh > 0 else 1.0

        last_pos: Optional[tuple[int, int]] = None
        last_new_click = time.perf_counter()
        last_found = time.perf_counter()

        with self.capture_cls(cap_mode) as cap:
            while not self._stop_check():
                if self._check_shake_exit_condition(cap):
                    return "fish_stage"
                now = time.perf_counter()
                frame = cap.grab(region)
                circ = vision.detect_circle_in_frame(frame, scale, scale) if frame is not None else None
                if circ is not None:
                    last_found = now
                    sx = region["left"] + circ[0]
                    sy = region["top"] + circ[1]
                    is_dup = (
                        last_pos is not None
                        and abs(sx - last_pos[0]) <= dist_tol
                        and abs(sy - last_pos[1]) <= dist_tol
                    )
                    if not is_dup or (now - last_new_click) >= dup_timeout:
                        self.inp.click_at(sx, sy, click_count=clicks)
                        last_pos = (sx, sy)
                        last_new_click = now
                elif (now - last_found) >= fail_timeout:
                    self.log("Shake (Circle) timeout -> restarting cycle")
                    return "restart"
                time.sleep(1.0 / fps)
        return "stopped"

    # ------------------------------------------------------------------
    # Fish Stage (Line & Color) - NO '2' Spam!
    # ------------------------------------------------------------------
    def _execute_fish_block_scan(self) -> None:
        s = self.config.settings
        timeout = float(s.get("fish_line_lost_timeout", 1.0))
        start = time.perf_counter()
        cap_mode = s.get("capture_mode", "MSS")
        with self.capture_cls(cap_mode) as cap:
            while not self._stop_check():
                if self._check_shake_exit_condition(cap):
                    break
                if (time.perf_counter() - start) >= timeout:
                    return
                time.sleep(0.02)
        if not self._stop_check():
            self._execute_fish_stage()

    def _wait_manual_fish_end(self) -> None:
        self.update_status("Fish", "Manual catch in progress...", "active")
        cap_mode = self.config.settings.get("capture_mode", "MSS")
        lost_since: Optional[float] = None
        with self.capture_cls(cap_mode) as cap:
            while not self._stop_check():
                if self._check_shake_exit_condition(cap):
                    lost_since = None
                else:
                    if lost_since is None:
                        lost_since = time.perf_counter()
                    elif time.perf_counter() - lost_since >= 1.0:
                        self.catches += 1
                        self.catches_since_totem += 1
                        self.catches_since_aquarium += 1
                        self.emit_stats()
                        return
                time.sleep(0.05)

    def _execute_fish_stage(self) -> None:
        style = self.config.settings.get("fish_track_style", "Line")
        if style == "Line":
            self._execute_fish_stage_line()
        else:
            self._execute_fish_stage_color()

    def _finish_fish_stage(self, caught: bool) -> None:
        self.inp.mouse_left_up()
        if self.on_fish_overlay:
            try:
                self.on_fish_overlay(None)
            except Exception:
                pass
        if self.on_cast_overlay:
            try:
                self.on_cast_overlay(None)
            except Exception:
                pass

        if caught:
            self.catches += 1
            self.catches_since_totem += 1
            self.catches_since_aquarium += 1
            self.update_status("Fish Complete", f"Catch #{self.catches}", "success")
            self.log(f"Fish caught! Total catches: {self.catches}")
        else:
            self.update_status("Fish", "Fish stage ended", "idle")

        # Bug 1 Fix: NEVER spam equipment bag key ('2') during or after fishing.
        # Optionally press fishing rod key ('1') once on clean exit.
        if not self._stop_check() and self.config.settings.get("re_equip_rod_after_fish", True):
            rod_key = str(self.config.settings.get("hotbar_fishing_rod", "1"))
            self.inp.send_key_press(rod_key)
        self.emit_stats()

    def _compute_fish_pd_control(
        self,
        target_x: float,
        bar_x: float,
        last_bar_x: Optional[float],
        last_error: Optional[float],
        dt: float,
        kp: float,
        kd: float,
        pd_clamp: float,
        box_width: float,
        prev_bar_velocity: Optional[float] = None,
    ) -> tuple[float, float, float, float]:
        """Compute exact IRUS Comet PD output with EMA-smoothed bar velocity (5.0x braking on approach, 0.2x else)."""
        error = float(target_x) - float(bar_x)
        p_term = kp * error
        d_term = 0.0
        if last_bar_x is not None and dt > 0:
            raw_vel = max(-2500.0, min(2500.0, (float(bar_x) - float(last_bar_x)) / dt))
            bar_velocity = (
                raw_vel if prev_bar_velocity is None else (0.30 * raw_vel + 0.70 * prev_bar_velocity)
            )
            self._last_fish_bar_velocity = bar_velocity
            error_decreasing = (last_error is not None) and (abs(error) < abs(last_error))
            moving_toward = (error > 0 and bar_velocity > 0) or (error < 0 and bar_velocity < 0)
            damping_mult = 5.0 if (error_decreasing and moving_toward) else 0.2
            d_term = -kd * bar_velocity * damping_mult
        limit = max(1.0, float(pd_clamp) * max(100.0, float(box_width)))
        control = max(-limit, min(limit, p_term + d_term))
        return error, p_term, d_term, control

    def _compute_edge_pin(self, target_x: float, box_width: float, bar_width: float) -> Optional[bool]:
        """Pin bar cleanly to left/right walls when fish sits within half-bar-width of an edge."""
        edge_margin = max(12.0, float(bar_width) * 0.45)
        if target_x <= edge_margin:
            return False
        if target_x >= float(box_width) - edge_margin:
            return True
        return None

    def _apply_fish_mouse_hold(
        self,
        control: float,
        is_holding: bool,
        error: float = 0.0,
        bar_width: float = 100.0,
        now: Optional[float] = None,
        force_hold: Optional[bool] = None,
    ) -> bool:
        """Apply smooth hold/release with edge-pinning, hysteresis, dwell anti-chatter, and OS resync."""
        if force_hold is not None:
            should_hold = bool(force_hold)
            urgent = True
        else:
            hyst = max(0.0, float(self.config.settings.get("fish_hysteresis_px", 2.0)))
            urgent = abs(error) >= max(15.0, float(bar_width) * 0.25)
            if urgent:
                if control > 0.0:
                    should_hold = True
                elif control < 0.0:
                    should_hold = False
                else:
                    should_hold = is_holding
            elif control > hyst:
                should_hold = True
            elif control < -hyst:
                should_hold = False
            else:
                should_hold = is_holding

        min_dwell = max(0.0, float(self.config.settings.get("fish_min_hold_ms", 25)) / 1000.0)
        if (
            now is not None
            and should_hold != is_holding
            and not urgent
            and (now - self._last_fish_toggle_time) < min_dwell
        ):
            should_hold = is_holding

        is_down_fn = getattr(self.inp, "is_left_mouse_down", None)
        actual_mismatch = callable(is_down_fn) and (bool(is_down_fn()) != should_hold)
        if should_hold != is_holding or actual_mismatch:
            if should_hold:
                self.inp.mouse_left_down()
            else:
                self.inp.mouse_left_up()
            if should_hold != is_holding and now is not None:
                self._last_fish_toggle_time = now
            return should_hold
        return is_holding

    def _execute_fish_stage_line(self) -> None:
        s = self.config.settings
        region = self.get_scaled_box("fish_box")
        shake_region = self.get_scaled_box("shake_box")
        fps = max(1.0, float(s.get("fish_line_scan_fps", 1000)))
        frame_delay = 1.0 / fps
        lost_timeout = float(s.get("fish_line_lost_timeout", 1.0))
        bar_ratio = float(s.get("fish_line_bar_ratio", 0.45))
        min_density = float(s.get("fish_line_min_density", 0.8))
        kp = float(s.get("fish_line_kp", 0.93))
        kd = float(s.get("fish_line_kd", 0.07))
        pd_clamp = float(s.get("fish_line_pd_clamp", 1.0))
        cap_mode = s.get("capture_mode", "MSS")
        show_overlay = bool(self.config.gui_settings.get("Show Fishing Overlay", True))

        self.update_status("Fish (Line)", "Tracking fish bar...", "active")
        shake_cx = shake_region["left"] + shake_region["width"] // 2
        shake_top_y = shake_region["top"]
        self.inp.move_cursor_for_roblox(shake_cx, shake_top_y)

        is_holding = False
        last_error: Optional[float] = None
        last_bar_x: Optional[float] = None
        last_time = time.perf_counter()
        last_overlay_update = 0.0
        fish_lost_timer: Optional[float] = None
        caught = False
        self._last_fish_bar_velocity = None
        self._last_fish_toggle_time = 0.0

        # Initial stabilization & bar geometry
        is_initial = True
        initial_target_gap: Optional[float] = None
        last_target_left: Optional[int] = None
        last_target_right: Optional[int] = None
        last_left_bar: Optional[int] = None
        last_right_bar: Optional[int] = None
        last_bar_width: float = max(20.0, region["width"] * bar_ratio)
        teleport_since: Optional[float] = None

        stability_mode = True
        stability_init_target: Optional[float] = None
        stability_init_bar: Optional[float] = None
        stability_scans = 0
        image_center_x = region["width"] // 2
        timer_ctx = getattr(self.inp, "high_resolution_timer", contextlib.nullcontext)

        try:
            with timer_ctx(), self.capture_cls(cap_mode) as cap:
                while not self._stop_check():
                    now = time.perf_counter()
                    frame = cap.grab(region)
                    if frame is None:
                        time.sleep(0.001)
                        continue

                    lines = vision.detect_lines_in_frame(frame, min_density)
                    if len(lines) < 2:
                        if fish_lost_timer is None:
                            fish_lost_timer = now
                        elif (now - fish_lost_timer) >= lost_timeout:
                            caught = not is_initial
                            break
                        rem = frame_delay - (time.perf_counter() - now)
                        if rem > 0:
                            time.sleep(rem)
                        continue

                    fish_lost_timer = None
                    lines_sorted = sorted(lines)

                    if is_initial:
                        # Identify closest pair near center as target line, outer lines as bar bounds
                        if len(lines_sorted) >= 4:
                            best_pair = min(
                                ((lines_sorted[i], lines_sorted[i + 1]) for i in range(len(lines_sorted) - 1)),
                                key=lambda p: abs(((p[0] + p[1]) / 2.0) - image_center_x),
                            )
                            last_target_left, last_target_right = best_pair
                            initial_target_gap = max(2.0, float(last_target_right - last_target_left))
                            remaining = [x for x in lines_sorted if x not in best_pair]
                            last_left_bar = min(remaining) if remaining else lines_sorted[0]
                            last_right_bar = max(remaining) if remaining else lines_sorted[-1]
                        else:
                            last_target_left = lines_sorted[len(lines_sorted) // 2 - 1]
                            last_target_right = lines_sorted[len(lines_sorted) // 2]
                            initial_target_gap = max(2.0, float(last_target_right - last_target_left))
                            last_left_bar = lines_sorted[0]
                            last_right_bar = lines_sorted[-1]
                        if last_right_bar > last_left_bar:
                            last_bar_width = float(last_right_bar - last_left_bar)
                        is_initial = False
                        target_mid = (last_target_left + last_target_right) / 2.0
                        bar_mid = (last_left_bar + last_right_bar) / 2.0
                    else:
                        # Match pair closest to expected target gap
                        assert initial_target_gap is not None
                        assert last_target_left is not None and last_target_right is not None
                        assert last_left_bar is not None and last_right_bar is not None
                        pairs = [
                            (lines_sorted[i], lines_sorted[i + 1])
                            for i in range(len(lines_sorted) - 1)
                        ]
                        t_left, t_right = min(
                            pairs,
                            key=lambda p: abs((p[1] - p[0]) - initial_target_gap)
                            + 0.25 * abs(((p[0] + p[1]) / 2.0) - ((last_target_left + last_target_right) / 2.0)),
                        )
                        others = [x for x in lines_sorted if x not in (t_left, t_right)]
                        if len(others) >= 2:
                            l_bar = min(others, key=lambda x: abs(x - last_left_bar))
                            right_candidates = [x for x in others if x != l_bar] or others
                            r_bar = min(right_candidates, key=lambda x: abs(x - last_right_bar))
                            if l_bar > r_bar:
                                l_bar, r_bar = r_bar, l_bar
                        elif len(others) == 1:
                            solo = others[0]
                            if abs(solo - last_left_bar) <= abs(solo - last_right_bar):
                                l_bar = solo
                                r_bar = min(region["width"] - 1, int(round(solo + last_bar_width)))
                            else:
                                r_bar = solo
                                l_bar = max(0, int(round(solo - last_bar_width)))
                        else:
                            l_bar = last_left_bar
                            r_bar = last_right_bar

                        # Teleport guard (0.15s confirmation on >25% width jump)
                        jump = abs(((t_left + t_right) / 2.0) - ((last_target_left + last_target_right) / 2.0))
                        if jump > region["width"] * 0.25:
                            if teleport_since is None:
                                teleport_since = now
                                t_left, t_right = last_target_left, last_target_right
                                l_bar, r_bar = last_left_bar, last_right_bar
                            elif (now - teleport_since) < 0.15:
                                t_left, t_right = last_target_left, last_target_right
                                l_bar, r_bar = last_left_bar, last_right_bar
                            else:
                                teleport_since = None
                        else:
                            teleport_since = None

                        if len(others) >= 2 and r_bar > l_bar:
                            last_bar_width = float(r_bar - l_bar)
                        last_target_left, last_target_right = t_left, t_right
                        last_left_bar, last_right_bar = l_bar, r_bar
                        target_mid = (t_left + t_right) / 2.0
                        bar_mid = (l_bar + r_bar) / 2.0

                    if show_overlay and self.on_fish_overlay and (now - last_overlay_update) >= 0.04:
                        last_overlay_update = now
                        self.on_fish_overlay(
                            {
                                "box": region,
                                "tl": last_target_left,
                                "tr": last_target_right,
                                "tm": target_mid,
                                "bl": last_left_bar,
                                "br": last_right_bar,
                                "bm": bar_mid,
                            }
                        )

                    if stability_mode:
                        if stability_init_target is None:
                            stability_init_target = target_mid
                            stability_init_bar = bar_mid
                        stability_scans += 1
                        if (
                            abs(target_mid - stability_init_target) > 3.0
                            or abs(bar_mid - (stability_init_bar or bar_mid)) > 3.0
                            or stability_scans >= 10
                        ):
                            stability_mode = False
                        else:
                            should_hold = (stability_scans % 2) == 1
                            if should_hold != is_holding and (now - self._last_fish_toggle_time) >= 0.04:
                                if should_hold:
                                    self.inp.mouse_left_down()
                                else:
                                    self.inp.mouse_left_up()
                                is_holding = should_hold
                                self._last_fish_toggle_time = now
                            rem = frame_delay - (time.perf_counter() - now)
                            if rem > 0:
                                time.sleep(rem)
                            continue

                    dt = max(1e-4, now - last_time)
                    error, _p_term, _d_term, control = self._compute_fish_pd_control(
                        target_x=target_mid,
                        bar_x=bar_mid,
                        last_bar_x=last_bar_x,
                        last_error=last_error,
                        dt=dt,
                        kp=kp,
                        kd=kd,
                        pd_clamp=pd_clamp,
                        box_width=float(region["width"]),
                        prev_bar_velocity=self._last_fish_bar_velocity,
                    )
                    last_error = error
                    last_bar_x = bar_mid
                    last_time = now

                    force_hold = self._compute_edge_pin(
                        target_mid, float(region["width"]), last_bar_width
                    )
                    is_holding = self._apply_fish_mouse_hold(
                        control,
                        is_holding,
                        error=error,
                        bar_width=last_bar_width,
                        now=now,
                        force_hold=force_hold,
                    )

                    rem = frame_delay - (time.perf_counter() - now)
                    if rem > 0:
                        time.sleep(rem)
        finally:
            self._finish_fish_stage(caught=caught)

    def _execute_fish_stage_color(self) -> None:
        s = self.config.settings
        region = self.get_scaled_box("fish_box")
        shake_region = self.get_scaled_box("shake_box")
        rod = s.get("fish_rod_type", "Default")

        target_bgr = vision.hex_to_bgr(self.config.get_rod_setting("fish_target_line_color", rod, "#434b5b"))
        left_bgr = vision.hex_to_bgr(self.config.get_rod_setting("fish_left_bar_color", rod, "#f1f1f1"))
        right_bgr = vision.hex_to_bgr(self.config.get_rod_setting("fish_right_bar_color", rod, "#ffffff"))
        arrow_bgr = vision.hex_to_bgr(self.config.get_rod_setting("fish_arrow_color", rod, "#848587"))

        tol_target = int(self.config.get_rod_setting("fish_target_line_tolerance", rod, 2))
        tol_left = int(self.config.get_rod_setting("fish_left_bar_tolerance", rod, 3))
        tol_right = int(self.config.get_rod_setting("fish_right_bar_tolerance", rod, 3))
        tol_arrow = int(self.config.get_rod_setting("fish_arrow_tolerance", rod, 0))

        fps = max(1.0, float(s.get("fish_scan_fps", 150)))
        frame_delay = 1.0 / fps
        lost_timeout = float(s.get("fish_lost_timeout", 1.0))
        kp = float(s.get("fish_kp", 0.93))
        kd = float(s.get("fish_kd", 0.07))
        pd_clamp = float(s.get("fish_pd_clamp", 1.0))
        cap_mode = s.get("capture_mode", "MSS")
        show_overlay = bool(self.config.gui_settings.get("Show Fishing Overlay", True))

        self.update_status("Fish (Color)", f"Rod: {rod}", "active")
        shake_cx = shake_region["left"] + shake_region["width"] // 2
        self.inp.move_cursor_for_roblox(shake_cx, shake_region["top"])

        is_holding = False
        bars_found_previously = False
        last_error: Optional[float] = None
        last_bar_x: Optional[float] = None
        last_time = time.perf_counter()
        last_overlay_update = 0.0
        target_lost_timer: Optional[float] = None
        caught = False
        self._last_fish_bar_velocity = None
        self._last_fish_toggle_time = 0.0
        timer_ctx = getattr(self.inp, "high_resolution_timer", contextlib.nullcontext)

        try:
            with timer_ctx(), self.capture_cls(cap_mode) as cap:
                while not self._stop_check():
                    now = time.perf_counter()
                    frame = cap.grab(region)
                    if frame is None:
                        time.sleep(0.001)
                        continue

                    det = vision.detect_fish_colors_in_frame(
                        frame,
                        target_bgr,
                        left_bgr,
                        right_bgr,
                        arrow_bgr,
                        tol_target,
                        tol_left,
                        tol_right,
                        tol_arrow,
                        skip_arrow=bars_found_previously,
                    )

                    tx = det["target_x"]
                    if tx is None:
                        if target_lost_timer is None:
                            target_lost_timer = now
                        elif (now - target_lost_timer) >= lost_timeout:
                            caught = bars_found_previously
                            break
                        rem = frame_delay - (time.perf_counter() - now)
                        if rem > 0:
                            time.sleep(rem)
                        continue

                    target_lost_timer = None
                    lx = det["left_x"]
                    rx = det["right_x"]
                    ax = det["arrow_x"]

                    if lx is not None and rx is not None:
                        if lx > rx:
                            lx, rx = rx, lx
                        bars_found_previously = True
                        self._last_bar_left_x = lx
                        self._last_bar_right_x = rx
                        self._last_bar_box_size = max(10, rx - lx)
                        self._last_bar_center_x = (lx + rx) // 2
                        bar_center = float(self._last_bar_center_x)
                    elif ax is not None:
                        box_sz = self._last_bar_box_size or (region["width"] // 2)
                        if self._last_bar_center_x is not None and ax < self._last_bar_center_x:
                            bar_center = float(ax + box_sz // 2)
                        else:
                            bar_center = float(ax - box_sz // 2)
                    else:
                        bar_center = float(self._last_bar_center_x or (region["width"] // 2))

                    if show_overlay and self.on_fish_overlay and (now - last_overlay_update) >= 0.04:
                        last_overlay_update = now
                        self.on_fish_overlay(
                            {
                                "box": region,
                                "tl": tx,
                                "tr": tx,
                                "tm": tx,
                                "bl": self._last_bar_left_x or int(bar_center),
                                "br": self._last_bar_right_x or int(bar_center),
                                "bm": bar_center,
                                "arrow": ax,
                            }
                        )

                    dt = max(1e-4, now - last_time)
                    error, _p_term, _d_term, control = self._compute_fish_pd_control(
                        target_x=float(tx),
                        bar_x=bar_center,
                        last_bar_x=last_bar_x,
                        last_error=last_error,
                        dt=dt,
                        kp=kp,
                        kd=kd,
                        pd_clamp=pd_clamp,
                        box_width=float(region["width"]),
                        prev_bar_velocity=self._last_fish_bar_velocity,
                    )
                    last_error = error
                    last_bar_x = bar_center
                    last_time = now

                    bar_w = float(self._last_bar_box_size or region["width"] * 0.45)
                    force_hold = self._compute_edge_pin(float(tx), float(region["width"]), bar_w)
                    is_holding = self._apply_fish_mouse_hold(
                        control,
                        is_holding,
                        error=error,
                        bar_width=bar_w,
                        now=now,
                        force_hold=force_hold,
                    )

                    rem = frame_delay - (time.perf_counter() - now)
                    if rem > 0:
                        time.sleep(rem)
        finally:
            self._finish_fish_stage(caught=caught)

    # ------------------------------------------------------------------
    # Discord Webhooks (Optional)
    # ------------------------------------------------------------------
    def _send_periodic_discord(self) -> None:
        s = self.config.settings
        if not s.get("discord_enabled") or not str(s.get("webhook_url", "")).strip():
            return
        style = s.get("discord_message_style", "Screenshot")
        interval = max(1, int(s.get("loops_screenshot" if style == "Screenshot" else "loops_text", 10)))
        if self.cycles % interval != 0:
            return
        if style == "Screenshot":
            self.send_discord_screenshot(f"Loop #{self.cycles} | Catches: {self.catches}")
        else:
            self._send_discord_text(f"Loop #{self.cycles} | Catches: {self.catches}")

    def _send_discord_text(self, message: str) -> None:
        url = str(self.config.settings.get("webhook_url", "")).strip()
        if not url:
            return

        def _worker() -> None:
            try:
                body = json.dumps({"content": message}).encode("utf-8")
                req = urllib.request.Request(
                    url,
                    data=body,
                    headers={"Content-Type": "application/json", "User-Agent": "SenatsopFisch/1.0"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=8):
                    pass
            except Exception as exc:
                self.log(f"Discord text error: {exc}")

        threading.Thread(target=_worker, daemon=True).start()

    def send_discord_screenshot(self, message: str = "Senatsop Fisch Status") -> None:
        url = str(self.config.settings.get("webhook_url", "")).strip()
        if not url:
            return

        def _worker() -> None:
            try:
                with self.capture_cls("MSS") as cap:
                    w, h = self.inp.get_screen_size()
                    frame = cap.grab({"left": 0, "top": 0, "width": w, "height": h})
                if frame is None:
                    return
                rgb = frame[:, :, ::-1]
                img = Image.fromarray(rgb)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                png_bytes = buf.getvalue()
                boundary = f"----SenatsopBoundary{uuid.uuid4().hex}"
                parts = [
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\nContent-Type: application/json\r\n\r\n{json.dumps({'content': message})}\r\n".encode("utf-8"),
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"senatsop_fisch.png\"\r\nContent-Type: image/png\r\n\r\n".encode("utf-8"),
                    png_bytes,
                    f"\r\n--{boundary}--\r\n".encode("utf-8"),
                ]
                body = b"".join(parts)
                req = urllib.request.Request(
                    url,
                    data=body,
                    headers={
                        "Content-Type": f"multipart/form-data; boundary={boundary}",
                        "User-Agent": "SenatsopFisch/1.0",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10):
                    pass
            except Exception as exc:
                self.log(f"Discord screenshot error: {exc}")

        threading.Thread(target=_worker, daemon=True).start()
