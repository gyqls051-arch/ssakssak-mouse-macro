"""독립 리뷰 지적 8건의 회귀 시험. 실제 마우스 입력은 보내지 않고 가짜 마우스만 쓴다."""
import json
import os
import random
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QCoreApplication, QDateTime, QRect
from pynput import keyboard

import app as macro_app
from conftest import FakeMouse

SCREEN = [(0, 0, 1920, 1080)]
RELEASE_URL = "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest"
REAL_TIME = time.time
REAL_MONOTONIC = time.monotonic


class ButtonMouse(FakeMouse):
    """누름·뗌을 따로 기록하는 가짜 마우스. click()은 pynput 기본 구현처럼 누름 뒤 뗌을 부른다."""

    def __init__(self, pos=(500, 500)):
        super().__init__(pos)
        self.presses = []
        self.held = set()
        self.on_press = None
        self.release_failures = 0

    def press(self, button):
        self.presses.append((REAL_TIME(), self._pos))
        self.held.add(button)
        if self.on_press is not None:
            self.on_press()

    def release(self, button):
        if self.release_failures > 0:
            self.release_failures -= 1
            raise OSError("release failed")
        self.held.discard(button)

    def click(self, button, count=1):
        for _ in range(count):
            self.press(button)
            self.release(button)


class ShiftedClock:
    """시스템 시각만(wall) 또는 절전처럼 경과 시간까지(steady) 건너뛰게 하는 시계."""

    def __init__(self, monkeypatch):
        self.wall = 0.0
        self.steady = 0.0
        self.calls = 0
        self.back_after = None  # 이 시각 이후 20번째 조회(정밀 대기 중)부터 30초 뒤로 간다
        self.late_calls = 0
        monkeypatch.setattr(macro_app.time, "time", self._time)
        monkeypatch.setattr(macro_app.time, "monotonic", lambda: REAL_MONOTONIC() + self.steady)
        # macOS 의 _steady_now 는 time.monotonic 이 아닌 다른 시계를 읽는다
        monkeypatch.setattr(macro_app, "_steady_now", lambda: REAL_MONOTONIC() + self.steady)

    def _time(self):
        self.calls += 1
        now = REAL_TIME()
        if self.back_after is not None and now >= self.back_after:
            self.late_calls += 1
            if self.late_calls >= 20:
                self.wall = -30.0
            else:
                now = self.back_after + 0.04  # PC가 느려도 그 전에 예약 시각이 지나지 않게 잡아 둔다
        return now + self.wall


@pytest.fixture
def window(make_window, monkeypatch):
    def _factory(mouse=None, screens=None):
        mouse = mouse or ButtonMouse()
        win = make_window(mouse_controller=mouse)
        rects = SCREEN if screens is None else screens
        monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(rects))
        return win, mouse

    return _factory


def run_in_thread(target, *args, **kwargs):
    t = threading.Thread(target=target, args=args, kwargs=kwargs, daemon=True)
    t.start()
    return t


def setup_interval(win, *, fixed=None, interval=10, count=None):
    win.tabs.setCurrentIndex(2)
    win.interval_unit.setCurrentIndex(0)
    win.interval_val.setValue(interval)
    if count is None:
        win.radio_infinite.setChecked(True)
    else:
        win.radio_finite.setChecked(True)
        win.click_count.setValue(count)
    if fixed is not None:
        win._on_coord_locked(*fixed)


# ─── 1. 종료 뒤 대기열의 F9 ───

def test_r1_f9_queued_before_close_never_clicks(window):
    win, mouse = window()
    setup_interval(win)
    run_in_thread(win._handle_hotkey_press, keyboard.Key.f9).join(1.0)
    win.close()
    QCoreApplication.processEvents()
    time.sleep(0.05)

    assert mouse.presses == []
    assert win._is_macro_running() is False
    # 종료가 시작된 뒤의 새 시작도 모두 거부한다
    assert win._on_start() is False
    assert win._on_hotkey_start(win._stop_seq) is False


def test_r1_close_waits_until_worker_is_gone(window):
    win, mouse = window()
    setup_interval(win)
    assert win._on_start() is True
    time.sleep(0.03)
    win.close()
    count = len(mouse.presses)

    assert win._is_macro_running() is False
    time.sleep(0.04)
    assert len(mouse.presses) == count
    assert mouse.held == set()


# ─── 2. 모든 모드가 같은 안전 검사를 거친다 ───

def test_r2_button_start_waits_before_fixed_repeat(window):
    win, mouse = window()
    setup_interval(win, fixed=(800, 300), count=1)
    win._button_start_delay_seconds = 0.4
    win.start_btn.click()
    time.sleep(0.1)
    assert mouse.presses == []
    win.macro_thread.join(2.0)
    assert len(mouse.presses) == 1


@pytest.mark.parametrize("fixed", [(500, 500), None], ids=["fixed", "cursor"])
@pytest.mark.parametrize("mode", ["countdown", "scheduled", "interval"])
def test_r2_no_mode_clicks_own_window(window, monkeypatch, mode, fixed):
    win, mouse = window()
    win._own_window_rect = (400, 400, 600, 600)
    monkeypatch.setattr(win, "_refresh_own_window_rect", lambda: None)  # 시작할 때 다시 계산하지 않게 둔다
    tx, ty = fixed or (None, None)
    if mode == "countdown":
        win._worker_countdown(0.02, "왼쪽 클릭", tx, ty)
    elif mode == "scheduled":
        win._worker_scheduled(time.time() + 0.05, "왼쪽 클릭", tx, ty)
    else:
        setup_interval(win, fixed=fixed, count=1)
        assert win._on_start() is True
        time.sleep(0.12)
    QCoreApplication.processEvents()

    assert mouse.presses == []
    assert "매크로 창 위" in win.log_box.toPlainText()


