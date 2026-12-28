import ctypes
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QScrollArea
from pynput import keyboard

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

    def fake_worker(
        interval_ms,
        max_clicks,
        click_type,
        tx,
        ty,
        corner_failsafe=False,
        screen_rects=(),
        **kwargs,
    ):
        captured["interval_ms"] = interval_ms
        captured["max_clicks"] = max_clicks
        captured["stop_on_move"] = kwargs.get("stop_on_move")

    monkeypatch.setattr(win, "_worker_interval", fake_worker)
    started = win._on_start()
    assert started is True
    win.macro_thread.join(timeout=1.0)
    qapp.processEvents()

    assert captured["interval_ms"] == macro_app.MIN_INTERVAL_MS
    assert captured["max_clicks"] == 2
    assert captured["stop_on_move"] is True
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
        now[0] += 1.0
        return now[0]

    monkeypatch.setattr(macro_app, "_steady_now", fake_time)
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
    fake_popen.assert_called_once_with(["/usr/bin/caffeinate", "-dims", "-w", str(macro_app.os.getpid())])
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


# ─── B1: F9/F10 from non-Qt Python thread (pynput listener thread) ───

def test_b1_f9_and_f10_from_separate_python_thread_start_and_stop(make_window, monkeypatch, qapp):
    """pynput과 동일한 비-Qt Python 스레드에서 F9 시작 · F10 비상 정지가 실제로 동작해야 한다."""
    mouse = FakeMouse((500, 500))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])
    win.tabs.setCurrentIndex(0)  # 카운트다운
    win.delay_h.setValue(0)
    win.delay_m.setValue(0)
    win.delay_s.setValue(10)

    # 1) 별도 Python 스레드에서 F9 입력 -> QueuedConnection으로 메인 스레드 _on_start 실행
    t_f9 = threading.Thread(target=win._handle_hotkey_press, args=(keyboard.Key.f9,))
    t_f9.start()
    t_f9.join(timeout=1.0)
    QCoreApplication.processEvents()

    assert win._is_macro_running() is True
    assert win.macro_stop.is_set() is False
    assert win.panic_bar.isHidden() is False
    assert win.start_btn.isEnabled() is False

    # 2) 별도 Python 스레드에서 F10 입력 -> 이벤트 루프 전 즉시 macro_stop.set() + GUI 정지
    t_f10 = threading.Thread(target=win._handle_hotkey_press, args=(keyboard.Key.f10,))
    t_f10.start()
    t_f10.join(timeout=1.0)

    # Qt 이벤트 루프를 돌리기 전에 이미 stop_event가 세팅되어 있어야 한다.
    assert win.macro_stop.is_set() is True

    QCoreApplication.processEvents()
    win.macro_thread.join(timeout=1.5)
    QCoreApplication.processEvents()

    assert win._is_macro_running() is False
    assert "중단" in win.status_badge.text()
    assert win.panic_bar.isHidden() is True
    assert win.start_btn.isEnabled() is True
    assert "[HOTKEY] F9" in win.log_box.toPlainText()
    assert "[HOTKEY] F10" in win.log_box.toPlainText()


def test_b1_start_hotkey_listener_wires_callback_in_background_thread(make_window, monkeypatch, qapp):
    """_start_hotkey_listener()가 실제 리스너 콜백을 연결해 F8/F9/F10이 동작하는지 검증한다."""
    created_listeners = []

    class FakeListener:
        def __init__(self, on_press=None, on_release=None):
            self.on_press = on_press
            self.on_release = on_release
            self.daemon = False
            self._alive = False
            self.stopped = False
            created_listeners.append(self)

        def start(self):
            self._alive = True

        def is_alive(self):
            return self._alive

        def stop(self):
            self.stopped = True
            self._alive = False

        def emit_from_thread(self, key):
            t = threading.Thread(target=self.on_press, args=(key,))
            t.start()
            t.join(timeout=1.0)
            if self.on_release is not None:
                tr = threading.Thread(target=self.on_release, args=(key,))
                tr.start()
                tr.join(timeout=1.0)

    monkeypatch.setattr(macro_app.keyboard, "Listener", FakeListener)
    mouse = FakeMouse((640, 360))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])
    win.tabs.setCurrentIndex(0)
    win.delay_s.setValue(10)

    win._start_hotkey_listener()
    assert len(created_listeners) == 1
    listener = created_listeners[0]
    assert win.hotkey_banner.isHidden() is True

    # F8 좌표 고정
    listener.emit_from_thread(keyboard.Key.f8)
    QCoreApplication.processEvents()
    assert win.locked_coords == (640, 360)

    # F9 시작
    listener.emit_from_thread(keyboard.Key.f9)
    QCoreApplication.processEvents()
    assert win._is_macro_running() is True

    # F10 즉시 정지
    listener.emit_from_thread(keyboard.Key.f10)
    assert win.macro_stop.is_set() is True
    QCoreApplication.processEvents()
    win.macro_thread.join(timeout=1.5)
    QCoreApplication.processEvents()
    assert win._is_macro_running() is False


