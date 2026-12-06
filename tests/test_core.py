"""Regression and unit tests for Senatsop Fisch core vision, config, and engine."""

from __future__ import annotations

import contextlib
import pathlib
import tempfile
import unittest

import numpy as np

from senatsop import vision
from senatsop.bot_engine import BotEngine
from senatsop.config import ConfigManager
from senatsop.ui import SenatsopFischApp


class FakeInput:
    """Mock input API recording every mouse/keyboard event."""

    def __init__(self) -> None:
        self.events: list[tuple] = []
        self.left_down = False

    def get_screen_size(self) -> tuple[int, int]:
        return (2560, 1440)

    def focus_roblox_window(self) -> bool:
        self.events.append(("focus",))
        return True

    def is_left_mouse_down(self) -> bool:
        return self.left_down

    def high_resolution_timer(self):
        return contextlib.nullcontext()

    def send_key_press(self, key: str, hold_seconds: float = 0.06) -> None:
        self.events.append(("key", key))

    def send_key_combo(self, mod_key: str, key: str, hold_seconds: float = 0.05) -> None:
        self.events.append(("combo", mod_key, key))

    def type_text(self, text: str, char_delay: float = 0.03) -> None:
        self.events.append(("type", text))

    def mouse_left_down(self) -> None:
        self.left_down = True
        self.events.append(("ldown",))

    def mouse_left_up(self) -> None:
        self.left_down = False
        self.events.append(("lup",))

    def move_cursor_for_roblox(self, x: int, y: int) -> None:
        self.events.append(("move", x, y))

    def click_at(
        self,
        x: int,
        y: int,
        click_count: int = 1,
        move_delay: float = 0.04,
        hold_seconds: float = 0.05,
        click_gap: float = 0.06,
    ) -> None:
        self.events.append(("click", x, y, click_count))

    def drag_mouse(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration: float = 0.35,
        steps: int = 20,
        stop_check=None,
    ) -> bool:
        self.events.append(("drag", x1, y1, x2, y2))
        return not (stop_check and stop_check())

    def interruptible_sleep(self, duration: float, stop_check=None, interval: float = 0.05) -> bool:
        return not (stop_check and stop_check())


class FakeCaptureFactory:
    """Returns a scripted sequence of BGR frames, then None/empty frames."""

    def __init__(self, frames: list[np.ndarray]) -> None:
        self.frames = list(frames)
        self.idx = 0

    def __call__(self, _mode: str = "MSS"):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_a) -> None:
        pass

    def grab(self, _region: dict[str, int]):
        if self.idx < len(self.frames):
            f = self.frames[self.idx]
            self.idx += 1
            return f
        return np.zeros((30, 774, 3), dtype=np.uint8)