def test_r2_fixed_repeat_resumes_after_own_window_moves_away(window):
    win, mouse = window()
    win._own_window_rect = (400, 400, 600, 600)
    t = run_in_thread(win._worker_interval, 10, 1, "왼쪽 클릭", 500, 500)
    time.sleep(0.1)
    assert mouse.presses == []
    assert mouse.moves == []  # 창을 옮기려는 사용자의 커서를 빼앗지 않는다
    win._own_window_rect = (1000, 0, 1200, 300)
    t.join(1.0)
    assert len(mouse.presses) == 1


def test_r2_covered_own_window_does_not_block_windows_click(window, monkeypatch):
    """Windows에서는 다른 창에 가려진 매크로 창 자리를 누르는 것을 막지 않는다."""
    win, mouse = window()
    win._own_window_rect = (400, 400, 600, 600)
    win._native_hit_test = True
    owner = {"pid": os.getpid()}
    monkeypatch.setattr(macro_app, "_get_window_pid_at", lambda x, y: owner["pid"])
    assert win._perform_click("왼쪽 클릭", 500, 500) == "own_window"
    owner["pid"] = os.getpid() + 1
    assert win._perform_click("왼쪽 클릭", 500, 500) == "clicked"
    assert len(mouse.presses) == 1


@pytest.mark.parametrize("mode", ["countdown", "scheduled", "interval"])
def test_r2_monitor_removed_while_running_stops(window, mode):
    screens = [(0, 0, 1920, 1080), (1920, 0, 1920, 1080)]
    win, mouse = window(screens=screens)
    args = ("왼쪽 클릭", 2500, 500)
    if mode == "interval":
        mouse.on_press = lambda: screens.__delitem__(slice(1, None))
        win._worker_interval(10, 5, *args)
        expected = 1
    else:
        del screens[1]
        expected = 0
        if mode == "countdown":
            win._worker_countdown(0.02, *args)
        else:
            win._worker_scheduled(time.time() + 0.05, *args)
    QCoreApplication.processEvents()

    assert len(mouse.presses) == expected
    assert "화면 밖" in win.feedback_title_lbl.text()


def test_r2_one_shot_never_clicks_away_from_fixed_point(window):
    """커서가 고정 좌표로 가지 않으면(차단·사용자 이동) 엉뚱한 곳을 누르지 않는다."""

    class StuckMouse(ButtonMouse):
        position = property(lambda self: (100, 100), lambda self, value: None)

    win, mouse = window(StuckMouse())
    win._worker_countdown(0.02, "왼쪽 클릭", 800, 800)
    QCoreApplication.processEvents()
    assert mouse.presses == []
    assert "커서가 계속 움직여" in win.feedback_title_lbl.text()


def test_r2_unknown_cursor_position_never_clicks(window):
    class NoCursorMouse(ButtonMouse):
        position = property(lambda self: None, lambda self, value: None)

    win, mouse = window(NoCursorMouse())
    win._worker_countdown(0.02, "왼쪽 클릭", None, None)
    assert mouse.presses == []


# ─── 3. 누른 버튼은 반드시 뗀다 ───

@pytest.mark.parametrize("click_type", ["왼쪽 클릭", "오른쪽 클릭", "왼쪽 더블 클릭"])
@pytest.mark.parametrize("mode", ["countdown", "scheduled", "interval"])
def test_r3_button_released_when_press_raises(window, mode, click_type):
    win, mouse = window()

    def boom():
        raise OSError("input failed after press")

    mouse.on_press = boom
    if mode == "countdown":
        win._worker_countdown(0.01, click_type, None, None)
    elif mode == "scheduled":
        win._worker_scheduled(time.time() + 0.03, click_type, None, None)
    else:
        win._worker_interval(10, 3, click_type, None, None)
    QCoreApplication.processEvents()

    assert len(mouse.presses) == 1
    assert mouse.held == set()
    assert "오류" in win.status_badge.text()


@pytest.mark.parametrize("failures", [1, 2, 4])
def test_r3_release_is_retried(window, failures):
    win, mouse = window()
    mouse.release_failures = failures
    win._worker_interval(10, 1, "왼쪽 클릭", None, None)
    assert mouse.held == set()


def test_r3_stop_between_double_click_presses(window):
    win, mouse = window()
    mouse.on_press = win.macro_stop.set
    win._worker_interval(10, 3, "왼쪽 더블 클릭", None, None)
    assert len(mouse.presses) == 1
    assert mouse.held == set()


# ─── 4. 시스템 시각 변경·절전 ───

def test_r4_scheduled_clock_jump_past_target_does_not_click(window, monkeypatch):
    clock = ShiftedClock(monkeypatch)
    win, mouse = window()
    t = run_in_thread(win._worker_scheduled, REAL_TIME() + 1.0, "왼쪽 클릭", 500, 500)
    time.sleep(0.15)
    clock.wall = 3600.0
    t.join(2.0)
    QCoreApplication.processEvents()

    assert mouse.presses == []
    assert "예정 시각이 지나" in win.feedback_title_lbl.text()


