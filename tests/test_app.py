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

from konvert import engine
from konvert.app import context_menu, formats, settings_window, updates, windows, window as window_module
from konvert.app.instant import InstantConvert
from konvert.app.preferences import Preferences
from konvert.app.settings_window import SettingsWindow
from konvert.app.window import Window
from konvert.converters import office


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
def instant_hotkey():
    result = windows.Hotkey(lambda: None, 1)
    yield result
    result.release()


@pytest.fixture
def settings(preferences, hotkey, instant_hotkey, monkeypatch):
    # Never touch this PC's real right-click menu, sign-in list or Word, and never go online.
    state = {"menu": False, "sign_in": False, "word": False, "checks": 0}
    monkeypatch.setattr(office, "word_can_open_pdfs", lambda: True)
    monkeypatch.setattr(office, "word_opens_pdfs", lambda: state["word"])
    monkeypatch.setattr(office, "let_word_open_pdfs", lambda on: state.update(word=on))
    monkeypatch.setattr(updates.Updates, "check", lambda self: state.update(checks=state["checks"] + 1))
    monkeypatch.setattr(context_menu, "installed", lambda: state["menu"])
    monkeypatch.setattr(context_menu, "install", lambda: state.update(menu=True))
    monkeypatch.setattr(context_menu, "remove", lambda: state.update(menu=False))
    monkeypatch.setattr(windows, "starts_at_sign_in", lambda: state["sign_in"])
    monkeypatch.setattr(windows, "start_at_sign_in", lambda on, command: state.update(sign_in=on))
    result = SettingsWindow(
        preferences, {"hotkey": hotkey, "instant_hotkey": instant_hotkey}, updates.Updates(), QIcon()
    )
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
    settings.recorders["hotkey"].setChecked(True)
    assert not hotkey.active, "the old shortcut must not fire while recording"
    press(settings.recorders["hotkey"], Qt.Key.Key_C, 0x43, CTRL)
    assert "Hold two" in settings.recorder_rows["hotkey"].detail.text() and settings.recorders["hotkey"].isChecked()
    # Shift changes what Qt calls the key, so this also checks "1" isn't saved as "!".
    press(settings.recorders["hotkey"], Qt.Key.Key_Exclam, 0x31, CTRL, ALT, SHIFT)
    assert preferences["hotkey"] == "Ctrl+Alt+Shift+1" and hotkey.active
    settings.recorders["hotkey"].setChecked(True)
    press(settings.recorders["hotkey"], Qt.Key.Key_Escape, 0x1B)
    assert preferences["hotkey"] == "Ctrl+Alt+Shift+1" and hotkey.active


def test_shortcut_taken_by_another_app_keeps_the_old_one(settings, preferences, hotkey):
    settings._recorded("hotkey", "Ctrl+Alt+Shift+F10")
    other = windows.ctypes.windll.user32
    assert other.RegisterHotKey(None, 99, 7, windows.KEYS["F11"])
    try:
        settings._recorded("hotkey", "Ctrl+Alt+Shift+F11")
        assert "already uses" in settings.recorder_rows["hotkey"].detail.text()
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
    settings.pdf_to_word.click()
    assert settings.state == {"menu": True, "sign_in": True, "word": True, "checks": 0}
    preferences["quality"] = "best"
    settings.reset_button.click()
    assert preferences["quality"] == "best"
    settings.reset_button.click()
    assert preferences["quality"] == "balanced"
    assert settings.state == {"menu": False, "sign_in": False, "word": False, "checks": 0}
    assert not settings.menu_entry.isChecked()


def test_every_page_opens(settings):
    for page in SettingsWindow.PAGES:
        settings.show_page(page)
        assert settings.stack.currentIndex() == SettingsWindow.PAGES.index(page)
    settings.hide()


def test_every_format_is_described():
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


def test_uninstalling_undoes_every_windows_change(monkeypatch, preferences):
    from konvert.app import launch

    done = []
    monkeypatch.setattr(launch, "send", lambda message: done.append(message))
    monkeypatch.setattr(context_menu, "remove", lambda: done.append("menu"))
    monkeypatch.setattr(windows, "start_at_sign_in", lambda on, _: done.append(("sign in", on)))
    monkeypatch.setattr(office, "let_word_open_pdfs", lambda on: done.append(("word", on)))
    monkeypatch.setattr("konvert.app.preferences.Preferences", lambda: preferences)
    monkeypatch.setattr(sys, "argv", ["konvert-app", "--clean-up"])
    assert launch.main() == 0
    assert done == [[launch.QUIT], "menu", ("sign in", False)], "Word was never changed, so leave it alone"
    preferences["pdf_to_word"] = True
    assert launch.main() == 0
    assert done[-1] == ("word", False)


def wait_for(app, ready, seconds=15):
    deadline = time.time() + seconds
    while not ready():
        assert time.time() < deadline, "it never happened"
        app.processEvents()
        time.sleep(0.01)


