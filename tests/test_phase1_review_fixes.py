"""82000b2..fcedfc4 변경을 다시 읽다가 찾은 두 문제의 회귀 시험 (가짜 마우스·가짜 시계만 사용)."""
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QRect

import app as macro_app
from conftest import FakeMouse

SCREEN = [(0, 0, 1920, 1080)]


def _fake_clock(monkeypatch, win):
    now = [1000.0]
    monkeypatch.setattr(macro_app, "_steady_now", lambda: now[0])
    monkeypatch.setattr(macro_app.time, "sleep", lambda s: now.__setitem__(0, now[0] + float(s)))

    def wait(timeout=None):
        now[0] += float(timeout or 0)
        return False

    monkeypatch.setattr(win.macro_stop, "wait", wait)
    win.macro_stop.clear()
    return now


def test_moving_the_mouse_for_long_does_not_stop_a_run_with_move_stop_turned_off(make_window, monkeypatch):
    """커서 이동 중지를 껐다면 8초 동안 마우스를 움직여도 멈추지 않고, 손을 떼면 이어서 누른다."""

    class ShakyMouse(FakeMouse):
        shaky_until = 0.0

        @property
        def position(self):
            x, y = self._pos
            return (x + 200, y) if self.clock[0] < self.shaky_until else (x, y)

        @position.setter
        def position(self, value):
            self._pos = (int(value[0]), int(value[1]))

    mouse = ShakyMouse()
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    blocked = MagicMock()
    monkeypatch.setattr(win, "_report_click_blocked", blocked)
    mouse.clock = _fake_clock(monkeypatch, win)
    mouse.shaky_until = mouse.clock[0] + 8.0

    win._worker_interval(100, 3, "왼쪽 클릭", 700, 400, False, tuple(SCREEN), stop_on_move=False)

    blocked.assert_not_called()
    assert [c[2] for c in mouse.clicks] == [(700, 400)] * 3


@pytest.mark.parametrize("reason", ["moved", "own_window"])
def test_sleep_during_a_skipped_turn_still_stops_instead_of_clicking_late(make_window, monkeypatch, reason):
    """건너뛴 차례를 기다리는 사이 절전에서 돌아왔다면 이어서 누르지 않고 멈춘다."""
    mouse = FakeMouse()
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    now = _fake_clock(monkeypatch, win)
    real_click = win._perform_click
    turns = []

    def click(*args, **kwargs):
        turns.append(1)
        return reason if len(turns) == 1 else real_click(*args, **kwargs)

    def wait(timeout=None):
        now[0] += 60.0 if len(turns) == 1 else float(timeout or 0)
        return False

    monkeypatch.setattr(win, "_perform_click", click)
    monkeypatch.setattr(win.macro_stop, "wait", wait)
    blocked = MagicMock()
    monkeypatch.setattr(win, "_report_click_blocked", blocked)

    win._worker_interval(100, 3, "왼쪽 클릭", 700, 400, False, tuple(SCREEN), stop_on_move=False)

    assert mouse.clicks == []
    blocked.assert_called_once_with("late")


@pytest.mark.parametrize(
    "pos, moved",
    [((970, 100), True), ((100, 790), True), ((-600, 100), True), ((500, 100), False), ((-200, 100), False)],
)
def test_window_comes_back_when_only_a_sliver_is_left_on_screen(make_window, monkeypatch, qapp, pos, moved):
    """해상도가 줄어 제목 표시줄을 잡을 수 없게 되면 되돌리고, 잡을 수 있으면 사용자가 둔 자리를 지킨다."""

    class FakeScreen:
        @staticmethod
        def availableGeometry():
            return QRect(0, 0, 1000, 800)

    win = make_window()
    win.show()
    qapp.processEvents()
    win.resize(620, 680)
    win.move(*pos)
    qapp.processEvents()
    before = (win.x(), win.y())
    monkeypatch.setattr(win, "screen", lambda: FakeScreen())
    monkeypatch.setattr(win, "_available_screen_rects", lambda: [QRect(0, 0, 1000, 800)])

    win._on_screens_changed()
    qapp.processEvents()

    if moved:
        assert 0 <= win.x() and win.x() + win.width() <= 1000
        assert 0 <= win.y() and win.y() + win.height() <= 800
    else:
        assert (win.x(), win.y()) == before


def test_window_between_two_monitors_is_not_pulled_back(make_window, monkeypatch, qapp):
    """위아래 모니터 사이로 끄는 중이면 제목 표시줄이 위 모니터에 보이므로 건드리지 않는다."""

    class Lower:
        @staticmethod
        def availableGeometry():
            return QRect(0, 800, 1000, 800)

    win = make_window()
    win.show()
    win.resize(620, 680)
    win.move(100, 600)
    qapp.processEvents()
    before = (win.x(), win.y())
    monkeypatch.setattr(win, "screen", lambda: Lower())
    monkeypatch.setattr(win, "_available_screen_rects", lambda: [QRect(0, 0, 1000, 800), QRect(0, 800, 1000, 800)])
    win._on_screens_changed()
    assert (win.x(), win.y()) == before