# ─── B2: Mixed DPI (100%/125%/150%/200%) & Left Negative Monitor Corner Failsafe ───

@pytest.mark.parametrize(
    "x,y,screens,expected",
    [
        # 2560x1440 @ 150% DPI 물리 픽셀 기준: 네 모서리는 True, 기존 Qt 논리 오탐 지점(1706,959 등)은 False
        (0, 0, [(0, 0, 2560, 1440)], True),
        (2559, 0, [(0, 0, 2560, 1440)], True),
        (0, 1439, [(0, 0, 2560, 1440)], True),
        (2559, 1439, [(0, 0, 2560, 1440)], True),
        (1706, 0, [(0, 0, 2560, 1440)], False),
        (0, 959, [(0, 0, 2560, 1440)], False),
        (1706, 959, [(0, 0, 2560, 1440)], False),
        # 1920x1080 @ 125% DPI: 물리 우하단 True, 논리 크기 위치(1535, 863) False
        (1919, 1079, [(0, 0, 1920, 1080)], True),
        (1535, 863, [(0, 0, 1920, 1080)], False),
        # 혼합 DPI: 좌 1920x1080(100%) + 우 4K 3840x2160(200%) 물리 좌표
        (1920, 0, [(0, 0, 1920, 1080), (1920, 0, 3840, 2160)], True),
        (5759, 0, [(0, 0, 1920, 1080), (1920, 0, 3840, 2160)], True),
        (1920, 2159, [(0, 0, 1920, 1080), (1920, 0, 3840, 2160)], True),
        (5759, 2159, [(0, 0, 1920, 1080), (1920, 0, 3840, 2160)], True),
        (3839, 1079, [(0, 0, 1920, 1080), (1920, 0, 3840, 2160)], False),
        # 혼합 DPI + 왼쪽 음수 모니터: 좌 QHD 2560x1440(150%, x=-2560..0) + 주 4K 3840x2160(200%)
        (-2560, 0, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], True),
        (-1, 0, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], True),
        (-2560, 1439, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], True),
        (-1, 1439, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], True),
        (-1707, 959, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], False),
        (-854, 959, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], False),
        (0, 0, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], True),
        (3839, 0, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], True),
        (0, 2159, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], True),
        (3839, 2159, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], True),
        (1919, 1079, [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)], False),
    ],
)
def test_b2_corner_failsafe_mixed_dpi_and_negative_monitors(x, y, screens, expected):
    assert macro_app.is_cursor_in_failsafe_corner(x, y, screens, margin=2) is expected


def test_b2_get_monitor_geometries_uses_win32_physical_coords_on_windows(monkeypatch):
    """Windows에서는 Qt 배율 논리 좌표 대신 Win32 물리 픽셀 좌표를 반환해야 한다."""
    fake_qt_rect = SimpleNamespace(x=lambda: 0, y=lambda: 0, width=lambda: 1707, height=lambda: 960)
    fake_qt_screen = SimpleNamespace(geometry=lambda: fake_qt_rect)

    monkeypatch.setattr(macro_app, "IS_WINDOWS", True)
    monkeypatch.setattr(
        macro_app,
        "_get_windows_monitor_geometries",
        lambda: [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)],
    )
    monkeypatch.setattr(macro_app.QGuiApplication, "screens", staticmethod(lambda: [fake_qt_screen]))

    rects = macro_app.get_monitor_geometries()
    assert rects == [(-2560, 0, 2560, 1440), (0, 0, 3840, 2160)]


