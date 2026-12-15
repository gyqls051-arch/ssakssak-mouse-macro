"""QLocalServer/QLocalSocket 기반 단일 인스턴스 가드."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket


INSTANCE_KEY = "SSAKSSAK_MACRO_SINGLE_INSTANCE_v1"
HANDSHAKE_TIMEOUT_MS = 800
RETRY_COUNT = 3


def already_running(
    server_name: str = INSTANCE_KEY,
    timeout_ms: int = HANDSHAKE_TIMEOUT_MS,
    retries: int = RETRY_COUNT,
) -> bool:
    """기존 인스턴스가 실행 중이면 창 활성화 신호를 보내고 True를 반환한다."""
    for _ in range(max(1, retries)):
        sock = QLocalSocket()
        sock.connectToServer(server_name)
        if sock.waitForConnected(timeout_ms):
            try:
                sock.write(b"show")
                sock.flush()
                if sock.bytesToWrite() > 0:
                    sock.waitForBytesWritten(timeout_ms)
                # 서버가 메시지를 읽고 ack("ok")를 돌려줄 때까지 대기 (Windows pipe 조기 종료 방지)
                sock.waitForReadyRead(timeout_ms)
            finally:
                sock.disconnectFromServer()
            return True
    return False


class InstanceServer(QObject):
    """단일 인스턴스 IPC 서버. 새 실행 요청이 오면 콜백으로 전달한다."""

    def __init__(
        self,
        on_message: Callable[[str], None],
        server_name: str = INSTANCE_KEY,
        timeout_ms: int = HANDSHAKE_TIMEOUT_MS,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._on_message = on_message
        self._server_name = server_name
        self._timeout_ms = timeout_ms
        QLocalServer.removeServer(server_name)
        self._server = QLocalServer(self)
        self._server.listen(server_name)
        self._server.newConnection.connect(self._on_new_connection)

    @property
    def is_listening(self) -> bool:
        return self._server.isListening()

    def close(self) -> None:
        if self._server.isListening():
            self._server.close()
        QLocalServer.removeServer(self._server_name)

    def _on_new_connection(self) -> None:
        while self._server.hasPendingConnections():
            conn: Optional[QLocalSocket] = self._server.nextPendingConnection()
            if conn is None:
                return
            try:
                if conn.bytesAvailable() == 0:
                    conn.waitForReadyRead(self._timeout_ms)
                raw = bytes(conn.readAll())
                if raw:
                    data = raw.decode("utf-8", errors="ignore")
                    self._on_message(data)
                conn.write(b"ok")
                conn.flush()
            finally:
                conn.disconnectFromServer()
                conn.deleteLater()
