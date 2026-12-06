"""Configuration manager compatible with IRUS Config.dat plus Senatsop Fisch settings."""

from __future__ import annotations

import base64
import copy
import json
import sys
from pathlib import Path
from typing import Any

LEGACY_CONFIG_PATH = Path(
    r"c:\Users\User\OneDrive\Documents\Macro's\Fisch macro\Irus Comet\Config.dat"
)

DEFAULT_ROD_TYPES = [
    "Default",
    "Evil Pitch Fork",
    "Onirifalx",
    "Polaris Serenade",
    "Sword of Darkness",
    "Wingripper",
    "Chrysalis",
    "Luminescent Oath",
    "Ruinous Oath",
    "Duskwire",
    "Sanguine Spire",
    "Rod of Shadow",
    "Rainbow Cluster",
]

PRESET_ROD_COLORS: dict[str, dict[str, Any]] = {
    "Default": {
        "target_line": "#434b5b",
        "arrow": "#848587",
        "left_bar": "#f1f1f1",
        "right_bar": "#ffffff",
        "tol_target": 2,
        "tol_arrow": 0,
        "tol_left": 3,
        "tol_right": 3,
    },
    "Evil Pitch Fork": {
        "target_line": "#671515",
        "arrow": "#848587",
        "left_bar": "#f1f1f1",
        "right_bar": "#ffffff",
        "tol_target": 2,
        "tol_arrow": 3,
        "tol_left": 3,
        "tol_right": 3,
    },
    "Onirifalx": {
        "target_line": "#000000",
        "arrow": "None",
        "left_bar": "#b4def6",
        "right_bar": "#6689b5",
        "tol_target": 0,
        "tol_arrow": 0,
        "tol_left": 3,
        "tol_right": 3,
    },
    "Polaris Serenade": {
        "target_line": "#29caf5",
        "arrow": "#848587",
        "left_bar": "#f1f1f1",
        "right_bar": "#ffffff",
        "tol_target": 2,
        "tol_arrow": 3,
        "tol_left": 3,
        "tol_right": 3,
    },
    "Sword of Darkness": {
        "target_line": "#000000",
        "arrow": "None",
        "left_bar": "#171716",
        "right_bar": "None",
        "tol_target": 0,
        "tol_arrow": 0,
        "tol_left": 5,
        "tol_right": 5,
    },
    "Wingripper": {
        "target_line": "#707777",
        "arrow": "None",
        "left_bar": "#151515",
        "right_bar": "None",
        "tol_target": 15,
        "tol_arrow": 0,
        "tol_left": 3,
        "tol_right": 3,
    },
    "Chrysalis": {
        "target_line": "#000000",
        "arrow": "None",
        "left_bar": "#ebadf6",
        "right_bar": "None",
        "tol_target": 0,
        "tol_arrow": 0,
        "tol_left": 5,
        "tol_right": 5,
    },
    "Luminescent Oath": {
        "target_line": "#434b5b",
        "arrow": "#848587",
        "left_bar": "#f1f1f1",
        "right_bar": "#0000ff",
        "tol_target": 2,
        "tol_arrow": 3,
        "tol_left": 20,
        "tol_right": 20,
    },
    "Ruinous Oath": {
        "target_line": "#434b5b",
        "arrow": "#848587",
        "left_bar": "#f1f1f1",
        "right_bar": "#ff0000",
        "tol_target": 2,
        "tol_arrow": 3,
        "tol_left": 20,
        "tol_right": 20,
    },
    "Duskwire": {
        "target_line": "#ffffff",
        "arrow": "None",
        "left_bar": "#2f2f2f",
        "right_bar": "#000000",
        "tol_target": 2,
        "tol_arrow": 0,
        "tol_left": 5,
        "tol_right": 5,
    },
    "Sanguine Spire": {
        "target_line": "#44110f",
        "arrow": "None",
        "left_bar": "#540000",
        "right_bar": "#220000",
        "tol_target": 2,
        "tol_arrow": 0,
        "tol_left": 3,
        "tol_right": 3,
    },
    "Rod of Shadow": {
        "target_line": "#000000",
        "arrow": "None",
        "left_bar": "#171716",
        "right_bar": "None",
        "tol_target": 0,
        "tol_arrow": 0,
        "tol_left": 3,
        "tol_right": 3,
    },
    "Rainbow Cluster": {
        "target_line": "#eaeaea",
        "arrow": "None",
        "left_bar": "#f48f8a",
        "right_bar": "#9470bb",
        "tol_target": 0,
        "tol_arrow": 0,
        "tol_left": 5,
        "tol_right": 5,
    },
}


