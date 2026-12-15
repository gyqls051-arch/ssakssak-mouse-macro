import threading
from unittest.mock import MagicMock

import pytest

import app as macro_app
from conftest import FakeMouse


def test_min_interval_ms_clamped(make_window, monkeypatch, qapp):
    win = make_window()
    win.tabs.setCurrentIndex(2)  # 반복 클릭
    win.interval_val.setValue(1)
    win.interval_unit.setCurrentIndex(0)  # 밀리초
    win.radio_finite.setChecked(True)
    win.click_count.setValue(2)

    captured = {}

    def fake_worker(interval_ms, max_clicks, click_type, tx, ty, corner_failsafe=False, screen_rects=()):
        captured["interval_ms"] = interval_ms
        captured["max_clicks"] = max_clicks

    monkeypatch.setattr(win, "_worker_interval", fake_worker)
    started = win._on_start()
    assert started is True
    win.macro_thread.join(timeout=1.0)
    qapp.processEvents()

    assert captured["interval_ms"] == macro_app.MIN_INTERVAL_MS
    assert captured["max_clicks"] == 2
    assert f"최소 {macro_app.MIN_INTERVAL_MS}ms" in win.log_box.toPlainText()


def test_max_total_clicks_stops_infinite_worker(make_window, monkeypatch, qapp):
    mouse = FakeMouse((400, 400))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(macro_app, "MAX_TOTAL_CLICKS", 3)
    monkeypatch.setattr(macro_app.time, "sleep", lambda _s: None)

    win.macro_stop.clear()
    win._worker_interval(10, -1, "왼쪽 클릭", None, None, corner_failsafe=False, screen_rects=())
    qapp.processEvents()

    assert len(mouse.clicks) == 3
    assert "안전 상한(3회)" in win.log_box.toPlainText()
    assert "완료" in win.status_badge.text()


def test_max_runtime_seconds_stops_infinite_worker(make_window, monkeypatch, qapp):
    mouse = FakeMouse((400, 400))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(macro_app, "MAX_RUNTIME_SECONDS", 5)
    monkeypatch.setattr(macro_app.time, "sleep", lambda _s: None)

    now = [1000.0]

    def fake_time():
        now[0] += 3.0
        return now[0]

    monkeypatch.setattr(macro_app.time, "time", fake_time)
    win.macro_stop.clear()
    win._worker_interval(10, -1, "왼쪽 클릭", None, None, corner_failsafe=False, screen_rects=())
    qapp.processEvents()

    assert len(mouse.clicks) < 5
    assert "최대 실행시간" in win.log_box.toPlainText()
    assert "완료" in win.status_badge.text()


def test_worker_join_timeout_race_rejects_new_start(make_window, qapp):
    win = make_window()

    class StuckThread:
        def __init__(self):
            self.join_calls = []

        def is_alive(self):
            return True

        def join(self, timeout=None):
            self.join_calls.append(timeout)

    stuck = StuckThread()
    win.macro_thread = stuck
    win._worker_join_timeout = 0.02

    started = win._on_start()
    qapp.processEvents()

    assert started is False
    assert stuck.join_calls == [0.02]
    assert win.macro_thread is stuck
    assert win.macro_stop.is_set() is True
    assert "이전 작업" in win.status_badge.text() or "중단 대기" in win.status_badge.text()
    assert "아직 종료되지 않아" in win.log_box.toPlainText()
    assert win.feedback_banner.isHidden() is False
    # 정리 시 StuckThread join 방지
    win.macro_thread = None


@pytest.mark.parametrize(
    "x,y,screens,expected",
    [
        # 단일 모니터 1920x1080 네 모서리 (margin=2)
        (0, 0, [(0, 0, 1920, 1080)], True),
        (2, 2, [(0, 0, 1920, 1080)], True),
        (1919, 0, [(0, 0, 1920, 1080)], True),
        (1917, 2, [(0, 0, 1920, 1080)], True),
        (0, 1079, [(0, 0, 1920, 1080)], True),
        (2, 1077, [(0, 0, 1920, 1080)], True),
        (1919, 1079, [(0, 0, 1920, 1080)], True),
        (1917, 1077, [(0, 0, 1920, 1080)], True),
        # OS 경계 1px 바깥 오프셋 보정
        (-1, -1, [(0, 0, 1920, 1080)], True),
        (1920, 1080, [(0, 0, 1920, 1080)], True),
        # 모서리 바로 바깥 / 가장자리 중앙 / 화면 중앙
        (3, 3, [(0, 0, 1920, 1080)], False),
        (3, 0, [(0, 0, 1920, 1080)], False),
        (0, 3, [(0, 0, 1920, 1080)], False),
        (960, 0, [(0, 0, 1920, 1080)], False),
        (0, 540, [(0, 0, 1920, 1080)], False),
        (960, 540, [(0, 0, 1920, 1080)], False),
        (-500, 500, [(0, 0, 1920, 1080)], False),
        # 듀얼 모니터 (좌측 음수 좌표)
        (-1920, 0, [(-1920, 0, 1920, 1080), (0, 0, 1920, 1080)], True),
        (-1918, 1078, [(-1920, 0, 1920, 1080), (0, 0, 1920, 1080)], True),
        (-1000, 500, [(-1920, 0, 1920, 1080), (0, 0, 1920, 1080)], False),
        # 빈 화면 정보
        (0, 0, [], False),
    ],
)
def test_corner_failsafe_geometry(x, y, screens, expected):
    assert macro_app.is_cursor_in_failsafe_corner(x, y, screens, margin=2) is expected


