"""새 화면 시험: 읽기 쉬운 색, 크기별 잘림, 키보드, 큰 상태 글자, 설정 이어받기, 포장."""
import json
import re
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QLabel

import app as macro_app
import ui_kit

ROOT = Path(macro_app.__file__).resolve().parent
THEMES = [ui_kit.LIGHT, ui_kit.DARK]


def ids(theme):
    return theme.name


@pytest.fixture(autouse=True)
def app_font(qapp, monkeypatch):
    """실제 앱처럼 묶어 둔 글꼴로 잰다. 다른 시험에는 남기지 않는다."""
    monkeypatch.setattr(ui_kit, "_font_family", ui_kit._font_family)
    ui_kit.load_app_fonts()


@pytest.fixture
def show(make_window, monkeypatch, qapp):
    def _show(size=(940, 780), mode=2, theme=ui_kit.LIGHT, **kwargs):
        win = make_window(**kwargs)
        monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])
        win._apply_theme(theme)
        win.tabs.setCurrentIndex(mode)
        win.show()
        win.resize(*size)
        qapp.processEvents()
        return win

    return _show


# ─── 색 ───

@pytest.mark.parametrize("t", THEMES, ids=ids)
def test_text_and_marks_have_enough_contrast(t):
    text_pairs = [
        (t.ink, t.bg), (t.ink, t.band), (t.ink, t.chip), (t.ink, t.field), (t.ink, t.pill), (t.ink, t.pill_hover),
        (t.muted, t.bg), (t.muted, t.band), (t.point_ink, t.point), (t.point_ink, t.point_hover),
        (t.point_text, t.band), (t.solid_ink, t.solid), (t.solid_ink, t.solid_hover),
        (t.danger, t.danger_soft), (t.danger, t.bg), (t.danger, t.band), (t.warning, t.warning_soft), (t.warning, t.bg),
        (t.ink, t.danger_soft), (t.ink, t.warning_soft), (t.ink, t.point_soft), (t.success, t.bg), (t.success, t.band),
    ]
    low = [(a, b, round(ui_kit.contrast(a, b), 2)) for a, b in text_pairs if ui_kit.contrast(a, b) < 4.5]
    assert low == []
    mark_pairs = [(t.point_strong, t.bg), (t.point_strong, t.band), (t.border, t.bg), (t.switch_off, t.bg)]
    low = [(a, b, round(ui_kit.contrast(a, b), 2)) for a, b in mark_pairs if ui_kit.contrast(a, b) < 3]
    assert low == []


def test_teal_stays_a_point_colour(show):
    """화면 바탕은 흰색과 옅은 회색. 청록은 광고 배너를 뺀 화면의 1할 안팎이어야 한다."""
    win = show((930, 700))
    img = win.grab().toImage()
    bottom = win.promo_footer.mapTo(win, QPoint(0, 0)).y()
    teal = total = 0
    for y in range(0, bottom, 3):
        for x in range(0, img.width(), 3):
            c = QColor(img.pixel(x, y))
            total += 1
            teal += 150 <= c.hue() <= 200 and c.saturation() > 60
    assert teal / total < 0.12


# ─── 크기별 잘림 ───

@pytest.mark.parametrize("size", [(420, 520), (420, 640), (620, 940), (930, 700), (1280, 800), (1900, 1000)])
@pytest.mark.parametrize("mode", [0, 1, 2])
def test_nothing_is_cut_at_any_size(show, qapp, size, mode):
    win = show(size, mode)
    win._on_coord_locked(-12345, -12345)
    for running in (False, True):
        if running:
            win._run_mode = mode
            win._run_started_ts, win._run_target_ts = time.time() - 10, time.time() + 40 * 86400
            win._set_running_ui(True)
            win._refresh_schedule_progress()
        qapp.processEvents()
        assert win.scroll_area.horizontalScrollBar().maximum() == 0
        assert win.width() == size[0]
        for w in (*win.findChildren(QLabel), *win.findChildren(QAbstractButton)):
            if not w.isVisible() or not getattr(w, "text", str)():
                continue
            if isinstance(w, QLabel) and w.wordWrap():
                assert w.height() >= w.heightForWidth(w.width()) - 1, w.text()
            elif isinstance(w, QLabel) or type(w).__name__ != "ToggleSwitch":
                assert w.width() >= w.minimumSizeHint().width() - 1, w.text()
        # 정지 단추와 멈추는 방법은 창 안에 온전히 보인다
        for w in (win.stop_btn, win.start_btn, win.panic_bar if running else win.mode_bar):
            assert w.visibleRegion().boundingRect() == w.rect()


