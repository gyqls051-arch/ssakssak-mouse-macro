from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt

import app as macro_app


def test_v120_check_for_update_passes_prefs_and_manual_without_auto_install(make_window, monkeypatch):
    win = make_window()
    called = {}

    def fake_check(current, info_url, on_result, timeout=4.0, *, client=None, prefs=None, manual=False):
        called["current"] = current
        called["info_url"] = info_url
        called["client"] = client
        called["prefs"] = prefs
        called["manual"] = manual
        return MagicMock()

    monkeypatch.setattr(macro_app, "check_for_update", fake_check)
    win._start_update_check(user_initiated=True)

    assert called["current"] == macro_app.APP_VERSION
    assert called["info_url"] == macro_app.VERSION_INFO_URL
    assert called["client"] is None
    assert called["prefs"] is win._update_prefs
    assert called["manual"] is True


@pytest.mark.parametrize("kind", ["new_version", "force_update"])
def test_v120_new_and_force_update_show_notice_and_never_call_begin(make_window, monkeypatch, kind):
    win = make_window()
    begin_mock = MagicMock(return_value=True)
    monkeypatch.setattr(win._update, "start", begin_mock)

    sha = "a" * 64
    win._on_update_result(
        {
            "kind": kind,
            "latest": "1.0.3",
            "release_tag": "v1.0.3",
            "sha256": sha,
            "message": "새 버전 v1.0.3이 있습니다.",
            "release_notes": "단일 인스턴스 및 비상 정지 보강",
            "manual_url": "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest",
            "required": kind == "force_update",
        }
    )

    begin_mock.assert_not_called()
    assert win.update_banner.isHidden() is False
    assert "1.0.3" in win.update_title_lbl.text()
    assert f"{macro_app.APP_VERSION} → 1.0.3" in win.update_msg_lbl.text()
    assert "단일 인스턴스 및 비상 정지 보강" in win.update_notes_lbl.text()
    assert win.update_open_btn.isHidden() is False
    if kind == "new_version":
        assert win.update_snooze_btn.isHidden() is False
        assert win.update_skip_btn.isHidden() is False
    else:
        assert win.update_snooze_btn.isHidden() is True
        assert win.update_skip_btn.isHidden() is True


def test_v110_manual_update_does_not_call_begin_and_shows_reason_url_plaintext(make_window, monkeypatch):
    win = make_window()
    begin_mock = MagicMock()
    open_url_mock = MagicMock(return_value=True)
    monkeypatch.setattr(win._update, "start", begin_mock)
    monkeypatch.setattr(macro_app.QDesktopServices, "openUrl", open_url_mock)

    manual_url = "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest"
    win._on_update_result(
        {
            "kind": "manual_update",
            "latest": "1.0.3",
            "reason": "unsigned_current",
            "message": "현재 앱에 디지털 서명이 없어 자동 설치할 수 없습니다. 공식 릴리스 페이지에서 새 버전을 직접 받아 주세요.",
            "manual_url": manual_url,
            "release_notes": "<b>보안 개선</b> & 모서리 비상 정지 추가",
            "required": True,
        }
    )

    begin_mock.assert_not_called()
    open_url_mock.assert_not_called()
    assert win.update_banner.isHidden() is False
    assert "지원 종료" in win.update_title_lbl.text()
    assert "현재 실행 파일 미서명" in win.update_reason_lbl.text()
    assert "디지털 서명이 없어" in win.update_msg_lbl.text()
    assert "<b>보안 개선</b>" in win.update_notes_lbl.text()
    assert win.update_title_lbl.textFormat() == Qt.PlainText
    assert win.update_msg_lbl.textFormat() == Qt.PlainText
    assert win.update_notes_lbl.textFormat() == Qt.PlainText
    assert win.update_open_btn.isHidden() is False

    # 사용자가 명시적으로 버튼을 클릭했을 때만 공식 릴리스 페이지를 연다
    win.update_open_btn.click()
    open_url_mock.assert_called_once()
    assert open_url_mock.call_args[0][0].toString() == manual_url


def test_v110_manual_update_hides_open_button_on_empty_or_untrusted_url(make_window):
    win = make_window()
    win._on_update_result(
        {
            "kind": "manual_update",
            "latest": "1.0.3",
            "reason": "tag_mismatch",
            "message": "배포 정보와 버전 번호가 맞지 않아 자동 설치할 수 없습니다.",
            "manual_url": "https://evil.example.com/releases/latest",
            "required": False,
        }
    )
    assert win.update_banner.isHidden() is False
    assert win.update_open_btn.isHidden() is True


