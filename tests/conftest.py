import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication

import app as macro_app


class FakeMouse:
    """실제 OS 마우스를 절대 건드리지 않는 테스트용 더미 컨트롤러."""

    def __init__(self, pos=(500, 500)):
        self._pos = pos
        self.clicks = []
        self.moves = []

    @property
    def position(self):
        return self._pos

    @position.setter
    def position(self, value):
        self._pos = (int(value[0]), int(value[1]))
        self.moves.append(self._pos)

    def click(self, button, count=1):
        self.clicks.append((button, count, self._pos))

    # 앱은 press/release로 나눠 누른다. 뗄 때 클릭 1회로 기록해 click()을 바꾼 하위 클래스도 그대로 동작한다.
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return None

    def press(self, button):
        pass

    def release(self, button):
        self.click(button, 1)


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture(autouse=True)
def isolated_config_dir(tmp_path, monkeypatch):
    """모든 테스트에서 사용자의 실제 설정 폴더를 절대 건드리지 않도록 임시 폴더로 격리한다."""
    cfg_dir = tmp_path / "macro_config"
    monkeypatch.setenv("SSAK_MACRO_CONFIG_DIR", str(cfg_dir))
    return cfg_dir


@pytest.fixture
def make_window(qapp, monkeypatch, isolated_config_dir):
    created = []
    monkeypatch.setattr(macro_app, "prevent_sleep", MagicMock())
    monkeypatch.setattr(macro_app, "allow_sleep", MagicMock())

    def _factory(**kwargs):
        mouse = kwargs.pop("mouse_controller", None) or FakeMouse()
        kwargs.setdefault("enable_hotkeys", False)
        kwargs.setdefault("check_updates", False)
        kwargs.setdefault("start_timers", False)
        kwargs.setdefault("interactive_dialogs", False)
        kwargs.setdefault("config_dir", isolated_config_dir)
        win = macro_app.MacroWindow(
            mouse_controller=mouse,
            **kwargs,
        )
        created.append(win)
        return win

    yield _factory

    for win in created:
        win._force_close = True
        win.macro_stop.set()
        if win.macro_thread and win.macro_thread.is_alive():
            win.macro_thread.join(timeout=0.5)
        win.close()
        win.deleteLater()
    qapp.processEvents()
    # processEvents()만으로는 deleteLater가 실행되지 않아 창이 쌓이고 시험이 점점 느려진다.
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
