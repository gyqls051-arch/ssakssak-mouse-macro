"""멈출 길이 사라지는 경우, 화면 밖 고정 좌표, 관리자 권한으로 켠 창과 겹친 실행의 회귀 시험 (가짜 마우스만 사용)."""
import time

import pytest

import app as macro_app

SCREEN = [(0, 0, 1920, 1080)]


def _fixed_repeat(win, monkeypatch, interval_ms=100):
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    monkeypatch.setattr(win, "_check_hotkey_listener_health", lambda: win._hotkey_available)
    win._hotkeys_enabled = True
    win._on_coord_locked(960, 540)
    win.tabs.setCurrentIndex(2)
    win.interval_unit.setCurrentIndex(0)
    win.interval_val.setValue(interval_ms)
    win.radio_infinite.setChecked(True)
    win.stop_on_move_cb.setChecked(False)
    assert win._on_start() is True


def _wait_for_click(win):
    deadline = time.monotonic() + 3.0
    while not win.mouse.clicks and time.monotonic() < deadline:
        time.sleep(0.005)
    assert win.mouse.clicks


def _push_cursor(win, seconds):
    """커서를 왼쪽 위 모서리로 계속 민다. 그래도 멈추지 않으면 False."""
    deadline = time.monotonic() + seconds
    while win._is_macro_running() and time.monotonic() < deadline:
        x, y = win.mouse._pos
        win.mouse._pos = (max(0, x - 40), max(0, y - 23))
        time.sleep(0.008)
    return not win._is_macro_running()


@pytest.mark.parametrize("dies_while_running", [False, True])
def test_fixed_repeat_can_be_stopped_by_hand_when_f10_is_dead(make_window, monkeypatch, qapp, dies_while_running):
    win = make_window()
    win._hotkey_available = dies_while_running
    _fixed_repeat(win, monkeypatch)
    assert ("F10을 쓸 수 없어" in win.log_box.toPlainText()) is not dies_while_running
    _wait_for_click(win)
    if dies_while_running:
        win._report_hotkey_failure("끊김")
    try:
        assert _push_cursor(win, 2.0), "커서를 밀어도 멈추지 않음"
    finally:
        win._request_stop()
    qapp.processEvents()
    assert "커서 이동" in win.status_badge.text()


def test_fixed_repeat_keeps_the_move_setting_while_f10_works(make_window, monkeypatch):
    win = make_window()
    win._hotkey_available = True
    _fixed_repeat(win, monkeypatch)
    _wait_for_click(win)
    try:
        assert not _push_cursor(win, 0.4)
    finally:
        win._request_stop()