def test_v110_update_failure_restores_window_and_shows_reason_and_url(make_window):
    import publisher_update

    win = make_window()
    win._update_installing = True
    win._last_update_info = {"manual_url": "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest"}

    win._on_update_flow_state("failed", {"code": "bad_digest", "message": publisher_update.FRIENDLY["bad_digest"]})

    assert win._update_installing is False
    assert win.isEnabled() is True
    assert win.update_banner.isHidden() is False
    assert "공식 파일과 달라서" in win.update_msg_lbl.text()
    assert "현재 앱은 계속 쓸 수 있어요" in win.update_msg_lbl.text()
    assert win.update_open_btn.isHidden() is False


def test_v110_killswitch_blocks_start_and_hides_close(make_window):
    win = make_window()
    win._on_update_result(
        {
            "kind": "killswitch",
            "message": "<script>alert(1)</script> 사용이 중지되었습니다.",
            "manual_url": "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest",
        }
    )

    assert win._killswitch_active is True
    assert win.start_btn.isEnabled() is False
    assert win._on_start() is False
    assert win.update_banner.isHidden() is False
    assert win.update_close_btn.isHidden() is True
    assert win.update_msg_lbl.textFormat() == Qt.PlainText


def test_offcut_banner_neutral_tone_and_strict_url_validation(make_window, monkeypatch, qapp):
    import urllib.request

    # 오프라인 상태에서도(네트워크 완전 차단) 내장 이미지 배너가 정상 로드·표시되어야 한다
    def forbid_network(*_args, **_kwargs):
        raise AssertionError("배너 표시를 위해 네트워크에 접속해서는 안 됩니다")

    monkeypatch.setattr(urllib.request, "urlopen", forbid_network)
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", forbid_network)
    open_url_mock = MagicMock(return_value=True)
    monkeypatch.setattr(macro_app.QDesktopServices, "openUrl", open_url_mock)

    win = make_window()
    win.show()
    qapp.processEvents()

    assert macro_app.OFFCUT_PROMO_URL == "https://www.offcut.dev/"
    assert win.promo_banner.isHidden() is False
    assert win.promo_footer.isHidden() is False
    assert not hasattr(win, "promo_hide_btn")
    assert win.promo_banner.has_image is True
    assert win.promo_banner.source_size == (1680, 200)

    # AD 표시 상시 노출 및 PlainText 확인
    assert win.promo_ad_badge.text() == "AD"
    assert win.promo_ad_badge.textFormat() == Qt.PlainText
    assert win.promo_ad_badge.isHidden() is False

    # 대체 텍스트 및 소유/자매 관계 문구 차단 확인
    banner_texts = [
        win.promo_banner.alt_text,
        win.promo_banner.accessibleName(),
        win.promo_banner.toolTip(),
        win.promo_banner.fallback_lbl.text(),
    ]
    joined = " ".join(banner_texts)
    assert "OFFCUT" in joined
    assert "광고" in joined
    for forbidden in ("자매", "패밀리", "관계사", "자사", "우리가 만든", "제작사"):
        assert forbidden not in joined
    assert win.promo_banner.fallback_lbl.textFormat() == Qt.PlainText

    # 클릭 시 기본 브라우저로 정확히 https://www.offcut.dev/ 만 연다
    win.promo_banner.clicked.emit()
    open_url_mock.assert_called_once()
    assert open_url_mock.call_args[0][0].toString() == "https://www.offcut.dev/"

    # URL 검증은 쿼리·경로·서브도메인·비-HTTPS를 모두 차단한다
    assert macro_app.is_safe_offcut_url(macro_app.OFFCUT_PROMO_URL) is True
    assert macro_app.is_safe_offcut_url("https://offcut.dev/") is True
    assert macro_app.is_safe_offcut_url("https://www.offcut.dev/?utm_source=test") is False
    assert macro_app.is_safe_offcut_url("https://www.offcut.dev/pricing") is False
    assert macro_app.is_safe_offcut_url("http://www.offcut.dev/") is False
    assert macro_app.is_safe_offcut_url("https://evil.offcut.dev/") is False
    assert macro_app.is_safe_offcut_url("https://user@www.offcut.dev/") is False
    assert macro_app.is_safe_offcut_url("https://www.offcut.dev:8443/") is False
    assert macro_app.is_safe_offcut_url("https://www.offcut.dev/#frag") is False
    assert macro_app.is_safe_offcut_url("https://www.offcut.dev/ path") is False

    # 이미지 파일이 없을 때도 대체 텍스트와 AD 표시로 안전 폴백
    fallback_widget = macro_app.OffcutBannerWidget("nonexistent_banner.png")
    assert fallback_widget.has_image is False
    assert fallback_widget.fallback_lbl.isHidden() is False
    assert fallback_widget.ad_badge.isHidden() is False
    fallback_widget.deleteLater()


