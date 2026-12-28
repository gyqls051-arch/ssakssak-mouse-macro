"""멈출 길이 사라지는 경우, 화면 밖 고정 좌표, 관리자 권한으로 켠 창과 겹친 실행의 회귀 시험 (가짜 마우스만 사용)."""
import time
from types import SimpleNamespace

import pytest

import app as macro_app
import single_instance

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


def test_time_limit_notice_does_not_hide_how_to_stop_without_f10(make_window, monkeypatch):
    """두 안내가 함께 필요한 실행에서 뒤의 안내가 멈추는 방법을 덮으면 안 된다."""
    win = make_window()
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    monkeypatch.setattr(win, "_check_hotkey_listener_health", lambda: False)
    monkeypatch.setattr(win, "_worker_interval", lambda *a, **k: None)
    win._hotkeys_enabled, win._hotkey_available = True, False
    win._on_coord_locked(960, 540)
    win.tabs.setCurrentIndex(2)
    win.interval_unit.setCurrentIndex(1)
    win.interval_val.setValue(60)
    win.radio_finite.setChecked(True)
    win.click_count.setValue(100)
    win.stop_on_move_cb.setChecked(False)
    assert win._on_start() is True
    assert not win.feedback_banner.isHidden()
    assert win.feedback_title_lbl.text() == "이번 실행은 커서를 크게 움직이면 멈춰요"
    body = win.feedback_body_lbl.text()
    assert "커서 이동 정지를 켰어요" in body
    assert "60분이 지나면 횟수를 다 채우지 못하고 멈춰요" in body and "100회 중 약 60회" in body


def test_fixed_repeat_keeps_the_move_setting_while_f10_works(make_window, monkeypatch):
    win = make_window()
    win._hotkey_available = True
    _fixed_repeat(win, monkeypatch)
    _wait_for_click(win)
    try:
        assert not _push_cursor(win, 0.4)
    finally:
        win._request_stop()


@pytest.mark.parametrize("mode", [0, 1, 2])
def test_start_is_refused_when_the_fixed_point_is_on_a_removed_monitor(make_window, monkeypatch, mode):
    win = make_window()
    screens = [(-1920, 0, 1920, 1080), (0, 0, 1920, 1080)]
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(screens))
    alerts = []
    monkeypatch.setattr(win, "_alert_window", lambda: alerts.append(1))
    win._on_coord_locked(-900, 400)
    win.tabs.setCurrentIndex(mode)
    win.interval_unit.setCurrentIndex(1)
    win.interval_val.setValue(60)
    assert win._on_start() is True  # 왼쪽(음수 좌표) 모니터가 있을 때는 시작한다
    win._on_stop()
    win.macro_thread.join(timeout=1.0)

    del screens[0]
    assert win._on_start() is False
    assert "화면 밖" in win.feedback_title_lbl.text()
    assert len(alerts) == (1 if mode == 1 else 0)
    assert win.locked_coords == (-900, 400)  # 모니터를 다시 꽂으면 그대로 쓸 수 있다


@pytest.mark.parametrize("err, blocked", [(5, True), (183, True), (8, False)])
def test_second_copy_is_blocked_even_when_the_first_runs_as_administrator(qapp, monkeypatch, err, blocked):
    """관리자 권한으로 켠 창의 뮤텍스는 열 수 없어 핸들 없이 ERROR_ACCESS_DENIED(5)만 돌아온다."""
    handle = 1 if err == single_instance.ERROR_ALREADY_EXISTS else None
    kernel32 = SimpleNamespace(CreateMutexW=lambda *_a: handle, CloseHandle=lambda _h: 1)
    monkeypatch.setattr(single_instance, "IS_WINDOWS", True)
    monkeypatch.setattr(single_instance, "_kernel32", kernel32)
    monkeypatch.setattr(single_instance, "ctypes", SimpleNamespace(get_last_error=lambda: err), raising=False)
    server = single_instance.InstanceServer(lambda _m: None, server_name=f"ssak_macro_admin_{time.time_ns()}")
    try:
        assert server.already_locked is blocked
        assert server.locked_by_admin is (err == single_instance.ERROR_ACCESS_DENIED)
    finally:
        server.close()


def test_cursor_pushed_after_the_last_check_is_not_clicked_there(make_window, monkeypatch):
    """마지막 창 검사와 누름 사이에 커서를 밀면 그 자리를 누르지 않고, 고정 좌표로 다시 맞춰 한 번만 누른다."""
    win = make_window()
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    checks = []

    def own_window(x, y):
        checks.append((x, y))
        if len(checks) == 3:  # 옮기기 전 1번 + 옮긴 뒤 2번. 검사가 끝난 바로 그때 커서를 민다.
            win.mouse.position = (1000, 565)
        return False

    monkeypatch.setattr(win, "_is_own_window_at", own_window)
    win.macro_stop.clear()

    assert win._perform_click("왼쪽 클릭", 960, 540) == "clicked"
    assert [c[2] for c in win.mouse.clicks] == [(960, 540)]


@pytest.mark.parametrize("push_at", [4, 6])  # 두 번째 클릭에서 커서를 옮기기 전(4)과 누르기 직전(6)
def test_push_while_the_next_click_is_being_prepared_stops_the_repeat(make_window, monkeypatch, push_at):
    """클릭을 준비하는 사이에 민 커서를 고정 좌표로 끌어와 계속하지 않고 바로 멈춘다."""
    win = make_window()
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    checks = []

    def own_window(x, y):
        checks.append((x, y))
        if len(checks) == push_at:
            win.mouse.position = (1000, 565)
        return False

    monkeypatch.setattr(win, "_is_own_window_at", own_window)

    win._worker_interval(20, 5, "왼쪽 클릭", 960, 540, False, tuple(SCREEN), stop_on_move=True)

    assert [c[2] for c in win.mouse.clicks] == [(960, 540)]
    assert win.macro_stop.is_set()
    assert win.mouse.position == (1000, 565)
