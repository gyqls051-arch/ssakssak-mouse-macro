"""실행 중 F8/F9 잠금, 1시간 상한 안내, 설정 백업의 회귀 시험 (가짜 마우스만 사용)."""
import pytest

import app as macro_app

keyboard = macro_app.keyboard
SCREEN = [(0, 0, 1920, 1080)]


def _press(win, qapp, key):
    win._handle_hotkey_press(key)
    win._handle_hotkey_release(key)
    qapp.processEvents()


def _start_waiting_run(win, monkeypatch, qapp):
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: list(SCREEN))
    win._on_coord_locked(500, 500)
    win.tabs.setCurrentIndex(0)
    win.delay_s.setValue(30)
    _press(win, qapp, keyboard.Key.f9)
    assert win._is_macro_running()


def test_f8_during_a_run_keeps_the_coordinate_the_run_will_click(make_window, monkeypatch, qapp):
    win = make_window()
    _start_waiting_run(win, monkeypatch, qapp)
    win.mouse.position = (900, 700)

    _press(win, qapp, keyboard.Key.f8)
    assert win.locked_coords == (500, 500)
    assert "좌표를 바꾸지 않았어요" in win.log_box.toPlainText()

    _press(win, qapp, keyboard.Key.f10)
    _press(win, qapp, keyboard.Key.f8)
    assert win.locked_coords == (900, 700)


def test_f9_during_a_run_does_not_restart_it(make_window, monkeypatch, qapp):
    win = make_window()
    _start_waiting_run(win, monkeypatch, qapp)
    first, run_id = win.macro_thread, win._run_seq

    _press(win, qapp, keyboard.Key.f9)
    assert win.macro_thread is first and win._run_seq == run_id
    assert first.is_alive() and not win.macro_stop.is_set()
    # 시작 직전에 겹쳐 들어온 요청도 GUI 쪽에서 막는다.
    assert win._on_hotkey_start(win._stop_seq) is False
    assert win.macro_thread is first

    _press(win, qapp, keyboard.Key.f10)
    _press(win, qapp, keyboard.Key.f9)
    assert win.macro_thread is not first and win._is_macro_running()