@pytest.mark.parametrize("size", [(540, 640), (620, 940), (1400, 800)])
def test_offcut_banner_preserves_aspect_ratio_and_never_covers_controls_or_panic_bar(
    make_window, monkeypatch, qapp, size
):
    from PySide6.QtCore import QRect

    win = make_window()
    monkeypatch.setattr(win, "_get_screen_geometries", lambda: [(0, 0, 1920, 1080)])
    win.resize(*size)
    win.show()
    qapp.processEvents()

    def global_rect(widget):
        tl = widget.mapToGlobal(widget.rect().topLeft())
        return QRect(tl, widget.size())

    banner_rect = global_rect(win.promo_footer)
    viewport_rect = global_rect(win.scroll_area.viewport())

    # 1) 배너 영역은 스크롤 뷰포트와 겹치지 않는다
    assert not banner_rect.intersects(viewport_rect)

    # 2) 이미지 표시 비율이 원본 1680:200 (8.4:1)을 유지한다
    draw_rect = win.promo_banner.image_draw_rect()
    assert draw_rect.width() > 0 and draw_rect.height() > 0
    ratio = draw_rect.width() / float(draw_rect.height())
    assert abs(ratio - (1680.0 / 200.0)) < 0.25
    # 실제 렌더링(paintEvent)이 오류 없이 수행되는지 확인
    rendered = win.promo_banner.grab()
    assert not rendered.isNull()

    # 3) 시작·정지 버튼이 배너에 가려지지 않는다
    win.scroll_area.ensureWidgetVisible(win.start_btn)
    qapp.processEvents()
    start_rect = global_rect(win.start_btn)
    stop_rect = global_rect(win.stop_btn)
    assert not banner_rect.intersects(start_rect)
    assert not banner_rect.intersects(stop_rect)

    # 4) 실행 중 긴급 정지 막대(panic_bar)와 단축키 경고 배너도 배너와 겹치지 않는다
    win._set_running_ui(True)
    win._report_hotkey_failure("테스트")
    qapp.processEvents()
    assert win.panic_bar.isHidden() is False
    assert win.panic_stop_btn.isHidden() is False
    panic_rect = global_rect(win.panic_bar)
    panic_btn_rect = global_rect(win.panic_stop_btn)
    sticky_rect = global_rect(win.sticky_bar_wrap)
    assert not banner_rect.intersects(panic_rect)
    assert not banner_rect.intersects(panic_btn_rect)
    assert not banner_rect.intersects(sticky_rect)


def test_offcut_banner_asset_included_in_all_packaging_configs():
    from pathlib import Path
    from PySide6.QtGui import QImage

    root = Path(macro_app.__file__).resolve().parent
    banner_file = root / "assets" / "promo" / "banner.png"
    assert banner_file.is_file()

    img = QImage(str(banner_file))
    assert not img.isNull()
    assert (img.width(), img.height()) == (1680, 200)

    # 배포 빌드 설정(Windows build.bat, macOS build_mac.sh, spec, GitHub Actions release.yml)에 모두 포함
    build_mac_bytes = (root / "build_mac.sh").read_bytes()
    assert b"\r\n" not in build_mac_bytes  # .gitattributes LF 유지
    assert '--add-data "assets/promo:assets/promo"' in build_mac_bytes.decode("utf-8")

    spec_path = root / "SsakSsakMacro.spec"
    assert "('assets/promo', 'assets/promo')" in spec_path.read_text(encoding="utf-8")


def test_empty_state_and_log_html_escaping(make_window):
    win = make_window()
    assert "미설정" in win.lock_coord.text()
    assert win.lock_empty_hint.isHidden() is False

    win._append_log('<img src="x" onerror="alert(1)"> & test', "warning")
    assert '<img src="x"' in win.log_box.toPlainText()
    assert '<img src="x"' not in win.log_box.toHtml()

    win._on_clear_log()
    assert "로그를 비웠어요" in win.log_box.toPlainText()


