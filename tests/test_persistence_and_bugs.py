import json
import time
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QCoreApplication, QDate, QDateTime, QPoint, QPointF, QTime, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication

import app as macro_app
from conftest import FakeMouse


# ─── Bug 4-1: Scheduled click hidden milliseconds ───

def test_bug_4_1_schedule_dt_init_has_zero_milliseconds(make_window):
    win = make_window()
    qdt = win.schedule_dt.dateTime()
    assert qdt.time().msec() == 0
    assert qdt.toPython().microsecond == 0


@pytest.mark.parametrize("hidden_ms,user_ms", [(732, 0), (999, 250), (501, 500)])
def test_bug_4_1_scheduled_start_strips_hidden_ms_and_adds_only_schedule_ms(
    make_window, monkeypatch, qapp, hidden_ms, user_ms
):
    win = make_window()
    win.tabs.setCurrentIndex(1)  # 시간 지정

    future_base = datetime.now().replace(microsecond=0) + timedelta(seconds=120)
    qdt_with_hidden_ms = QDateTime(
        future_base.date(),
        QTime(future_base.hour, future_base.minute, future_base.second, hidden_ms),
    )
    win.schedule_dt.setDateTime(qdt_with_hidden_ms)
    win.schedule_ms.setValue(user_ms)

    captured = {}

    def fake_scheduled(target_ts, *args, **kwargs):
        captured["target_ts"] = target_ts

    monkeypatch.setattr(win, "_worker_scheduled", fake_scheduled)
    assert win._on_start() is True
    win.macro_thread.join(timeout=1.0)
    qapp.processEvents()

    expected_ts = future_base.timestamp() + user_ms / 1000.0
    assert abs(captured["target_ts"] - expected_ts) < 1e-6


# ─── Bug 4-2 & Req 3: Settings persistence, atomic save, recovery, full lifecycle ───

