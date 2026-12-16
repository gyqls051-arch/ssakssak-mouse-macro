"""1단계 현재 기능 실기 점검 회귀 시험.

실제 OS 마우스·키보드 입력은 보내지 않는다. 마우스는 FakeMouse만 사용하고,
키보드 확인은 QTest/QInputMethodEvent가 위젯에 보내는 Qt 이벤트로 제한한다.
"""
import time
from datetime import datetime, timedelta, time as dt_time
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import app as macro_app
from conftest import FakeMouse

SCREEN = [(0, 0, 1920, 1080)]


def test_stage1_interval_spacing_is_click_to_click_not_click_plus_overhead(make_window, monkeypatch):
    """50ms 반복은 누름·안전 검사 시간을 더한 뒤가 아니라 클릭 시작 간격 50ms를 지켜야 한다.

    OS 타이머 상태에 흔들리지 않도록 가짜 시계로 검사한다. 가짜 시계에서도
    커서 정착 5ms와 해제 3ms 비용을 넣으므로, 예전의 "클릭 후 50ms 대기"
    방식이라면 클릭 시작 간격이 약 58ms로 벌어져 이 시험에서 실패한다.
    """
    now = [1000.0]

    def fake_now():
        return now[0]

    def fake_sleep(seconds):
        now[0] += float(seconds)

    class DeterministicMouse(FakeMouse):
        def __init__(self):
            super().__init__((500, 500))
            self.press_times = []

        def press(self, button):
            self.press_times.append(fake_now())

        def release(self, button):
            now[0] += 0.003
            super().release(button)

    monkeypatch.setattr(macro_app.time, "sleep", fake_sleep)
    monkeypatch.setattr(macro_app, "_steady_now", fake_now)
    mouse = DeterministicMouse()
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))

    def fake_wait(timeout=None):
        if timeout:
            now[0] += float(timeout)
        return False

    monkeypatch.setattr(win.macro_stop, "wait", fake_wait)
    win.macro_stop.clear()
    win._worker_interval(
        50,
        7,
        "왼쪽 클릭",
        700,
        400,
        corner_failsafe=False,
        screen_rects=tuple(SCREEN),
    )

    assert len(mouse.press_times) == 7
    first_press = 1000.0 + macro_app.CURSOR_SETTLE_SECONDS
    expected = [first_press + i * 0.050 for i in range(7)]
    assert mouse.press_times == pytest.approx(expected, abs=1e-9)


