import os
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("the app is Windows only", allow_module_level=True)

import winreg

from konvert.app import formats, windows


def test_shortcuts_need_two_modifiers_and_a_real_key():
    assert windows.parse_shortcut("Ctrl+Alt+K") == (3, 0x4B)
    assert windows.parse_shortcut("Ctrl+Shift+F9") == (6, 0x78)
    for bad in ("", "K", "Ctrl+C", "Ctrl+Ctrl+C", "Ctrl+Alt+", "Ctrl+Alt+Banana"):
        assert windows.parse_shortcut(bad) is None


def test_every_format_is_described():
    from konvert import engine

    for source in ("png", "pdf", "docx", "xlsx"):
        for target in engine.targets_for(f"a.{source}"):
            assert formats.describe(target, {source}), f"{source} to {target}"


def test_sign_in_entry_is_added_and_removed():
    key = rf"Software\KonvertRunTest{os.getpid()}"
    try:
        windows.start_at_sign_in(True, '"C:\\k.exe"', key)
        assert windows.starts_at_sign_in(key)
        windows.start_at_sign_in(False, "", key)
        assert not windows.starts_at_sign_in(key)
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
