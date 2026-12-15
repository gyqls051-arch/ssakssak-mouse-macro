import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from unittest.mock import MagicMock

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