def test_b2_get_monitor_geometries_uses_qt_screens_on_macos(monkeypatch):
    """macOS에서는 pynput(CoreGraphics)과 동일한 논리 포인트인 QScreen.geometry()를 사용한다."""
    r1 = SimpleNamespace(x=lambda: -1440, y=lambda: 0, width=lambda: 1440, height=lambda: 900)
    r2 = SimpleNamespace(x=lambda: 0, y=lambda: 0, width=lambda: 1728, height=lambda: 1117)
    monkeypatch.setattr(macro_app, "IS_WINDOWS", False)
    monkeypatch.setattr(
        macro_app.QGuiApplication,
        "screens",
        staticmethod(lambda: [SimpleNamespace(geometry=lambda: r1), SimpleNamespace(geometry=lambda: r2)]),
    )

    assert macro_app.get_monitor_geometries() == [(-1440, 0, 1440, 900), (0, 0, 1728, 1117)]


# ─── M1: Fixed-coordinate short-interval cursor move failsafe ───

@pytest.mark.parametrize("interval_ms", [10, 100, 200])
def test_m1_fixed_coord_short_interval_stops_before_snapping_cursor_back(
    make_window, monkeypatch, qapp, interval_ms
):
    """10/100/200ms 고정 좌표 반복 중 사용자가 커서를 25px 이상 움직이면 되돌리기 전에 즉시 중지한다."""

    class SwipedMouse(FakeMouse):
        def click(self, button, count=1):
            super().click(button, count)
            # 첫 클릭 직후 사용자가 마우스를 오른쪽으로 30px 밀었다고 가정
            if len(self.clicks) == 1:
                self._pos = (self._pos[0] + 30, self._pos[1])

    mouse = SwipedMouse((200, 800))  # 시작 시점엔 시작 버튼 위(고정 좌표 밖)에 있음
    win = make_window(mouse_controller=mouse)
    assert win.stop_on_move_cb.isChecked() is True  # 기본 ON 검증
    monkeypatch.setattr(macro_app.time, "sleep", lambda _s: None)

    win.macro_stop.clear()
    win._failsafe_handled = False
    win._worker_interval(
        interval_ms,
        -1,
        "왼쪽 클릭",
        500,
        500,
        corner_failsafe=True,
        screen_rects=((0, 0, 1920, 1080),),
        stop_on_move=True,
    )
    QCoreApplication.processEvents()

    # 첫 클릭 1회 후, 커서를 (500, 500)으로 되돌리지 않고 즉시 정지해야 한다.
    assert len(mouse.clicks) == 1
    assert mouse.moves == [(500, 500)]
    assert win.macro_stop.is_set() is True
    assert "커서 이동" in win.status_badge.text()
    assert win.feedback_banner.isHidden() is False


def test_m1_fixed_coord_small_jitter_and_toggle_off(make_window, monkeypatch, qapp):
    """임계값 미만(10px) 흔들림은 유지되고, 옵션 OFF 시 커서 이동만으로 중단되지 않는다."""

    class JitterMouse(FakeMouse):
        def __init__(self, pos, dx):
            super().__init__(pos)
            self._dx = dx

        def click(self, button, count=1):
            super().click(button, count)
            self._pos = (self._pos[0] + self._dx, self._pos[1])

    monkeypatch.setattr(macro_app.time, "sleep", lambda _s: None)

    # 1) 10px 흔들림 (< 25px): stop_on_move=True 여도 3회 정상 완료
    m1 = JitterMouse((100, 100), dx=10)
    win = make_window(mouse_controller=m1)
    win.macro_stop.clear()
    win._worker_interval(
        10, 3, "왼쪽 클릭", 500, 500, corner_failsafe=True, screen_rects=((0, 0, 1920, 1080),), stop_on_move=True
    )
    QCoreApplication.processEvents()
    assert len(m1.clicks) == 3
    assert win.macro_stop.is_set() is False

    # 2) 100px 이동이지만 stop_on_move=False: 3회 정상 완료
    m2 = JitterMouse((100, 100), dx=100)
    win2 = make_window(mouse_controller=m2)
    win2.macro_stop.clear()
    win2._worker_interval(
        10, 3, "왼쪽 클릭", 500, 500, corner_failsafe=True, screen_rects=((0, 0, 1920, 1080),), stop_on_move=False
    )
    QCoreApplication.processEvents()
    assert len(m2.clicks) == 3
    assert win2.macro_stop.is_set() is False


