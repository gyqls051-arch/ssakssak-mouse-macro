"""앱 안 업데이트(설치판 + 공개키 + 서명된 목록)의 화면 연결을 확인한다. 실제 내려받기·설치는 하지 않는다(받기·설치 프로그램은 가짜로 바꾼다)."""
import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import app as macro_app
import publisher_update as pu
import single_instance
import update_controller as uc
import update_product

ROOT = Path(__file__).resolve().parent.parent
LATEST = "9.9.9"
NEW_VERSION = {
    "kind": "new_version",
    "latest": LATEST,
    "release_tag": f"v{LATEST}",
    "message": f"새 버전 v{LATEST}이 있습니다.",
    "release_notes": "새 기능",
    "manual_url": "https://github.com/gyqls051-arch/ssakssak-mouse-macro/releases/latest",
}


class FakeSession:
    """UpdateSession 대신: 받기·설치를 시작했는지만 기록한다."""

    def __init__(self, state="idle", info=None):
        self.state, self.info = state, dict(info or {})
        self.started, self.installed, self.cancelled = [], [], 0

    def snapshot(self):
        return self.state, dict(self.info)

    def start(self, expected=None):
        self.started.append(expected)
        return True

    def confirm_install(self, minimized=False, precheck=None):
        if precheck is not None and not precheck():
            return False
        self.installed.append(minimized)
        return True

    def cancel(self):
        self.cancelled += 1


@pytest.fixture
def on(monkeypatch):
    """설치판 + 공개키가 있는 것처럼 보이게 한다(공개 판은 공개키가 비어 있어 꺼져 있다)."""
    monkeypatch.setattr(uc, "in_app_update_available", lambda: True)
    monkeypatch.setattr(macro_app, "in_app_update_available", lambda: True)
    monkeypatch.setattr(update_product, "install_kind", lambda: "installed")


def show_notice(win, signed=True):
    win._update._signed[LATEST] = (signed, time.time())
    win._on_update_result(dict(NEW_VERSION))


def running_macro(win):
    stop = threading.Event()
    thread = threading.Thread(target=stop.wait, daemon=True)
    thread.start()
    win.macro_thread = thread
    return stop


def test_without_publisher_key_the_banner_only_opens_the_release_page(make_window, monkeypatch):
    monkeypatch.setattr(pu, "PUBLIC_KEY", "")
    monkeypatch.setattr(update_product, "PUBLIC_KEY", "")
    win = make_window()
    win._on_update_result(dict(NEW_VERSION))
    assert win.update_banner.isHidden() is False
    assert win.update_apply_btn.isHidden() is True and win.update_open_btn.isHidden() is False
    assert win._update._session is None  # 받기 도구를 만들지도 않는다


def test_installed_with_signed_list_shows_update_button_instead_of_the_download_link(make_window, on):
    win = make_window()
    show_notice(win)
    assert win.update_apply_btn.isHidden() is False and win.update_apply_btn.text() == "지금 업데이트"
    assert win.update_open_btn.isHidden() is True
    assert win.update_snooze_btn.isHidden() is False  # 지금까지 있던 '안 보기' · '건너뛰기'는 그대로


def test_unsigned_or_unchecked_list_falls_back_to_the_download_link(make_window, on):
    win = make_window()
    show_notice(win, signed=False)
    assert win.update_apply_btn.isHidden() is True and win.update_open_btn.isHidden() is False


def test_signed_check_runs_first_and_the_notice_waits_for_it(make_window, on, monkeypatch):
    win = make_window()
    probes = []
    monkeypatch.setattr(win._update, "probe", lambda latest, then: probes.append((latest, then)))
    win._on_update_result(dict(NEW_VERSION))
    assert [p[0] for p in probes] == [LATEST] and win.update_banner.isHidden() is True
    win._update._signed[LATEST] = (True, time.time())
    probes[0][1]()  # 확인이 끝나면 같은 안내를 다시 그린다
    assert win.update_apply_btn.isHidden() is False