def test_bug_4_2_full_lifecycle_run_core_tasks_change_settings_close_relaunch(
    qapp, monkeypatch, tmp_path
):
    """실행 → 핵심 작업 → 설정 변경 → 완전 종료 → 재실행 → 상태 유지 전체 흐름을 임시 설정 폴더로 검증한다."""
    cfg_dir = tmp_path / "lifecycle_cfg"
    monkeypatch.setattr(macro_app, "prevent_sleep", MagicMock())
    monkeypatch.setattr(macro_app, "allow_sleep", MagicMock())
    monkeypatch.setattr(macro_app, "get_monitor_geometries", lambda: [(0, 0, 1920, 1080)])

    # 1) 첫 실행
    mouse1 = FakeMouse((420, 310))
    win1 = macro_app.MacroWindow(
        enable_hotkeys=False,
        check_updates=False,
        mouse_controller=mouse1,
        start_timers=False,
        interactive_dialogs=False,
        config_dir=cfg_dir,
    )
    try:
        # 2) 핵심 작업: 좌표 고정 + 유한 반복 클릭 2회 실행 및 완료 확인
        win1._on_coord_locked(420, 310)
        win1.tabs.setCurrentIndex(2)
        win1.interval_val.setValue(10)
        win1.interval_unit.setCurrentIndex(0)
        win1.radio_finite.setChecked(True)
        win1.click_count.setValue(2)
        assert win1._on_start() is True
        win1.macro_thread.join(timeout=2.0)
        qapp.processEvents()
        assert len(mouse1.clicks) == 2
        assert "완료" in win1.status_badge.text()

        # 3) 모든 저장 대상 설정 변경
        win1.delay_h.setValue(1)
        win1.delay_m.setValue(23)
        win1.delay_s.setValue(45)
        win1.schedule_ms.setValue(345)
        stale_dt = QDateTime(2020, 1, 1, 9, 0, 0)
        win1.schedule_dt.setDateTime(stale_dt)
        win1.interval_val.setValue(777)
        win1.interval_unit.setCurrentIndex(1)  # 초
        win1.radio_finite.setChecked(True)
        win1.click_count.setValue(33)
        win1.click_type.setCurrentIndex(1)  # 오른쪽 클릭
        win1.corner_failsafe_cb.setChecked(False)
        win1.stop_on_move_cb.setChecked(False)
        win1.auto_update_cb.setChecked(False)
        win1.resize(650, 720)
        win1.move(60, 40)
        qapp.processEvents()

        # 4) 완전 종료
        win1._force_close = True
        win1.close()
        qapp.processEvents()
    finally:
        win1.deleteLater()
        qapp.processEvents()

    # 임시 파일 잔여 없음 및 설정 파일 생성 확인
    settings_file = cfg_dir / "settings.json"
    prefs_file = cfg_dir / "update_prefs.json"
    assert settings_file.is_file()
    assert prefs_file.is_file()
    assert list(cfg_dir.glob("*.tmp")) == []

    # 5) 재실행 및 모든 상태 유지 검증
    win2 = macro_app.MacroWindow(
        enable_hotkeys=False,
        check_updates=False,
        mouse_controller=FakeMouse((100, 100)),
        start_timers=False,
        interactive_dialogs=False,
        config_dir=cfg_dir,
    )
    try:
        assert win2.locked_coords == (420, 310)
        assert win2.use_locked_cb.isChecked() is True
        assert win2.lock_empty_hint.isHidden() is True
        assert win2.tabs.currentIndex() == 2
        assert (win2.delay_h.value(), win2.delay_m.value(), win2.delay_s.value()) == (1, 23, 45)
        assert win2.schedule_ms.value() == 345
        # 예약 날짜는 저장하지 않고 매번 현재+60초(밀리초 0)로 새로 시작해야 한다
        assert win2.schedule_dt.dateTime().date().year() >= 2026
        assert win2.schedule_dt.dateTime().time().msec() == 0
        assert win2.interval_val.value() == 777
        assert win2.interval_unit.currentIndex() == 1
        assert win2.radio_finite.isChecked() is True
        assert win2.radio_infinite.isChecked() is False
        assert win2.click_count.isEnabled() is True
        assert win2.click_count.value() == 33
        assert win2.click_type.currentIndex() == 1
        assert win2.corner_failsafe_cb.isChecked() is False
        assert win2.stop_on_move_cb.isChecked() is False
        assert win2.auto_update_cb.isChecked() is False
        assert win2.width() == 650
        assert win2.height() == 720
        assert win2.x() == 60
        assert win2.y() == 40
    finally:
        win2._force_close = True
        win2.close()
        win2.deleteLater()
        qapp.processEvents()


def test_bug_4_2_offscreen_locked_coord_rejected_with_notice(
    make_window, monkeypatch, isolated_config_dir
):
    monkeypatch.setattr(macro_app, "get_monitor_geometries", lambda: [(0, 0, 1920, 1080)])
    macro_app.save_macro_settings(
        isolated_config_dir / "settings.json",
        {
            "locked_coords": [9999, 9999],
            "use_locked": True,
            "interval_val": 555,
        },
    )

    win = make_window(config_dir=isolated_config_dir)
    assert win.locked_coords is None
    assert win.use_locked_cb.isChecked() is False
    assert win.interval_val.value() == 555  # 다른 정상 설정은 그대로 복원
    assert win.feedback_banner.isHidden() is False
    assert "화면 밖" in win.feedback_title_lbl.text()
    assert "9999" in win.log_box.toPlainText()


@pytest.mark.parametrize(
    "bad_content",
    [
        "{not valid json",
        "[1, 2, 3]",
        "x" * (macro_app._MAX_SETTINGS_BYTES + 100),
    ],
    ids=["bad_json", "non_dict", "oversized"],
)
def test_req3_corrupt_settings_file_recovers_to_defaults(
    make_window, isolated_config_dir, bad_content
):
    isolated_config_dir.mkdir(parents=True, exist_ok=True)
    (isolated_config_dir / "settings.json").write_text(bad_content, encoding="utf-8")

    win = make_window(config_dir=isolated_config_dir)
    defaults = macro_app.default_macro_settings()
    assert win.locked_coords is None
    assert win.use_locked_cb.isChecked() is defaults["use_locked"]
    assert win.interval_val.value() == defaults["interval_val"]
    assert win.click_type.currentIndex() == defaults["click_type"]
    assert win.corner_failsafe_cb.isChecked() is defaults["corner_failsafe"]
    assert win.stop_on_move_cb.isChecked() is defaults["stop_on_move"]
    assert win.feedback_banner.isHidden() is False
    assert "복구" in win.feedback_title_lbl.text()