def build_default_config() -> dict[str, Any]:
    """Return a full default configuration dictionary."""
    settings: dict[str, Any] = {
        "cast_mode": "Perfect",
        "cast_delay1": 0.0,
        "cast_delay2": 0.5,
        "cast_delay3": 1.0,
        "perfect_delay1": 0.0,
        "perfect_delay2": 0.0,
        "perfect_delay3": 0.0,
        "perfect_delay4": 0.2,
        "perfect_delay5": 0.2,
        "perfect_delay6": 0.0,
        "perfect_delay7": 0.0,
        "perfect_delay8": 0.0,
        "perfect_delay9": 0.0,
        "perfect_delay10": 0.2,
        "zoom_out": 13,
        "zoom_in": 6,
        "look_down": 2000,
        "look_up": 200,
        "final_zoom_in": 1,
        "final_look_up": 100,
        "perfect_cast_green_color_tolerance": 10,
        "perfect_cast_white_color_tolerance": 10,
        "perfect_cast_fail_scan_timeout": 3.0,
        "perfect_cast_scan_fps": 200,
        "perfect_cast_timing_adjustment_slow": 0,
        "perfect_cast_timing_adjustment_fast": 0,
        "perfect_cast_minimum_distance": 25,
        "perfect_cast_slow_speed_time": 0.05,
        "perfect_cast_fast_speed_time": 0.05,
        "perfect_cast_speed_threshold": 1000,
        "perfect_cast_reference_height": 1440,
        "perfect_cast_timing_offset_ms": 0,
        "perfect_cast_timing_700": 0,
        "perfect_cast_timing_800": 0,
        "perfect_cast_timing_900": 0,
        "perfect_cast_timing_1000": 0,
        "perfect_cast_timing_1100": 0,
        "perfect_cast_timing_1200": 0,
        "perfect_cast_timing_1300": 0,
        "perfect_cast_timing_1400": 0,
        "perfect_cast_timing_1500": 0,
        "perfect_cast_timing_1600": 0,
        "perfect_cast_timing_1600plus": 0,
        # White-hair conflict fixes
        "perfect_cast_white_band_width": 30,
        "perfect_cast_ignore_static_white": True,
        # Capture & Hotbar
        "capture_mode": "MSS",
        "hotbar_fishing_rod": "1",
        "hotbar_equipment_bag": "2",
        "re_equip_rod_after_fish": True,
        "auto_select_rod_enabled": False,
        "auto_select_rod_delay1": 0.0,
        "auto_select_rod_delay2": 0.5,
        "auto_select_rod_delay3": 0.0,
        # Shake
        "shake_style": "Circle",
        "shake_capture_mode": "MSS",
        "shake_click_count": 1,
        "shake_color_tolerance": 0,
        "shake_pixel_distance_tolerance": 10,
        "shake_scan_fps": 1000,
        "shake_duplicate_timeout": 1.0,
        "shake_fail_cast_timeout": 3.0,
        "nav_key": "\\",
        "nav_color_tolerance": 0,
        "nav_scan_fps": 1000,
        "nav_fail_cast_timeout": 3.0,
        "circle_click_count": 1,
        "circle_pixel_distance_tolerance": 10,
        "circle_scan_fps": 1000,
        "circle_duplicate_timeout": 1.0,
        "circle_fail_cast_timeout": 3.0,
        "pixel_scan_fps": 1000,
        # Fish
        "fish_track_style": "Line",
        "fish_rod_type": "Default",
        "fish_target_line_color": "#434b5b",
        "fish_arrow_color": "#848587",
        "fish_left_bar_color": "#f1f1f1",
        "fish_right_bar_color": "#ffffff",
        "fish_target_line_tolerance": 0,
        "fish_arrow_tolerance": 0,
        "fish_left_bar_tolerance": 0,
        "fish_right_bar_tolerance": 0,
        "fish_scan_fps": 150,
        "fish_lost_timeout": 1.0,
        "fish_bar_ratio_from_side": 0.5,
        "fish_kp": 0.93,
        "fish_kd": 0.07,
        "fish_pd_clamp": 1.0,
        "fish_line_scan_fps": 1000,
        "fish_line_lost_timeout": 1.0,
        "fish_line_bar_ratio": 0.45,
        "fish_line_min_density": 0.8,
        "fish_line_kp": 0.93,
        "fish_line_kd": 0.07,
        "fish_line_pd_clamp": 1.0,
        "fish_min_hold_ms": 25,
        "fish_hysteresis_px": 2.0,
        # Discord
        "discord_enabled": False,
        "webhook_url": "",
        "discord_message_style": "Screenshot",
        "loops_screenshot": "10",
        "loops_text": "10",
        "rod_types": list(DEFAULT_ROD_TYPES),
        "auto_equip_rod_on_start": True,
        # Auto Totem
        "auto_totem_enabled": False,
        "auto_totem_mode": "Hotbar",
        "auto_totem_hotbar_slot": "3",
        "auto_totem_search_name": "Sundial Totem",
        "auto_totem_inventory_key": "g",
        "auto_totem_search_box_pos": None,
        "auto_totem_first_item_pos": None,
        "auto_totem_trigger_mode": "Timer",
        "auto_totem_interval_seconds": 65,
        "auto_totem_every_catches": 8,
        "auto_totem_use_delay": 1.0,
        "auto_totem_click_count": 2,
        "auto_totem_humanize": True,
        # Auto Aquarium
        "auto_aquarium_enabled": False,
        "auto_aquarium_press_inventory_first": False,
        "auto_aquarium_inventory_key": "g",
        "auto_aquarium_open_pos": None,
        "auto_aquarium_claim_pos": None,
        "auto_aquarium_food_pos": None,
        "auto_aquarium_food_pos_2": None,
        "auto_aquarium_food_clicks": 3,
        "auto_aquarium_slide_enabled": False,
        "auto_aquarium_slide_start_pos": None,
        "auto_aquarium_slide_end_pos": None,
        "auto_aquarium_slide_steps": 3,
        "auto_aquarium_slide_back": True,
        "auto_aquarium_close_pos": None,
        "auto_aquarium_trigger_mode": "Timer",
        "auto_aquarium_interval_minutes": 60,
        "auto_aquarium_every_catches": 50,
        "auto_aquarium_step_delay": 0.8,
    }

    for rod, spec in PRESET_ROD_COLORS.items():
        settings[f"fish_target_line_color_{rod}"] = spec["target_line"]
        settings[f"fish_arrow_color_{rod}"] = spec["arrow"]
        settings[f"fish_left_bar_color_{rod}"] = spec["left_bar"]
        settings[f"fish_right_bar_color_{rod}"] = spec["right_bar"]
        settings[f"fish_target_line_tolerance_{rod}"] = spec["tol_target"]
        settings[f"fish_arrow_tolerance_{rod}"] = spec["tol_arrow"]
        settings[f"fish_left_bar_tolerance_{rod}"] = spec["tol_left"]
        settings[f"fish_right_bar_tolerance_{rod}"] = spec["tol_right"]

    return {
        "settings": settings,
        "global_gui_settings": {
            "Always On Top": False,
            "Auto Minimize GUI": False,
            "Show Perfect Cast Overlay": True,
            "Show Fishing Overlay": True,
            "Show Status Overlay": True,
        },
        "hotkeys": {
            "Start/Stop": "F1",
            "Change Area": "F2",
            "Exit": "F3",
        },
        "fish_box": {"x1": 573, "y1": 911, "x2": 1347, "y2": 941},
        "shake_box": {"x1": 177, "y1": 170, "x2": 1824, "y2": 844},
        "bottom_button_states": {
            "Misc": True,
            "Cast": True,
            "Shake": True,
            "Fish": True,
        },
    }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def get_asset_path(filename: str) -> Path:
    """Resolve an asset path in PyInstaller bundle (_MEIPASS) or source workspace."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        meipass = Path(getattr(sys, "_MEIPASS")) / "assets" / filename
        if meipass.exists():
            return meipass
    return Path(__file__).resolve().parent.parent / "assets" / filename


class ConfigManager:
    """Loads and saves Base64-encoded JSON Config.dat with full schema defaults."""

    def __init__(self, config_path: Path | None = None, import_legacy: bool = True) -> None:
        if config_path is None:
            if getattr(sys, "frozen", False):
                config_path = Path(sys.executable).resolve().parent / "Config.dat"
            else:
                config_path = Path(__file__).resolve().parent.parent / "Config.dat"
        self.config_path = Path(config_path)
        self.import_legacy = import_legacy
        self.data: dict[str, Any] = build_default_config()

    def load(self) -> dict[str, Any]:
        defaults = build_default_config()
        source = self.config_path
        if not source.exists() and self.import_legacy and LEGACY_CONFIG_PATH.exists():
            source = LEGACY_CONFIG_PATH

        if source.exists():
            try:
                raw_b64 = source.read_bytes().strip()
                parsed = json.loads(base64.b64decode(raw_b64).decode("utf-8"))
                if isinstance(parsed, dict):
                    self.data = _deep_merge(defaults, parsed)
                    # Persist migrated copy to workspace Config.dat if we read from legacy
                    if source != self.config_path:
                        self.save()
                    return self.data
            except Exception:
                pass

        self.data = defaults
        return self.data

    def save(self) -> None:
        payload = json.dumps(self.data, indent=2).encode("utf-8")
        encoded = base64.b64encode(payload)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_bytes(encoded)

    @property
    def settings(self) -> dict[str, Any]:
        return self.data["settings"]

    @property
    def gui_settings(self) -> dict[str, Any]:
        return self.data["global_gui_settings"]

    @property
    def hotkeys(self) -> dict[str, str]:
        return self.data["hotkeys"]

    @property
    def block_states(self) -> dict[str, bool]:
        return self.data["bottom_button_states"]

    def get_rod_setting(self, key: str, rod_type: str | None = None, default: Any = None) -> Any:
        rod = rod_type or self.settings.get("fish_rod_type", "Default")
        rod_key = f"{key}_{rod}"
        if rod_key in self.settings:
            return self.settings[rod_key]
        return self.settings.get(key, default)

    def set_rod_setting(self, key: str, value: Any, rod_type: str | None = None) -> None:
        rod = rod_type or self.settings.get("fish_rod_type", "Default")
        self.settings[f"{key}_{rod}"] = value
