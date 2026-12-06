"""Modern minimalist dark UI for Senatsop Fisch (CustomTkinter)."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from typing import Any, Callable, Optional

import customtkinter as ctk
from PIL import Image

from . import APP_NAME, __version__
from .bot_engine import BotEngine
from .config import ConfigManager, get_asset_path
from .hotkeys import HotkeyManager
from .overlays import (
    DualAreaSelector,
    FishDebugOverlay,
    PerfectCastOverlay,
    PointPickerOverlay,
    StatusOverlay,
)

# OLED Dark palette
BG_WINDOW = "#020617"
BG_SIDEBAR = "#0F172A"
BG_CARD = "#1E293B"
BORDER_CARD = "#334155"
ACCENT_GREEN = "#22C55E"
ACCENT_GREEN_HOVER = "#16A34A"
ACCENT_RED = "#EF4444"
ACCENT_RED_HOVER = "#DC2626"
ACCENT_CYAN = "#38BDF8"
TEXT_PRIMARY = "#F8FAFC"
TEXT_MUTED = "#94A3B8"


class SenatsopFischApp(ctk.CTk):
    """Main desktop dashboard for Senatsop Fisch."""

    NAV_ITEMS = [
        ("dashboard", "Dashboard"),
        ("cast", "Cast"),
        ("shake", "Shake"),
        ("fish", "Fish"),
        ("totem", "Auto Totem"),
        ("aquarium", "Auto Aquarium"),
        ("misc", "Discord & Misc"),
    ]

    def __init__(self, config: Optional[ConfigManager] = None) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        super().__init__()

        self.config_mgr = config or ConfigManager()
        self.config_mgr.load()

        self.title(f"{APP_NAME} v{__version__}")
        self.geometry("1040x700")
        self.minsize(920, 620)
        self.configure(fg_color=BG_WINDOW)
        try:
            ico_path = get_asset_path("senatsop_fisch.ico")
            if ico_path.exists():
                self.iconbitmap(str(ico_path))
        except Exception:
            pass

        if self.config_mgr.gui_settings.get("Always On Top", False):
            self.attributes("-topmost", True)

        self.status_overlay = StatusOverlay(self)
        self.cast_overlay = PerfectCastOverlay(self)
        self.fish_overlay = FishDebugOverlay(self)
        self._area_selector_open = False
        self._closing = False
        self._shared_dropdown_vars: dict[str, tk.StringVar] = {}

        self.engine = BotEngine(
            config=self.config_mgr,
            on_log=lambda msg: self._safe_ui(self._append_log, msg),
            on_status=lambda st, det, tone: self._safe_ui(self._on_engine_status, st, det, tone),
            on_stats=lambda stats: self._safe_ui(self._on_engine_stats, stats),
            on_cast_overlay=lambda p: self._safe_ui(self._on_cast_overlay, p),
            on_fish_overlay=lambda p: self._safe_ui(self._on_fish_overlay, p),
        )

        self.hotkey_mgr = HotkeyManager(
            {
                "Start/Stop": lambda: self._safe_ui(self.toggle_bot),
                "Change Area": lambda: self._safe_ui(self.open_area_selector),
                "Exit": lambda: self._safe_ui(self.quit_app),
            }
        )
        self.hotkey_mgr.initialize(self.config_mgr.hotkeys)

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        self.pages: dict[str, ctk.CTkScrollableFrame] = {}
        self.current_page = "dashboard"

        # Telemetry & dynamic dashboard labels
        self.lbl_state_badge: Optional[ctk.CTkLabel] = None
        self.lbl_catches: Optional[ctk.CTkLabel] = None
        self.lbl_runtime: Optional[ctk.CTkLabel] = None
        self.lbl_totem_timer: Optional[ctk.CTkLabel] = None
        self.lbl_aqua_timer: Optional[ctk.CTkLabel] = None
        self.lbl_hotkey_banner: Optional[ctk.CTkLabel] = None
        self.btn_start_stop: Optional[ctk.CTkButton] = None
        self.btn_edit_area: Optional[ctk.CTkButton] = None
        self.log_box: Optional[ctk.CTkTextbox] = None
        self.point_labels: dict[str, ctk.CTkLabel] = {}

        self._build_layout()
        self.show_page("dashboard")
        self.protocol("WM_DELETE_WINDOW", self.quit_app)
        self.after(1000, self._tick_runtime)

    def _safe_ui(self, func: Callable[..., Any], *args: Any) -> None:
        """Schedule UI callback on main thread safely, ignoring calls during teardown."""
        if self._closing:
            return
        try:
            self.after(0, func, *args)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Layout & Helpers
    # ------------------------------------------------------------------
    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(
            self, width=215, corner_radius=0, fg_color=BG_SIDEBAR, border_width=0
        )
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        brand_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand_frame.pack(fill="x", padx=18, pady=(22, 16))
        brand_row = ctk.CTkFrame(brand_frame, fg_color="transparent")
        brand_row.pack(fill="x")
        try:
            png_path = get_asset_path("senatsop_fisch.png")
            if png_path.exists():
                logo_img = ctk.CTkImage(
                    light_image=Image.open(png_path),
                    dark_image=Image.open(png_path),
                    size=(28, 28),
                )
                ctk.CTkLabel(brand_row, text="", image=logo_img).pack(side="left", padx=(0, 8))
        except Exception:
            pass
        ctk.CTkLabel(
            brand_row,
            text="SENATSOP FISCH",
            font=("Segoe UI", 16, "bold"),
            text_color=TEXT_PRIMARY,
            anchor="w",
        ).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            brand_frame,
            text="External Vision Macro",
            font=("Segoe UI", 11),
            text_color=TEXT_MUTED,
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        for key, title in self.NAV_ITEMS:
            btn = ctk.CTkButton(
                sidebar,
                text=title,
                anchor="w",
                height=38,
                corner_radius=8,
                fg_color="transparent",
                hover_color=BG_CARD,
                text_color=TEXT_MUTED,
                font=("Segoe UI", 13, "bold"),
                command=lambda k=key: self.show_page(k),
            )
            btn.pack(fill="x", padx=12, pady=3)
            self.nav_buttons[key] = btn

        footer = ctk.CTkFrame(sidebar, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=16, pady=16)
        self.lbl_state_badge = ctk.CTkLabel(
            footer,
            text="IDLE",
            fg_color=BG_CARD,
            text_color=TEXT_MUTED,
            corner_radius=6,
            height=28,
            font=("Consolas", 12, "bold"),
        )
        self.lbl_state_badge.pack(fill="x", pady=(0, 8))
        ctk.CTkButton(
            footer,
            text="Save Config",
            height=32,
            corner_radius=8,
            fg_color=BG_CARD,
            hover_color="#334155",
            text_color=TEXT_PRIMARY,
            command=self._save_and_notify,
        ).pack(fill="x")

        main_container = ctk.CTkFrame(self, fg_color=BG_WINDOW, corner_radius=0)
        main_container.grid(row=0, column=1, sticky="nsew", padx=16, pady=16)
        main_container.grid_rowconfigure(0, weight=1)
        main_container.grid_columnconfigure(0, weight=1)

        for key, _ in self.NAV_ITEMS:
            page = ctk.CTkScrollableFrame(
                main_container, fg_color="transparent", scrollbar_button_color=BG_CARD
            )
            page.grid(row=0, column=0, sticky="nsew")
            self.pages[key] = page

        self._build_dashboard_page(self.pages["dashboard"])
        self._build_cast_page(self.pages["cast"])
        self._build_shake_page(self.pages["shake"])
        self._build_fish_page(self.pages["fish"])
        self._build_totem_page(self.pages["totem"])
        self._build_aquarium_page(self.pages["aquarium"])
        self._build_misc_page(self.pages["misc"])

    def show_page(self, key: str) -> None:
        self.current_page = key
        for k, page in self.pages.items():
            if k == key:
                page.grid(row=0, column=0, sticky="nsew")
                page.lift()
            else:
                page.grid_remove()
        for k, btn in self.nav_buttons.items():
            if k == key:
                btn.configure(fg_color=BG_CARD, text_color=TEXT_PRIMARY)
            else:
                btn.configure(fg_color="transparent", text_color=TEXT_MUTED)
        if key == "dashboard":
            self.engine.emit_stats()

    def _card(
        self, parent: tk.Misc, title: str, subtitle: str = ""
    ) -> ctk.CTkFrame:
        card, _ = self._card_with_header(parent, title, subtitle)
        return card

    def _card_with_header(
        self, parent: tk.Misc, title: str, subtitle: str = ""
    ) -> tuple[ctk.CTkFrame, Optional[ctk.CTkLabel]]:
        card = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            border_color=BORDER_CARD,
            border_width=1,
            corner_radius=12,
        )
        card.pack(fill="x", pady=(0, 12))
        hdr = ctk.CTkFrame(card, fg_color="transparent")
        hdr.pack(fill="x", padx=16, pady=(12, 6))
        ctk.CTkLabel(
            hdr, text=title, font=("Segoe UI", 14, "bold"), text_color=TEXT_PRIMARY, anchor="w"
        ).pack(side="left")
        sub_lbl: Optional[ctk.CTkLabel] = None
        if subtitle:
            sub_lbl = ctk.CTkLabel(
                hdr, text=subtitle, font=("Segoe UI", 11), text_color=TEXT_MUTED, anchor="e"
            )
            sub_lbl.pack(side="right")
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(fill="x", padx=16, pady=(0, 14))
        return body, sub_lbl

    def _add_number_row(
        self,
        parent: tk.Misc,
        label: str,
        setting_key: str,
        is_float: bool = True,
        hint: str = "",
        rod_specific: bool = False,
    ) -> ctk.StringVar:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=4)
        ctk.CTkLabel(
            row, text=label, font=("Segoe UI", 12), text_color=TEXT_PRIMARY, anchor="w"
        ).pack(side="left")
        if hint:
            ctk.CTkLabel(
                row, text=f"  ({hint})", font=("Segoe UI", 11), text_color=TEXT_MUTED
            ).pack(side="left")

        val = (
            self.config_mgr.get_rod_setting(setting_key)
            if rod_specific
            else self.config_mgr.settings.get(setting_key, 0)
        )
        var = tk.StringVar(value=str(val))

        def _commit(*_args: Any) -> None:
            raw = var.get().strip()
            try:
                parsed = float(raw) if is_float else int(float(raw))
                if rod_specific:
                    self.config_mgr.set_rod_setting(setting_key, parsed)
                else:
                    self.config_mgr.settings[setting_key] = parsed
                self.config_mgr.save()
            except ValueError:
                pass

        entry = ctk.CTkEntry(
            row, textvariable=var, width=110, fg_color=BG_SIDEBAR, border_color=BORDER_CARD
        )
        entry.pack(side="right")
        entry.bind("<FocusOut>", _commit)
        entry.bind("<Return>", _commit)
        return var

    def _add_switch_row(
        self,
        parent: tk.Misc,
        label: str,
        getter: Callable[[], bool],
        setter: Callable[[bool], None],
        hint: str = "",
    ) -> ctk.BooleanVar:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=4)
        lbl_box = ctk.CTkFrame(row, fg_color="transparent")
        lbl_box.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            lbl_box, text=label, font=("Segoe UI", 12), text_color=TEXT_PRIMARY, anchor="w"
        ).pack(anchor="w")
        if hint:
            ctk.CTkLabel(
                lbl_box, text=hint, font=("Segoe UI", 11), text_color=TEXT_MUTED, anchor="w"
            ).pack(anchor="w")

        var = tk.BooleanVar(value=bool(getter()))

        def _toggle() -> None:
            setter(bool(var.get()))
            self.config_mgr.save()

        sw = ctk.CTkSwitch(
            row, text="", variable=var, command=_toggle, progress_color=ACCENT_GREEN
        )
        sw.pack(side="right")
        return var

    def _add_dropdown_row(
        self,
        parent: tk.Misc,
        label: str,
        values: list[str],
        getter: Callable[[], str],
        setter: Callable[[str], None],
        shared_key: Optional[str] = None,
    ) -> tk.StringVar:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=4)
        ctk.CTkLabel(
            row, text=label, font=("Segoe UI", 12), text_color=TEXT_PRIMARY, anchor="w"
        ).pack(side="left")
        if shared_key:
            var = self._shared_dropdown_vars.setdefault(
                shared_key, tk.StringVar(value=str(getter()))
            )
            var.set(str(getter()))
        else:
            var = tk.StringVar(value=str(getter()))

        def _changed(choice: str) -> None:
            setter(choice)
            self.config_mgr.save()

        menu = ctk.CTkOptionMenu(
            row,
            values=values,
            variable=var,
            command=_changed,
            width=180,
            fg_color=BG_SIDEBAR,
            button_color="#334155",
            button_hover_color="#475569",
        )
        menu.pack(side="right")
        return var

    def _add_point_picker_row(
        self,
        parent: tk.Misc,
        label: str,
        setting_key: str,
        prompt_text: str,
    ) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=5)
        ctk.CTkLabel(
            row, text=label, font=("Segoe UI", 12), text_color=TEXT_PRIMARY, anchor="w"
        ).pack(side="left")

        pos = self.config_mgr.settings.get(setting_key)
        coord_txt = f"({pos['x']}, {pos['y']})" if pos else "Not set"
        lbl = ctk.CTkLabel(
            row, text=coord_txt, font=("Consolas", 11), text_color=ACCENT_CYAN, width=120
        )
        lbl.pack(side="right", padx=(8, 0))
        self.point_labels[setting_key] = lbl

        ctk.CTkButton(
            row,
            text="Clear",
            width=58,
            height=28,
            fg_color=BG_SIDEBAR,
            hover_color="#334155",
            command=lambda k=setting_key: self._clear_point(k),
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            row,
            text="Pick Point",
            width=92,
            height=28,
            fg_color="#0284C7",
            hover_color="#0369A1",
            command=lambda k=setting_key, p=prompt_text: self._pick_point(k, p),
        ).pack(side="right")

    def _pick_point(self, setting_key: str, prompt_text: str) -> None:
        self.withdraw()
        self.after(
            200,
            lambda: PointPickerOverlay(
                self,
                prompt_text,
                lambda pos: self._on_point_picked(setting_key, pos),
                on_cancel=self.deiconify,
            ),
        )

    def _on_point_picked(self, setting_key: str, pos: dict[str, int]) -> None:
        self.deiconify()
        self.config_mgr.settings[setting_key] = pos
        self.config_mgr.save()
        if setting_key in self.point_labels:
            self.point_labels[setting_key].configure(text=f"({pos['x']}, {pos['y']})")
        self._append_log(f"Saved {setting_key} = ({pos['x']}, {pos['y']})")

    def _clear_point(self, setting_key: str) -> None:
        self.config_mgr.settings[setting_key] = None
        self.config_mgr.save()
        if setting_key in self.point_labels:
            self.point_labels[setting_key].configure(text="Not set")

    # ------------------------------------------------------------------
    # Pages
    # ------------------------------------------------------------------
    def _hotkey_summary_text(self) -> str:
        return (
            f"Hotkeys: {self.config_mgr.hotkeys.get('Start/Stop', 'F1')} Start/Stop | "
            f"{self.config_mgr.hotkeys.get('Change Area', 'F2')} Areas | "
            f"{self.config_mgr.hotkeys.get('Exit', 'F3')} Exit"
        )

    def _refresh_hotkey_labels(self) -> None:
        if self.lbl_hotkey_banner:
            self.lbl_hotkey_banner.configure(text=self._hotkey_summary_text())
        if self.btn_edit_area:
            area_key = self.config_mgr.hotkeys.get("Change Area", "F2")
            self.btn_edit_area.configure(text=f"Edit Scan Areas ({area_key})")

    def _build_dashboard_page(self, page: ctk.CTkScrollableFrame) -> None:
        ctrl, self.lbl_hotkey_banner = self._card_with_header(
            page,
            "Macro Control",
            self._hotkey_summary_text(),
        )
        btn_row = ctk.CTkFrame(ctrl, fg_color="transparent")
        btn_row.pack(fill="x", pady=(4, 10))
        self.btn_start_stop = ctk.CTkButton(
            btn_row,
            text="START MACRO",
            height=44,
            font=("Segoe UI", 14, "bold"),
            fg_color=ACCENT_GREEN,
            hover_color=ACCENT_GREEN_HOVER,
            command=self.toggle_bot,
        )
        self.btn_start_stop.pack(side="left", fill="x", expand=True, padx=(0, 8))
        area_key = self.config_mgr.hotkeys.get("Change Area", "F2")
        self.btn_edit_area = ctk.CTkButton(
            btn_row,
            text=f"Edit Scan Areas ({area_key})",
            height=44,
            width=185,
            font=("Segoe UI", 13, "bold"),
            fg_color=BG_SIDEBAR,
            hover_color="#334155",
            command=self.open_area_selector,
        )
        self.btn_edit_area.pack(side="right")

        stats_grid = ctk.CTkFrame(ctrl, fg_color="transparent")
        stats_grid.pack(fill="x")
        for col in range(4):
            stats_grid.grid_columnconfigure(col, weight=1)

        def _stat_tile(col: int, title: str, initial: str) -> ctk.CTkLabel:
            tile = ctk.CTkFrame(stats_grid, fg_color=BG_SIDEBAR, corner_radius=8)
            tile.grid(row=0, column=col, sticky="ew", padx=4)
            ctk.CTkLabel(
                tile, text=title, font=("Segoe UI", 11), text_color=TEXT_MUTED
            ).pack(pady=(8, 0))
            val_lbl = ctk.CTkLabel(
                tile, text=initial, font=("Consolas", 15, "bold"), text_color=TEXT_PRIMARY
            )
            val_lbl.pack(pady=(2, 8))
            return val_lbl

        self.lbl_catches = _stat_tile(0, "Catches", "0")
        self.lbl_runtime = _stat_tile(1, "Runtime", "00:00:00")
        self.lbl_totem_timer = _stat_tile(2, "Next Totem", "Off")
        self.lbl_aqua_timer = _stat_tile(3, "Next Aquarium", "Off")

        stages = self._card(page, "Active Stages", "Toggle which blocks run each cycle")
        stage_row = ctk.CTkFrame(stages, fg_color="transparent")
        stage_row.pack(fill="x")
        for block_name in ("Misc", "Cast", "Shake", "Fish"):
            var = tk.BooleanVar(value=bool(self.config_mgr.block_states.get(block_name, True)))

            def _on_blk(bn: str = block_name, v: tk.BooleanVar = var) -> None:
                self.config_mgr.block_states[bn] = bool(v.get())
                self.config_mgr.save()

            ctk.CTkCheckBox(
                stage_row,
                text=block_name,
                variable=var,
                command=_on_blk,
                fg_color=ACCENT_GREEN,
                hover_color=ACCENT_GREEN_HOVER,
            ).pack(side="left", expand=True)

        quick = self._card(page, "Quick Settings & Overlays")
        self._add_dropdown_row(
            quick,
            "Cast Mode",
            ["Perfect", "Normal"],
            lambda: str(self.config_mgr.settings.get("cast_mode", "Perfect")),
            lambda v: self.config_mgr.settings.__setitem__("cast_mode", v),
            shared_key="cast_mode",
        )
        self._add_dropdown_row(
            quick,
            "Shake Mode (Circle / Pixel / Navigation)",
            ["Circle", "Pixel", "Navigation"],
            lambda: str(self.config_mgr.settings.get("shake_style", "Circle")),
            lambda v: self.config_mgr.settings.__setitem__("shake_style", v),
            shared_key="shake_style",
        )
        self._add_dropdown_row(
            quick,
            "Fish Tracking Style",
            ["Line", "Color"],
            lambda: str(self.config_mgr.settings.get("fish_track_style", "Line")),
            lambda v: self.config_mgr.settings.__setitem__("fish_track_style", v),
            shared_key="fish_track_style",
        )
        slots = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"]
        self._add_dropdown_row(
            quick,
            "Fishing Rod Hotbar Slot",
            slots,
            lambda: str(self.config_mgr.settings.get("hotbar_fishing_rod", "1")),
            lambda v: self.config_mgr.settings.__setitem__("hotbar_fishing_rod", v),
        )
        self._add_dropdown_row(
            quick,
            "Screen Capture Engine",
            ["MSS", "DXCAM"],
            lambda: str(self.config_mgr.settings.get("capture_mode", "MSS")),
            lambda v: self._set_capture_mode(v),
        )
        self._add_dropdown_row(
            quick,
            "Start/Stop Hotkey",
            HotkeyManager.AVAILABLE_KEYS,
            lambda: str(self.config_mgr.hotkeys.get("Start/Stop", "F1")),
            lambda v: self._update_hotkey("Start/Stop", v),
        )
        self._add_dropdown_row(
            quick,
            "Edit Area Hotkey",
            HotkeyManager.AVAILABLE_KEYS,
            lambda: str(self.config_mgr.hotkeys.get("Change Area", "F2")),
            lambda v: self._update_hotkey("Change Area", v),
        )
        self._add_switch_row(
            quick,
            "Auto Equip Rod On Start",
            lambda: bool(self.config_mgr.settings.get("auto_equip_rod_on_start", True)),
            lambda v: self.config_mgr.settings.__setitem__("auto_equip_rod_on_start", v),
            hint="Focuses Roblox and presses your Fishing Rod slot once when macro starts.",
        )
        self._add_switch_row(
            quick,
            "Always On Top",
            lambda: bool(self.config_mgr.gui_settings.get("Always On Top", False)),
            lambda v: self._set_always_on_top(v),
        )
        self._add_switch_row(
            quick,
            "Show Perfect Cast Overlay (Red Boxes)",
            lambda: bool(self.config_mgr.gui_settings.get("Show Perfect Cast Overlay", True)),
            lambda v: self._set_show_cast_overlay(v),
        )
        self._add_switch_row(
            quick,
            "Show Status Overlay",
            lambda: bool(self.config_mgr.gui_settings.get("Show Status Overlay", True)),
            lambda v: self._set_show_status_overlay(v),
        )
        self._add_switch_row(
            quick,
            "Show Fishing Line Overlay",
            lambda: bool(self.config_mgr.gui_settings.get("Show Fishing Overlay", True)),
            lambda v: self._set_show_fish_overlay(v),
        )

        logs = self._card(page, "Activity Log")
        self.log_box = ctk.CTkTextbox(
            logs,
            height=150,
            fg_color=BG_SIDEBAR,
            text_color=TEXT_PRIMARY,
            font=("Consolas", 11),
            state="disabled",
        )
        self.log_box.pack(fill="x")
        self._append_log("Senatsop Fisch ready. Press F1 or START MACRO to begin.")

    def _build_cast_page(self, page: ctk.CTkScrollableFrame) -> None:
        mode_card = self._card(page, "Cast Mode")
        self._add_dropdown_row(
            mode_card,
            "Casting Mode",
            ["Perfect", "Normal"],
            lambda: str(self.config_mgr.settings.get("cast_mode", "Perfect")),
            lambda v: self.config_mgr.settings.__setitem__("cast_mode", v),
            shared_key="cast_mode",
        )

        hair_card = self._card(
            page,
            "White-Hair Protection (Perfect Cast Accuracy Fix)",
            "Prevents white hair/accessories from triggering early release",
        )
        self._add_switch_row(
            hair_card,
            "Ignore Static White Pixels on Cast Start",
            lambda: bool(self.config_mgr.settings.get("perfect_cast_ignore_static_white", True)),
            lambda v: self.config_mgr.settings.__setitem__("perfect_cast_ignore_static_white", v),
            hint="Snapshots stationary white pixels (hair/avatar) on frame 1 and ignores them.",
        )
        self._add_number_row(
            hair_card,
            "Bobber Search Half-Width (px @ 1440p)",
            "perfect_cast_white_band_width",
            is_float=False,
            hint="Recommended: 25-40px around green bobber X",
        )

        perf = self._card(page, "Perfect Cast Detection & Camera Calibration")
        self._add_number_row(perf, "Timing Offset (ms, +earlier / -later)", "perfect_cast_timing_offset_ms", is_float=False)
        self._add_number_row(perf, "Green Color Tolerance", "perfect_cast_green_color_tolerance", is_float=False)
        self._add_number_row(perf, "White Color Tolerance", "perfect_cast_white_color_tolerance", is_float=False)
        self._add_number_row(perf, "Fail Scan Timeout (s)", "perfect_cast_fail_scan_timeout", is_float=True)
        self._add_number_row(perf, "Scan FPS", "perfect_cast_scan_fps", is_float=False)
        self._add_number_row(perf, "Minimum Release Distance (px)", "perfect_cast_minimum_distance", is_float=False)
        self._add_number_row(perf, "Zoom Out Steps", "zoom_out", is_float=False)
        self._add_number_row(perf, "Zoom In Steps", "zoom_in", is_float=False)
        self._add_number_row(perf, "Look Down Pixels", "look_down", is_float=False)
        self._add_number_row(perf, "Look Up Pixels", "look_up", is_float=False)
        self._add_number_row(perf, "Post-Cast Zoom In Steps", "final_zoom_in", is_float=False)
        self._add_number_row(perf, "Post-Cast Look Up Pixels", "final_look_up", is_float=False)

        norm = self._card(page, "Normal Cast Delays")
        self._add_number_row(norm, "Pre-Cast Delay (s)", "cast_delay1", is_float=True)
        self._add_number_row(norm, "Hold Duration (s)", "cast_delay2", is_float=True)
        self._add_number_row(norm, "Post-Cast Delay (s)", "cast_delay3", is_float=True)

    def _build_shake_page(self, page: ctk.CTkScrollableFrame) -> None:
        c = self._card(page, "Shake Settings")
        self._add_dropdown_row(
            c,
            "Shake Mode",
            ["Circle", "Pixel", "Navigation"],
            lambda: str(self.config_mgr.settings.get("shake_style", "Circle")),
            lambda v: self.config_mgr.settings.__setitem__("shake_style", v),
            shared_key="shake_style",
        )
        self._add_number_row(c, "Circle Scan FPS", "circle_scan_fps", is_float=False)
        self._add_number_row(c, "Circle Click Count", "circle_click_count", is_float=False)
        self._add_number_row(c, "Circle Duplicate Timeout (s)", "circle_duplicate_timeout", is_float=True)
        self._add_number_row(c, "Circle Fail Timeout (s)", "circle_fail_cast_timeout", is_float=True)
        self._add_number_row(c, "Pixel Scan FPS", "shake_scan_fps", is_float=False)
        self._add_number_row(c, "Pixel White Tolerance", "shake_color_tolerance", is_float=False)
        self._add_number_row(c, "Pixel Fail Timeout (s)", "shake_fail_cast_timeout", is_float=True)

        nav_row = ctk.CTkFrame(c, fg_color="transparent")
        nav_row.pack(fill="x", pady=4)
        ctk.CTkLabel(nav_row, text="Navigation Toggle Key", font=("Segoe UI", 12), text_color=TEXT_PRIMARY).pack(side="left")
        nav_var = tk.StringVar(value=str(self.config_mgr.settings.get("nav_key", "\\")))

        def _save_nav(*_a: Any) -> None:
            self.config_mgr.settings["nav_key"] = nav_var.get().strip() or "\\"
            self.config_mgr.save()

        nav_ent = ctk.CTkEntry(nav_row, textvariable=nav_var, width=110, fg_color=BG_SIDEBAR, border_color=BORDER_CARD)
        nav_ent.pack(side="right")
        nav_ent.bind("<FocusOut>", _save_nav)
        nav_ent.bind("<Return>", _save_nav)

        self._add_number_row(c, "Nav White Tolerance", "nav_color_tolerance", is_float=False)
        self._add_number_row(c, "Nav Fail Timeout (s)", "nav_fail_cast_timeout", is_float=True)

    def _build_fish_page(self, page: ctk.CTkScrollableFrame) -> None:
        general = self._card(page, "Fish Tracking Mode & Post-Fish Fix")
        self._add_dropdown_row(
            general,
            "Tracking Style",
            ["Line", "Color"],
            lambda: str(self.config_mgr.settings.get("fish_track_style", "Line")),
            lambda v: self.config_mgr.settings.__setitem__("fish_track_style", v),
            shared_key="fish_track_style",
        )
        rods = list(self.config_mgr.settings.get("rod_types", ["Default"]))
        self._add_dropdown_row(
            general,
            "Rod Preset (Color Mode)",
            rods,
            lambda: str(self.config_mgr.settings.get("fish_rod_type", "Default")),
            lambda v: self.config_mgr.settings.__setitem__("fish_rod_type", v),
        )
        self._add_switch_row(
            general,
            "Re-equip Fishing Rod Once After Fish",
            lambda: bool(self.config_mgr.settings.get("re_equip_rod_after_fish", True)),
            lambda v: self.config_mgr.settings.__setitem__("re_equip_rod_after_fish", v),
            hint="Presses slot 1 once after catching. Never spams Equipment Bag (2).",
        )

        line = self._card(page, "Line Mode & PD Controller")
        self._add_number_row(line, "Line Scan FPS", "fish_line_scan_fps", is_float=False)
        self._add_number_row(line, "Line Lost Timeout (s)", "fish_line_lost_timeout", is_float=True)
        self._add_number_row(line, "Bar Width Ratio (0.1-1.0)", "fish_line_bar_ratio", is_float=True)
        self._add_number_row(line, "Line Min Density (0.1-1.0)", "fish_line_min_density", is_float=True)
        self._add_number_row(line, "PD Proportional (Kp)", "fish_line_kp", is_float=True)
        self._add_number_row(line, "PD Derivative (Kd)", "fish_line_kd", is_float=True)
        self._add_number_row(line, "PD Clamp", "fish_line_pd_clamp", is_float=True)
        self._add_number_row(line, "Min Hold/Release Dwell (ms)", "fish_min_hold_ms", is_float=False)
        self._add_number_row(line, "Anti-Chatter Hysteresis (px)", "fish_hysteresis_px", is_float=True)

        col = self._card(page, "Color Mode PD Settings")
        self._add_number_row(col, "Color Scan FPS", "fish_scan_fps", is_float=False)
        self._add_number_row(col, "Color Lost Timeout (s)", "fish_lost_timeout", is_float=True)
        self._add_number_row(col, "Color Kp", "fish_kp", is_float=True)
        self._add_number_row(col, "Color Kd", "fish_kd", is_float=True)
        self._add_number_row(col, "Color Clamp", "fish_pd_clamp", is_float=True)

    def _build_totem_page(self, page: ctk.CTkScrollableFrame) -> None:
        c = self._card(
            page,
            "Auto Totem (Sundial / Aurora / Weather)",
            "Runs cleanly between fishing cycles",
        )
        self._add_switch_row(
            c,
            "Enable Auto Totem",
            lambda: bool(self.config_mgr.settings.get("auto_totem_enabled", False)),
            lambda v: self.config_mgr.settings.__setitem__("auto_totem_enabled", v),
            hint="Sundial Totem has a 60s cooldown; default timer is 65s.",
        )
        self._add_dropdown_row(
            c,
            "Activation Mode",
            ["Hotbar", "Inventory Search"],
            lambda: str(self.config_mgr.settings.get("auto_totem_mode", "Hotbar")),
            lambda v: self.config_mgr.settings.__setitem__("auto_totem_mode", v),
        )
        slots = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"]
        self._add_dropdown_row(
            c,
            "Hotbar Totem Slot (Hotbar Mode)",
            slots,
            lambda: str(self.config_mgr.settings.get("auto_totem_hotbar_slot", "3")),
            lambda v: self.config_mgr.settings.__setitem__("auto_totem_hotbar_slot", v),
        )
        self._add_dropdown_row(
            c,
            "Trigger Type",
            ["Timer", "Catches"],
            lambda: str(self.config_mgr.settings.get("auto_totem_trigger_mode", "Timer")),
            lambda v: self.config_mgr.settings.__setitem__("auto_totem_trigger_mode", v),
        )
        self._add_number_row(c, "Interval (seconds, Timer mode)", "auto_totem_interval_seconds", is_float=False)
        self._add_number_row(c, "Every N Catches (Catches mode)", "auto_totem_every_catches", is_float=False)
        self._add_number_row(c, "Activation Clicks", "auto_totem_click_count", is_float=False)
        self._add_number_row(c, "Wait After Click (s)", "auto_totem_use_delay", is_float=True)
        self._add_switch_row(
            c,
            "Humanize Delays",
            lambda: bool(self.config_mgr.settings.get("auto_totem_humanize", True)),
            lambda v: self.config_mgr.settings.__setitem__("auto_totem_humanize", v),
        )

        inv_card = self._card(
            page,
            "Inventory Search Mode (Optional)",
            "Test focuses Roblox automatically before running",
        )
        inv_key_row = ctk.CTkFrame(inv_card, fg_color="transparent")
        inv_key_row.pack(fill="x", pady=4)
        ctk.CTkLabel(inv_key_row, text="Inventory Open Key", font=("Segoe UI", 12), text_color=TEXT_PRIMARY).pack(side="left")
        tinv_var = tk.StringVar(value=str(self.config_mgr.settings.get("auto_totem_inventory_key", "g")))

        def _save_tinv(*_a: Any) -> None:
            self.config_mgr.settings["auto_totem_inventory_key"] = tinv_var.get().strip() or "g"
            self.config_mgr.save()

        inv_ent = ctk.CTkEntry(inv_key_row, textvariable=tinv_var, width=110, fg_color=BG_SIDEBAR, border_color=BORDER_CARD)
        inv_ent.pack(side="right")
        inv_ent.bind("<FocusOut>", _save_tinv)
        inv_ent.bind("<Return>", _save_tinv)

        row = ctk.CTkFrame(inv_card, fg_color="transparent")
        row.pack(fill="x", pady=4)
        ctk.CTkLabel(row, text="Totem Search Name", font=("Segoe UI", 12), text_color=TEXT_PRIMARY).pack(side="left")
        tname_var = tk.StringVar(value=str(self.config_mgr.settings.get("auto_totem_search_name", "Sundial Totem")))

        def _save_tname(*_a: Any) -> None:
            self.config_mgr.settings["auto_totem_search_name"] = tname_var.get()
            self.config_mgr.save()

        ent = ctk.CTkEntry(row, textvariable=tname_var, width=180, fg_color=BG_SIDEBAR, border_color=BORDER_CARD)
        ent.pack(side="right")
        ent.bind("<FocusOut>", _save_tname)
        ent.bind("<Return>", _save_tname)

        self._add_point_picker_row(
            inv_card, "Inventory Search Box Position", "auto_totem_search_box_pos", "Inventory Search Bar"
        )
        self._add_point_picker_row(
            inv_card, "First Result Item Position", "auto_totem_first_item_pos", "First Totem Result Slot"
        )

        ctk.CTkButton(
            inv_card,
            text="Test Totem Sequence Now (Focuses Roblox)",
            height=36,
            fg_color="#0284C7",
            hover_color="#0369A1",
            command=lambda: threading.Thread(target=lambda: self.engine.run_auto_totem(force=True), daemon=True).start(),
        ).pack(fill="x", pady=(10, 0))

    def _build_aquarium_page(self, page: ctk.CTkScrollableFrame) -> None:
        c = self._card(
            page,
            "Auto Aquarium (Buy & Use Fish Food / Claim)",
            "Fish Food shop stock resets every 60 minutes",
        )
        self._add_switch_row(
            c,
            "Enable Auto Aquarium",
            lambda: bool(self.config_mgr.settings.get("auto_aquarium_enabled", False)),
            lambda v: self.config_mgr.settings.__setitem__("auto_aquarium_enabled", v),
        )
        self._add_dropdown_row(
            c,
            "Trigger Type",
            ["Timer", "Catches"],
            lambda: str(self.config_mgr.settings.get("auto_aquarium_trigger_mode", "Timer")),
            lambda v: self.config_mgr.settings.__setitem__("auto_aquarium_trigger_mode", v),
        )
        self._add_number_row(c, "Interval (minutes, Timer mode)", "auto_aquarium_interval_minutes", is_float=False)
        self._add_number_row(c, "Every N Catches (Catches mode)", "auto_aquarium_every_catches", is_float=False)
        self._add_number_row(c, "Clicks Per Food Card", "auto_aquarium_food_clicks", is_float=False)
        self._add_number_row(c, "Step Delay (s)", "auto_aquarium_step_delay", is_float=True)
        self._add_switch_row(
            c,
            "Press Inventory Key (G) Before Clicking Aquarium",
            lambda: bool(self.config_mgr.settings.get("auto_aquarium_press_inventory_first", False)),
            lambda v: self.config_mgr.settings.__setitem__("auto_aquarium_press_inventory_first", v),
            hint="Enable if your topbar Aquariums button only shows/clicks reliably with G open.",
        )
        self._add_switch_row(
            c,
            "Slide Right To Buy Multiple Fish Food",
            lambda: bool(self.config_mgr.settings.get("auto_aquarium_slide_enabled", False)),
            lambda v: self.config_mgr.settings.__setitem__("auto_aquarium_slide_enabled", v),
            hint="Drags the Fish Food horizontal scrollbar to the right across steps and clicks Use again.",
        )
        self._add_number_row(c, "Slide Steps Right", "auto_aquarium_slide_steps", is_float=False)
        self._add_switch_row(
            c,
            "Slide Back Right -> Left After Buying",
            lambda: bool(self.config_mgr.settings.get("auto_aquarium_slide_back", True)),
            lambda v: self.config_mgr.settings.__setitem__("auto_aquarium_slide_back", v),
            hint="Drags the Fish Food scrollbar back to the left so the next run starts from Card 1.",
        )

        pts = self._card(
            page,
            "Aquarium Screen Coordinates",
            "Click Pick Point while Aquarium UI is visible",
        )
        self._add_point_picker_row(
            pts, "1. Top-Screen 'Aquariums' Button", "auto_aquarium_open_pos", "Top-Screen Aquariums Button"
        )
        self._add_point_picker_row(
            pts, "2. Claim / Collect Button (Optional)", "auto_aquarium_claim_pos", "Aquarium Claim Button"
        )
        self._add_point_picker_row(
            pts, "3a. Fish Food Card 1 'Use' Button", "auto_aquarium_food_pos", "First Fish Food Use Button"
        )
        self._add_point_picker_row(
            pts, "3b. Fish Food Card 2 'Use' Button (Optional)", "auto_aquarium_food_pos_2", "Second Fish Food Use Button"
        )
        self._add_point_picker_row(
            pts, "3c. Fish Food Scrollbar Start (Left)", "auto_aquarium_slide_start_pos", "Fish Food Scrollbar Thumb Left"
        )
        self._add_point_picker_row(
            pts, "3d. Fish Food Scrollbar End (Right)", "auto_aquarium_slide_end_pos", "Fish Food Scrollbar Track Right"
        )
        self._add_point_picker_row(
            pts, "4. Close (X) Button (Optional)", "auto_aquarium_close_pos", "Aquarium Close X Button"
        )

        ctk.CTkButton(
            pts,
            text="Test Auto Aquarium Now (Focuses Roblox)",
            height=36,
            fg_color="#0284C7",
            hover_color="#0369A1",
            command=lambda: threading.Thread(target=lambda: self.engine.run_auto_aquarium(force=True), daemon=True).start(),
        ).pack(fill="x", pady=(10, 0))

    def _build_misc_page(self, page: ctk.CTkScrollableFrame) -> None:
        rod_card = self._card(page, "Auto Select Rod (Optional Start-of-Cycle)")
        self._add_switch_row(
            rod_card,
            "Enable Auto Select Rod Before Cast",
            lambda: bool(self.config_mgr.settings.get("auto_select_rod_enabled", False)),
            lambda v: self.config_mgr.settings.__setitem__("auto_select_rod_enabled", v),
            hint="Presses Equipment Bag (2) then Fishing Rod (1) once before casting.",
        )
        self._add_number_row(rod_card, "Delay Before Bag (s)", "auto_select_rod_delay1", is_float=True)
        self._add_number_row(rod_card, "Delay Before Rod (s)", "auto_select_rod_delay2", is_float=True)
        self._add_number_row(rod_card, "Delay After Rod (s)", "auto_select_rod_delay3", is_float=True)

        disc = self._card(page, "Discord Webhook Updates (Optional)")
        self._add_switch_row(
            disc,
            "Enable Discord Updates",
            lambda: bool(self.config_mgr.settings.get("discord_enabled", False)),
            lambda v: self.config_mgr.settings.__setitem__("discord_enabled", v),
        )
        row = ctk.CTkFrame(disc, fg_color="transparent")
        row.pack(fill="x", pady=4)
        ctk.CTkLabel(row, text="Webhook URL", font=("Segoe UI", 12), text_color=TEXT_PRIMARY).pack(side="left")
        wh_var = tk.StringVar(value=str(self.config_mgr.settings.get("webhook_url", "")))

        def _save_wh(*_a: Any) -> None:
            self.config_mgr.settings["webhook_url"] = wh_var.get().strip()
            self.config_mgr.save()

        ent = ctk.CTkEntry(row, textvariable=wh_var, width=320, fg_color=BG_SIDEBAR, border_color=BORDER_CARD)
        ent.pack(side="right")
        ent.bind("<FocusOut>", _save_wh)
        ent.bind("<Return>", _save_wh)

        self._add_dropdown_row(
            disc,
            "Message Style",
            ["Screenshot", "Text"],
            lambda: str(self.config_mgr.settings.get("discord_message_style", "Screenshot")),
            lambda v: self.config_mgr.settings.__setitem__("discord_message_style", v),
        )
        self._add_number_row(disc, "Screenshot Every N Loops", "loops_screenshot", is_float=False)
        self._add_number_row(disc, "Text Every N Loops", "loops_text", is_float=False)
        ctk.CTkButton(
            disc,
            text="Send Test Discord Screenshot",
            height=34,
            fg_color="#0284C7",
            hover_color="#0369A1",
            command=lambda: self.engine.send_discord_screenshot("Senatsop Fisch Test Screenshot"),
        ).pack(fill="x", pady=(8, 0))

    # ------------------------------------------------------------------
    # Actions & Callbacks
    # ------------------------------------------------------------------
    def toggle_bot(self) -> None:
        if self.engine.is_running:
            self.engine.stop()
            if self.btn_start_stop:
                self.btn_start_stop.configure(
                    text="START MACRO", fg_color=ACCENT_GREEN, hover_color=ACCENT_GREEN_HOVER
                )
            if self.lbl_state_badge:
                self.lbl_state_badge.configure(text="IDLE", text_color=TEXT_MUTED)
            self.status_overlay.hide()
            self.cast_overlay.hide()
        else:
            self.config_mgr.save()
            self.engine.start()
            if self.btn_start_stop:
                self.btn_start_stop.configure(
                    text="STOP MACRO", fg_color=ACCENT_RED, hover_color=ACCENT_RED_HOVER
                )
            if self.lbl_state_badge:
                self.lbl_state_badge.configure(text="RUNNING", text_color=ACCENT_GREEN)
            if self.lbl_runtime:
                self.lbl_runtime.configure(text="00:00:00")

    def open_area_selector(self) -> None:
        if self._area_selector_open:
            return
        self._area_selector_open = True
        if self.engine.is_running:
            self.toggle_bot()
        self.withdraw()

        def _on_save(fish: dict[str, int], shake: dict[str, int]) -> None:
            self.config_mgr.data["fish_box"] = fish
            self.config_mgr.data["shake_box"] = shake
            self.config_mgr.save()
            self._append_log(f"Updated areas: fish={fish}, shake={shake}")

        def _on_close() -> None:
            self._area_selector_open = False
            self.deiconify()

        self.after(
            180,
            lambda: DualAreaSelector(
                self,
                self.config_mgr.data["fish_box"],
                self.config_mgr.data["shake_box"],
                on_save=_on_save,
                on_close=_on_close,
            ),
        )

    def _set_capture_mode(self, mode: str) -> None:
        self.config_mgr.settings["capture_mode"] = mode
        self.config_mgr.settings["shake_capture_mode"] = mode

    def _update_hotkey(self, option: str, new_key: str) -> None:
        self.config_mgr.hotkeys[option] = new_key
        self.hotkey_mgr.update_hotkey(option, new_key)
        self._refresh_hotkey_labels()

    def _set_always_on_top(self, val: bool) -> None:
        self.config_mgr.gui_settings["Always On Top"] = val
        self.attributes("-topmost", val)

    def _set_show_status_overlay(self, val: bool) -> None:
        self.config_mgr.gui_settings["Show Status Overlay"] = val
        if not val:
            self.status_overlay.hide()

    def _set_show_cast_overlay(self, val: bool) -> None:
        self.config_mgr.gui_settings["Show Perfect Cast Overlay"] = val
        if not val:
            self.cast_overlay.hide()

    def _set_show_fish_overlay(self, val: bool) -> None:
        self.config_mgr.gui_settings["Show Fishing Overlay"] = val
        if not val:
            self.fish_overlay.hide()

    def _save_and_notify(self) -> None:
        self.config_mgr.save()
        self._append_log("Configuration saved to Config.dat.")

    def _append_log(self, text: str) -> None:
        if not self.log_box:
            return
        ts = time.strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"[{ts}] {text}\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _on_engine_status(self, stage: str, detail: str, tone: str) -> None:
        if self.engine.is_running and self.config_mgr.gui_settings.get("Show Status Overlay", True):
            self.status_overlay.show(stage, detail, tone)
        elif not self.engine.is_running:
            self.status_overlay.hide()

    def _on_cast_overlay(self, payload: Optional[dict[str, Any]]) -> None:
        if payload and self.config_mgr.gui_settings.get("Show Perfect Cast Overlay", True):
            self.cast_overlay.update_state(payload)
        else:
            self.cast_overlay.hide()

    def _on_fish_overlay(self, payload: Optional[dict[str, Any]]) -> None:
        if payload and self.config_mgr.gui_settings.get("Show Fishing Overlay", True):
            self.fish_overlay.update_state(payload)
        else:
            self.fish_overlay.hide()

    def _on_engine_stats(self, stats: dict[str, Any]) -> None:
        if self.lbl_catches:
            self.lbl_catches.configure(text=str(stats.get("catches", 0)))
        if self.lbl_totem_timer:
            totem_text = stats.get("totem_text")
            if totem_text is not None:
                self.lbl_totem_timer.configure(text=str(totem_text))
            else:
                td = stats.get("totem_due_in")
                self.lbl_totem_timer.configure(text="Off" if td is None else f"{td}s")
        if self.lbl_aqua_timer:
            aqua_text = stats.get("aqua_text")
            if aqua_text is not None:
                self.lbl_aqua_timer.configure(text=str(aqua_text))
            else:
                ad = stats.get("aqua_due_in")
                if ad is None:
                    self.lbl_aqua_timer.configure(text="Off")
                else:
                    m, s = divmod(ad, 60)
                    self.lbl_aqua_timer.configure(text=f"{m}m {s:02d}s")

    def _tick_runtime(self) -> None:
        if self._closing:
            return
        if self.engine.is_running and self.engine.start_time and self.lbl_runtime:
            elapsed = int(time.time() - self.engine.start_time)
            h, rem = divmod(elapsed, 3600)
            m, s = divmod(rem, 60)
            self.lbl_runtime.configure(text=f"{h:02d}:{m:02d}:{s:02d}")
            self.engine.emit_stats()
        self.after(1000, self._tick_runtime)

    def quit_app(self) -> None:
        self._closing = True
        self.engine.shutdown()
        self.hotkey_mgr.unhook_all()
        self.status_overlay.hide()
        self.cast_overlay.hide()
        self.fish_overlay.hide()
        self.config_mgr.save()
        self.destroy()