# ─── M2: Hotkey listener failure & unexpected exit detection ───

def test_m2_hotkey_listener_start_exception_shows_warning_and_panic_guidance(make_window, monkeypatch, qapp):
    """pynput 리스너 시작 예외 시 경고 배너·상태·패닉 바 안내가 표시되어야 한다."""

    def boom(*_args, **_kwargs):
        raise RuntimeError("SetWindowsHookEx failed")

    monkeypatch.setattr(macro_app.keyboard, "Listener", boom)
    win = make_window()
    win._start_hotkey_listener()
    QCoreApplication.processEvents()

    assert win._hotkey_available is False
    assert win.hotkey_banner.isHidden() is False
    assert win.sticky_bar_wrap.isHidden() is False
    assert "비상 정지" in win.hotkey_body_lbl.text()
    assert "모서리" in win.hotkey_body_lbl.text()
    assert "단축키 비활성" in win.status_badge.text()

    # 매크로 실행 UI 활성화 시 패닉 바에도 F10 비활성 경고가 표시된다.
    win._set_running_ui(True)
    assert "F10 비활성" in win.panic_desc_lbl.text()


def test_m2_hotkey_listener_unexpected_exit_and_untrusted_detected(make_window, monkeypatch, qapp):
    """start() 이후 리스너 스레드 종료(not is_alive) 또는 macOS 권한 없음(IS_TRUSTED=False)을 감지해야 한다."""

    class DyingListener:
        def __init__(self, on_press=None, on_release=None):
            self.on_press = on_press
            self.on_release = on_release
            self.daemon = False
            self.alive = True
            self.IS_TRUSTED = True

        def start(self):
            pass

        def is_alive(self):
            return self.alive

        def stop(self):
            self.alive = False

    holder = {}

    def factory(on_press=None, on_release=None):
        inst = DyingListener(on_press=on_press, on_release=on_release)
        holder["inst"] = inst
        return inst

    monkeypatch.setattr(macro_app.keyboard, "Listener", factory)
    win = make_window()
    win._start_hotkey_listener()
    assert win.hotkey_banner.isHidden() is True
    assert win._hotkey_available is True

    # 실행 중 리스너가 예기치 않게 종료됨
    holder["inst"].alive = False
    assert win._check_hotkey_listener_health() is False
    assert win.hotkey_banner.isHidden() is False
    assert "예기치 않게 종료" in win.hotkey_body_lbl.text()

    # 다시 연결 시 macOS 권한 없음(IS_TRUSTED=False) 감지
    def untrusted_factory(on_press=None, on_release=None):
        inst = DyingListener(on_press=on_press, on_release=on_release)
        inst.IS_TRUSTED = False
        return inst

    monkeypatch.setattr(macro_app.keyboard, "Listener", untrusted_factory)
    win._start_hotkey_listener()
    assert win._hotkey_available is False
    assert win.hotkey_banner.isHidden() is False
    assert "권한" in win.hotkey_body_lbl.text()


# ─── M3 & Minors: Sticky Panic Bar & Worker-Finish Race Guard ───

def test_m3_panic_bar_sticky_outside_scroll_visible_and_stops_running_macro(make_window, monkeypatch, qapp):
    """패닉 바는 스크롤 영역 밖에 고정되고, 실행 중 표시되며, 클릭 시 실제로 매크로를 멈춰야 한다."""
    win = make_window()
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])

    # 스크롤 영역 안에 있지 않음을 구조적으로 검증
    ancestor = win.panic_bar.parentWidget()
    while ancestor is not None and ancestor is not win:
        assert not isinstance(ancestor, QScrollArea)
        ancestor = ancestor.parentWidget()

    assert win.panic_bar.isHidden() is True

    win.tabs.setCurrentIndex(0)
    win.delay_s.setValue(10)
    assert win._on_start() is True
    QCoreApplication.processEvents()

    assert win._is_macro_running() is True
    assert win.panic_bar.isHidden() is False
    assert win.sticky_bar_wrap.isHidden() is False

    # 패닉 바의 '비상 정지' 버튼 클릭 -> 즉시 중단 및 UI 복원
    win.panic_stop_btn.click()
    QCoreApplication.processEvents()
    win.macro_thread.join(timeout=1.5)
    QCoreApplication.processEvents()

    assert win.macro_stop.is_set() is True
    assert win._is_macro_running() is False
    assert win.panic_bar.isHidden() is True
    assert win.start_btn.isEnabled() is True


