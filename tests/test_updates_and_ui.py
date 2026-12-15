from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt

import app as macro_app


def test_v110_check_for_update_passes_client(make_window, monkeypatch):
    win = make_window()
    called = {}

    def fake_check(current, info_url, on_result, timeout=4.0, *, client=None):
        called["current"] = current
        called["info_url"] = info_url
        called["client"] = client
        return MagicMock()

    monkeypatch.setattr(macro_app, "check_for_update", fake_check)
    win._start_update_check(user_initiated=True)

    assert called["current"] == macro_app.APP_VERSION
    assert called["info_url"] == macro_app.VERSION_INFO_URL
    assert called["client"] is win._update_client


@pytest.mark.parametrize("kind", ["new_version", "force_update"])
def test_v110_new_and_force_update_call_begin_with_tag_and_sha(make_window, monkeypatch, kind):
    win = make_window()
    begin_mock = MagicMock(return_value=True)
    monkeypatch.setattr(win._update_client, "begin", begin_mock)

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

    begin_mock.assert_called_once_with("1.0.3", release_tag="v1.0.3", sha256=sha)


def test_v110_manual_update_does_not_call_begin_and_shows_reason_url_plaintext(make_window, monkeypatch):
    win = make_window()
    begin_mock = MagicMock()
    open_url_mock = MagicMock(return_value=True)
    monkeypatch.setattr(win._update_client, "begin", begin_mock)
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


def test_v110_install_error_restores_window_and_shows_reason_and_url(make_window):
    win = make_window()
    win._update_installing = True
    win.setEnabled(False)

    manual_url = "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest"
    win._on_update_result(
        {
            "kind": "install_error",
            "reason": "hash_mismatch",
            "message": "파일이 공식 배포 정보와 일치하지 않아 설치를 멈췄습니다.",
            "manual_url": manual_url,
        }
    )

    assert win._update_installing is False
    assert win.isEnabled() is True
    assert win.update_banner.isHidden() is False
    assert "SHA-256" in win.update_reason_lbl.text()
    assert "일치하지 않아" in win.update_msg_lbl.text()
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


def test_offcut_banner_neutral_tone_and_strict_url_validation(make_window):
    win = make_window()
    banner_texts = [
        win.promo_title_lbl.text(),
        win.promo_tag_lbl.text(),
        win.promo_desc_lbl.text(),
    ]
    joined = " ".join(banner_texts)
    assert "자매" not in joined
    assert "OFFCUT" in joined
    assert win.promo_title_lbl.textFormat() == Qt.PlainText
    assert win.promo_tag_lbl.textFormat() == Qt.PlainText
    assert win.promo_desc_lbl.textFormat() == Qt.PlainText

    assert macro_app.is_safe_offcut_url(macro_app.OFFCUT_PROMO_URL) is True
    assert macro_app.is_safe_offcut_url("https://offcut.dev/") is True
    assert macro_app.is_safe_offcut_url("http://www.offcut.dev/") is False
    assert macro_app.is_safe_offcut_url("https://evil.offcut.dev/") is False
    assert macro_app.is_safe_offcut_url("https://user@www.offcut.dev/") is False
    assert macro_app.is_safe_offcut_url("https://www.offcut.dev:8443/") is False
    assert macro_app.is_safe_offcut_url("https://www.offcut.dev/#frag") is False
    assert macro_app.is_safe_offcut_url("https://www.offcut.dev/ path") is False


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
    assert macro_app.APP_VERSION == file_ver == prod_ver == vjson["latest_version"]
    assert vjson.get("release_tag", f"v{macro_app.APP_VERSION}") == f"v{macro_app.APP_VERSION}"