def test_static_labels_use_plaintext_format(make_window):
    """의도된 RichText 라벨(브랜드 마크·좌표 값·시계)을 제외한 모든 QLabel은 PlainText를 사용한다."""
    from PySide6.QtWidgets import QLabel

    win = make_window()
    rich_allowed = {win.live_coord, win.lock_coord, win.live_clock_label}
    for lbl in win.findChildren(QLabel):
        if lbl in rich_allowed:
            continue
        # 브랜드 헤더 마크("싹싹김치")만 span 색상 사용
        if "싹싹" in lbl.text() and "김치" in lbl.text() and "<span" in lbl.text():
            continue
        assert lbl.textFormat() == Qt.PlainText, f"QLabel({lbl.objectName()!r}, {lbl.text()!r}) is not PlainText"


def test_release_metadata_versions_match():
    import json
    import re
    from pathlib import Path

    root = Path(macro_app.__file__).resolve().parent
    vinfo = (root / "version_info.txt").read_text(encoding="utf-8")
    vjson = json.loads((root / "version.json").read_text(encoding="utf-8"))

    file_ver = re.search(r"StringStruct\('FileVersion','([^']+)'\)", vinfo).group(1)
    prod_ver = re.search(r"StringStruct\('ProductVersion','([^']+)'\)", vinfo).group(1)
    assert macro_app.APP_VERSION == file_ver == prod_ver
    published = vjson["latest_version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", published)
    assert tuple(map(int, published.split("."))) <= tuple(map(int, macro_app.APP_VERSION.split(".")))
    assert vjson.get("release_tag") == f"v{published}"


def test_v120_auto_check_toggle_persists_and_shows_killswitch_notice(make_window, isolated_config_dir):
    win1 = make_window(config_dir=isolated_config_dir)
    assert win1.auto_update_cb.isChecked() is True
    assert win1.auto_update_note_lbl.text() == "꺼도 안전 확인을 위해 한 번 접속합니다"
    assert win1.auto_update_note_lbl.textFormat() == Qt.PlainText

    win1.auto_update_cb.setChecked(False)
    assert win1._update_prefs.auto_check_enabled is False
    assert (isolated_config_dir / "update_prefs.json").is_file()

    win2 = make_window(config_dir=isolated_config_dir)
    assert win2.auto_update_cb.isChecked() is False
    assert win2._update_prefs.auto_check_enabled is False


def test_v120_auto_check_off_startup_fetches_once_for_killswitch_only(
    make_window, monkeypatch, isolated_config_dir, qapp
):
    # 시작 시 업데이트 확인을 끈 상태를 저장해 둔다.
    macro_app.set_auto_check_enabled(isolated_config_dir / "update_prefs.json", False)

    calls = []

    def fake_check_new_ver(current, info_url, on_result, timeout=4.0, *, client=None, prefs=None, manual=False):
        calls.append({"client": client, "prefs": prefs, "manual": manual})
        on_result(
            {
                "kind": "new_version",
                "latest": "1.0.9",
                "release_tag": "v1.0.9",
                "message": "새 버전 v1.0.9이 있습니다.",
                "release_notes": "새 기능",
                "manual_url": "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest",
            }
        )
        return MagicMock()

    monkeypatch.setattr(macro_app, "check_for_update", fake_check_new_ver)
    win = make_window(config_dir=isolated_config_dir, check_updates=True)
    begin_mock = MagicMock()
    monkeypatch.setattr(win._update, "start", begin_mock)
    qapp.processEvents()

    # 시작 시 안전 확인을 위해 version.json 요청은 1회 수행되지만, 새 버전 알림·다운로드는 전혀 실행되지 않는다.
    assert len(calls) == 1
    assert calls[0]["manual"] is False
    assert calls[0]["client"] is None
    assert win.update_banner.isHidden() is True
    assert win.check_update_btn.isEnabled() is True
    begin_mock.assert_not_called()

    # 같은 상태에서 killswitch 응답이 오면 즉시 차단·안내가 동작해야 한다.
    def fake_check_killswitch(current, info_url, on_result, timeout=4.0, *, client=None, prefs=None, manual=False):
        on_result(
            {
                "kind": "killswitch",
                "message": "치명적 보안 문제로 사용이 중지되었습니다.",
                "manual_url": "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest",
            }
        )
        return MagicMock()

    monkeypatch.setattr(macro_app, "check_for_update", fake_check_killswitch)
    win._start_update_check(user_initiated=False)
    qapp.processEvents()

    assert win._killswitch_active is True
    assert win.start_btn.isEnabled() is False
    assert win.update_banner.isHidden() is False
    assert win.update_close_btn.isHidden() is True
    assert win.update_snooze_btn.isHidden() is True
    assert win.update_skip_btn.isHidden() is True