def test_minor_worker_finished_restores_ui_and_sleep_even_while_thread_exiting(qapp, monkeypatch):
    """종료 신호가 스레드 완전 종료 직전에 처리돼도 run_id 일치 시 UI 복원·절전 해제가 누락되지 않는다."""
    allow_mock = MagicMock()
    monkeypatch.setattr(macro_app, "prevent_sleep", MagicMock())
    monkeypatch.setattr(macro_app, "allow_sleep", allow_mock)

    win = macro_app.MacroWindow(
        enable_hotkeys=False,
        check_updates=False,
        mouse_controller=FakeMouse(),
        start_timers=False,
        interactive_dialogs=False,
    )
    try:
        class StillExitingThread:
            def is_alive(self):
                return True

            def join(self, timeout=None):
                pass

        win._run_seq = 5
        win.macro_thread = StillExitingThread()
        win._sleep_prevented = True
        win._set_running_ui(True)

        # 이전 실행(run_id=4)의 지연된 신호는 무시되어야 함
        win._on_worker_release_sleep(4)
        win._on_worker_finished(4)
        assert win.panic_bar.isHidden() is False
        assert win._sleep_prevented is True
        assert allow_mock.call_count == 0

        # 현재 실행(run_id=5)의 종료 신호는 thread.is_alive()==True여도 반드시 UI 복원·절전 해제
        win._on_worker_release_sleep(5)
        win._on_worker_finished(5)
        assert win.panic_bar.isHidden() is True
        assert win.start_btn.isEnabled() is True
        assert win._sleep_prevented is False
        assert allow_mock.call_count == 1
        win.macro_thread = None
    finally:
        win._force_close = True
        win.close()
        win.deleteLater()
        qapp.processEvents()


# ─── N1: No ctypes cache leak in _get_windows_monitor_geometries ───

def test_n1_windows_monitor_geometries_no_ctypes_cache_growth(monkeypatch):
    """_get_windows_monitor_geometries()를 200회 호출해도 ctypes 전역 타입 캐시가 늘어나지 않아야 한다."""
    if not macro_app.IS_WINDOWS:
        pytest.skip("Windows 전용 ctypes 캐시 회귀 테스트")

    # 1회 워밍업
    first = macro_app._get_windows_monitor_geometries()
    assert len(first) >= 1
    assert all(w > 0 and h > 0 for _x, _y, w, h in first)

    ptr_before = len(ctypes._pointer_type_cache)
    winfn_before = len(ctypes._win_functype_cache)

    for _ in range(200):
        rects = macro_app._get_windows_monitor_geometries()
        assert rects == first

    assert len(ctypes._pointer_type_cache) == ptr_before
    assert len(ctypes._win_functype_cache) == winfn_before

    # EnumDisplayMonitors가 0(실패)을 반환하면 빈 리스트를 반환해 Qt 폴백이 동작해야 한다.
    fake_user32 = SimpleNamespace(EnumDisplayMonitors=lambda *_a: 0)
    monkeypatch.setattr(macro_app, "_win_user32", fake_user32)
    assert macro_app._get_windows_monitor_geometries() == []


# ─── N2: F9 repeat suppression, stop_seq monotonic guard, immediate wait wake, safe emit ───