def test_update_is_not_started_while_the_macro_runs_and_the_reason_is_shown(make_window, on):
    win = make_window()
    show_notice(win)
    session = FakeSession()
    win._update._session = session
    stop = running_macro(win)
    try:
        win.update_apply_btn.click()
        assert session.started == []
        assert win.feedback_banner.isHidden() is False
        assert "매크로가 실행 중이라 업데이트를 시작하지 않았어요" in win.feedback_body_lbl.text()
        assert "멈춘 뒤에 다시" in win.feedback_body_lbl.text()
    finally:
        stop.set()
        win.macro_thread = None
    win.update_apply_btn.click()  # 멈춘 뒤에는 시작한다
    assert session.started == [LATEST]


def test_install_is_not_started_while_the_macro_runs_either(make_window, on):
    win = make_window()
    show_notice(win)
    session = FakeSession("ready", {"version": LATEST})
    win._update._session = session
    win._on_update_flow_state("ready", {"version": LATEST})
    assert win.update_apply_btn.text() == "설치하고 다시 켜기" and win._update_apply_mode == "install"
    stop = running_macro(win)
    try:
        win.update_apply_btn.click()
        assert session.installed == [] and "매크로가 실행 중" in win.feedback_body_lbl.text()
    finally:
        stop.set()
        win.macro_thread = None
    win.update_apply_btn.click()
    assert session.installed == [False]


def test_progress_ready_installing_and_failure_are_drawn_from_the_state(make_window, on):
    win = make_window()
    win._update_target = LATEST
    win._on_update_flow_state("downloading", {"done": 50, "total": 100})
    assert "50%" in win.update_title_lbl.text() and win.update_cancel_btn.isHidden() is False
    assert win.update_apply_btn.isHidden() is True
    win._on_update_flow_state("installing", {})
    assert win._update_installing is True and win.update_close_btn.isHidden() is True
    assert win._on_start() is False  # 설치 프로그램을 여는 동안은 매크로를 시작할 수 없다
    win._on_update_flow_state("failed", {"code": "offline", "message": pu.FRIENDLY["offline"]})
    assert win._update_installing is False
    assert pu.FRIENDLY["offline"] in win.update_msg_lbl.text() and "계속 쓸 수 있어요" in win.update_msg_lbl.text()
    assert win.update_apply_btn.isHidden() is True


def test_notice_shows_its_title_again_when_its_stage_changes(make_window, on, qapp):
    """단추가 사라지며 초점이 아래 설정으로 넘어가 안내 제목이 화면 밖으로 밀리던 문제."""
    win = make_window()
    win.resize(940, 560)
    win.show()
    show_notice(win)
    win._update_target = LATEST
    qapp.processEvents()
    bar = win.scroll_area.verticalScrollBar()

    def title_is_visible():
        qapp.processEvents()
        view = win.scroll_area.viewport()
        top = win.update_title_lbl.mapTo(view, win.update_title_lbl.rect().topLeft()).y()
        return 0 <= top and top + win.update_title_lbl.height() <= view.height()

    win.focusNextPrevChild(True)  # 키보드로 옮겨 다니는 중
    win.update_apply_btn.setFocus()
    for state, info in (("checking", {}), ("downloading", {"done": 1, "total": 100}), ("ready", {}), ("installing", {}),
                        ("failed", {"code": "offline", "message": "x"})):
        bar.setValue(bar.maximum())
        assert bar.maximum() > 0
        win._on_update_flow_state(state, info)
        assert title_is_visible(), state
        if state in ("checking", "downloading", "ready"):  # "installing" 에는 누를 단추가 없어 초점이 안내를 떠난다
            assert win.update_banner.isAncestorOf(win.focusWidget()), state
    # 내려받기 %만 바뀔 때는 사용자가 보던 자리를 그대로 둔다
    win._on_update_flow_state("downloading", {"done": 2, "total": 100})
    qapp.processEvents()
    bar.setValue(bar.maximum())
    kept = bar.value()
    win._on_update_flow_state("downloading", {"done": 60, "total": 100})
    qapp.processEvents()
    assert kept > 0 and bar.value() == kept