def test_the_two_shortcuts_cannot_be_the_same(settings, preferences):
    settings._recorded("instant_hotkey", preferences["hotkey"])
    assert "other shortcut" in settings.recorder_rows["instant_hotkey"].detail.text()
    assert preferences["instant_hotkey"] == "Ctrl+Alt+Shift+K"


def test_default_shortcuts_come_back_together(settings, preferences, hotkey, instant_hotkey):
    settings._recorded("hotkey", "Ctrl+Alt+Shift+F7")
    settings._recorded("instant_hotkey", "Ctrl+Alt+Shift+F8")
    assert hotkey.active and instant_hotkey.active and settings.default_shortcuts.isEnabled()
    settings.default_shortcuts.click()
    assert (preferences["hotkey"], preferences["instant_hotkey"]) == ("Ctrl+Alt+K", "Ctrl+Alt+Shift+K")
    assert not settings.default_shortcuts.isEnabled()


def test_cancelling_keeps_finished_files(app, window, tmp_path, monkeypatch):
    real = engine.convert

    def convert(path, *rest):
        if path.name == "b.png":
            window.cancel_button.click()
            wait = engine.cancelling.get()
            assert wait.wait(5)
        return real(path, *rest)

    monkeypatch.setattr(engine, "convert", convert)
    window.add_files([picture(tmp_path, name) for name in ("a.png", "b.png", "c.png")])
    choose(window, "jpg")
    window.action.click()
    assert not window.cancel_button.isHidden()
    finish(app, window)
    assert [row.state for row in window.rows] == ["done", "stopped", "stopped"]
    assert window.title.text() == "Cancelled" and window.cancel_button.isHidden()
    assert sorted(p.name for p in tmp_path.glob("*.jpg")) == ["a.jpg"]


def test_instant_convert_repeats_the_last_choice_for_each_kind(app, preferences, tmp_path):
    instant = InstantConvert(preferences)
    messages, results = [], []
    instant.message.connect(lambda *message: messages.append(message))
    instant.finished.connect(results.append)
    photo, drawing = picture(tmp_path, "photo.png"), picture(tmp_path, "drawing.bmp")
    assert not instant.convert([photo]), "nothing to repeat yet"
    preferences.remember_target("png", "jpg")
    assert not instant.convert([photo, drawing]), "one kind is still unknown"
    preferences.remember_target("bmp", "webp")
    assert instant.convert([photo, drawing]) and instant.convert([photo]), "the second one waits its turn"
    wait_for(app, lambda: len(results) == 2)
    assert [path.name for path in results[0]] == ["photo.jpg", "drawing.webp"]
    assert [path.name for path in results[1]] == ["photo (1).jpg"]
    assert messages == [("2 files converted", "photo.jpg and 1 more"), ("Converted", "photo (1).jpg")]


def test_instant_convert_explains_failures(app, preferences, tmp_path):
    instant = InstantConvert(preferences)
    messages = []
    instant.message.connect(lambda *message: messages.append(message))
    broken = tmp_path / "broken.png"
    broken.write_bytes(b"nonsense")
    preferences.remember_target("png", "jpg")
    assert instant.convert([broken])
    wait_for(app, lambda: messages)
    assert messages[0][0] == "Couldn't convert" and messages[0][1]


def test_versions_are_compared_as_numbers():
    assert updates.is_newer("v0.10.0", "0.9.1") and updates.is_newer("1.0", "0.9")
    for version in ("0.2.0", "0.2", "0.1.9", "nonsense", "0.3.0-beta"):
        assert not updates.is_newer(version, "0.2.0")


def test_only_this_projects_releases_are_trusted():
    page = f"{updates.PROJECT}/releases/tag/v9.0.0"

    def answer(url):
        return updates.read_release(b'{"tag_name": "v9.0.0", "html_url": "%s"}' % url.encode())

    assert answer(page) == ("9.0.0", page)
    for bad in ("https://example.com/TalhaKhattakk/konvert/releases/x", page.replace("https", "http"),
                "https://github.com/someone/else/releases/x", updates.PROJECT + "/issues"):
        assert answer(bad) is None
    for bad in (b"", b"[]", b"{}", b'{"tag_name": null, "html_url": 3}'):
        assert updates.read_release(bad) is None


def test_nothing_goes_online_until_asked(settings, preferences):
    assert preferences["updates"] == "ask" and settings.state["checks"] == 0
    settings.updates.set_automatic(False)
    assert settings.state["checks"] == 0
    settings.update_button.click()
    assert settings.state["checks"] == 1 and not settings.update_button.isEnabled()
    settings.updates.found.emit("9.0.0", "https://example.invalid")
    settings.updates.finished.emit("Version 9.0.0 is available.")
    assert settings.update_button.text() == "Download" and settings.update_button.isEnabled()


def test_offers_take_the_tips_place(window):
    window.set_shortcut("Ctrl+Alt+K")
    answers = []
    window.make_offer("Tell you about new versions?", "Yes", answers.append)
    assert window.tip.isHidden() and not window.offer.isHidden()
    window.offer_no.click()
    assert answers == [False] and window.offer.isHidden() and not window.tip.isHidden()