def test_n2_f9_repeat_30_times_then_f10_stops_immediately_with_zero_restarts(make_window, monkeypatch, qapp):
    """F9 30회 반복 후 F10 입력 시 F10 이후 재시작 0회·대기 지연 없이 즉시 정지해야 한다."""
    mouse = FakeMouse((500, 500))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])
    win.tabs.setCurrentIndex(0)  # 카운트다운 1시간 (update_interval=0.5s)
    win.delay_h.setValue(1)
    win.delay_m.setValue(0)
    win.delay_s.setValue(0)

    starts_total = 0
    starts_after_f10 = 0
    f10_fired = False
    orig_on_start = win._on_start

    def tracked_start(*args, **kwargs):
        nonlocal starts_total, starts_after_f10
        ok = orig_on_start(*args, **kwargs)
        if ok:
            starts_total += 1
            if f10_fired:
                starts_after_f10 += 1
        return ok

    monkeypatch.setattr(win, "_on_start", tracked_start)

    # 1) F9 키를 떼지 않고 30회 OS 반복 입력 -> 1회만 시작 요청
    def press_f9_repeat():
        for _ in range(30):
            win._handle_hotkey_press(keyboard.Key.f9)

    t_hold = threading.Thread(target=press_f9_repeat)
    t_hold.start()
    t_hold.join(timeout=1.0)
    QCoreApplication.processEvents()

    assert starts_total == 1
    assert win._is_macro_running() is True

    # 2) F10 입력 -> 1시간 카운트다운 워커가 update_interval(0.5s)을 기다리지 않고 즉시 종료
    f10_fired = True
    t0 = time.monotonic()
    t_f10 = threading.Thread(target=win._handle_hotkey_press, args=(keyboard.Key.f10,))
    t_f10.start()
    t_f10.join(timeout=1.0)
    assert win.macro_stop.is_set() is True

    win.macro_thread.join(timeout=0.35)
    elapsed = time.monotonic() - t0
    QCoreApplication.processEvents()

    assert win._is_macro_running() is False
    assert elapsed < 0.35
    assert starts_after_f10 == 0
    assert win.macro_stop.is_set() is True

    # 3) F9 press+release 30회를 이벤트 루프 처리 전에 모두 큐에 쌓고 F10을 누른 경우에도
    #    정지 순번(_stop_seq) 비교로 F10 이전 시작 요청이 전부 무효화되어야 한다.
    win._handle_hotkey_release(keyboard.Key.f9)
    f10_fired = True
    starts_after_f10 = 0

    def flood_f9_then_f10():
        for _ in range(30):
            win._handle_hotkey_press(keyboard.Key.f9)
            win._handle_hotkey_release(keyboard.Key.f9)
        win._handle_hotkey_press(keyboard.Key.f10)

    t_flood = threading.Thread(target=flood_f9_then_f10)
    t_flood.start()
    t_flood.join(timeout=1.0)
    QCoreApplication.processEvents()

    assert starts_after_f10 == 0
    assert win._is_macro_running() is False
    assert win.macro_stop.is_set() is True

    # 4) 창 비활성화 시 F9 눌림 상태가 초기화되어야 한다.
    win._handle_hotkey_press(keyboard.Key.f9)
    assert win._f9_pressed is True
    win.changeEvent(QEvent(QEvent.ActivationChange))
    assert win._f9_pressed is False

    # 5) 종료 중 SignalBridge emit에서 RuntimeError가 나도 안전하게 무시한다.
    class DestroyedSignal:
        def emit(self, *_args):
            raise RuntimeError("Internal C++ object already deleted")

    monkeypatch.setattr(win.bridge, "log_signal", DestroyedSignal())
    monkeypatch.setattr(win.bridge, "hotkey_stop_signal", DestroyedSignal())
    win._handle_hotkey_press(keyboard.Key.f10)  # 예외 없이 통과해야 함


# ─── N3: Windows NULL hook detection & macOS delayed IS_TRUSTED recovery ───

def test_n3_windows_null_hook_detected_and_updates_banner_and_panic_bar(make_window, monkeypatch, qapp):
    """Windows에서 SetWindowsHookEx가 NULL(0)을 반환하면 is_alive=True여도 실패로 감지하고 F10 안내를 제거한다."""
    if not macro_app.IS_WINDOWS:
        pytest.skip("Windows 전용 Win32 SystemHook 테스트")

    from pynput._util.win32 import SystemHook

    monkeypatch.setattr(SystemHook, "_SetWindowsHookEx", staticmethod(lambda *_args: 0))

    win = make_window()
    win._hotkey_grace_seconds = 0.05
    try:
        win._start_hotkey_listener()
        listener = win.hotkey_listener
        assert listener is not None

        # 리스너 준비 및 유예 경과 대기
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and (not getattr(listener, "_ready", False) or time.monotonic() - win._hotkey_started_at < 0.08):
            time.sleep(0.01)

        assert listener.is_alive() is True
        assert win._check_hotkey_listener_health() is False
        assert win._hotkey_available is False
        assert win.hotkey_banner.isHidden() is False
        assert "훅" in win.hotkey_body_lbl.text()

        win._set_running_ui(True)
        assert "F10 비활성" in win.panic_desc_lbl.text()
        assert "F10 키" not in win.panic_desc_lbl.text()
    finally:
        if win.hotkey_listener is not None:
            win.hotkey_listener.stop()
            win.hotkey_listener.join(timeout=1.0)
            win.hotkey_listener = None


