"""Global keyboard hotkey manager using the keyboard package."""

from __future__ import annotations

import threading
import time
from typing import Callable

import keyboard


class HotkeyManager:
    """Binds Start/Stop, Change Area, and Exit global hotkeys safely."""

    AVAILABLE_KEYS = [
        "F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10", "F11", "F12",
        "Insert", "Delete", "Home", "End", "Page Up", "Page Down",
        "1", "2", "3", "4", "5", "6", "7", "8", "9", "0",
    ]

    def __init__(self, callbacks: dict[str, Callable[[], None]]) -> None:
        self.callbacks = callbacks
        self.bindings: dict[str, str] = {}
        self._hooks: dict[str, object] = {}
        self._last_trigger: dict[str, float] = {}

    def initialize(self, hotkeys: dict[str, str]) -> None:
        self.unhook_all()
        for option_name, key_name in hotkeys.items():
            if option_name in self.callbacks and key_name:
                self._bind_key(option_name, key_name)

    def unhook_all(self) -> None:
        for hook in list(self._hooks.values()):
            try:
                keyboard.unhook(hook)
            except Exception:
                pass
        self._hooks.clear()
        self.bindings.clear()

    def _bind_key(self, option_name: str, key_name: str) -> None:
        cb = self.callbacks.get(option_name)
        if not cb:
            return
        normalized = key_name.lower()

        def _handler(event: keyboard.KeyboardEvent) -> None:
            if event.event_type == keyboard.KEY_DOWN:
                now = time.monotonic()
                if now - self._last_trigger.get(option_name, 0.0) < 0.3:
                    return
                self._last_trigger[option_name] = now
                threading.Thread(target=cb, daemon=True).start()

        try:
            hook = keyboard.hook_key(normalized, _handler, suppress=False)
            self._hooks[option_name] = hook
            self.bindings[option_name] = key_name
        except Exception:
            pass

    def update_hotkey(self, option_name: str, new_key: str) -> None:
        old = self._hooks.pop(option_name, None)
        if old is not None:
            try:
                keyboard.unhook(old)
            except Exception:
                pass
        self._bind_key(option_name, new_key)
