import os
import sys
import time

import pytest
from PIL import Image

if sys.platform != "win32":
    pytest.skip("the app is Windows only", allow_module_level=True)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import winreg

from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QIcon, QKeyEvent
from PySide6.QtWidgets import QApplication

from konvert.app import context_menu, formats, settings_window, windows, window as window_module
from konvert.app.preferences import Preferences
from konvert.app.settings_window import SettingsWindow
from konvert.app.window import Window


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def preferences(app, tmp_path):
    return Preferences(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))


@pytest.fixture
def window(preferences):
    result = Window(preferences)
    yield result
    result.deleteLater()


def picture(folder, name):
    path = folder / name
    Image.new("RGB", (40, 30), "teal").save(path)
    return path


def finish(app, window):
    deadline = time.time() + 15
    while window.state != "done":
        assert time.time() < deadline, "the conversion never finished"
        app.processEvents()
        time.sleep(0.01)


def choose(window, target):
    next(c for c in window.chip_group.buttons() if c.format == target).click()


def test_convert_from_start_to_finish(app, window, tmp_path):
    window.add_files([picture(tmp_path, "a.png")])
    assert window.state == "ready" and window.title.text() == "1 file"
    choose(window, "jpg")
    assert window.action.text() == "Convert to JPG"
    window.action.click()
    finish(app, window)
    assert (tmp_path / "a.jpg").exists() and window.title.text() == "Done"
    window.clear()
    window.add_files([picture(tmp_path, "b.png")])
    assert window.target == "jpg", "the last choice should be remembered"


def test_mixed_photos_skip_the_ones_already_right(app, window, tmp_path):
    window.add_files([picture(tmp_path, "a.png"), picture(tmp_path, "b.jpg")])
    choose(window, "jpg")
    window.action.click()
    finish(app, window)
    assert sorted(p.name for p in tmp_path.glob("*.jpg")) == ["a.jpg", "b.jpg"]
    assert window.title.text() == "Done"


def test_combine(app, window, tmp_path):
    window.add_files([picture(tmp_path, "a.png"), picture(tmp_path, "b.png")])
    choose(window, "webp")
    assert window.combine.isHidden()
    choose(window, "pdf")
    assert not window.combine.isHidden()
    window.combine.setChecked(True)
    window.action.click()
    finish(app, window)
    assert [p.name for p in tmp_path.glob("*.pdf")] == ["a + 1 more.pdf"]


def test_failure_can_be_retried(app, window, tmp_path):
    path = tmp_path / "bad.png"
    path.write_bytes(b"no")
    window.add_files([path])
    window.action.click()
    finish(app, window)
    assert window.title.text() == "Couldn't convert"
    window.action.click()
    assert window.state == "ready"


def test_unsupported_files_are_explained(window, tmp_path):
    archive = tmp_path / "x.zip"
    archive.write_bytes(b"")
    window.add_files([archive])
    assert window.state == "empty" and "ZIP" in window.drop_zone.problem
    window.add_files([archive, picture(tmp_path, "a.png")])
    assert len(window.rows) == 1 and "ZIP" in window.notice.text()


def test_files_are_listed_in_explorer_order(window, tmp_path):
    names = ["Photo 10.png", "photo 2.png", "Photo 1.png", "3.png"]
    window.receive([picture(tmp_path, name) for name in names[:2]])
    window.receive([picture(tmp_path, name) for name in names[2:]])
    expected = ["3.png", "Photo 1.png", "photo 2.png", "Photo 10.png"]
    assert [row.path.name for row in window.rows] == expected
    assert [window.list_layout.itemAt(i).widget().path.name for i in range(4)] == expected


def test_new_selection_replaces_the_old_one(window, tmp_path, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(window_module.time, "monotonic", lambda: clock[0])
    a, b, c = (picture(tmp_path, f"{n}.png") for n in "abc")
    window.receive([a])
    clock[0] += 0.3
    window.receive([b])
    assert len(window.rows) == 2
    clock[0] += 10
    window.receive([c])
    assert [row.path for row in window.rows] == [c]


def test_context_menu_is_added_and_fully_removed():
    base = rf"Software\KonvertTest{os.getpid()}"
    try:
        assert not context_menu.installed(base)
        context_menu.install(base)
        assert context_menu.installed(base)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{base}\.pdf\shell\Konvert\command") as key:
            assert winreg.QueryValue(key, None).endswith('"%1"')
        context_menu.remove(base)
        assert not context_menu.installed(base)
        with pytest.raises(FileNotFoundError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{base}\.pdf\shell\Konvert")
    finally:
        for extension in context_menu._extensions(base):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{base}\{extension}\shell")
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{base}\{extension}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, base)


# --- Settings -----------------------------------------------------------------


@pytest.fixture
def hotkey():
    result = windows.Hotkey(lambda: None)
    yield result
    result.release()


@pytest.fixture
def settings(preferences, hotkey, monkeypatch):
    # Never touch this PC's real right-click menu or sign-in list.
    state = {"menu": False, "sign_in": False}
    monkeypatch.setattr(context_menu, "installed", lambda: state["menu"])
    monkeypatch.setattr(context_menu, "install", lambda: state.update(menu=True))
    monkeypatch.setattr(context_menu, "remove", lambda: state.update(menu=False))
    monkeypatch.setattr(windows, "starts_at_sign_in", lambda: state["sign_in"])
    monkeypatch.setattr(windows, "start_at_sign_in", lambda on, command: state.update(sign_in=on))
    result = SettingsWindow(preferences, hotkey, QIcon())
    result.state = state
    yield result
    result.deleteLater()


def press(recorder, key, code, *modifiers):
    held = Qt.KeyboardModifier.NoModifier
    for modifier in modifiers:
        held |= modifier
    recorder.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, held, 0, code, 0))