def test_worker_stops_immediately_on_corner_failsafe(make_window, qapp):
    mouse = FakeMouse((0, 0))
    win = make_window(mouse_controller=mouse)
    win.macro_stop.clear()
    win._failsafe_handled = False

    win._worker_interval(
        10,
        5,
        "왼쪽 클릭",
        None,
        None,
        corner_failsafe=True,
        screen_rects=((0, 0, 1920, 1080),),
    )
    qapp.processEvents()

    assert len(mouse.clicks) == 0
    assert win.macro_stop.is_set() is True
    assert "비상 정지" in win.status_badge.text()
    assert "모서리" in win.log_box.toPlainText()


def test_gui_cursor_timer_triggers_corner_failsafe(make_window, monkeypatch, qapp):
    mouse = FakeMouse((1919, 1079))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])

    class AliveStub:
        def is_alive(self):
            return True

        def join(self, timeout=None):
            pass

    win.macro_thread = AliveStub()
    win.corner_failsafe_cb.setChecked(True)
    win._failsafe_handled = False
    win.macro_stop.clear()

    win._update_cursor_pos()
    qapp.processEvents()

    assert win.macro_stop.is_set() is True
    assert "비상 정지" in win.status_badge.text()
    win.macro_thread = None


def test_start_refuses_locked_coord_inside_failsafe_corner(make_window, monkeypatch, qapp):
    win = make_window()
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])
    win._on_coord_locked(1, 1)
    win.corner_failsafe_cb.setChecked(True)

    started = win._on_start()
    qapp.processEvents()

    assert started is False
    assert win.feedback_banner.isHidden() is False
    assert "모서리" in win.feedback_title_lbl.text()


def test_sleep_prevention_and_release_mocked_windows_and_macos(monkeypatch):
    # Windows 경로 테스트 (ctypes mock)
    calls = []
    fake_ctypes = MagicMock()
    fake_ctypes.windll.kernel32.SetThreadExecutionState.side_effect = lambda flags: calls.append(flags)
    monkeypatch.setattr(macro_app, "IS_WINDOWS", True)
    monkeypatch.setattr(macro_app, "IS_MACOS", False)
    monkeypatch.setattr(macro_app, "ctypes", fake_ctypes, raising=False)

    macro_app.prevent_sleep()
    macro_app.allow_sleep()
    assert calls == [
        macro_app.ES_CONTINUOUS | macro_app.ES_SYSTEM_REQUIRED | macro_app.ES_DISPLAY_REQUIRED,
        macro_app.ES_CONTINUOUS,
    ]

    # macOS 경로 테스트 (subprocess.Popen mock)
    fake_proc = MagicMock()
    fake_proc.poll.return_value = None
    fake_popen = MagicMock(return_value=fake_proc)
    monkeypatch.setattr(macro_app, "IS_WINDOWS", False)
    monkeypatch.setattr(macro_app, "IS_MACOS", True)
    monkeypatch.setattr(macro_app, "_caffeinate_proc", None)
    monkeypatch.setattr(macro_app.subprocess, "Popen", fake_popen)

    macro_app.prevent_sleep()
    fake_popen.assert_called_once_with(["/usr/bin/caffeinate", "-dims"])
    macro_app.allow_sleep()
    fake_proc.terminate.assert_called_once()
    assert macro_app._caffeinate_proc is None


def test_window_releases_sleep_on_stop_worker_error_and_close(qapp, monkeypatch):
    prevent_mock = MagicMock()
    allow_mock = MagicMock()
    monkeypatch.setattr(macro_app, "prevent_sleep", prevent_mock)
    monkeypatch.setattr(macro_app, "allow_sleep", allow_mock)

    win = macro_app.MacroWindow(
        enable_hotkeys=False,
        check_updates=False,
        mouse_controller=FakeMouse(),
        start_timers=False,
        interactive_dialogs=False,
    )
    try:
        # 1) _on_stop 에서 단 한 번만 해제
        win._sleep_prevented = True
        win._on_stop()
        win._on_stop()
        assert allow_mock.call_count == 1
        assert win._sleep_prevented is False

        # 2) 워커 예외 발생 시 finally에서 release_sleep_signal 통해 해제
        allow_mock.reset_mock()
        win._sleep_prevented = True
        monkeypatch.setattr(win, "_perform_click", MagicMock(side_effect=RuntimeError("boom")))
        win._worker_countdown(0, "왼쪽 클릭", None, None)
        qapp.processEvents()
        assert allow_mock.call_count == 1
        assert win._sleep_prevented is False

        # 3) closeEvent 에서 해제
        allow_mock.reset_mock()
        win._sleep_prevented = True
        win._force_close = True
        win.close()
        assert allow_mock.call_count == 1
    finally:
        win.deleteLater()
        qapp.processEvents()