def test_handoff_closes_the_window_without_the_running_macro_question(make_window, on, monkeypatch):
    win = make_window()
    closed = []
    monkeypatch.setattr(win, "close", lambda: closed.append(True) or True)
    win._quit_for_update()
    assert win._force_close is True and closed == [True]


def test_settings_that_cannot_be_saved_stop_the_install_and_keep_the_app(make_window, on, monkeypatch):
    win = make_window()
    session = FakeSession("ready", {"version": LATEST})
    win._update._session = session
    monkeypatch.setattr(macro_app, "save_macro_settings", MagicMock(side_effect=OSError("disk full")))
    assert win._save_for_update() is False
    assert win._update.confirm_install() != "" and session.installed == []


def _installed_exe(monkeypatch, tmp_path):
    exe = tmp_path / "SsakSsakMacro.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(uc.sys, "frozen", True, raising=False)
    monkeypatch.setattr(uc.sys, "executable", str(exe))
    monkeypatch.setattr(update_product, "install_kind", lambda: "installed")
    return exe


def test_outcome_done_only_when_the_completion_marker_matches_this_version(make_window, monkeypatch, tmp_path):
    exe = _installed_exe(monkeypatch, tmp_path)
    win = make_window()
    root = win._update.cache_dir
    root.mkdir(parents=True)
    pu.atomic_json(root / "state.json", {"highest": macro_app.APP_VERSION, "installing": macro_app.APP_VERSION})
    (exe.parent / update_product.INSTALL_MARKER).write_text(macro_app.APP_VERSION, encoding="ascii")
    win._announce_update_outcome()
    assert win.feedback_banner.isHidden() is False and "업데이트했어요" in win.feedback_title_lbl.text()
    assert "installing" not in json.loads((root / "state.json").read_text())


def test_outcome_unfinished_keeps_the_setup_and_offers_reinstall(make_window, monkeypatch, tmp_path):
    _installed_exe(monkeypatch, tmp_path)
    win = make_window()
    root = win._update.cache_dir
    root.mkdir(parents=True)
    pu.atomic_json(root / "state.json", {"highest": LATEST, "installing": LATEST})
    win._announce_update_outcome()  # 완료 표시가 없다
    assert win._update.unfinished == LATEST
    assert win.update_apply_btn.text() == "다시 설치하기" and win._update_apply_mode == "resume"
    assert json.loads((root / "state.json").read_text())["installing"] == LATEST  # 기록은 그대로


@pytest.mark.parametrize("kind", ["portable", "dev"])
def test_portable_and_dev_runs_never_read_or_clear_the_update_record(make_window, monkeypatch, tmp_path, kind):
    _installed_exe(monkeypatch, tmp_path)
    monkeypatch.setattr(update_product, "install_kind", lambda: kind)
    win = make_window()
    root = win._update.cache_dir
    root.mkdir(parents=True)
    pu.atomic_json(root / "state.json", {"highest": LATEST, "installing": LATEST})
    before = (root / "state.json").read_bytes()
    win._announce_update_outcome()
    assert win.update_banner.isHidden() is True and win.feedback_banner.isHidden() is True
    assert (root / "state.json").read_bytes() == before


def test_resume_refuses_while_the_macro_runs_and_when_the_setup_is_gone(make_window, monkeypatch, tmp_path):
    _installed_exe(monkeypatch, tmp_path)
    win = make_window()
    win._update.unfinished = LATEST
    stop = running_macro(win)
    try:
        assert "매크로가 실행 중" in win._update.resume()
    finally:
        stop.set()
        win.macro_thread = None
    assert "받아 둔 설치 파일을 찾지 못했어요" in win._update.resume()


def test_newer_version_than_the_unfinished_one_is_offered_first(make_window):
    win = make_window()
    win._update.unfinished = "1.0.5"
    assert win._update.newer_than_unfinished("1.0.6") is True
    assert win._update.newer_than_unfinished("1.0.5") is False and win._update.newer_than_unfinished("") is False


# ---------------------------------------------------------------- 설치 프로그램 · 묶음 약속

def _code():
    return (ROOT / "installer_common.iss").read_text(encoding="utf-8-sig")