def test_r4_scheduled_clock_back_in_last_50ms_does_not_burn_cpu(window, monkeypatch):
    clock = ShiftedClock(monkeypatch)
    win, mouse = window()
    target = REAL_TIME() + 0.2
    clock.back_after = target - 0.05
    t = run_in_thread(win._worker_scheduled, target, "왼쪽 클릭", None, None)
    time.sleep(0.3)
    assert clock.wall == -30.0
    before = clock.calls
    time.sleep(0.4)
    spins = clock.calls - before
    win.macro_stop.set()
    t.join(1.0)

    assert spins < 200
    assert t.is_alive() is False
    assert mouse.presses == []


def test_r4_fixed_scheduled_click_has_no_extra_settle_delay(window):
    delays = []
    for _ in range(5):
        win, mouse = window()
        target = REAL_TIME() + 0.12
        win._worker_scheduled(target, "왼쪽 클릭", 700, 400)
        assert mouse.presses[0][1] == (700, 400)
        delays.append(mouse.presses[0][0] - target)
    assert min(delays) >= 0
    assert min(delays) < 0.004


def test_r4_countdown_ignores_clock_change_but_rejects_resume_from_sleep(window, monkeypatch):
    clock = ShiftedClock(monkeypatch)
    # 시스템 시각만 앞으로 바뀌면 정해진 시간을 그대로 기다린다
    win, mouse = window()
    started = REAL_MONOTONIC()
    t = run_in_thread(win._worker_countdown, 0.6, "왼쪽 클릭", None, None)
    time.sleep(0.1)
    clock.wall = 3600.0
    t.join(2.0)
    assert len(mouse.presses) == 1
    assert REAL_MONOTONIC() - started >= 0.59

    # 절전에서 돌아와 예정 시각을 크게 넘겼으면 누르지 않는다
    win2, mouse2 = window()
    t2 = run_in_thread(win2._worker_countdown, 5, "왼쪽 클릭", None, None)
    time.sleep(0.1)
    clock.wall = clock.steady = 7200.0
    t2.join(2.0)
    QCoreApplication.processEvents()
    assert mouse2.presses == []
    assert "예정 시각이 지나" in win2.feedback_title_lbl.text()


def test_r4_interval_survives_clock_back_and_stops_after_sleep(window, monkeypatch):
    clock = ShiftedClock(monkeypatch)
    win, mouse = window()
    t = run_in_thread(win._worker_interval, 20, -1, "왼쪽 클릭", None, None)
    time.sleep(0.1)
    clock.wall = -3600.0
    time.sleep(0.05)
    count = len(mouse.presses)
    time.sleep(0.15)
    assert len(mouse.presses) > count  # 시각이 뒤로 가도 멈춰 있지 않는다
    clock.steady = 600.0
    t.join(1.0)
    assert t.is_alive() is False
    count = len(mouse.presses)
    time.sleep(0.05)
    assert len(mouse.presses) == count


def test_r4_interval_stops_when_sleep_begins_during_a_click(window, monkeypatch):
    clock = ShiftedClock(monkeypatch)
    win, mouse = window()

    def sleep_now():
        clock.wall = clock.steady = 600.0

    mouse.on_press = sleep_now
    win._worker_interval(10, 3, "왼쪽 클릭", None, None)
    QCoreApplication.processEvents()
    assert len(mouse.presses) == 1
    assert mouse.held == set()
    assert "예정 시각이 지나" in win.feedback_title_lbl.text()


# ─── 5. 사용 중지 안내 우선 ───

@pytest.mark.parametrize(
    "later",
    [
        {"kind": "error", "reason": "network_error", "message": "연결 실패"},
        {"kind": "new_version", "latest": "9.9.9", "message": "새 버전"},
        {"kind": "force_update", "latest": "9.9.9", "required": True, "message": "지원 종료"},
        {"kind": "install_error", "reason": "hash_mismatch", "message": "실패"},
        {"kind": "uptodate", "latest": "1.0.2"},
    ],
    ids=lambda d: d["kind"],
)
def test_r5_killswitch_notice_is_never_replaced(window, later):
    win, _mouse = window()
    win._on_update_result({"kind": "killswitch", "message": "위험한 문제", "manual_url": RELEASE_URL})
    win._manual_update_check_requested = True
    win.check_update_btn.setEnabled(False)
    win._on_update_result({**later, "manual_url": RELEASE_URL, "_manual": True})

    assert "사용이 중지" in win.update_title_lbl.text()
    assert win.update_msg_lbl.text() == "위험한 문제"
    assert win.update_banner.isHidden() is False
    assert win.update_close_btn.isHidden() is True
    assert win.update_snooze_btn.isHidden() is True
    assert win.feedback_banner.isHidden() is True
    assert win.start_btn.isEnabled() is False
    assert win.check_update_btn.isEnabled() is True
    assert "사용이 중지된 상태" in win.log_box.toPlainText()


# ─── 6. 저장 실패를 성공이라고 하지 않는다 ───

