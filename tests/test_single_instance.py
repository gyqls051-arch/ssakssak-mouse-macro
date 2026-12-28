import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import MagicMock

import pytest

import single_instance

ROOT = Path(__file__).resolve().parent.parent


def test_single_instance_server_and_client_temp_socket(qapp):
    key = f"ssak_macro_test_{uuid.uuid4().hex}"
    received = []
    server = single_instance.InstanceServer(received.append, server_name=key, timeout_ms=800)
    try:
        assert server.is_listening is True

        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["QT_QPA_PLATFORM"] = "offscreen"
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        code = (
            "import sys, single_instance; "
            f"sys.exit(0 if single_instance.already_running({key!r}, 800, 1) else 2)"
        )
        proc = subprocess.Popen([sys.executable, "-c", code], env=env)
        deadline = time.monotonic() + 5.0
        while (proc.poll() is None or not received) and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        rc = proc.wait(timeout=2.0)
        qapp.processEvents()

        assert rc == 0
        assert received == ["show"]
    finally:
        server.close()

    assert single_instance.already_running(server_name=key, timeout_ms=100, retries=1) is False


def test_already_running_mock_timeout_and_retry(monkeypatch):
    attempts = []

    class FlakySocket:
        def connectToServer(self, name):
            attempts.append(name)

        def waitForConnected(self, timeout_ms):
            assert timeout_ms == single_instance.HANDSHAKE_TIMEOUT_MS
            return len(attempts) == 2

        def write(self, data):
            assert data == b"show"
            return len(data)

        def flush(self):
            pass

        def bytesToWrite(self):
            return 4

        def waitForBytesWritten(self, timeout_ms):
            assert timeout_ms == single_instance.HANDSHAKE_TIMEOUT_MS
            return True

        def waitForReadyRead(self, timeout_ms):
            assert timeout_ms == single_instance.HANDSHAKE_TIMEOUT_MS
            return True

        def readAll(self):
            return b"ok"

        def disconnectFromServer(self):
            pass

    monkeypatch.setattr(single_instance, "QLocalSocket", FlakySocket)
    assert single_instance.already_running("mock_key", retries=3) is True
    assert len(attempts) == 2

    # 모든 재시도 실패 시 False
    failing = MagicMock()
    failing.return_value.waitForConnected.return_value = False
    monkeypatch.setattr(single_instance, "QLocalSocket", failing)
    assert single_instance.already_running("mock_key", retries=3) is False
    assert failing.call_count == 3


def test_already_running_returns_false_when_server_does_not_ack_ok(monkeypatch):
    """기존 창이 멈춰 ack('ok')를 돌려주지 않으면 조용히 종료하지 않고 False를 반환한다."""

    class HungSocket:
        def connectToServer(self, _name):
            pass

        def waitForConnected(self, _timeout_ms):
            return True

        def write(self, data):
            return len(data)

        def flush(self):
            pass

        def bytesToWrite(self):
            return 0

        def waitForReadyRead(self, _timeout_ms):
            return False

        def readAll(self):
            return b""

        def disconnectFromServer(self):
            pass

    monkeypatch.setattr(single_instance, "QLocalSocket", HungSocket)
    assert single_instance.already_running("hung_key", timeout_ms=50, retries=2) is False

    class BadAckSocket(HungSocket):
        def waitForReadyRead(self, _timeout_ms):
            return True

        def readAll(self):
            return b"err"

    monkeypatch.setattr(single_instance, "QLocalSocket", BadAckSocket)
    assert single_instance.already_running("bad_ack_key", timeout_ms=50, retries=2) is False


def test_duplicate_instance_server_prevented_on_windows(qapp):
    """Windows에서 같은 이름 서버를 두 번 열면 두 번째 서버는 Named Mutex로 차단된다."""
    if not single_instance.IS_WINDOWS:
        return
    key = f"ssak_macro_dup_{uuid.uuid4().hex}"
    s1 = single_instance.InstanceServer(lambda _m: None, server_name=key)
    s2 = None
    s3 = None
    try:
        assert s1.is_listening is True
        assert s1.already_locked is False

        s2 = single_instance.InstanceServer(lambda _m: None, server_name=key)
        assert s2.is_listening is False
        assert s2.already_locked is True
    finally:
        if s2 is not None:
            s2.close()
        s1.close()

    # 첫 서버를 닫으면 다시 listen 가능해야 한다.
    s3 = single_instance.InstanceServer(lambda _m: None, server_name=key)
    try:
        assert s3.is_listening is True
    finally:
        s3.close()


@pytest.mark.parametrize("as_admin", [False, True])
def test_minor3_main_checks_mutex_before_window_and_warns_when_unresponsive(qapp, monkeypatch, as_admin):
    """기존 창이 응답하지 않아 already_running()=False지만 뮤텍스 선점 시 MacroWindow 생성 전 안내 후 종료한다."""
    import app as macro_app

    class LockedServer:
        def __init__(self, on_message, parent=None):
            self.on_message = on_message
            self.parent = parent
            self.is_listening = False
            self.already_locked = True
            self.locked_by_admin = as_admin
            self.closed = False

        def close(self):
            self.closed = True

    msg_calls = []

    class SpyMessageBox:
        Information = macro_app.MessageBox.Information

        def setIcon(self, icon):
            self.icon = icon

        def setWindowTitle(self, title):
            self.title = title

        def setTextFormat(self, fmt):
            self.fmt = fmt

        def setText(self, text):
            self.text = text

        def exec(self):
            msg_calls.append((self.title, self.text, self.fmt))
            return 0

    window_ctor = MagicMock()
    monkeypatch.setattr(macro_app, "setup_logging", lambda: "macro_log.txt")
    monkeypatch.setattr(macro_app, "QApplication", lambda _argv: qapp)
    monkeypatch.setattr(macro_app, "already_running", lambda **_kwargs: False)
    monkeypatch.setattr(macro_app, "load_app_fonts", lambda: False)
    monkeypatch.setattr(macro_app, "InstanceServer", LockedServer)
    monkeypatch.setattr(macro_app, "MacroWindow", window_ctor)
    monkeypatch.setattr(macro_app, "MessageBox", SpyMessageBox)

    with pytest.raises(SystemExit) as exc_info:
        macro_app.main()

    assert exc_info.value.code == 0
    window_ctor.assert_not_called()
    assert len(msg_calls) == 1
    # 관리자 권한으로 켠 창은 멀쩡해도 답을 받을 수 없으므로 응답하지 않는다고 하지 않는다.
    assert ("응답하지" in msg_calls[0][1]) is not as_admin
    assert ("관리자 권한으로 실행 중" in msg_calls[0][1]) is as_admin
    assert msg_calls[0][2] == macro_app.Qt.PlainText