CTRL, ALT, SHIFT = (
    Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier, Qt.KeyboardModifier.ShiftModifier,
)


def test_shortcuts_need_two_modifiers_and_a_real_key():
    assert windows.parse_shortcut("Ctrl+Alt+K") == (3, 0x4B)
    assert windows.parse_shortcut("Ctrl+Shift+F9") == (6, 0x78)
    for bad in ("", "K", "Ctrl+C", "Ctrl+Ctrl+C", "Ctrl+Alt+", "Ctrl+Alt+Banana"):
        assert windows.parse_shortcut(bad) is None


def test_recording_a_new_shortcut(settings, preferences, hotkey):
    settings.recorder.setChecked(True)
    assert not hotkey.active, "the old shortcut must not fire while recording"
    press(settings.recorder, Qt.Key.Key_C, 0x43, CTRL)
    assert "Hold two" in settings.recorder_row.detail.text() and settings.recorder.isChecked()
    # Shift changes what Qt calls the key, so this also checks "1" isn't saved as "!".
    press(settings.recorder, Qt.Key.Key_Exclam, 0x31, CTRL, ALT, SHIFT)
    assert preferences["hotkey"] == "Ctrl+Alt+Shift+1" and hotkey.active
    settings.recorder.setChecked(True)
    press(settings.recorder, Qt.Key.Key_Escape, 0x1B)
    assert preferences["hotkey"] == "Ctrl+Alt+Shift+1" and hotkey.active


def test_shortcut_taken_by_another_app_keeps_the_old_one(settings, preferences, hotkey):
    settings._recorded("Ctrl+Alt+Shift+F10")
    other = windows.ctypes.windll.user32
    assert other.RegisterHotKey(None, 99, 7, windows.KEYS["F11"])
    try:
        settings._recorded("Ctrl+Alt+Shift+F11")
        assert "already uses" in settings.recorder_row.detail.text()
        assert preferences["hotkey"] == "Ctrl+Alt+Shift+F10" and hotkey.active
    finally:
        other.UnregisterHotKey(None, 99)


def test_saving_to_one_folder(app, window, preferences, tmp_path):
    preferences["folder"], preferences["save_to_folder"] = str(tmp_path / "out"), True
    assert window.place.text() == "Saves in out"
    window.add_files([picture(tmp_path, "a.png")])
    choose(window, "jpg")
    window.action.click()
    finish(app, window)
    assert (tmp_path / "out" / "a.jpg").exists() and not (tmp_path / "a.jpg").exists()


def test_quality_reaches_the_converter(app, window, preferences, tmp_path):
    sizes = {}
    for quality in ("small", "best"):
        path = tmp_path / f"{quality}.png"
        Image.effect_noise((300, 300), 80).save(path)
        preferences["quality"] = quality
        window.add_files([path])
        choose(window, "jpg")
        window.action.click()
        finish(app, window)
        sizes[quality] = path.with_suffix(".jpg").stat().st_size
    assert sizes["best"] > sizes["small"] * 1.3


def test_choosing_one_folder_can_be_cancelled(settings, preferences, monkeypatch, tmp_path):
    answers = iter(["", str(tmp_path)])
    monkeypatch.setattr(settings_window.QFileDialog, "getExistingDirectory", lambda *_: next(answers))
    settings._pick_place("folder")
    assert preferences.output_folder is None
    settings._pick_place("folder")
    assert preferences.output_folder == tmp_path


def test_reset_asks_first_then_restores_everything(settings, preferences):
    settings.menu_entry.click()
    settings.sign_in.click()
    assert settings.state == {"menu": True, "sign_in": True}
    preferences["quality"] = "best"
    settings.reset_button.click()
    assert preferences["quality"] == "best"
    settings.reset_button.click()
    assert preferences["quality"] == "balanced"
    assert settings.state == {"menu": False, "sign_in": False}
    assert not settings.menu_entry.isChecked()


def test_every_page_opens(settings):
    for page in SettingsWindow.PAGES:
        settings.show_page(page)
        assert settings.stack.currentIndex() == SettingsWindow.PAGES.index(page)
    settings.hide()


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


def test_uninstalling_undoes_every_windows_change(monkeypatch):
    from konvert.app import launch

    done = []
    monkeypatch.setattr(launch, "send", lambda message: done.append(message))
    monkeypatch.setattr(context_menu, "remove", lambda: done.append("menu"))
    monkeypatch.setattr(windows, "start_at_sign_in", lambda on, _: done.append(("sign in", on)))
    monkeypatch.setattr(sys, "argv", ["konvert-app", "--clean-up"])
    assert launch.main() == 0
    assert done == [[launch.QUIT], "menu", ("sign in", False)]