@pytest.mark.parametrize("action", ["toggle", "snooze", "skip"])
def test_r6_refused_save_is_reported_as_failure(window, monkeypatch, action):
    def refuse(*_args, **_kwargs):
        raise PermissionError("denied")

    for name in ("set_auto_check_enabled", "snooze_update_alerts", "skip_update_version"):
        monkeypatch.setattr(macro_app, name, refuse)
    win, _mouse = window()
    win._on_update_result({"kind": "new_version", "latest": "9.9.9", "manual_url": RELEASE_URL})
    win._on_clear_log()
    if action == "toggle":
        win.auto_update_cb.setChecked(False)
        assert win._update_prefs.auto_check_enabled is False
    elif action == "snooze":
        win.update_snooze_btn.click()
        assert win._update_prefs.is_snoozed() is True
    else:
        win.update_skip_btn.click()
        assert win._update_prefs.skipped_version == "9.9.9"

    log = win.log_box.toPlainText()
    assert "저장 실패" in log
    for claimed in ("껐어요", "표시하지 않아요", "저장했어요"):
        assert claimed not in log
    assert win.feedback_banner.isHidden() is False
    assert "저장하지 못했어요" in win.feedback_title_lbl.text()


# ─── 7. 설정 숫자 범위 ───

HUGE = [2**31 - 1, 2**31, -(2**31) - 1, 2**63, -(2**63), 10**30]


@pytest.mark.parametrize("value", HUGE)
@pytest.mark.parametrize("field", ["x", "y", "width", "height", "x_and_y"])
def test_r7_huge_window_geometry_does_not_break_startup(make_window, isolated_config_dir, field, value):
    geom = {"x": 10, "y": 10, "width": 600, "height": 700}
    geom.update({"x": value, "y": value} if field == "x_and_y" else {field: value})
    isolated_config_dir.mkdir(parents=True, exist_ok=True)
    (isolated_config_dir / "settings.json").write_text(
        json.dumps({"window_geometry": geom, "interval_val": 321}), encoding="utf-8"
    )
    win = make_window(config_dir=isolated_config_dir)
    assert win.interval_val.value() == 321
    assert macro_app.normalize_macro_settings({"window_geometry": geom})["window_geometry"] is None


@pytest.mark.parametrize("value", HUGE)
def test_r7_every_numeric_setting_is_bounded(make_window, isolated_config_dir, value):
    defaults = macro_app.default_macro_settings()
    data = {
        k: value for k, v in defaults.items() if isinstance(v, int) and not isinstance(v, bool)
    }
    data["locked_coords"] = [value, value]
    data["window_geometry"] = dict.fromkeys(("x", "y", "width", "height"), value)
    normalized = macro_app.normalize_macro_settings(data)
    numbers = [v for v in normalized.values() if isinstance(v, int)] + normalized["locked_coords"]
    assert all(abs(n) < 2**31 for n in numbers)

    isolated_config_dir.mkdir(parents=True, exist_ok=True)
    (isolated_config_dir / "settings.json").write_text(json.dumps(data), encoding="utf-8")
    win = make_window(config_dir=isolated_config_dir)
    assert win.locked_coords is None


# ─── 8. 작은 화면·높은 배율 ───

@pytest.mark.parametrize("saved", [None, {"x": 0, "y": 300, "width": 620, "height": 940}], ids=["first", "saved"])
@pytest.mark.parametrize("area", [(911, 472), (683, 344), (1280, 680), (500, 800)])
def test_r8_small_work_area_keeps_buttons_and_banner_visible(
    make_window, monkeypatch, isolated_config_dir, qapp, area, saved
):
    rect = QRect(0, 0, *area)
    screen = SimpleNamespace(
        availableGeometry=lambda: rect, geometry=lambda: rect, availableGeometryChanged=MagicMock()
    )
    monkeypatch.setattr(macro_app.QGuiApplication, "screens", staticmethod(lambda: [screen]))
    monkeypatch.setattr(macro_app.QGuiApplication, "primaryScreen", staticmethod(lambda: screen))
    if saved:
        macro_app.save_macro_settings(isolated_config_dir / "settings.json", {"window_geometry": saved})
    win = make_window(config_dir=isolated_config_dir)
    win.show()
    qapp.processEvents()

    # 제목 표시줄(약 32px)까지 포함해 창 전체가 작업 영역 안에 있다
    assert win.y() >= 0 and win.y() + win.height() + 32 <= area[1]
    assert win.x() >= 0 and win.x() + win.width() <= area[0]

    # 실행 중 막대와 단축키 경고가 함께 떠도 시작·정지·배너·AD 표시가 온전히 보인다
    win._set_running_ui(True)
    win._report_hotkey_failure("시험")
    qapp.processEvents()

    def in_window(widget):
        return QRect(widget.mapTo(win, widget.rect().topLeft()), widget.size())

    sticky = in_window(win.sticky_bar_wrap)
    for widget in (win.start_btn, win.stop_btn, win.promo_banner, win.promo_ad_badge, win.panic_stop_btn):
        assert widget.visibleRegion().boundingRect() == widget.rect(), widget.objectName()
        assert win.rect().contains(in_window(widget))
        if widget is not win.panic_stop_btn:
            assert not sticky.intersects(in_window(widget)), widget.objectName()

    # 나머지 내용은 스크롤로 끝까지 갈 수 있다
    page, view = win.scroll_area.widget(), win.scroll_area.viewport()
    assert win.scroll_area.verticalScrollBar().maximum() + view.height() >= page.height()
    assert win.scroll_area.horizontalScrollBar().maximum() + view.width() >= page.width()


# ─── 재리뷰: 해당 지점을 일부러 멈춰 놓고 겹치게 한다 ───