def test_app_name_is_readable_while_checking_updates_in_small_window(show, qapp):
    win = show((420, 520))
    name = next(w for w in win.findChildren(QLabel) if w.objectName() == "appName")
    win.check_update_btn.setEnabled(False)
    for _ in range(2):
        win._refresh_update_btn()
        qapp.processEvents()
        assert name.width() >= name.sizeHint().width()
        win.check_update_btn.setEnabled(True)
    assert win.check_update_btn.accessibleName() == "업데이트 확인"


def test_ad_mark_does_not_cover_banner_picture(show):
    for size in ((420, 520), (930, 700)):
        win = show(size)
        badge = QRect(win.promo_ad_badge.pos(), win.promo_ad_badge.size())
        assert not badge.intersects(win.promo_banner.image_draw_rect())


# ─── 키보드 ───

def test_tab_reaches_every_button_and_shows_focus_ring(show, qapp):
    win = show((620, 940))
    win.activateWindow()
    qapp.processEvents()
    wanted = {
        win.start_btn, win.stop_btn, win.clear_btn, win.open_log_btn, win.check_update_btn, win.click_type,
        win.use_locked_cb, win.corner_failsafe_cb, win.stop_on_move_cb, win.auto_update_cb,
        win.interval_val, win.interval_unit, win.promo_banner,
    }
    seen = set()
    for _ in range(60):
        QTest.keyClick(qapp.focusWidget() or win, Qt.Key_Tab)
        qapp.processEvents()
        now = qapp.focusWidget()
        if now is None:
            continue
        seen.add(now)
        # 스크롤 밖에 있던 것도 초점이 오면 보여야 초점선이 그려진다
        assert win.focus_ring.isVisible() and win.focus_ring.target is now, now
    assert wanted - seen == set()


def test_space_presses_focused_switch(show):
    win = show()
    before = win.corner_failsafe_cb.isChecked()
    win.corner_failsafe_cb.setFocus()
    QTest.keyClick(win.corner_failsafe_cb, Qt.Key_Space)
    assert win.corner_failsafe_cb.isChecked() is not before


# ─── 큰 상태 글자 ───

def test_big_title_tells_current_state(show):
    win = show(mode=1)
    assert win.hero_text.title == "대기 중"
    win._run_mode, win._run_started_ts, win._run_target_ts = 1, time.time(), time.time() + 3725
    win._set_running_ui(True)
    win._update_status("예약 대기 중: 10:00:00.000")
    win._refresh_schedule_progress()
    assert win.hero_text.title == "예약됨"
    assert re.fullmatch(r"1:02:0\d", win.hero_text.counter)
    win._set_running_ui(False)
    for status, title in (("중단됨", "멈췄어요"), ("오류 발생", "오류"), ("완료", "완료")):
        win._update_status(status)
        assert win.hero_text.title == title
        assert win.hero_text.counter == ""


def test_running_header_matches_button_and_keeps_rows_in_place(show, qapp):
    win = show((940, 780), 2)
    idle_hero, idle_view = win.hero.height(), win.scroll_area.viewport().height()
    win._run_mode = 2
    win._set_running_ui(True)
    qapp.processEvents()
    assert win.hero_text.title == "실행 중"
    assert win.start_btn.text() == "실행 중…"
    assert win.hero.height() == idle_hero
    assert win.scroll_area.viewport().height() == idle_view
    view_h = win.scroll_area.viewport().height()
    top = win.click_type.mapTo(win.scroll_area.viewport(), QPoint(0, 0)).y()
    assert top + win.click_type.height() <= view_h or top >= view_h


def test_default_window_shows_all_settings_without_scrolling(show, qapp):
    win = show((940, 780), 0)
    assert win.scroll_area.verticalScrollBar().maximum() == 0
    assert win._safety_in_side
    assert win.safety_panel.parentWidget() is win.side_panel
    for w in (win.click_type, win.corner_failsafe_cb, win.stop_on_move_cb, win.auto_update_cb):
        assert w.isVisible()
        assert w.visibleRegion().boundingRect() == w.rect(), w


def test_small_window_returns_settings_to_the_scroll_page(show, qapp):
    win = show((420, 520), 0)
    assert not win._safety_in_side
    assert win.safety_panel.parentWidget() is win.scroll_area.widget()
    assert win.scroll_area.horizontalScrollBar().maximum() == 0
    assert win.stop_btn.visibleRegion().boundingRect() == win.stop_btn.rect()


def test_corner_stop_still_works_right_before_scheduled_click(show, monkeypatch):
    """정각 직전에는 글자만 안 바꾼다. 모서리 정지 검사는 쉬지 않는다."""
    win = show(mode=1)
    win._run_mode, win._run_started_ts, win._run_target_ts = 1, time.time() - 5, time.time() + 0.1
    win._set_running_ui(True)
    assert win._click_imminent()
    win.macro_thread = threading.Thread(target=win.macro_stop.wait, args=(5,), daemon=True)
    win.macro_thread.start()
    stops = []
    monkeypatch.setattr(win, "_on_failsafe_triggered", lambda x, y: stops.append((x, y)))
    win.mouse.position = (0, 0)
    win._update_cursor_pos()
    assert stops == [(0, 0)]