def test_installer_relaunches_after_the_marker_not_from_run_section():
    text = (ROOT / "installer.iss").read_text(encoding="utf-8-sig") + "\n" + _code()
    run = text.split("[Run]", 1)[1].split("[Code]", 1)[0]
    assert "RELAUNCH" not in run and "--minimized" not in run  # [Run] 은 ssPostInstall 보다 먼저 돈다
    step = _code().split("procedure CurStepChanged", 1)[1]
    assert step.index("SaveStringToFile(ExpandConstant('{app}\\install-complete.txt')") < step.index("RelaunchApp();")
    assert "ssInstall" in step and "DeleteFile(ExpandConstant('{app}\\install-complete.txt'))" in step
    assert "SweepStale" not in text and "DelTree" not in text and "DeleteUserData" not in text
    code = _code()
    assert "GetSHA256OfFile(" in code and "'# ssak-owned-v1'" in code
    assert "SSAK_PACKAGE_LIST_NAME" in code and "SaveStringsToUTF8File" in code and "ScanOwnedFiles" not in code
    assert "CurUninstallStepChanged" in code and "usUninstall" in code
    assert "kept changed file" in code and "PathChainHasReparse" in code and "TreeHasReparse" in code
    assert "PrepareTransitionBackup" in code
    files = (ROOT / "installer.iss").read_text(encoding="utf-8-sig").split("[Files]", 1)[1].split("[", 1)[0]
    source_lines = [line for line in files.splitlines() if line.strip().startswith("Source:")]
    assert source_lines and all("uninsneveruninstall" in line for line in source_lines)
    assert "install-complete.txt" == update_product.INSTALL_MARKER
    assert '#error dist\\{#MyDistDir}\\keep-list.txt' in text  # 목록이 없으면 설치 파일을 만들지 않는다


def test_installer_waits_for_the_apps_single_instance_lock_before_starting():
    iss = (ROOT / "installer.iss").read_text(encoding="utf-8-sig")
    test_part, prod_part = iss.split("#ifdef TestBuild", 1)[1].split("#else", 1)
    test_mutex = test_part.split('#define MyAppMutex "', 1)[1].split('"')[0]
    mutex = prod_part.split("#endif", 1)[0].split('#define MyAppMutex "', 1)[1].split('"')[0]
    assert mutex == "Local\\" + "SSAKSSAK_MACRO_SINGLE_INSTANCE_v1" == "Local\\" + single_instance.INSTANCE_KEY
    assert test_mutex == mutex + "_Test"  # 시험 설치는 오너의 실제 앱을 기다리지 않는다
    code = _code()
    assert "CheckForMutexes('{#MyAppMutex}')" in code and "Waited < 60000" in code
    assert "ExpandConstant('{param:RELAUNCH|}') <> ''" in code  # 직접 설치할 때는 기다리지 않는다


def test_app_is_built_as_a_folder_with_a_keep_list():
    spec = (ROOT / "SsakSsakMacro.spec").read_text(encoding="utf-8")
    assert "exclude_binaries=True" in spec and "COLLECT(" in spec
    bat = (ROOT / "build.bat").read_text(encoding="utf-8")
    assert "make_keep_list.py dist\\SsakSsakMacro" in bat and "check_bundle.py dist\\SsakSsakMacro" in bat