class Pause:
    """워커를 특정 지점에 세워 두었다가 시험이 풀어 줄 때 다시 가게 한다."""

    def __init__(self):
        self.reached = threading.Event()
        self.resume = threading.Event()

    def __call__(self):
        self.reached.set()
        assert self.resume.wait(10)


def pause_final_stop_check(win, monkeypatch, pause):
    """누르기 직전 잠금 안의 마지막 정지 확인이 '정지 아님'을 읽은 바로 뒤에 멈춘다."""
    real = win.macro_stop.is_set

    def is_set():
        value = real()
        if sys._getframe(1).f_code.co_name == "_press_and_release" and not pause.reached.is_set():
            pause()
        return value

    monkeypatch.setattr(win.macro_stop, "is_set", is_set)


@pytest.mark.parametrize("how", ["f10", "button", "corner"])
@pytest.mark.parametrize("where", ["check", "press"])
def test_rr1_no_press_starts_after_stop_returns(window, monkeypatch, where, how):
    started = []
    pause = Pause()

    class M(ButtonMouse):
        def press(self, button):
            if where == "press" and not pause.reached.is_set():
                pause()
            started.append(REAL_MONOTONIC())
            super().press(button)

    win, mouse = window(M())
    if where == "check":
        pause_final_stop_check(win, monkeypatch, pause)
    t = run_in_thread(win._worker_interval, 10, -1, "왼쪽 더블 클릭", 700, 400)
    assert pause.reached.wait(2)
    stop = {
        "f10": lambda: win._handle_hotkey_press(keyboard.Key.f10),
        "button": win._on_stop,
        "corner": lambda: win._on_failsafe_triggered(0, 0),
    }[how]
    # 예전 대기 상한(100ms)보다 훨씬 오래 멈춰 있어도 정지가 먼저 돌아오면 안 된다
    threading.Timer(0.5, pause.resume.set).start()
    stop()
    count = len(started)
    t.join(2)
    assert t.is_alive() is False
    assert len(started) == count
    assert mouse.held == set()


def test_rr2_close_has_total_deadline_when_release_hangs(window, monkeypatch):
    monkeypatch.setattr(macro_app, "SHUTDOWN_DEADLINE_S", 0.6)
    pause = Pause()

    class M(ButtonMouse):
        def release(self, button):
            pause()
            super().release(button)

    win, mouse = window(M())
    setup_interval(win)
    assert win._on_start() is True
    assert pause.reached.wait(2)
    began = REAL_MONOTONIC()
    assert win.close() is True
    assert REAL_MONOTONIC() - began < 1.0
    pause.resume.set()
    win.macro_thread.join(2)
    assert len(mouse.presses) == 1
    assert mouse.held == set()


def test_rr2_close_has_total_deadline_when_press_hangs(window, monkeypatch):
    monkeypatch.setattr(macro_app, "SHUTDOWN_DEADLINE_S", 0.6)
    win, mouse = window()
    pause = mouse.on_press = Pause()
    setup_interval(win)
    assert win._on_start() is True
    assert pause.reached.wait(2)
    began = REAL_MONOTONIC()
    assert win.close() is True
    assert REAL_MONOTONIC() - began < 1.0
    pause.resume.set()
    win.macro_thread.join(2)
    assert len(mouse.presses) == 1
    assert mouse.held == set()


@pytest.mark.parametrize(
    "mode,stall_at",
    [("countdown", 1), ("countdown", 2), ("scheduled", 1), ("scheduled", 2)]
    + [("interval", n) for n in (1, 2, 3, 4)],
)
def test_rr2_no_move_or_press_after_close_when_screen_lookup_hangs(window, monkeypatch, mode, stall_at):
    monkeypatch.setattr(macro_app, "SHUTDOWN_DEADLINE_S", 0.3)
    win, mouse = window()
    pause = Pause()
    calls = []

    def lookup():
        calls.append(1)
        if len(calls) == stall_at:
            pause()
        return SCREEN

    monkeypatch.setattr(win, "_live_screen_geometries", lookup)
    if mode == "countdown":
        target, args = win._worker_countdown, (0.05, "왼쪽 클릭", 700, 400)
    elif mode == "scheduled":
        target, args = win._worker_scheduled, (time.time() + 0.1, "왼쪽 클릭", 700, 400)
    else:
        target, args = win._worker_interval, (10, -1, "왼쪽 클릭", 700, 400)
    win.macro_thread = run_in_thread(target, *args)
    assert pause.reached.wait(2)
    assert win.close() is True
    moves, presses = len(mouse.moves), len(mouse.presses)
    pause.resume.set()
    win.macro_thread.join(2)
    assert (len(mouse.moves), len(mouse.presses)) == (moves, presses)
    assert mouse.held == set()


def test_rr2_paused_final_check_does_not_press_after_close(window, monkeypatch):
    """마지막 확인에서 종료 기한보다 오래 멈춰 있던 워커도 깨어난 뒤 누르지 않는다."""
    monkeypatch.setattr(macro_app, "SHUTDOWN_DEADLINE_S", 0.3)
    win, mouse = window()
    pause = Pause()
    pause_final_stop_check(win, monkeypatch, pause)
    win.macro_thread = run_in_thread(win._worker_interval, 10, -1, "왼쪽 클릭", 700, 400)
    assert pause.reached.wait(2)
    assert win.close() is True
    pause.resume.set()
    win.macro_thread.join(2)
    assert mouse.presses == []


