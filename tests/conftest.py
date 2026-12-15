import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest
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


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def make_window(qapp, monkeypatch):
    created = []
    monkeypatch.setattr(macro_app, "prevent_sleep", MagicMock())
    monkeypatch.setattr(macro_app, "allow_sleep", MagicMock())

    def _factory(**kwargs):
        mouse = kwargs.pop("mouse_controller", None) or FakeMouse()
        win = macro_app.MacroWindow(
            enable_hotkeys=False,
            check_updates=False,
            mouse_controller=mouse,
            start_timers=False,
            interactive_dialogs=False,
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