def test_signature_check_module_is_not_loaded_when_the_app_starts():
    """cryptography 는 업데이트를 확인할 때만 불러온다(앱을 켜는 시간에 넣지 않는다)."""
    code = ("import sys; import app, update_controller, publisher_update; "
            "assert 'cryptography' not in sys.modules, 'cryptography was imported at startup'")
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                          env={**__import__("os").environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONDONTWRITEBYTECODE": "1"})
    assert done.returncode == 0, done.stderr[-400:]


def test_shared_update_files_are_identical_in_the_sibling_app_when_present():
    for name in ("publisher_update.py", "update_controller.py", "installer_common.iss"):
        sibling = [p for p in ROOT.parent.glob(f"*/{name}") if p.resolve() != (ROOT / name).resolve()]
        if not sibling:
            pytest.skip("다른 앱 저장소가 없는 환경 (CI)")
        current = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        for other in sibling:
            data = other.read_bytes()
            # 예전 정책을 그대로 쥔 오래된 작업 트리 사본은 비교 대상이 아니다.
            if name == "installer_common.iss" and b"procedure SweepStale" in data:
                continue
            assert data.replace(b"\r\n", b"\n") == current, (name, other)


# ---------------------------------------------------------------- 오래 둔 안내: 누르면 조용히 한 번 다시 확인하고 이어 간다

def _controller(tmp_path, code="ok", busy=lambda: "", monkeypatch=None):
    monkeypatch.setattr(uc, "in_app_update_available", lambda: True)
    ctl = uc.UpdateController("1.0.0", tmp_path, lambda fn: fn(), busy_reason=busy, run_async=False)
    probes, events = [], []

    class Updater:
        def probe(self, latest):
            probes.append(latest)
            return code

    ctl.updater = lambda: Updater()
    ctl._session = FakeSession()
    ctl.listener = lambda state, info: events.append((state, info))
    return ctl, probes, events


def test_stale_signed_result_is_rechecked_quietly_and_the_download_continues(tmp_path, monkeypatch):
    ctl, probes, events = _controller(tmp_path, "ok", monkeypatch=monkeypatch)
    ctl._signed[LATEST] = (True, time.time() - 700)  # 안내가 뜬 지 10분이 넘었다
    assert ctl.start(LATEST) == ""
    assert probes == [LATEST] and ctl._session.started == [LATEST] and events == []


def test_a_fresh_result_starts_at_once_without_another_check(tmp_path, monkeypatch):
    ctl, probes, _ = _controller(tmp_path, "ok", monkeypatch=monkeypatch)
    ctl._signed[LATEST] = (True, time.time())
    assert ctl.start(LATEST) == "" and probes == [] and ctl._session.started == [LATEST]


def test_recheck_that_no_longer_matches_stops_with_the_reason_and_never_downloads(tmp_path, monkeypatch):
    for code in ("no_channel", "not_ready", "bad_signature", "offline"):
        ctl, probes, events = _controller(tmp_path, code, monkeypatch=monkeypatch)
        assert ctl.start(LATEST) == ""  # 확인은 뒤에서 끝난다
        assert probes == [LATEST] and ctl._session.started == [], code
        assert events and events[0][0] == "failed" and events[0][1]["message"], code
        assert ctl.signed_result(LATEST) is False


def test_recently_failed_check_is_not_repeated_on_every_click(tmp_path, monkeypatch):
    ctl, probes, _ = _controller(tmp_path, "ok", monkeypatch=monkeypatch)
    ctl._signed[LATEST] = (False, time.time())
    assert ctl.start(LATEST) == pu.FRIENDLY["no_channel"] and probes == [] and ctl._session.started == []


def test_app_busy_before_or_during_the_recheck_still_blocks_the_download(tmp_path, monkeypatch):
    ctl, probes, _ = _controller(tmp_path, "ok", busy=lambda: "매크로가 실행 중이라", monkeypatch=monkeypatch)
    assert "실행 중" in ctl.start(LATEST) and probes == []  # 누를 때 바쁘면 확인도 하지 않는다
    state = {"busy": ""}
    ctl, probes, events = _controller(tmp_path, "ok", busy=lambda: state["busy"], monkeypatch=monkeypatch)
    real = ctl.updater

    class Late:
        def probe(self, latest):
            state["busy"] = "분석하는 중이라"  # 확인하는 사이 앱이 일을 시작했다
            return "ok"
    ctl.updater = lambda: Late()
    assert ctl.start(LATEST) == ""
    assert ctl._session.started == [] and events[0][0] == "failed" and "분석" in events[0][1]["message"]


def test_without_public_key_start_never_checks_or_downloads(tmp_path, monkeypatch):
    ctl, probes, _ = _controller(tmp_path, "ok", monkeypatch=monkeypatch)
    monkeypatch.setattr(uc, "in_app_update_available", lambda: False)
    assert ctl.start(LATEST) == pu.FRIENDLY["no_channel"] and probes == [] and ctl._session.started == []