def test_rr3_failed_release_blocks_start_until_released(window):
    from pynput.mouse import Button

    class M(ButtonMouse):
        broken = True

        def release(self, button):
            if self.broken and button == Button.left:
                raise OSError("release failed")
            super().release(button)

    win, mouse = window(M())
    setup_interval(win, count=1)
    assert win._on_start() is True
    win.macro_thread.join(2)
    QCoreApplication.processEvents()
    assert mouse.held == {Button.left}
    assert "눌린 채" in win.feedback_title_lbl.text()

    # 다른 버튼으로 바꿔도 시작되지 않고, 앞 버튼 기록도 남아 있다
    win.click_type.setCurrentIndex(1)
    win.feedback_banner.hide()
    assert win._on_start() is False
    QCoreApplication.processEvents()
    assert len(mouse.presses) == 1
    assert win._held_buttons == {Button.left}
    assert win.feedback_banner.isHidden() is False
    assert "왼쪽" in win.feedback_body_lbl.text()
    # 시작 검사를 거치지 않는 경로로도 새로 누르지 않는다
    assert win._perform_click("오른쪽 클릭", None, None) == "button_held"
    assert len(mouse.presses) == 1

    # 뗄 수 있게 되면 앞 버튼을 떼고 정상 시작한다
    mouse.broken = False
    assert win._on_start() is True
    win.macro_thread.join(2)
    assert len(mouse.presses) == 2
    assert mouse.held == set()


def test_rr3_hanging_release_does_not_freeze_start(window):
    from pynput.mouse import Button

    pause = Pause()

    class M(ButtonMouse):
        def release(self, button):
            pause()
            super().release(button)

    win, mouse = window(M())
    mouse.held.add(Button.left)
    win._held_buttons.add(Button.left)
    began = REAL_MONOTONIC()
    assert win._on_start() is False
    assert win._on_start() is False
    assert REAL_MONOTONIC() - began < 1.5
    pause.resume.set()
    win._release_thread.join(2)
    assert mouse.held == set() and win._held_buttons == set()


@pytest.mark.parametrize("fixed", [(700, 400), None], ids=["fixed", "cursor"])
@pytest.mark.parametrize("mode", ["countdown", "scheduled"])
def test_rr4_slow_screen_lookup_never_sends_late_click(window, monkeypatch, mode, fixed):
    win, mouse = window()
    due = {}

    def lookup():
        if REAL_TIME() >= due["at"] - 0.01 and (fixed is None or mouse.moves):
            time.sleep(0.7)
        return SCREEN

    monkeypatch.setattr(win, "_live_screen_geometries", lookup)
    tx, ty = fixed or (None, None)
    due["at"] = REAL_TIME() + 0.15
    if mode == "countdown":
        win._worker_countdown(0.15, "왼쪽 클릭", tx, ty)
    else:
        win._worker_scheduled(due["at"], "왼쪽 클릭", tx, ty)
    QCoreApplication.processEvents()
    assert mouse.presses == []
    assert "예정 시각이 지나" in win.feedback_title_lbl.text()


@pytest.mark.parametrize("stalled_click", [0, 1, 2])
def test_rr4_interval_stall_during_lookup_is_caught_before_press(window, monkeypatch, stalled_click):
    clock = ShiftedClock(monkeypatch)
    win, mouse = window()

    def lookup():
        if len(mouse.presses) == stalled_click:
            clock.wall = clock.steady = 600.0
        return SCREEN

    monkeypatch.setattr(win, "_live_screen_geometries", lookup)
    win._worker_interval(10, 5, "왼쪽 클릭", None, None)
    QCoreApplication.processEvents()
    assert len(mouse.presses) == stalled_click
    assert "예정 시각이 지나" in win.feedback_title_lbl.text()


def test_rr4_double_click_is_not_finished_after_long_stall(window, monkeypatch):
    clock = ShiftedClock(monkeypatch)
    win, mouse = window()
    mouse.on_press = lambda: setattr(clock, "steady", clock.steady + 600.0)
    win._worker_countdown(0.02, "왼쪽 더블 클릭", None, None)
    assert len(mouse.presses) == 1
    assert mouse.held == set()


def test_rr_no_slow_call_runs_inside_press_lock(window, monkeypatch):
    """화면 조회·창 조회·버튼 해제는 누름 잠금을 잡지 않은 채 부른다."""
    owned = []

    class M(ButtonMouse):
        def release(self, button):
            owned.append(win._press_lock._is_owned())
            super().release(button)

    win, mouse = window(M())
    monkeypatch.setattr(
        win, "_live_screen_geometries", lambda: owned.append(win._press_lock._is_owned()) or SCREEN
    )
    monkeypatch.setattr(
        win, "_is_own_window_at", lambda x, y: bool(owned.append(win._press_lock._is_owned()))
    )
    win._worker_interval(10, 3, "왼쪽 더블 클릭", 700, 400)
    assert len(mouse.presses) == 6
    assert owned and not any(owned)


@pytest.mark.parametrize("fixed", [(700, 400), None], ids=["fixed", "cursor"])
def test_rr_fast_repeat_is_not_stopped_by_safety_checks(window, fixed):
    win, mouse = window()
    tx, ty = fixed or (None, None)
    began = REAL_MONOTONIC()
    win._worker_interval(10, 150, "왼쪽 클릭", tx, ty, corner_failsafe=True, screen_rects=tuple(SCREEN))
    elapsed = REAL_MONOTONIC() - began
    QCoreApplication.processEvents()
    assert len(mouse.presses) == 150
    assert elapsed < 10
    assert "완료" in win.status_badge.text()