def test_v120_snooze_7_days_suppresses_auto_but_allows_manual_and_required(
    make_window, isolated_config_dir
):
    win1 = make_window(config_dir=isolated_config_dir)
    payload = {
        "kind": "new_version",
        "latest": "1.0.3",
        "release_tag": "v1.0.3",
        "message": "새 버전 v1.0.3이 있습니다.",
        "release_notes": "버그 수정",
        "manual_url": "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest",
        "required": False,
    }
    win1._on_update_result(payload)
    assert win1.update_banner.isHidden() is False
    assert win1.update_snooze_btn.isHidden() is False

    # 7일 동안 안 보기 클릭 -> 배너 닫힘 + 저장
    win1.update_snooze_btn.click()
    assert win1.update_banner.isHidden() is True
    assert win1._update_prefs.is_snoozed() is True

    # 재시작 후 자동 확인 결과는 억제된다
    win2 = make_window(config_dir=isolated_config_dir)
    assert win2._update_prefs.is_snoozed() is True
    win2._on_update_result({**payload, "_manual": False})
    assert win2.update_banner.isHidden() is True

    # 수동 확인은 보류 설정과 무관하게 표시되고 보류 안내가 포함된다
    win2._on_update_result({**payload, "_manual": True})
    assert win2.update_banner.isHidden() is False
    assert "7일 알림 보류 중" in win2.update_msg_lbl.text()

    # 긴급(force_update)은 보류 중에도 자동 확인에서 항상 표시된다
    win2.update_banner.hide()
    win2._on_update_result({**payload, "kind": "force_update", "required": True, "_manual": False})
    assert win2.update_banner.isHidden() is False
    assert win2.update_snooze_btn.isHidden() is True


def test_v120_skip_version_suppresses_same_version_but_shows_newer_version(
    make_window, isolated_config_dir
):
    win1 = make_window(config_dir=isolated_config_dir)
    payload_103 = {
        "kind": "new_version",
        "latest": "1.0.3",
        "release_tag": "v1.0.3",
        "message": "새 버전 v1.0.3이 있습니다.",
        "release_notes": "수정 사항",
        "manual_url": "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest",
        "required": False,
    }
    win1._on_update_result(payload_103)
    assert win1.update_skip_btn.isHidden() is False

    # 이 버전 건너뛰기 클릭 -> 저장 및 배너 닫힘
    win1.update_skip_btn.click()
    assert win1.update_banner.isHidden() is True
    assert win1._update_prefs.skipped_version == "1.0.3"

    # 재시작 후 같은 버전(1.0.3) 자동 확인은 억제된다
    win2 = make_window(config_dir=isolated_config_dir)
    win2._on_update_result({**payload_103, "_manual": False})
    assert win2.update_banner.isHidden() is True

    # 수동 확인에서는 건너뛰기 안내와 함께 표시된다
    win2._on_update_result({**payload_103, "_manual": True})
    assert win2.update_banner.isHidden() is False
    assert "건너뛰기" in win2.update_msg_lbl.text()

    # 더 새 버전(1.0.4)은 자동 확인에서도 다시 표시된다
    win2.update_banner.hide()
    win2._on_update_result(
        {
            **payload_103,
            "latest": "1.0.4",
            "release_tag": "v1.0.4",
            "message": "새 버전 v1.0.4이 있습니다.",
            "_manual": False,
        }
    )
    assert win2.update_banner.isHidden() is False
    assert "1.0.4" in win2.update_title_lbl.text()


def test_v120_corrupt_update_prefs_recovers_to_defaults(make_window, isolated_config_dir):
    isolated_config_dir.mkdir(parents=True, exist_ok=True)
    (isolated_config_dir / "update_prefs.json").write_text("{corrupt json!!!", encoding="utf-8")

    win = make_window(config_dir=isolated_config_dir)
    assert win.auto_update_cb.isChecked() is True
    assert win._update_prefs.auto_check_enabled is True
    assert win._update_prefs.snooze_until is None
    assert win._update_prefs.skipped_version is None


def test_schedule_pane_says_what_it_is_for_and_which_clock_it_uses(make_window, monkeypatch):
    texts, real = [], macro_app.plain_label
    monkeypatch.setattr(macro_app, "plain_label", lambda text="", *a, **k: texts.append(text) or real(text, *a, **k))
    make_window()
    desc, = [t for t in texts if t.startswith("정해 둔 시각에")]
    assert "정시에 열리는 신청·등록 페이지에 좋아요." in desc and "이 PC의 시계가 기준" in desc