def test_n3_macos_delayed_is_trusted_recovery_hides_banner(make_window, monkeypatch, qapp):
    """macOS에서 _ready 전 성급한 오탐을 막고, IS_TRUSTED가 지연 후 True로 복구되면 배너와 상태를 정상 복원한다."""

    class DelayedMacListener:
        def __init__(self, on_press=None, on_release=None):
            self.on_press = on_press
            self.on_release = on_release
            self.daemon = False
            self._ready = False
            self.IS_TRUSTED = False
            self._alive = False

        def start(self):
            self._alive = True

        def is_alive(self):
            return self._alive

        def stop(self):
            self._alive = False

    holder = {}

    def factory(on_press=None, on_release=None):
        inst = DelayedMacListener(on_press=on_press, on_release=on_release)
        holder["inst"] = inst
        return inst

    monkeypatch.setattr(macro_app.keyboard, "Listener", factory)
    win = make_window()
    win._hotkey_grace_seconds = 0.5

    # 1) start() 직후 _ready=False, IS_TRUSTED=False여도 유예 중에는 오탐 배너를 띄우지 않음
    win._start_hotkey_listener()
    assert win.hotkey_banner.isHidden() is True
    assert win._hotkey_available is True

    # 2) 준비 완료 후에도 IS_TRUSTED=False이면 경고 배너 표시 + 상태 변경
    holder["inst"]._ready = True
    assert win._check_hotkey_listener_health() is False
    assert win._hotkey_available is False
    assert win.hotkey_banner.isHidden() is False
    assert "단축키 비활성" in win.status_badge.text()

    # 3) 지연 후 IS_TRUSTED=True로 복구 -> 배너 숨김, 상태·패닉 바 문구 정상 복구
    holder["inst"].IS_TRUSTED = True
    assert win._check_hotkey_listener_health() is True
    assert win._hotkey_available is True
    assert win.hotkey_banner.isHidden() is True
    assert win.sticky_bar_wrap.isHidden() is True
    assert "IDLE" in win.status_badge.text()
    win._set_running_ui(True)
    assert "F10 키" in win.panic_desc_lbl.text()


# ─── Minor 2: Dynamic panic bar stop methods ───

def test_minor2_panic_bar_shows_only_active_stop_methods(make_window, monkeypatch, qapp):
    """패닉 바는 현재 실제로 동작하는 정지 방법만 동적으로 안내해야 한다."""
    win = make_window()
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])

    # 1) 단축키 정상 + 모서리 ON + 카운트다운(이동 감지 미동작)
    win._hotkeys_enabled = True
    win._hotkey_available = True
    monkeypatch.setattr(win, "_check_hotkey_listener_health", lambda: win._hotkey_available)
    win.corner_failsafe_cb.setChecked(True)
    win.tabs.setCurrentIndex(0)
    win.delay_s.setValue(10)
    assert win._on_start() is True
    text = win.panic_desc_lbl.text()
    assert "F10 키" in text
    assert "화면 모서리" in text
    assert "커서 크게 움직이기" not in text

    # 모서리 OFF로 전환하면 패닉 바에서도 즉시 제거
    win.corner_failsafe_cb.setChecked(False)
    text = win.panic_desc_lbl.text()
    assert "F10 키" in text
    assert "화면 모서리" not in text
    assert "커서 크게 움직이기" not in text
    win._on_stop()
    win.macro_thread.join(timeout=1.0)

    # 2) 고정 좌표 반복 클릭 + 이동 감지 ON + 모서리 ON + 단축키 비활성
    win._hotkey_available = False
    win.corner_failsafe_cb.setChecked(True)
    win.stop_on_move_cb.setChecked(True)
    win._on_coord_locked(500, 500)
    win.tabs.setCurrentIndex(2)
    win.interval_val.setValue(100)
    win.interval_unit.setCurrentIndex(0)
    assert win._on_start() is True
    text = win.panic_desc_lbl.text()
    assert "F10 키" not in text
    assert "F10 비활성" in text
    assert "화면 모서리" in text
    assert "커서 크게 움직이기" in text
    win._on_stop()
    win.macro_thread.join(timeout=1.0)

    # 3) 고정 좌표 반복 클릭이지만 이동 감지 OFF -> '커서 크게 움직이기' 미표시
    win.stop_on_move_cb.setChecked(False)
    assert win._on_start() is True
    assert "커서 크게 움직이기" not in win.panic_desc_lbl.text()
    win._on_stop()
    win.macro_thread.join(timeout=1.0)