@pytest.mark.parametrize("fixed", [(700, 400), None], ids=["fixed", "cursor"])
@pytest.mark.parametrize("mode", ["countdown", "scheduled", "interval"])
def test_rr_slow_pc_still_clicks(window, monkeypatch, mode, fixed):
    """화면 조회가 매번 100ms, 누름·뗌이 30ms 걸리는 느린 PC에서도 잘못 멈추지 않는다."""

    class M(ButtonMouse):
        def press(self, button):
            time.sleep(0.03)
            super().press(button)

        def release(self, button):
            time.sleep(0.03)
            super().release(button)

    win, mouse = window(M())
    monkeypatch.setattr(win, "_live_screen_geometries", lambda: time.sleep(0.1) or SCREEN)
    tx, ty = fixed or (None, None)
    if mode == "countdown":
        win._worker_countdown(0.1, "왼쪽 더블 클릭", tx, ty)
        expected = 2
    elif mode == "scheduled":
        win._worker_scheduled(time.time() + 0.2, "왼쪽 더블 클릭", tx, ty)
        expected = 2
    else:
        win._worker_interval(10, 5, "왼쪽 클릭", tx, ty)
        expected = 5
    QCoreApplication.processEvents()
    assert len(mouse.presses) == expected
    assert "완료" in win.status_badge.text()


# ─── 시작·정지·종료·예외를 섞은 순서 ───

@pytest.mark.parametrize("seed", range(8))
def test_mixed_start_stop_close_error_orders(window, qapp, seed):
    """어떤 순서로 겹쳐도 정지가 돌아온 뒤에는 누르지 않고, 눌린 버튼이 남지 않는다."""
    rng = random.Random(seed)

    class SlowMouse(ButtonMouse):
        def release(self, button):
            time.sleep(0.002)  # 누름과 뗌 사이를 벌려 겹칠 기회를 늘린다
            super().release(button)

    for round_no in range(6):
        win, mouse = window(SlowMouse())
        setup_interval(win, fixed=rng.choice([None, (700, 400)]))
        win.click_type.setCurrentIndex(rng.randrange(3))
        if rng.random() < 0.3:
            fail_at = rng.randrange(1, 4)

            def maybe_fail(m=mouse, n=fail_at):
                if len(m.presses) == n:
                    raise OSError("boom")

            mouse.on_press = maybe_fail

        def f9():
            win._handle_hotkey_press(keyboard.Key.f9)
            win._handle_hotkey_release(keyboard.Key.f9)

        for _ in range(rng.randrange(1, 4)):
            run_in_thread(f9).join(1.0)
            if rng.random() < 0.7:
                qapp.processEvents()
                time.sleep(rng.random() * 0.03)

        stop = rng.choice(["f10", "button", "close", "corner", "killswitch"])
        if stop == "f10":
            run_in_thread(win._handle_hotkey_press, keyboard.Key.f10).join(1.0)
        elif stop == "button":
            win.panic_stop_btn.click()
        elif stop == "close":
            win.close()
        elif stop == "corner":
            win._on_failsafe_triggered(0, 0)
        else:
            win._on_update_result({"kind": "killswitch", "message": "중지"})
            win._on_stop()

        count = len(mouse.presses)
        for _ in range(3):
            qapp.processEvents()  # 대기열에 남은 시작 요청이 있으면 여기서 실행된다
            time.sleep(0.01)
        context = f"seed={seed} round={round_no} stop={stop}"
        assert len(mouse.presses) == count, context
        assert mouse.held == set(), context
        assert win.macro_stop.is_set() or not win._is_macro_running(), context
        assert win._is_macro_running() is False, context


# ─── 예약을 기다리는 동안의 모서리 정지와 클릭 없이 끝난 예약 알림 ───

@pytest.fixture
def schedule(window, monkeypatch):
    """두 시간 뒤로 예약을 시작한다. until(초)은 예정 시각이 그만큼 남은 때로 시간을 흘려보낸다."""
    alerts = []

    def alert(target, msec=0):
        assert threading.current_thread() is threading.main_thread()  # 창 알림은 GUI 스레드에서만 부른다
        alerts.append(target)

    monkeypatch.setattr(macro_app.QApplication, "alert", staticmethod(alert))

    def _start(mouse=None, ahead=7200, fixed=None):
        clock = ShiftedClock(monkeypatch)
        win, mouse = window(mouse)
        if fixed is not None:
            win._on_coord_locked(*fixed)
        win.corner_failsafe_cb.setChecked(True)
        win.tabs.setCurrentIndex(1)
        win.schedule_dt.setDateTime(QDateTime.currentDateTime().addSecs(ahead))
        started = win._on_start()

        def until(seconds):
            clock.wall = clock.steady = win._run_target_ts - seconds - REAL_TIME()

        return SimpleNamespace(win=win, mouse=mouse, alerts=alerts, until=until, started=started)

    return _start


def look_at_cursor(win):
    """실제 앱에서는 50ms 타이머가 하는 일: 커서 위치를 보고, 작업 스레드가 보낸 신호를 처리한다."""
    win._update_cursor_pos()
    QCoreApplication.processEvents()