class TestSenatsopCore(unittest.TestCase):
    def test_green_full_and_tracking_scan(self) -> None:
        img = np.zeros((200, 300, 3), dtype=np.uint8)
        # Paint a green bobber line at x=140..160, y=50..54 (BGR [76, 160, 100])
        img[50:55, 140:161] = [76, 160, 100]

        gx, gy, box = vision.find_green_full_scan(img, tolerance=5)
        self.assertIsNotNone(gx)
        self.assertEqual(gy, 50)
        self.assertTrue(145 <= gx <= 155)
        self.assertIsNotNone(box)

        tx, ty, _ = vision.find_green_tracking_box(img, gx, gy, tolerance=5)
        self.assertEqual(ty, 50)
        self.assertEqual(tx, 150)

    def test_white_hair_protection_ignores_offband_and_static_white(self) -> None:
        # Frame 1: avatar has white hair BOTH to the left (x=40..70, y=60..140)
        # AND directly below the bobber (x=145..155, y=65..72)
        frame1 = np.zeros((200, 300, 3), dtype=np.uint8)
        frame1[40:44, 140:160] = [76, 160, 100]  # green bobber at x~150, y=40
        frame1[60:140, 40:70] = [223, 234, 234]  # off-axis white hair
        frame1[65:73, 145:156] = [223, 234, 234]  # static white hair right below bobber

        static_mask = vision.compute_white_mask(frame1, tolerance=10)

        # Frame 2: true moving cast white ring appears at x=148..152, y=120
        frame2 = frame1.copy()
        frame2[120:124, 148:153] = [223, 234, 234]

        # Old unscoped scan without static_mask would hit y=60 (the off-axis hair)!
        hit = vision.find_white_below_green(
            frame2,
            green_x=150,
            green_y=40,
            tolerance=10,
            band_half_width=30,
            static_mask=static_mask,
        )
        self.assertIsNotNone(hit)
        wx, wy = hit
        self.assertEqual(wy, 120)
        self.assertTrue(148 <= wx <= 152)

    def test_detect_lines_in_frame(self) -> None:
        frame = np.zeros((30, 517, 3), dtype=np.uint8)
        for x in (100, 240, 260, 380):
            frame[:, x : x + 3] = [255, 255, 255]
        lines = vision.detect_lines_in_frame(frame, min_density=0.7)
        self.assertGreaterEqual(len(lines), 4)

    def test_calculate_speed_and_predict(self) -> None:
        # Moving upward at 500 px/s (Y decreasing from 200 to 150 over 0.1s)
        ys = [200.0, 187.5, 175.0, 162.5, 150.0]
        ts = [1.000, 1.025, 1.050, 1.075, 1.100]
        vel = vision.calculate_speed_and_predict(ys, ts)
        self.assertIsNotNone(vel)
        self.assertAlmostEqual(vel, 500.0, places=2)

    def test_config_loads_workspace_and_merges_new_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = pathlib.Path(tmp) / "Config.dat"
            mgr = ConfigManager(config_path=cfg_path, import_legacy=True)
            data = mgr.load()
            self.assertIn("auto_totem_enabled", data["settings"])
            self.assertIn("auto_aquarium_enabled", data["settings"])
            self.assertIn("perfect_cast_white_band_width", data["settings"])
            self.assertIn("re_equip_rod_after_fish", data["settings"])
            self.assertEqual(data["settings"]["hotbar_fishing_rod"], "1")

    def test_no_key_2_spam_during_or_after_fishing_line_and_color(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            cfg.settings["fish_line_lost_timeout"] = 0.02
            cfg.settings["fish_lost_timeout"] = 0.02
            cfg.settings["fish_line_scan_fps"] = 1000
            cfg.settings["fish_scan_fps"] = 1000
            cfg.settings["re_equip_rod_after_fish"] = True

            # Line mode: 15 frames with lines, then 30 blank frames (post-fish timeout)
            line_frame = np.zeros((30, 517, 3), dtype=np.uint8)
            for x in (120, 250, 265, 360):
                line_frame[:, x : x + 3] = [255, 255, 255]
            frames_line = [line_frame] * 15

            fake_in = FakeInput()
            engine = BotEngine(
                config=cfg,
                capture_cls=FakeCaptureFactory(frames_line),
                input_api=fake_in,
            )
            engine._running = True
            engine._execute_fish_stage_line()

            keys_pressed = [ev[1] for ev in fake_in.events if ev[0] == "key"]
            self.assertNotIn("2", keys_pressed)
            self.assertEqual(keys_pressed.count("1"), 1)

            # Color mode: 15 frames with Default colors, then blank frames
            color_frame = np.zeros((30, 400, 3), dtype=np.uint8)
            color_frame[:, 100:103] = [0xF1, 0xF1, 0xF1]  # left bar #f1f1f1
            color_frame[:, 220:223] = [0xFF, 0xFF, 0xFF]  # right bar #ffffff
            color_frame[:, 160:162] = [0x5B, 0x4B, 0x43]  # target #434b5b in BGR

            fake_in2 = FakeInput()
            engine2 = BotEngine(
                config=cfg,
                capture_cls=FakeCaptureFactory([color_frame] * 15),
                input_api=fake_in2,
            )
            engine2._running = True
            engine2._execute_fish_stage_color()

            keys_pressed2 = [ev[1] for ev in fake_in2.events if ev[0] == "key"]
            self.assertNotIn("2", keys_pressed2)
            self.assertEqual(keys_pressed2.count("1"), 1)

    def test_auto_totem_and_auto_aquarium_sequences(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            cfg.settings["auto_totem_enabled"] = True
            cfg.settings["auto_totem_mode"] = "Hotbar"
            cfg.settings["auto_totem_hotbar_slot"] = "3"
            cfg.settings["auto_totem_humanize"] = False
            cfg.settings["auto_aquarium_enabled"] = True
            cfg.settings["auto_aquarium_press_inventory_first"] = True
            cfg.settings["auto_aquarium_open_pos"] = {"x": 500, "y": 40}
            cfg.settings["auto_aquarium_claim_pos"] = {"x": 600, "y": 500}
            cfg.settings["auto_aquarium_food_pos"] = {"x": 750, "y": 650}
            cfg.settings["auto_aquarium_food_clicks"] = 2
            cfg.settings["auto_aquarium_close_pos"] = {"x": 900, "y": 150}

            fake_in = FakeInput()
            engine = BotEngine(config=cfg, input_api=fake_in)

            ok_totem = engine.run_auto_totem(force=True)
            self.assertTrue(ok_totem)
            self.assertEqual(fake_in.events[0], ("focus",))
            self.assertEqual(fake_in.events[1], ("key", "3"))
            self.assertEqual(fake_in.events[2][0], "click")
            self.assertEqual(fake_in.events[2][3], 2)
            self.assertEqual(fake_in.events[-1], ("key", "1"))

            # Inventory Search mode clears existing text, types name, equips, closes, clicks world, re-equips rod
            cfg.settings["auto_totem_mode"] = "Inventory Search"
            cfg.settings["auto_totem_search_box_pos"] = {"x": 300, "y": 200}
            cfg.settings["auto_totem_first_item_pos"] = {"x": 320, "y": 280}
            fake_in.events.clear()
            ok_inv = engine.run_auto_totem(force=True)
            self.assertTrue(ok_inv)
            self.assertIn(("combo", "ctrl", "a"), fake_in.events)
            self.assertIn(("key", "backspace"), fake_in.events)
            self.assertIn(("type", "Sundial Totem"), fake_in.events)
            self.assertEqual(fake_in.events[-1], ("key", "1"))

            # Auto Aquarium with slide-right + second food card
            cfg.settings["auto_aquarium_food_pos_2"] = {"x": 850, "y": 650}
            cfg.settings["auto_aquarium_slide_enabled"] = True
            cfg.settings["auto_aquarium_slide_start_pos"] = {"x": 450, "y": 720}
            cfg.settings["auto_aquarium_slide_end_pos"] = {"x": 650, "y": 720}
            cfg.settings["auto_aquarium_slide_steps"] = 2
            cfg.settings["auto_aquarium_slide_back"] = True

            fake_in.events.clear()
            ok_aqua = engine.run_auto_aquarium(force=True)
            self.assertTrue(ok_aqua)
            drags = [e for e in fake_in.events if e[0] == "drag"]
            self.assertEqual(
                drags,
                [
                    ("drag", 450, 720, 550, 720),
                    ("drag", 550, 720, 650, 720),
                    ("drag", 650, 720, 450, 720),
                ],
            )
            food1_clicks = [e for e in fake_in.events if e == ("click", 750, 650, 1)]
            food2_clicks = [e for e in fake_in.events if e == ("click", 850, 650, 1)]
            # 1 initial page + 2 slide steps = 3 pages * 2 clicks = 6 clicks each
            self.assertEqual(len(food1_clicks), 6)
            self.assertEqual(len(food2_clicks), 6)
            self.assertEqual(fake_in.events[-1], ("key", "1"))

    def test_detect_lines_full_frame_even_with_blank_top_rows(self) -> None:
        # Original frame[:2] slice would return [] if the top 2 rows are blank
        frame = np.zeros((30, 517, 3), dtype=np.uint8)
        for x in (110, 240, 260, 390):
            frame[3:28, x : x + 3] = [255, 255, 255]
        lines = vision.detect_lines_in_frame(frame, min_density=0.8)
        self.assertGreaterEqual(len(lines), 4)

    def test_auto_equip_on_start_and_shake_navigation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            cfg.settings["hotbar_fishing_rod"] = "1"
            cfg.settings["auto_equip_rod_on_start"] = True
            cfg.settings["nav_key"] = "\\"
            cfg.settings["nav_color_tolerance"] = 0
            cfg.settings["fish_track_style"] = "Line"
            cfg.block_states.update({"Misc": False, "Cast": False, "Shake": True, "Fish": True})

            fake_in = FakeInput()

            # Build scripted capture: blank shake, white-pixel shake, 4 fish lines to exit shake
            shake_blank = np.zeros((50, 50, 3), dtype=np.uint8)
            shake_white = np.zeros((50, 50, 3), dtype=np.uint8)
            shake_white[25, 25] = [255, 255, 255]
            fish_ok = np.zeros((30, 517, 3), dtype=np.uint8)
            for x in (100, 250, 265, 350):
                fish_ok[:, x : x + 3] = [255, 255, 255]

            class RegionCapture:
                def __init__(self, _mode="MSS") -> None:
                    self.shake_idx = 0
                    self.fish_idx = 0

                def __enter__(self):
                    return self

                def __exit__(self, *_a) -> None:
                    pass

                def grab(self, region: dict[str, int]):
                    if region["height"] <= 40:
                        self.fish_idx += 1
                        # Exit shake once shake_white has triggered
                        if self.shake_idx >= 2:
                            return fish_ok
                        return np.zeros((30, 517, 3), dtype=np.uint8)
                    self.shake_idx += 1
                    return shake_white if self.shake_idx == 2 else shake_blank

            engine = BotEngine(config=cfg, capture_cls=RegionCapture, input_api=fake_in)
            engine._running = True
            res = engine._execute_shake_navigation_mode()
            self.assertEqual(res, "fish_stage")
            # Pressing nav key once, then enter ONLY on frame 2 where white pixel appeared
            keys = [e[1] for e in fake_in.events if e[0] == "key"]
            self.assertEqual(keys, ["\\", "enter"])

            # Verify auto_equip_rod_on_start fires once at _run_loop start
            fake_in2 = FakeInput()
            engine2 = BotEngine(config=cfg, capture_cls=FakeCaptureFactory([]), input_api=fake_in2)

            def _stop_after_one_cycle() -> bool:
                if engine2.cycles >= 1:
                    engine2._running = False
                    return True
                return False

            engine2._execute_shake_block = lambda: (setattr(engine2, "_running", False) or "stopped")  # type: ignore[method-assign]
            engine2._running = True
            engine2._run_loop()
            self.assertEqual(fake_in2.events[:2], [("focus",), ("key", "1")])

    def test_dashboard_page_switching_and_controls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            cfg.settings["auto_totem_enabled"] = True
            cfg.settings["auto_totem_trigger_mode"] = "Catches"
            cfg.settings["auto_totem_every_catches"] = 10
            cfg.save()

            app = SenatsopFischApp(cfg)
            app.withdraw()
            try:
                app.update_idletasks()
                # Stub _run_loop so toggle_bot tests button/state transitions without hardware I/O
                app.engine._run_loop = lambda: None  # type: ignore[method-assign]

                def _check_only_active(expected: str) -> None:
                    self.assertEqual(app.current_page, expected)
                    for key, page in app.pages.items():
                        mgr = page._parent_frame.winfo_manager()
                        self.assertEqual(mgr, "grid" if key == expected else "")

                _check_only_active("dashboard")
                for target in ("cast", "misc", "dashboard"):
                    app.show_page(target)
                    app.update()
                    _check_only_active(target)

                self.assertEqual(app.lbl_totem_timer.cget("text"), "0/10 catches")
                self.assertEqual(app.btn_start_stop.cget("text"), "START MACRO")

                # Shared dropdown synchronization between Dashboard & sub-pages
                app._shared_dropdown_vars["shake_style"].set("Navigation")
                app.config_mgr.settings["shake_style"] = "Navigation"
                self.assertEqual(app._shared_dropdown_vars["shake_style"].get(), "Navigation")

                # PerfectCastOverlay & FishDebugOverlay render and hide cleanly
                app._on_cast_overlay(
                    {
                        "green_box": (900, 300, 940, 330),
                        "white_box": (900, 420, 940, 436),
                        "shake_box": {"left": 177, "top": 170, "width": 1647, "height": 674},
                        "distance": 90.0,
                        "velocity": 950.0,
                        "tti": 0.095,
                        "release_timing": 0.056,
                        "released": False,
                    }
                )
                app._on_fish_overlay(
                    {
                        "box": {"left": 573, "top": 911, "width": 774, "height": 30},
                        "tl": 350,
                        "tr": 365,
                        "tm": 357.5,
                        "bl": 300,
                        "br": 420,
                        "bm": 360.0,
                    }
                )
                app.update_idletasks()
                app.cast_overlay.hide()
                app.fish_overlay.hide()

                app.toggle_bot()
                self.assertTrue(app.engine.is_running)
                self.assertEqual(app.btn_start_stop.cget("text"), "STOP MACRO")

                app.toggle_bot()
                self.assertFalse(app.engine.is_running)
                self.assertEqual(app.btn_start_stop.cget("text"), "START MACRO")

                app._update_hotkey("Start/Stop", "F5")
                self.assertIn("F5 Start/Stop", app.lbl_hotkey_banner.cget("text"))
                app._update_hotkey("Change Area", "F6")
                self.assertEqual(app.btn_edit_area.cget("text"), "Edit Scan Areas (F6)")
            finally:
                app.quit_app()

    def test_perfect_cast_velocity_scaling_and_offset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            engine = BotEngine(config=cfg, input_api=FakeInput())

            # At 1440p (res_scale=1.0), 900 px/s falls into the <1000 bucket (0.056s)
            self.assertAlmostEqual(engine._get_velocity_release_timing(900.0, res_scale=1.0), 0.056, places=4)
            # At 1080p (res_scale=0.75), 900 px/s = 1200 px/s normalized -> <1300 bucket (0.048s)
            self.assertAlmostEqual(engine._get_velocity_release_timing(900.0, res_scale=0.75), 0.048, places=4)

            cfg.settings["perfect_cast_timing_offset_ms"] = -10
            self.assertAlmostEqual(engine._get_velocity_release_timing(900.0, res_scale=0.75), 0.038, places=4)

    def test_fish_pd_braking_damping_and_zero_deadzone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            engine = BotEngine(config=cfg, input_api=FakeInput())

            # Zero deadzone: small 1px error with zero velocity yields positive control (>0)
            err0, p0, d0, ctrl0 = engine._compute_fish_pd_control(
                target_x=301.0,
                bar_x=300.0,
                last_bar_x=300.0,
                last_error=2.0,
                dt=0.01,
                kp=0.93,
                kd=0.07,
                pd_clamp=1.0,
                box_width=774.0,
            )
            self.assertEqual(err0, 1.0)
            self.assertGreater(ctrl0, 0.0)

            # Approaching target (error=10 < last_error=20, bar_velocity=+500) -> 5.0x braking opposes overshoot
            _, p_app, d_app, _ = engine._compute_fish_pd_control(
                target_x=310.0,
                bar_x=300.0,
                last_bar_x=295.0,
                last_error=20.0,
                dt=0.01,
                kp=0.93,
                kd=0.07,
                pd_clamp=1.0,
                box_width=774.0,
            )
            self.assertAlmostEqual(p_app, 9.3, places=3)
            self.assertAlmostEqual(d_app, -0.07 * 500.0 * 5.0, places=3)

            # Moving away from target -> gentle 0.2x damping
            _, _, d_away, _ = engine._compute_fish_pd_control(
                target_x=310.0,
                bar_x=300.0,
                last_bar_x=305.0,
                last_error=5.0,
                dt=0.01,
                kp=0.93,
                kd=0.07,
                pd_clamp=1.0,
                box_width=774.0,
            )
            self.assertAlmostEqual(d_away, -0.07 * (-500.0) * 0.2, places=3)

    def test_pre_cast_static_mask_does_not_hide_frame1_cast_bar(self) -> None:
        # Background frame before cast has NO cast bar; cast bar appears at y=120 on frame 1 of hold
        bg_frame = np.zeros((200, 300, 3), dtype=np.uint8)
        bg_frame[10:90, 40:70] = [223, 234, 234]  # stationary white hair off-axis
        pre_mask = vision.compute_white_mask(bg_frame, tolerance=10)

        cast_frame1 = bg_frame.copy()
        cast_frame1[40:44, 140:160] = [76, 160, 100]  # green bobber at x=150, y=40
        cast_frame1[120:124, 145:156] = [223, 234, 234]  # moving cast bar below bobber

        hit = vision.find_white_below_green(
            cast_frame1,
            green_x=150,
            green_y=40,
            tolerance=10,
            band_half_width=30,
            static_mask=pre_mask,
        )
        self.assertIsNotNone(hit)
        self.assertEqual(hit[1], 120)

    def test_fish_mouse_resync_represses_when_os_state_desyncs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            fake_in = FakeInput()
            engine = BotEngine(config=cfg, input_api=fake_in)

            # Logical is_holding=True, but OS dropped left_down -> should re-send ldown!
            fake_in.left_down = False
            new_state = engine._apply_fish_mouse_hold(control=12.0, is_holding=True)
            self.assertTrue(new_state)
            self.assertEqual(fake_in.events, [("ldown",)])

    def test_fish_smooth_hold_dwell_hysteresis_and_edge_pin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            cfg.settings["fish_min_hold_ms"] = 25
            cfg.settings["fish_hysteresis_px"] = 2.0
            fake_in = FakeInput()
            engine = BotEngine(config=cfg, input_api=fake_in)

            # Start holding at t=1.000
            hold = False
            hold = engine._apply_fish_mouse_hold(
                control=5.0, is_holding=hold, error=5.0, bar_width=100.0, now=1.000
            )
            self.assertTrue(hold)

            # Opposite small control flip inside 25ms dwell (t=1.010) must NOT release (prevents spam-clicking)
            hold = engine._apply_fish_mouse_hold(
                control=-4.0, is_holding=hold, error=-4.0, bar_width=100.0, now=1.010
            )
            self.assertTrue(hold)
            self.assertEqual(fake_in.events, [("ldown",)])

            # Control inside hysteresis band [-2, +2] at t=1.040 also keeps current hold
            hold = engine._apply_fish_mouse_hold(
                control=-1.5, is_holding=hold, error=-1.5, bar_width=100.0, now=1.040
            )
            self.assertTrue(hold)

            # Large fish dart (abs(error) >= bar_width*0.25) overrides dwell immediately even at t=1.045
            hold = engine._apply_fish_mouse_hold(
                control=-30.0, is_holding=hold, error=-30.0, bar_width=100.0, now=1.045
            )
            self.assertFalse(hold)
            self.assertEqual(fake_in.events, [("ldown",), ("lup",)])

            # Edge-pinning forces hold=True on right wall immediately regardless of dwell
            pin_right = engine._compute_edge_pin(target_x=760.0, box_width=774.0, bar_width=100.0)
            self.assertIs(pin_right, True)
            hold = engine._apply_fish_mouse_hold(
                control=-1.0, is_holding=hold, error=0.0, bar_width=100.0, now=1.046, force_hold=pin_right
            )
            self.assertTrue(hold)
            pin_left = engine._compute_edge_pin(target_x=10.0, box_width=774.0, bar_width=100.0)
            self.assertIs(pin_left, False)

            # EMA velocity smoothing damps single-frame quantization spike (0.30 * raw + 0.70 * prev)
            _, _, _, _ = engine._compute_fish_pd_control(
                target_x=310.0,
                bar_x=305.0,
                last_bar_x=300.0,
                last_error=20.0,
                dt=0.01,
                kp=0.93,
                kd=0.07,
                pd_clamp=1.0,
                box_width=774.0,
                prev_bar_velocity=100.0,
            )
            self.assertAlmostEqual(engine._last_fish_bar_velocity, 0.30 * 500.0 + 0.70 * 100.0, places=3)

    def test_audit_fixes_circle_capture_and_missing_coord_cooldown(self) -> None:
        import time as time_mod
        import cv2
        from senatsop.capture import ScreenCapture

        # 1. Crisp white circle detected reliably with GaussianBlur pre-pass
        circ_frame = np.zeros((300, 300, 3), dtype=np.uint8)
        cv2.circle(circ_frame, (150, 150), 75, (255, 255, 255), 4)
        c_hit = vision.detect_circle_in_frame(circ_frame, 1.0, 1.0)
        self.assertIsNotNone(c_hit)
        self.assertTrue(140 <= c_hit[0] <= 160 and 140 <= c_hit[1] <= 160)

        # 2. ScreenCapture MSS returns None cleanly on transient grab error
        cap = ScreenCapture("MSS")
        class BadSct:
            def grab(self, _r):
                raise RuntimeError("transient error")
        cap._sct = BadSct()  # type: ignore[assignment]
        self.assertIsNone(cap.grab({"left": 0, "top": 0, "width": 10, "height": 10}))

        # 3. Missing coords in non-forced Auto Totem/Aquarium update cooldown to prevent log spam
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            cfg.settings["auto_totem_enabled"] = True
            cfg.settings["auto_totem_mode"] = "Inventory Search"
            cfg.settings["auto_totem_search_box_pos"] = None
            cfg.settings["auto_totem_first_item_pos"] = None
            cfg.settings["auto_aquarium_enabled"] = True
            cfg.settings["auto_aquarium_open_pos"] = None

            fake_in = FakeInput()
            eng = BotEngine(config=cfg, input_api=fake_in)
            eng._running = True
            eng.last_totem_time = 0.0
            eng.last_aquarium_time = 0.0
            self.assertFalse(eng.run_auto_totem(force=False))
            self.assertFalse(eng.run_auto_aquarium(force=False))
            self.assertGreater(eng.last_totem_time, 0.0)
            self.assertGreater(eng.last_aquarium_time, 0.0)

            # 4. End-to-end Perfect Cast release on rising white bar with off-axis white hair masked
            bg = np.zeros((220, 300, 3), dtype=np.uint8)
            bg[60:150, 20:50] = [223, 234, 234]
            pre_mask = vision.compute_white_mask(bg, tolerance=10)
            frames = []
            for wy in [160, 145, 130, 115, 100, 85, 70, 58, 52]:
                f = bg.copy()
                f[50:54, 140:160] = [76, 160, 100]
                f[wy : wy + 4, 145:155] = [223, 234, 234]
                frames.append(f)

            class PacedCap:
                def __init__(self, _m="MSS"):
                    self.i = 0
                def __enter__(self): return self
                def __exit__(self, *a): pass
                def grab(self, _r):
                    time_mod.sleep(0.012)
                    idx = min(self.i, len(frames) - 1)
                    self.i += 1
                    return frames[idx]

            overlays = []
            eng2 = BotEngine(cfg, on_cast_overlay=overlays.append, capture_cls=PacedCap, input_api=fake_in)
            eng2._running = True
            fake_in.events.clear()
            eng2._perform_perfect_cast_release(pre_cast_static_mask=pre_mask)
            self.assertIn(("lup",), fake_in.events)
            self.assertTrue(any(p and p.get("released") for p in overlays))

    def test_perfect_cast_info_box_clamps_on_screen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=pathlib.Path(tmp) / "Config.dat", import_legacy=False)
            cfg.load()
            app = SenatsopFischApp(cfg)
            app.withdraw()
            try:
                app._on_cast_overlay(
                    {
                        "green_box": (1800, 1400, 1850, 1430),
                        "white_box": (1800, 1450, 1850, 1470),
                        "shake_box": {"left": 100, "top": 1400, "width": 1850, "height": 400},
                        "distance": 45.0,
                        "velocity": 1100.0,
                        "tti": 0.041,
                        "release_timing": 0.050,
                        "released": True,
                    }
                )
                app.update()
                info_win = app.cast_overlay._info_win
                self.assertIsNotNone(info_win)
                sw = app.winfo_screenwidth()
                sh = app.winfo_screenheight()
                iw = max(180, info_win.winfo_reqwidth())
                ih = max(60, info_win.winfo_reqheight())
                self.assertGreaterEqual(info_win.winfo_x(), 10)
                self.assertGreaterEqual(info_win.winfo_y(), 10)
                self.assertLessEqual(info_win.winfo_x(), max(10, sw - iw - 12))
                self.assertLessEqual(info_win.winfo_y(), max(10, sh - ih - 12))
            finally:
                app.quit_app()


if __name__ == "__main__":
    unittest.main()