def test_req3_partial_invalid_field_types_clamped_safely(make_window, isolated_config_dir):
    isolated_config_dir.mkdir(parents=True, exist_ok=True)
    (isolated_config_dir / "settings.json").write_text(
        json.dumps(
            {
                "locked_coords": [True, 100],
                "use_locked": "yes",
                "active_tab": 99,
                "delay_s": -5,
                "interval_val": "fast",
                "click_type": 2,
                "corner_failsafe": "no",
            }
        ),
        encoding="utf-8",
    )

    win = make_window(config_dir=isolated_config_dir)
    assert win.locked_coords is None
    assert win.use_locked_cb.isChecked() is False
    assert win.tabs.currentIndex() == 2  # clamped to max 2
    assert win.delay_s.value() == 0  # clamped to min 0
    assert win.interval_val.value() == 100  # invalid type -> default
    assert win.click_type.currentIndex() == 2  # valid field preserved
    assert win.corner_failsafe_cb.isChecked() is True


def test_req3_atomic_save_preserves_previous_file_on_replace_failure(tmp_path, monkeypatch):
    target = tmp_path / "settings.json"
    macro_app.save_macro_settings(target, {"interval_val": 321})
    original_text = target.read_text(encoding="utf-8")

    def boom(_src, _dst):
        raise OSError("disk error")

    monkeypatch.setattr(macro_app.os, "replace", boom)
    with pytest.raises(OSError):
        macro_app.save_macro_settings(target, {"interval_val": 999})

    # 기존 정상 파일이 손상되지 않고 임시 파일도 남지 않아야 한다
    assert target.read_text(encoding="utf-8") == original_text
    assert list(tmp_path.glob("*.tmp")) == []


# ─── Bug 4-3: Unfocused wheel must not mutate inputs and should scroll page ───

