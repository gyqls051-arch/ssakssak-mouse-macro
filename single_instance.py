"""QLocalServer/QLocalSocket 기반 단일 인스턴스 가드."""
from __future__ import annotations

import logging
import os
import sys
from typing import Callable, Optional

from PySide6.QtCore import QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

IS_WINDOWS = sys.platform.startswith("win")
ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _kernel32.CreateMutexW.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
else:
    _kernel32 = None


# installer.iss 의 MyAppMutex(Local\ 뒤의 이름)와 같아야 한다(앱 안 업데이트 때 설치 프로그램이 앱이 끝나기를 기다린다).
# SSAK_MACRO_INSTANCE_KEY 는 시험용: 실제로 쓰는 앱 창을 건드리지 않고 설치·다시 켜기를 시험할 때만 다른 이름을 준다.
INSTANCE_KEY = os.environ.get("SSAK_MACRO_INSTANCE_KEY") or "SSAKSSAK_MACRO_SINGLE_INSTANCE_v1"
HANDSHAKE_TIMEOUT_MS = 800
RETRY_COUNT = 3


def already_running(
    server_name: str = INSTANCE_KEY,
    timeout_ms: int = HANDSHAKE_TIMEOUT_MS,
    retries: int = RETRY_COUNT,
) -> bool:
    """기존 인스턴스가 살아 있고 ack('ok')로 응답하면 True를 반환한다."""
    for _ in range(max(1, retries)):
        sock = QLocalSocket()
        sock.connectToServer(server_name)
        if sock.waitForConnected(timeout_ms):
            try:
                sock.write(b"show")
                sock.flush()
                if sock.bytesToWrite() > 0:
                    sock.waitForBytesWritten(timeout_ms)
                # 서버가 메시지를 읽고 ack("ok")를 돌려줄 때까지 대기 (Windows pipe 조기 종료 및 멈춘 인스턴스 오탐 방지)
                if sock.waitForReadyRead(timeout_ms):
                    ack = bytes(sock.readAll()).strip()
                    if ack == b"ok":
                        return True
                    logging.warning("단일 인스턴스 서버로부터 예상치 못한 응답을 받았습니다: %r", ack)
                else:
                    logging.warning("기존 인스턴스 서버 응답(ack) 대기 시간 초과")
            finally:
                sock.disconnectFromServer()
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
        self._mutex_handle = None
        self._already_locked = False
        self._locked_by_admin = False
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_new_connection)

        if IS_WINDOWS and _kernel32 is not None:
            # Windows Named Pipe는 같은 이름으로 둘 이상 listen이 성공할 수 있어
            # 커널 Named Mutex로 동시 실행 레이스를 차단한다.
            mutex_name = f"Local\\{server_name}"
            handle = _kernel32.CreateMutexW(None, False, mutex_name)
            err = ctypes.get_last_error()
            if handle:
                if err == ERROR_ALREADY_EXISTS:
                    _kernel32.CloseHandle(handle)
                    self._already_locked = True
                    logging.warning("단일 인스턴스 뮤텍스가 이미 선점되어 있습니다: %s", server_name)
                    return
                self._mutex_handle = handle
            elif err == ERROR_ACCESS_DENIED:
                # 관리자 권한으로 켜 둔 창의 뮤텍스는 있어도 열 수 없다. 둘 다 켜지면 F9 한 번에 두 번씩 클릭한다.
                self._already_locked = self._locked_by_admin = True
                logging.warning("다른 권한으로 실행 중인 인스턴스가 있습니다: %s", server_name)
                return
            else:
                logging.warning("단일 인스턴스 뮤텍스 생성 실패 (err=%s)", err)

        QLocalServer.removeServer(server_name)
        if not self._server.listen(server_name):
            logging.warning(
                "단일 인스턴스 서버 listen 실패 (%s): %s",
                server_name,
                self._server.errorString(),
            )
            self._release_mutex()

    @property
    def is_listening(self) -> bool:
        return self._server.isListening()

    @property
    def already_locked(self) -> bool:
        return self._already_locked

    @property
    def locked_by_admin(self) -> bool:
        return self._locked_by_admin

    def _release_mutex(self) -> None:
        if self._mutex_handle is not None and _kernel32 is not None:
            _kernel32.CloseHandle(self._mutex_handle)
            self._mutex_handle = None

    def close(self) -> None:
        if self._server.isListening():
            self._server.close()
        QLocalServer.removeServer(self._server_name)
        self._release_mutex()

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