def test_stage1_settings_save_failure_is_reported(make_window, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(macro_app, "save_macro_settings", refuse)
    win = make_window()
    win._on_clear_log()

    win.interval_val.setValue(win.interval_val.value() + 1)

    assert win.feedback_banner.isHidden() is False
    assert "저장하지 못했어요" in win.feedback_title_lbl.text()
    assert "저장 실패" in win.log_box.toPlainText()


def test_stage1_screen_change_recenters_window_when_it_is_no_longer_visible(make_window, monkeypatch, qapp):
    """모니터가 사라져 창이 작업 영역 밖으로 나가면 다시 화면 안으로 넣어야 한다."""

    class FakeScreen:
        @staticmethod
        def availableGeometry():
            return QRect(0, 0, 1000, 800)

    win = make_window()
    win.show()
    qapp.processEvents()
    win.resize(620, 680)
    win.move(1400, 100)
    qapp.processEvents()
    monkeypatch.setattr(win, "screen", lambda: FakeScreen())

    win._on_screens_changed()
    qapp.processEvents()

    assert win.x() >= 0
    assert win.y() >= 0
    assert win.x() + win.width() <= 1000
    assert win.y() + win.height() <= 800


@pytest.mark.parametrize("widget_name", ["interval_val", "delay_s", "click_count"])
def test_stage1_korean_ime_text_is_rejected_without_changing_numeric_inputs(make_window, qapp, widget_name):
    win = make_window()
    widget = getattr(win, widget_name)
    if widget_name == "click_count":
        win.radio_finite.setChecked(True)
    widget.setValue(100)
    widget.setFocus()
    widget.selectAll()
    qapp.processEvents()
    before_text = widget.lineEdit().text()
    before_value = widget.value()

    event = QInputMethodEvent("", [])
    event.setCommitString("한글", 0, 0)
    QApplication.sendEvent(widget, event)
    qapp.processEvents()
    win.start_btn.setFocus()
    qapp.processEvents()

    assert widget.value() == before_value
    assert widget.lineEdit().text() == before_text


def test_stage1_blank_spinbox_restores_previous_value_and_huge_input_is_clamped(make_window, qapp):
    win = make_window()
    widget = win.interval_val
    widget.setValue(100)

    widget.setFocus()
    widget.selectAll()
    QTest.keyClick(widget, Qt.Key_Delete)
    QTest.keyClick(widget, Qt.Key_Return)
    qapp.processEvents()
    assert widget.value() == 100
    assert widget.lineEdit().text() == "100"

    widget.setFocus()
    widget.selectAll()
    QTest.keyClicks(widget, "999999999")
    QTest.keyClick(widget, Qt.Key_Return)
    qapp.processEvents()
    assert widget.value() == 999999
    assert widget.lineEdit().text() == "999999"


def test_stage1_scheduled_datetime_across_midnight_includes_date_and_ms(make_window, monkeypatch, qapp):
    win = make_window()
    win.tabs.setCurrentIndex(1)
    tomorrow = (datetime.now() + timedelta(days=1)).date()
    target_dt = datetime.combine(tomorrow, dt_time(0, 0, 5))
    win.schedule_dt.setDateTime(macro_app.QDateTime(target_dt.date(), macro_app.QTime(0, 0, 5, 0)))
    win.schedule_ms.setValue(123)

    captured = {}

    def fake_scheduled(target_ts, *args, **kwargs):
        captured["target_ts"] = target_ts

    monkeypatch.setattr(win, "_worker_scheduled", fake_scheduled)
    assert win._on_start() is True
    win.macro_thread.join(timeout=1.0)
    qapp.processEvents()

    assert abs(captured["target_ts"] - (target_dt.timestamp() + 0.123)) < 1e-6


def test_stage1_past_schedule_and_zero_countdown_are_rejected(make_window, qapp):
    win = make_window()

    win.tabs.setCurrentIndex(0)
    win.delay_h.setValue(0)
    win.delay_m.setValue(0)
    win.delay_s.setValue(0)
    assert win._on_start() is False
    assert "0초보다 커야" in win.log_box.toPlainText()

    win.tabs.setCurrentIndex(1)
    win.schedule_dt.setDateTime(macro_app.QDateTime.currentDateTime().addSecs(-10))
    assert win._on_start() is False
    assert "미래여야" in win.log_box.toPlainText()
    assert win._is_macro_running() is False


def test_stage1_large_values_are_carried_to_workers_without_overflow(make_window, monkeypatch, qapp):
    win = make_window()
    captured = {}

    def fake_countdown(total, *args, **kwargs):
        captured["countdown_total"] = total

    monkeypatch.setattr(win, "_worker_countdown", fake_countdown)
    win.delay_h.setValue(99)
    win.delay_m.setValue(59)
    win.delay_s.setValue(59)
    assert win._on_start() is True
    win.macro_thread.join(timeout=1.0)
    qapp.processEvents()
    assert captured["countdown_total"] == 99 * 3600 + 59 * 60 + 59

    def fake_interval(interval_ms, max_clicks, *args, **kwargs):
        captured["interval_ms"] = interval_ms
        captured["max_clicks"] = max_clicks

    monkeypatch.setattr(win, "_worker_interval", fake_interval)
    win.tabs.setCurrentIndex(2)
    win.interval_val.setValue(999999)
    win.interval_unit.setCurrentIndex(1)  # 초
    win.radio_finite.setChecked(True)
    win.click_count.setValue(999999)
    assert win._on_start() is True
    win.macro_thread.join(timeout=1.0)
    qapp.processEvents()
    assert captured["interval_ms"] == 999999000
    assert captured["max_clicks"] == 999999


def test_stage1_rapid_start_stop_cycles_do_not_click_after_stop(make_window, monkeypatch, qapp):
    mouse = FakeMouse((700, 400))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    win.tabs.setCurrentIndex(2)
    win.interval_val.setValue(50)
    win.interval_unit.setCurrentIndex(0)
    win.radio_finite.setChecked(True)
    win.click_count.setValue(100)
    win._on_coord_locked(700, 400)

    for round_no in range(8):
        assert win._on_start() is True
        win._on_stop()
        if win.macro_thread is not None:
            win.macro_thread.join(timeout=1.0)
        count_after_stop = len(mouse.clicks)
        qapp.processEvents()
        time.sleep(0.02)
        qapp.processEvents()
        assert len(mouse.clicks) == count_after_stop, f"{round_no}회차 정지 뒤 추가 클릭"
        assert not win._held_buttons


@pytest.mark.parametrize("mode", ["countdown", "scheduled", "interval"])
def test_stage1_close_while_running_stops_worker_and_prevents_late_clicks(make_window, monkeypatch, qapp, mode):
    mouse = FakeMouse((700, 400))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    win._on_coord_locked(700, 400)

    if mode == "countdown":
        win.tabs.setCurrentIndex(0)
        win.delay_h.setValue(0)
        win.delay_m.setValue(0)
        win.delay_s.setValue(30)
    elif mode == "scheduled":
        win.tabs.setCurrentIndex(1)
        win.schedule_dt.setDateTime(macro_app.QDateTime.currentDateTime().addSecs(30))
    else:
        win.tabs.setCurrentIndex(2)
        win.interval_val.setValue(50)
        win.radio_infinite.setChecked(True)

    assert win._on_start() is True
    assert win._is_macro_running() is True
    win.close()
    if win.macro_thread is not None:
        win.macro_thread.join(timeout=2.5)
    count_after_close = len(mouse.clicks)
    qapp.processEvents()
    time.sleep(0.03)
    qapp.processEvents()

    assert win._is_macro_running() is False
    assert len(mouse.clicks) == count_after_close
    assert not win._held_buttons


def test_stage1_log_dir_can_be_isolated_with_unicode_space_path(tmp_path, monkeypatch):
    """실기 시험용 로그 폴더 분리가 한글·공백 경로에서도 동작해야 한다."""
    target = tmp_path / "한글 공백 로그 폴더"
    real_local = tmp_path / "owner-local-appdata"
    monkeypatch.setenv("SSAK_MACRO_LOG_DIR", str(target))
    monkeypatch.setenv("LOCALAPPDATA", str(real_local))

    assert Path(macro_app._log_dir()) == target
    assert target.is_dir()
    assert not real_local.exists()


def test_stage1_settings_roundtrip_unicode_space_long_config_path(make_window, tmp_path):
    """한글·공백·긴 설정 경로에서도 저장 후 재실행 상태 복원이 유지되어야 한다."""
    cfg = tmp_path / ("한글 공백 " + ("긴-설정-폴더-" * 8))
    first = make_window(config_dir=cfg)
    first._on_coord_locked(777, 444)
    first.tabs.setCurrentIndex(2)
    first.interval_val.setValue(321)
    first.radio_finite.setChecked(True)
    first.click_count.setValue(42)
    first.click_type.setCurrentIndex(1)
    first.close()

    second = make_window(config_dir=cfg)
    assert second.locked_coords == (777, 444)
    assert second.tabs.currentIndex() == 2
    assert second.interval_val.value() == 321
    assert second.radio_finite.isChecked() is True
    assert second.click_count.value() == 42
    assert second.click_type.currentIndex() == 1


@pytest.mark.parametrize("disruption", ["delete", "move"])
def test_stage1_settings_file_deleted_or_moved_while_running_is_recreated(
    make_window, monkeypatch, qapp, isolated_config_dir, disruption
):
    """매크로 실행 중 설정 파일이 지워지거나 옮겨져도 다음 설정 저장에서 다시 만들어야 한다."""
    mouse = FakeMouse((700, 400))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    win._on_coord_locked(700, 400)
    win.tabs.setCurrentIndex(2)
    win.interval_val.setValue(100)
    win.radio_infinite.setChecked(True)

    settings_path = isolated_config_dir / "settings.json"
    assert settings_path.exists()
    assert win._on_start() is True
    assert win._is_macro_running() is True
    if disruption == "delete":
        settings_path.unlink()
    else:
        settings_path.replace(isolated_config_dir / "settings-moved.json")
    assert not settings_path.exists()

    win.stop_on_move_cb.setChecked(False)
    qapp.processEvents()
    assert settings_path.exists()

    win._on_stop()
    if win.macro_thread is not None:
        win.macro_thread.join(timeout=1.5)
    assert settings_path.exists()
    assert macro_app.load_macro_settings(settings_path)[0]["stop_on_move"] is False


def test_stage1_log_open_and_clear_buttons_are_safe(make_window, monkeypatch, tmp_path):
    """로그 폴더 열기는 OS를 직접 건드리지 않고 열기 API에 위임하고, 비우기는 화면 로그만 비워야 한다."""
    log_dir = tmp_path / "한글 로그"
    monkeypatch.setenv("SSAK_MACRO_LOG_DIR", str(log_dir))
    opened = []
    monkeypatch.setattr(macro_app.QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    win = make_window()

    win.open_log_btn.click()
    assert len(opened) == 1
    assert opened[0].isLocalFile()
    assert Path(opened[0].toLocalFile()) == log_dir

    assert win.log_box.toPlainText().strip()
    win.clear_btn.click()
    assert "로그를 비웠어요" in win.log_box.toPlainText()
    assert "불러왔어요" not in win.log_box.toPlainText()


def test_stage1_manual_update_network_error_shows_recoverable_banner(make_window):
    """인터넷 연결 실패는 조용히 끝나지 않고 수동 확인에서는 다시 시도 가능한 안내를 보여야 한다."""
    win = make_window()
    win._on_update_result(
        {
            "kind": "error",
            "reason": "network_error",
            "message": "업데이트 서버에 연결하지 못했습니다. 인터넷 연결을 확인한 뒤 다시 시도해 주세요.",
            "_manual": True,
        }
    )

    assert win.update_banner.isHidden() is False
    assert "확인하지 못했습니다" in win.update_title_lbl.text()
    assert "인터넷 연결" in win.update_msg_lbl.text()
    assert win.update_retry_btn.isHidden() is False
    assert win.check_update_btn.isEnabled() is True