def test_bug_4_3_unfocused_wheel_does_not_mutate_inputs_and_scrolls_page(make_window, qapp):
    win = make_window()
    win.resize(560, 640)
    win.tabs.setCurrentIndex(2)  # 반복 클릭 (interval_val, interval_unit, click_type)
    win.interval_val.setValue(100)
    win.interval_unit.setCurrentIndex(0)
    win.click_type.setCurrentIndex(0)
    win.show()
    win.start_btn.setFocus()
    qapp.processEvents()

    bar = win.scroll_area.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(0)
    qapp.processEvents()

    def send_wheel(widget, delta_y=-120):
        ev = QWheelEvent(
            QPointF(10, 10),
            QPointF(10, 10),
            QPoint(0, 0),
            QPoint(0, delta_y),
            Qt.NoButton,
            Qt.NoModifier,
            Qt.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(widget, ev)
        qapp.processEvents()

    # 초점이 없는 상태에서 휠을 굴려도 값이 바뀌지 않고 페이지가 스크롤된다
    send_wheel(win.interval_val, -120)
    assert win.interval_val.value() == 100
    assert bar.value() > 0

    scroll_after_first = bar.value()
    send_wheel(win.interval_unit, -120)
    assert win.interval_unit.currentIndex() == 0
    assert bar.value() >= scroll_after_first

    send_wheel(win.click_type, -120)
    assert win.click_type.currentIndex() == 0

    # 카운트다운 탭의 스핀박스·슬라이더도 초점이 없으면 휠로 바뀌지 않는다
    win.tabs.setCurrentIndex(0)
    win.delay_s.setValue(15)
    win.start_btn.setFocus()
    qapp.processEvents()
    send_wheel(win.delay_s, 120)
    send_wheel(win.delay_slider, 120)
    assert win.delay_s.value() == 15
    assert win.delay_slider.value() == 15

    # 반대로 직접 초점을 둔 뒤 휠을 굴리면 정상적으로 값이 바뀐다
    win.tabs.setCurrentIndex(2)
    win.interval_val.setFocus()
    qapp.processEvents()
    assert win.interval_val.hasFocus() is True
    send_wheel(win.interval_val, 120)
    assert win.interval_val.value() == 101


# ─── Bug 4-4: Start button must not jump layout or click own app ───

def test_bug_4_4_button_start_no_layout_shift_and_avoids_clicking_own_window(
    make_window, monkeypatch, qapp
):
    mouse = FakeMouse((0, 0))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])
    win.resize(560, 660)
    win.move(20, 20)
    win.tabs.setCurrentIndex(2)  # 반복 클릭
    win.use_locked_cb.setChecked(False)
    win.interval_val.setValue(10)
    win.interval_unit.setCurrentIndex(0)
    win.radio_finite.setChecked(True)
    win.click_count.setValue(1)
    win._button_start_delay_seconds = 0.12
    win.show()
    win.scroll_area.ensureWidgetVisible(win.start_btn)
    qapp.processEvents()

    btn_center_before = win.start_btn.mapToGlobal(win.start_btn.rect().center())
    assert win.frameGeometry().contains(btn_center_before)
    mouse._pos = (btn_center_before.x(), btn_center_before.y())

    # 시작 버튼 클릭으로 매크로 시작
    win.start_btn.click()
    qapp.processEvents()

    # 1) 패닉 바가 표시되어도 시작 버튼 위치가 1px도 밀리지 않는다 (0px 시프트)
    assert win.panic_bar.isHidden() is False
    btn_center_after = win.start_btn.mapToGlobal(win.start_btn.rect().center())
    assert btn_center_after == btn_center_before

    # 2) 시작 대기 시간(0.12s)이 지난 뒤에도 커서가 매크로 창 위에 있으면 자기 앱을 클릭하지 않는다
    time.sleep(0.24)
    QCoreApplication.processEvents()
    assert len(mouse.clicks) == 0
    assert "매크로 창 위" in win.log_box.toPlainText()

    # 3) 커서를 매크로 창 바깥으로 옮기면 비로소 정상 클릭 1회 후 완료된다
    outside_pos = (win.frameGeometry().right() + 80, win.frameGeometry().bottom() + 80)
    mouse._pos = outside_pos
    win.macro_thread.join(timeout=1.5)
    QCoreApplication.processEvents()

    assert len(mouse.clicks) == 1
    assert mouse.clicks[0][2] == outside_pos
    assert "완료" in win.status_badge.text()


def test_bug_4_4_button_start_delay_cancels_immediately_before_first_click(
    make_window, monkeypatch, qapp
):
    mouse = FakeMouse((1200, 700))
    win = make_window(mouse_controller=mouse)
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])
    win.tabs.setCurrentIndex(2)
    win.use_locked_cb.setChecked(False)
    win.radio_finite.setChecked(True)
    win.click_count.setValue(3)
    win._button_start_delay_seconds = 1.5
    win.show()
    qapp.processEvents()

    win.start_btn.click()
    qapp.processEvents()
    time.sleep(0.05)
    QCoreApplication.processEvents()

    # 시작 대기 중에는 아직 클릭이 발생하지 않았고, 비상 정지 시 즉시 중단된다
    assert len(mouse.clicks) == 0
    assert "시작 대기" in win.status_badge.text()
    win.panic_stop_btn.click()
    QCoreApplication.processEvents()
    win.macro_thread.join(timeout=0.5)
    QCoreApplication.processEvents()

    assert len(mouse.clicks) == 0
    assert win._is_macro_running() is False


@pytest.mark.parametrize("year,kept", [(1960, 2000), (3500, 2999)])
def test_schedule_year_stays_where_windows_can_start_it(make_window, year, kept):
    """Windows가 시각으로 바꾸지 못하는 해를 고르면 시작 단추가 아무 말 없이 멈춰 있었다."""
    win = make_window()
    win.schedule_dt.setDateTime(QDateTime(QDate(year, 1, 1), QTime(0, 0)))
    picked = win.schedule_dt.dateTime().toPython()
    assert picked.year == kept
    picked.timestamp()