# ─── Minor 4: Coverage gap tests ───

def test_minor4_stop_on_move_checkbox_off_passes_false_and_ignores_move(make_window, monkeypatch, qapp):
    """UI의 커서 이동 중지 스위치를 OFF로 두면 워커에 stop_on_move=False가 전달되어 이동이 무시된다."""

    class BigMoveMouse(FakeMouse):
        def click(self, button, count=1):
            super().click(button, count)
            self._pos = (self._pos[0] + 120, self._pos[1])

    mouse = BigMoveMouse((200, 200))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])
    win._on_coord_locked(500, 500)
    win.stop_on_move_cb.setChecked(False)
    win.tabs.setCurrentIndex(2)
    win.interval_val.setValue(10)
    win.interval_unit.setCurrentIndex(0)
    win.radio_finite.setChecked(True)
    win.click_count.setValue(3)

    assert win._on_start() is True
    win.macro_thread.join(timeout=2.0)
    QCoreApplication.processEvents()

    assert len(mouse.clicks) == 3
    assert "완료" in win.status_badge.text()


def test_minor4_hotkey_health_timer_starts_when_enabled(qapp, monkeypatch):
    """start_timers=True 및 enable_hotkeys=True로 창 생성 시 단축키 건강 검사 타이머가 기동되어야 한다."""
    monkeypatch.setattr(macro_app, "prevent_sleep", MagicMock())
    monkeypatch.setattr(macro_app, "allow_sleep", MagicMock())

    class StubListener:
        def __init__(self, on_press=None, on_release=None):
            self.daemon = False
            self.stopped = False

        def start(self):
            pass

        def is_alive(self):
            return True

        def stop(self):
            self.stopped = True

    monkeypatch.setattr(macro_app.keyboard, "Listener", StubListener)
    win = macro_app.MacroWindow(
        enable_hotkeys=True,
        check_updates=False,
        mouse_controller=FakeMouse(),
        start_timers=True,
        interactive_dialogs=False,
    )
    try:
        assert win.hotkey_health_timer is not None
        assert win.hotkey_health_timer.isActive() is True
        assert win.cursor_timer.isActive() is True
    finally:
        win._force_close = True
        win.close()
        win.deleteLater()
        qapp.processEvents()


def test_minor4_close_event_stops_hotkey_listener_and_health_timer(qapp, monkeypatch):
    """창을 닫을 때 전역 단축키 리스너 stop()과 건강 검사 타이머 stop()이 반드시 호출되어야 한다."""
    monkeypatch.setattr(macro_app, "prevent_sleep", MagicMock())
    monkeypatch.setattr(macro_app, "allow_sleep", MagicMock())

    created = []

    class TrackedListener:
        def __init__(self, on_press=None, on_release=None):
            self.daemon = False
            self.stop_calls = 0
            created.append(self)

        def start(self):
            pass

        def is_alive(self):
            return True

        def stop(self):
            self.stop_calls += 1

    monkeypatch.setattr(macro_app.keyboard, "Listener", TrackedListener)
    win = macro_app.MacroWindow(
        enable_hotkeys=True,
        check_updates=False,
        mouse_controller=FakeMouse(),
        start_timers=True,
        interactive_dialogs=False,
    )
    try:
        assert len(created) == 1
        assert win.hotkey_health_timer.isActive() is True
        win._force_close = True
        win.close()
        assert created[0].stop_calls == 1
        assert win.hotkey_health_timer.isActive() is False
    finally:
        win.deleteLater()
        qapp.processEvents()