def test_theme_change_keeps_log_and_settings(show):
    win = show()
    win.interval_val.setValue(321)
    win._append_log("[ERROR] 시험", "error")
    before = win.log_box.toPlainText()
    win._apply_theme(ui_kit.DARK)
    assert win.log_box.toPlainText() == before
    assert ui_kit.DARK.danger in win.log_box.toHtml()
    assert win.interval_val.value() == 321


# ─── 설정 이어받기 ───

def test_settings_saved_by_previous_look_are_kept(show, isolated_config_dir):
    """새 화면 직전 판이 실제로 저장한 파일."""
    isolated_config_dir.mkdir(parents=True, exist_ok=True)
    (isolated_config_dir / "settings.json").write_text(json.dumps({
        "schema_version": 1, "locked_coords": [640, 360], "use_locked": True, "active_tab": 2,
        "delay_h": 0, "delay_m": 2, "delay_s": 5, "schedule_ms": 0, "interval_val": 250, "interval_unit": 0,
        "interval_infinite": False, "click_count": 77, "click_type": 1, "corner_failsafe": False,
        "stop_on_move": False, "window_geometry": {"x": 82, "y": 0, "width": 620, "height": 940},
    }), encoding="utf-8")
    (isolated_config_dir / "update_prefs.json").write_text(
        '{"auto_check_enabled": false, "snooze_until": null, "skipped_version": "1.0.3"}', encoding="utf-8"
    )
    win = show((620, 940), config_dir=isolated_config_dir)
    assert win.locked_coords == (640, 360) and win.lock_coord.text() == "X 640   Y 360"
    assert win.use_locked_cb.isChecked() and win.tabs.currentIndex() == 2 and win.mode_buttons[2].isChecked()
    assert (win.delay_h.value(), win.delay_m.value(), win.delay_s.value()) == (0, 2, 5)
    assert (win.interval_val.value(), win.interval_unit.currentIndex(), win.click_count.value()) == (250, 0, 77)
    assert win.radio_finite.isChecked() and win.click_type.currentIndex() == 1
    assert not win.corner_failsafe_cb.isChecked() and not win.stop_on_move_cb.isChecked()
    assert not win.auto_update_cb.isChecked() and win._update_prefs.skipped_version == "1.0.3"


# ─── 포장 ───

def test_windows_file_info_and_names(monkeypatch):
    import single_instance

    info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
    fields = dict(re.findall(r"StringStruct\('([^']+)','([^']+)'\)", info))
    assert fields["FileDescription"] == macro_app.APP_NAME == "싹싹매크로"
    # exe 속성의 제품명은 한글 표시 이름과 같고, 업데이트 검사·서명 검증도 같은 값을 쓴다.
    assert fields["ProductName"] == fields["InternalName"] == "싹싹매크로"
    assert fields["OriginalFilename"] == "SsakSsakMacro.exe"
    assert macro_app.APP_USER_MODEL_ID == "SsakKimchi.MouseMacro"
    assert macro_app.UPDATE_REPO == "ssakssak-mouse-macro"
    assert single_instance.INSTANCE_KEY == "SSAKSSAK_MACRO_SINGLE_INSTANCE_v1"
    monkeypatch.delenv("SSAK_MACRO_CONFIG_DIR", raising=False)
    assert macro_app._config_dir().name == "SsakSsakMacro"


def test_ui_assets_are_bundled_everywhere():
    mac = (ROOT / "build_mac.sh").read_text(encoding="utf-8")
    spec = (ROOT / "SsakSsakMacro.spec").read_text(encoding="utf-8")
    for folder in ("assets/brand", "assets/ui", "fonts"):
        assert f'--add-data "{folder}:{folder}"' in mac, folder
        assert f"('{folder}', '{folder}')" in spec, folder
    for name in ("build.bat", ".github/workflows/release.yml"):
        assert "SsakSsakMacro.spec" in (ROOT / name).read_text(encoding="utf-8"), name
    for rel in ("assets/ui/character.png", "fonts/PretendardVariable.ttf", "fonts/LICENSE", "assets/brand/app.ico"):
        assert (ROOT / rel).is_file(), rel
    for theme in THEMES:
        for arrow in ("up", "down"):
            assert (ROOT / "assets" / "ui" / f"{arrow}-{theme.name}.svg").is_file()


def test_look_loads_nothing_from_outside():
    text = (ROOT / "ui_kit.py").read_text(encoding="utf-8").replace("http://www.w3.org/2000/svg", "")
    assert "http://" not in text and "https://" not in text
    assert re.findall(r"#[0-9a-fA-F]{6}\b", (ROOT / "app.py").read_text(encoding="utf-8")) in ([], [macro_app.OFFCUT_BANNER_BG])