def test_corner_while_schedule_waits_does_not_cancel(schedule):
    s = schedule()
    s.mouse.position = (0, 0)
    for remaining in (7200, 60, macro_app.SCHEDULE_CORNER_WINDOW_S + 1):
        s.until(remaining)
        for _ in range(5):
            look_at_cursor(s.win)
            time.sleep(0.05)
        assert s.win._is_macro_running() is True, remaining
        assert s.win.macro_stop.is_set() is False, remaining
        assert s.win.hero_text.title == "예약됨"

    # 모서리에서 나온 뒤에는 예약한 시각에 그대로 누른다
    s.mouse.position = (500, 500)
    s.until(0.3)
    s.win.macro_thread.join(2.0)
    QCoreApplication.processEvents()
    assert len(s.mouse.presses) == 1
    assert s.win.status_badge.text() == "완료"
    assert s.alerts == []


@pytest.mark.parametrize("seen_by", ["worker", "gui"])
@pytest.mark.parametrize("fixed", [(700, 400), None], ids=["fixed", "cursor"])
def test_corner_right_before_scheduled_click_cancels_and_alerts(schedule, monkeypatch, seen_by, fixed):
    s = schedule(fixed=fixed)
    if seen_by == "gui":
        monkeypatch.setattr(s.win, "_check_worker_failsafe", lambda *_a: False)
    s.until(macro_app.SCHEDULE_CORNER_WINDOW_S - 1)
    time.sleep(0.15)
    look_at_cursor(s.win)
    assert s.win._is_macro_running() is True

    s.mouse.position = (0, 0)
    if seen_by == "gui":
        look_at_cursor(s.win)
    s.win.macro_thread.join(1.0)
    QCoreApplication.processEvents()
    assert s.win._is_macro_running() is False
    assert s.mouse.presses == []
    assert "모서리" in s.win.feedback_title_lbl.text()
    assert "비상 정지" in s.win.status_badge.text()
    assert s.alerts == [s.win]


@pytest.mark.parametrize("remaining", [7200, 2])
@pytest.mark.parametrize("how", ["f10", "button", "close"])
def test_user_stop_ends_schedule_at_once_without_alert(schedule, how, remaining):
    s = schedule()
    s.until(remaining)
    time.sleep(0.15)
    began = REAL_MONOTONIC()
    if how == "f10":
        run_in_thread(s.win._handle_hotkey_press, keyboard.Key.f10).join(1.0)
    elif how == "button":
        s.win.panic_stop_btn.click()
    else:
        s.win.close()
    s.win.macro_thread.join(1.0)
    assert REAL_MONOTONIC() - began < 0.5
    assert s.win._is_macro_running() is False
    QCoreApplication.processEvents()
    assert s.mouse.presses == []
    assert s.alerts == []


@pytest.mark.parametrize("late", [0.6, 3 * 3600])
def test_waking_up_after_scheduled_time_does_not_click_and_alerts(schedule, late):
    """절전에서 깨어나니 예정 시각이 지난 경우. 허용 오차(0.5초)를 막 넘긴 때도 같다."""
    s = schedule()
    s.until(-late)
    s.win.macro_thread.join(2.0)
    QCoreApplication.processEvents()
    assert s.mouse.presses == []
    assert "예정 시각이 지나" in s.win.feedback_title_lbl.text()
    assert "중단" in s.win.status_badge.text()
    assert s.alerts == [s.win]


def test_schedule_error_is_shown_and_alerts(schedule):
    s = schedule()

    def boom():
        raise OSError("input failed")

    s.mouse.on_press = boom
    s.until(0.2)
    s.win.macro_thread.join(2.0)
    QCoreApplication.processEvents()
    assert "오류" in s.win.status_badge.text()
    assert "오류" in s.win.feedback_title_lbl.text()
    assert s.win.feedback_banner.isHidden() is False
    assert s.alerts == [s.win]


def test_blocked_scheduled_click_alerts(schedule, monkeypatch):
    s = schedule()
    monkeypatch.setattr(s.win, "_own_window_rect", (400, 400, 600, 600))
    s.until(0.2)
    s.win.macro_thread.join(2.0)
    QCoreApplication.processEvents()
    assert s.mouse.presses == []
    assert "매크로 창 위" in s.win.feedback_title_lbl.text()
    assert s.alerts == [s.win]


def test_killswitch_during_schedule_alerts(schedule):
    s = schedule()
    s.win._on_update_result({"kind": "killswitch", "message": "중지"})
    s.win.macro_thread.join(1.0)
    QCoreApplication.processEvents()
    assert s.mouse.presses == []
    assert s.alerts == [s.win]


def test_starting_with_past_time_alerts(schedule):
    s = schedule(ahead=-60)
    assert s.started is False
    assert "이미 지났어요" in s.win.feedback_title_lbl.text()
    assert s.alerts == [s.win]


def test_corner_guidance_tells_when_it_works_for_schedule(schedule):
    s = schedule()
    when = f"{macro_app.SCHEDULE_CORNER_WINDOW_S}초 전부터"
    assert f"화면 모서리로 커서 이동({when})" in s.win.panic_desc_lbl.text()
    assert when in s.win.corner_failsafe_cb.caption
    # 다른 방식은 실행하는 내내 켜져 있으므로 조건을 붙이지 않는다
    s.win._run_mode = 0
    s.win._refresh_panic_bar_text()
    assert when not in s.win.panic_desc_lbl.text()
    assert "화면 모서리로 커서 이동" in s.win.panic_desc_lbl.text()
