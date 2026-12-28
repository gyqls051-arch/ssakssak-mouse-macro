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


def _interval_run(win, monkeypatch, count):
    monkeypatch.setattr(win, "_worker_interval", lambda *a, **k: None)
    win.tabs.setCurrentIndex(2)
    win.interval_unit.setCurrentIndex(1)
    win.interval_val.setValue(60)
    win.radio_infinite.setChecked(False)
    win.radio_finite.setChecked(True)
    win.click_count.setValue(count)
    assert win._on_start() is True


@pytest.mark.parametrize("count, warned", [(60, False), (61, True), (100, True)])
def test_start_warns_when_the_count_cannot_fit_in_the_time_limit(make_window, monkeypatch, count, warned):
    win = make_window()
    _interval_run(win, monkeypatch, count)
    assert ("약 60회에서 멈춰요" in win.log_box.toPlainText()) is warned
    assert win.feedback_banner.isHidden() is not warned


def test_run_cut_by_the_time_limit_is_not_reported_as_done(make_window, monkeypatch, qapp):
    win = make_window()
    now = [1000.0]
    monkeypatch.setattr(macro_app, "_steady_now", lambda: now[0])
    monkeypatch.setattr(macro_app.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    monkeypatch.setattr(win.macro_stop, "wait", lambda t=None: now.__setitem__(0, now[0] + (t or 0)))
    monkeypatch.setattr(macro_app, "MAX_RUNTIME_SECONDS", 5)
    win.macro_stop.clear()

    win._worker_interval(1000, 100, "왼쪽 클릭", None, None)
    qapp.processEvents()

    assert len(win.mouse.clicks) == 5
    assert "완료" not in win.status_badge.text() and "5 / 100회" in win.status_badge.text()
    assert "100회 중 5회만" in win.log_box.toPlainText()


def test_unreadable_settings_are_kept_as_bak_before_defaults_are_saved(make_window, isolated_config_dir, monkeypatch):
    target = isolated_config_dir / "settings.json"
    macro_app.save_macro_settings(target, {"interval_val": 321})
    original = target.read_bytes()
    with monkeypatch.context() as m:
        m.setattr(macro_app.os, "fstat", lambda _fd: (_ for _ in ()).throw(PermissionError("locked")))
        win = make_window(config_dir=isolated_config_dir)
    backup = isolated_config_dir / "settings.json.bak"

    win._save_current_settings()
    assert backup.read_bytes() == original
    assert macro_app.load_macro_settings(target)[1] is False
    win._save_current_settings()  # 다음 저장이 백업을 덮어쓰지 않는다
    assert backup.read_bytes() == original


def test_unwritable_settings_folder_fails_at_once_instead_of_retrying(make_window, isolated_config_dir, monkeypatch):
    win = make_window()
    tries = []

    def denied(path, *_a, **_k):
        tries.append(path)
        raise PermissionError("denied")

    monkeypatch.setattr(macro_app.os, "open", denied)
    win._save_current_settings()
    assert len(tries) == 1
    assert "설정을 저장하지 못했어요" in win.feedback_title_lbl.text()

    tries.clear()
    win._on_auto_update_toggled(False)
    assert len(tries) == 1


def test_app_still_starts_when_the_log_file_cannot_be_opened(tmp_path, monkeypatch):
    monkeypatch.setenv("SSAK_MACRO_LOG_DIR", str(tmp_path))
    root = macro_app.logging.getLogger()
    saved, level = list(root.handlers), root.level

    def denied(*_a, **_k):
        raise PermissionError("denied")

    monkeypatch.setattr(macro_app, "RotatingFileHandler", denied)
    try:
        assert macro_app.setup_logging().endswith("macro_log.txt")
    finally:
        root.handlers[:] = saved
        root.setLevel(level)
