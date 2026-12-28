"""
싹싹매크로 (SsakSsak Macro)
Native PySide6 Desktop Application — Windows / macOS

UI: 색 · 글꼴 · 부품은 ui_kit.py 에 있고, 이 파일은 화면 구성과 매크로 동작을 맡는다.

macOS 참고: pynput 전역 단축키/마우스 제어는 시스템 설정 > 개인정보 보호 및 보안에서
'손쉬운 사용'과 '입력 모니터링' 권한을 앱(또는 터미널/Python)에 허용해야 동작한다.
"""
import html
import json
import sys
import os
import secrets
import re
import stat
import time
import logging
import threading
import subprocess
from pathlib import Path
from logging.handlers import RotatingFileHandler
from collections import deque
from datetime import datetime
from urllib.parse import urlsplit

IS_WINDOWS = sys.platform.startswith("win")
IS_MACOS = sys.platform == "darwin"

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as _wintypes

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QSpinBox, QComboBox, QButtonGroup,
    QRadioButton, QTextEdit, QDateTimeEdit,
    QFrame, QSlider, QScrollArea, QSizePolicy, QSpacerItem
)
from PySide6.QtCore import Qt, QEvent, QTimer, Signal, QObject, QDate, QDateTime, QTime, QRect, QRectF, QUrl
from PySide6.QtGui import (
    QColor, QPainter, QPainterPath, QPixmap, QDesktopServices, QGuiApplication
)

from pynput import keyboard
from pynput.mouse import Button, Controller as MouseController


from ui_kit import (
    BANNER_FALLBACK, BANNER_FALLBACK_INK, EdgeGrips, HeaderBar, HeroText, KeyboardFocusMixin,
    MessageBox, PageStack, PictureLabel, RunProgress, Theme, ThemedIconButton, ToggleSwitch,
    app_icon, build_stylesheet, load_app_fonts, make_palette, plain_label, resource_path,
    row_layout, rule_line, set_property, soften_window_frame, system_theme, ui_font,
)

APP_NAME = "싹싹매크로"
# 작업 표시줄이 파이썬이 아닌 이 앱으로 묶고 이 앱의 그림을 쓰게 하는 이름. 바꾸면 고정해 둔 아이콘이 끊긴다.
APP_USER_MODEL_ID = "SsakKimchi.MouseMacro"
MODE_NAMES = ("카운트다운", "시간 지정", "반복 클릭")

# ─── 버전 / 자동 업데이트 ───
# 배포 시 APP_VERSION 과 릴리스 태그를 맞출 것 (CI 가 tag==APP_VERSION 검증).
APP_VERSION = "1.0.7"
UPDATE_REPO = "ssakssak-mouse-macro"
# 이 앱의 공개 저장소 루트에 둔 version.json. CI 가 태그 릴리스 때 자동 갱신한다.
VERSION_INFO_URL = f"https://raw.githubusercontent.com/gyqls051-arch/{UPDATE_REPO}/main/version.json"
OFFCUT_PROMO_URL = "https://www.offcut.dev/"
OFFCUT_BANNER_REL_PATH = os.path.join("assets", "promo", "banner.png")
OFFCUT_BANNER_ALT_TEXT = "광고: OFFCUT — 프리미어 프로 AI 컷편집·자막 플러그인 (https://www.offcut.dev/)"
OFFCUT_BANNER_BG = "#001eff"
OFFCUT_BANNER_ASPECT = 1680.0 / 200.0
OFFCUT_BANNER_MIN_H = 44
OFFCUT_BANNER_MAX_H = 62

from ssak_update import (
    SNOOZE_DAYS,
    UpdateAlertPrefs,
    check_for_update,
    clear_alert_suppression,
    format_update_notice,
    load_alert_prefs,
    save_alert_prefs,
    set_auto_check_enabled,
    should_auto_check,
    should_show_update_alert,
    skip_update_version,
    snooze_update_alerts,
    _is_safe_http_url,
)
import update_product
from update_controller import UpdateController, in_app_update_available
from single_instance import InstanceServer, already_running


# ─── Safety limits (폭주 클릭 / 비상 정지) ───
# 반복 클릭 간격의 합리적 하한. 1ms는 사실상 시스템을 마비시킬 수 있어 막는다.
MIN_INTERVAL_MS = 10
# 무한 반복 모드에서도 적용되는 안전 상한. 둘 중 하나라도 도달하면 자동 정지한다.
MAX_RUNTIME_SECONDS = 60 * 60        # 최대 실행 시간 (1시간)
MAX_TOTAL_CLICKS = 1_000_000         # 최대 총 클릭 횟수
# 마우스 커서를 화면 네 모서리 안쪽(px 이내)으로 밀면 즉시 비상 정지한다.
CORNER_FAILSAFE_MARGIN_PX = 2
# 예약은 몇 시간씩 기다리기도 해서, 그사이 커서가 모서리에 스쳐도 취소하지 않는다. 클릭이 이만큼(초) 남았을 때부터
# 모서리 비상 정지를 켠다. 남은 시간을 보고 커서를 모서리로 밀기에 넉넉하면서, 우연히 닿을 틈은 짧은 길이다.
SCHEDULE_CORNER_WINDOW_S = 5
# 고정 좌표 반복 클릭 중 커서가 직전 고정 좌표에서 이 거리(px) 이상 벗어나면 즉시 비상 정지한다.
CURSOR_MOVE_FAILSAFE_PX = 25
# 고정 좌표 없이 시작 버튼으로 반복 클릭을 켤 때 커서를 창 밖으로 옮길 여유 시간(초).
BUTTON_START_DELAY_SECONDS = 3.0
# 예정 시각을 이보다 많이(초) 지났으면 누르지 않는다 (시스템 시각 변경·절전 복귀·긴 멈춤).
CLICK_LATE_TOLERANCE_S = 0.5
# 반복 클릭은 잠깐의 멈춤은 허용하되, 이보다 길게(초) 멈췄으면 절전 복귀로 보고 정지한다.
INTERVAL_LATE_TOLERANCE_S = 5.0
# 커서를 고정 좌표로 옮긴 뒤 대상 프로그램이 반응할 때까지 기다리는 시간(초).
CURSOR_SETTLE_SECONDS = 0.005
# 종료 처리(진행 중인 누름·작업 스레드·버튼 해제 기다리기)에 쓰는 전체 기한(초).
SHUTDOWN_DEADLINE_S = 2.0
# 새로 시작할 때 눌린 채 남은 버튼을 다시 떼어 보며 기다리는 시간(초).
HELD_RELEASE_WAIT_S = 0.3
# 화면 좌표로 받아들이는 최대 절댓값. 이보다 큰 값은 Qt/Win32 32비트 정수를 넘길 수 있다.
COORD_LIMIT = 100_000
WINDOW_SIZE_LIMIT = 16_384
WINDOW_MIN_W, WINDOW_MIN_H = 420, 520
WINDOW_DEFAULT_W, WINDOW_DEFAULT_H = 940, 780
# 이 폭부터 설정과 기록을 나란히 두고, 아주 넓으면 내용 폭을 이만큼까지만 늘린다(논리 px).
WIDE_LAYOUT_W, CONTENT_MAX_W = 820, 1200
SIDE_SETTINGS_MIN_H = 780  # 이 높이부터는 멈춤·업데이트 설정을 오른쪽 빈 자리로 옮긴다
LOG_LINES = 500
# 작업 영역에서 제목 표시줄·테두리 몫으로 남겨 두는 크기(논리 px).
WINDOW_FRAME_W, WINDOW_FRAME_H = 16, 40
# 창을 다시 끌어올 수 있으려면 제목 표시줄이 이만큼은 화면에 보여야 한다(논리 px).
WINDOW_GRAB_W, WINDOW_GRAB_H = 120, 32
SETTINGS_SCHEMA_VERSION = 1
_MAX_SETTINGS_BYTES = 65_536

UPDATE_REASON_LABELS = {
    "unsigned_current": "현재 실행 파일 미서명",
    "unsigned_download": "다운로드 파일 미서명",
    "tag_not_found": "공식 릴리스 태그 없음",
    "tag_mismatch": "릴리스 버전 정보 불일치",
    "network_error": "네트워크 연결 오류",
    "hash_mismatch": "파일 무결성(SHA-256) 불일치",
    "signature_mismatch": "디지털 서명·제품 정보 불일치",
    "symlink_rejected": "링크 경로 차단",
    "unknown": "원인 미확인 오류",
}


def is_safe_offcut_url(url: object) -> bool:
    """OFFCUT 배너 링크는 HTTPS https://www.offcut.dev/ (및 https://offcut.dev/)만 허용한다."""
    if not isinstance(url, str) or "\\" in url or any(c.isspace() or ord(c) < 32 for c in url):
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and parsed.hostname in ("offcut.dev", "www.offcut.dev")
        and parsed.username is None
        and parsed.password is None
        and parsed.port in (None, 443)
        and parsed.path in ("", "/")
        and not parsed.query
        and not parsed.fragment
    )


def is_safe_release_url(url: object) -> bool:
    """공식 GitHub 릴리스 HTTPS URL인지 검증한다."""
    return bool(_is_safe_http_url(url))


def is_cursor_in_failsafe_corner(
    x: int,
    y: int,
    screen_geometries: list[tuple[int, int, int, int]] | tuple[tuple[int, int, int, int], ...],
    margin: int = CORNER_FAILSAFE_MARGIN_PX,
) -> bool:
    """커서 좌표 (x, y)가 어느 모니터의 네 모서리(margin px 이내)에 있는지 판정한다."""
    valid = [(int(sx), int(sy), int(sw), int(sh)) for sx, sy, sw, sh in screen_geometries if sw > 0 and sh > 0]
    if not valid:
        return False

    m = max(0, int(margin))

    def _in_screen_corner(px: int, py: int) -> bool:
        for sx, sy, sw, sh in valid:
            right = sx + sw - 1
            bottom = sy + sh - 1
            if sx <= px <= right and sy <= py <= bottom:
                near_h = (px - sx <= m) or (right - px <= m)
                near_v = (py - sy <= m) or (bottom - py <= m)
                if near_h and near_v:
                    return True
        return False

    ix, iy = int(x), int(y)
    if _in_screen_corner(ix, iy):
        return True

    # 일부 OS/배율 환경에서 커서가 화면 가장자리 1~2px 바깥으로 보고되는 경우 보정
    min_x = min(s[0] for s in valid)
    min_y = min(s[1] for s in valid)
    max_x = max(s[0] + s[2] - 1 for s in valid)
    max_y = max(s[1] + s[3] - 1 for s in valid)
    cx = min(max(ix, min_x), max_x)
    cy = min(max(iy, min_y), max_y)
    if abs(ix - cx) <= m + 1 and abs(iy - cy) <= m + 1:
        return _in_screen_corner(cx, cy)
    return False


def is_cursor_moved_away(
    cur_x: int,
    cur_y: int,
    anchor_x: int,
    anchor_y: int,
    threshold_px: int = CURSOR_MOVE_FAILSAFE_PX,
) -> bool:
    """현재 커서가 직전 고정 클릭 좌표에서 threshold_px 이상 벗어났는지 판정한다."""
    dx = int(cur_x) - int(anchor_x)
    dy = int(cur_y) - int(anchor_y)
    t = max(1, int(threshold_px))
    return (dx * dx + dy * dy) >= (t * t)


def is_point_in_geometries(
    x: int,
    y: int,
    screen_geometries: list[tuple[int, int, int, int]] | tuple[tuple[int, int, int, int], ...],
) -> bool:
    """좌표 (x, y)가 현재 모니터 영역 중 하나 안에 있는지 판정한다."""
    ix, iy = int(x), int(y)
    for sx, sy, sw, sh in screen_geometries:
        sx, sy, sw, sh = int(sx), int(sy), int(sw), int(sh)
        if sw > 0 and sh > 0 and sx <= ix < sx + sw and sy <= iy < sy + sh:
            return True
    return False


def is_point_in_rect(x: int, y: int, rect: tuple[int, int, int, int] | None) -> bool:
    """좌표 (x, y)가 (left, top, right, bottom) 사각형 내부에 있는지 판정한다."""
    if rect is None:
        return False
    left, top, right, bottom = rect
    return left <= int(x) < right and top <= int(y) < bottom


def _steady_now() -> float:
    """시스템 시각 변경의 영향을 받지 않고, 절전 중에도 흐르는 초 단위 시계."""
    if IS_MACOS:
        # macOS의 time.monotonic()은 절전 중 멈추지만 CLOCK_MONOTONIC은 계속 흐른다.
        return time.clock_gettime(time.CLOCK_MONOTONIC)
    return time.monotonic()


def _whole_second_qdatetime(qdt: QDateTime) -> QDateTime:
    """QDateTime의 숨은 밀리초 성분을 0으로 맞춘다."""
    t = qdt.time()
    return QDateTime(qdt.date(), QTime(t.hour(), t.minute(), t.second(), 0))


def _truncate_datetime_ms(dt: datetime) -> datetime:
    """datetime의 마이크로초 성분을 0으로 맞춘다."""
    return dt.replace(microsecond=0)


if IS_WINDOWS:
    class _WIN_RECT(ctypes.Structure):
        _fields_ = [
            ("left", _wintypes.LONG),
            ("top", _wintypes.LONG),
            ("right", _wintypes.LONG),
            ("bottom", _wintypes.LONG),
        ]

    class _WIN_MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", _wintypes.DWORD),
            ("rcMonitor", _WIN_RECT),
            ("rcWork", _WIN_RECT),
            ("dwFlags", _wintypes.DWORD),
        ]

    _WIN_LPRECT = ctypes.POINTER(_WIN_RECT)
    _WIN_LPMONITORINFO = ctypes.POINTER(_WIN_MONITORINFO)
    _WIN_MONITOR_ENUM_PROC = ctypes.WINFUNCTYPE(
        _wintypes.BOOL,
        _wintypes.HMONITOR,
        _wintypes.HDC,
        _WIN_LPRECT,
        _wintypes.LPARAM,
    )
    _win_user32 = ctypes.WinDLL("user32", use_last_error=True)
    _win_user32.EnumDisplayMonitors.argtypes = [
        _wintypes.HDC,
        _WIN_LPRECT,
        _WIN_MONITOR_ENUM_PROC,
        _wintypes.LPARAM,
    ]
    _win_user32.EnumDisplayMonitors.restype = _wintypes.BOOL
    _win_user32.GetMonitorInfoW.argtypes = [
        _wintypes.HMONITOR,
        _WIN_LPMONITORINFO,
    ]
    _win_user32.GetMonitorInfoW.restype = _wintypes.BOOL
    _win_user32.GetWindowRect.argtypes = [
        _wintypes.HWND,
        _WIN_LPRECT,
    ]
    _win_user32.GetWindowRect.restype = _wintypes.BOOL
    _win_user32.WindowFromPoint.argtypes = [_wintypes.POINT]
    _win_user32.WindowFromPoint.restype = _wintypes.HWND
    _win_user32.GetWindowThreadProcessId.argtypes = [
        _wintypes.HWND,
        ctypes.POINTER(_wintypes.DWORD),
    ]
    _win_user32.GetWindowThreadProcessId.restype = _wintypes.DWORD
else:
    _win_user32 = None


def _get_windows_monitor_geometries() -> list[tuple[int, int, int, int]]:
    """Windows EnumDisplayMonitors/GetMonitorInfoW로 pynput(GetCursorPos)과 동일한 물리 픽셀 모니터 좌표를 조회한다."""
    if not IS_WINDOWS or _win_user32 is None:
        return []
    try:
        rects: list[tuple[int, int, int, int]] = []

        def _cb(hmon, _hdc, _lprect, _lparam):
            mi = _WIN_MONITORINFO()
            mi.cbSize = ctypes.sizeof(_WIN_MONITORINFO)
            if _win_user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                r = mi.rcMonitor
                w = int(r.right) - int(r.left)
                h = int(r.bottom) - int(r.top)
                if w > 0 and h > 0:
                    rects.append((int(r.left), int(r.top), w, h))
            return True

        if not _win_user32.EnumDisplayMonitors(None, None, _WIN_MONITOR_ENUM_PROC(_cb), 0):
            return []
        return rects
    except Exception as e:
        logging.warning(f"Windows 모니터 물리 좌표 조회 실패: {e}")
        return []


def _get_window_pid_at(x: int, y: int) -> int:
    """Windows에서 화면 좌표 (x, y)에 실제로 보이는 맨 위 창의 프로세스 번호를 반환한다 (없으면 0)."""
    hwnd = _win_user32.WindowFromPoint(_wintypes.POINT(int(x), int(y)))
    if not hwnd:
        return 0
    pid = _wintypes.DWORD(0)
    _win_user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _get_windows_hook_handle(listener) -> tuple[bool, int | None]:
    """Windows pynput 리스너의 실제 Win32 훅 핸들을 조회한다.

    pynput 1.8.2 Windows 백엔드는 Listener 인스턴스에 훅 핸들을 직접 저장하지 않고
    `pynput._util.win32.SystemHook._HOOKS[listener.ident]._hook`에 보관한다.
    (주의: Python 3.13의 threading.Thread._handle은 스레드 핸들이지 Win32 HHOOK이 아니다.)

    Returns:
        (inspected, handle):
        - inspected=True, handle=양수: 유효한 훅 핸들 등록됨
        - inspected=True, handle=0 또는 None: 훅 등록 실패(NULL) 또는 미등록
        - inspected=False, handle=None: Win32 pynput 훅 구조가 없는 리스너(타 OS/단순 테스트 더블)
    """
    if not IS_WINDOWS or listener is None:
        return (False, None)
    try:
        from pynput._util.win32 import SystemHook
    except Exception:
        SystemHook = None

    ident = getattr(listener, "ident", None)
    if SystemHook is not None and ident is not None:
        hook_obj = SystemHook._HOOKS.get(ident)
        if hook_obj is not None:
            return (True, getattr(hook_obj, "_hook", None))
        if hasattr(listener, "_message_loop"):
            return (True, None)

    if hasattr(listener, "_hook"):
        return (True, getattr(listener, "_hook"))
    return (False, None)


def get_monitor_geometries() -> list[tuple[int, int, int, int]]:
    """마우스 컨트롤러(pynput)와 동일한 좌표계의 모니터 영역 리스트 (x, y, w, h)를 반환한다.

    - Windows: GetCursorPos/SetCursorPos와 동일하게 Win32 EnumDisplayMonitors 물리 픽셀 좌표를 사용한다.
      (100%/125%/150%/200% 혼합 배율 및 좌측 음수 좌표 모니터에서 Qt 논리 좌표 불일치를 방지한다.)
    - macOS: pynput(CoreGraphics)과 동일한 Quartz 논리 포인트 좌표인 QScreen.geometry()를 사용한다.
    - 기타 OS / Win32 폴백: Qt QScreen.geometry()를 반환한다.
    """
    if IS_WINDOWS:
        win_rects = _get_windows_monitor_geometries()
        if win_rects:
            return win_rects
        if threading.current_thread() is not threading.main_thread():
            # 워커 스레드에서는 Qt 화면 목록을 읽지 않는다. 확인 불가는 '모니터 없음'으로 본다.
            return []

    screens = QGuiApplication.screens()
    if not screens:
        return [(0, 0, 1920, 1080)]
    rects: list[tuple[int, int, int, int]] = []
    for s in screens:
        g = s.geometry()
        w, h = int(g.width()), int(g.height())
        if w > 0 and h > 0:
            rects.append((int(g.x()), int(g.y()), w, h))
    return rects or [(0, 0, 1920, 1080)]


# ─── Sleep Prevention (Windows: SetThreadExecutionState / macOS: caffeinate) ───
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

# macOS: caffeinate 자식 프로세스가 살아있는 동안 절전이 막힌다.
_caffeinate_proc = None

def prevent_sleep():
    """OS가 절전 모드로 들어가지 않도록 방지"""
    global _caffeinate_proc
    if IS_WINDOWS:
        ctypes.windll.kernel32.SetThreadExecutionState(
            ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
        )
    elif IS_MACOS:
        if _caffeinate_proc is None or _caffeinate_proc.poll() is not None:
            # -d 디스플레이, -i 유휴, -m 디스크, -s 시스템(AC 전원) 절전 방지
            # -w: 앱이 강제 종료되어도 caffeinate 가 남아 절전을 계속 막지 않게 한다.
            _caffeinate_proc = subprocess.Popen(["/usr/bin/caffeinate", "-dims", "-w", str(os.getpid())])

def allow_sleep():
    """절전 방지 해제"""
    global _caffeinate_proc
    if IS_WINDOWS:
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    elif IS_MACOS:
        if _caffeinate_proc is not None:
            _caffeinate_proc.terminate()
            _caffeinate_proc = None


# ─── File Logging ───
def _log_dir():
    """사용자별 앱데이터 폴더를 우선 사용.
    Windows: %LOCALAPPDATA%\\SsakSsakMacro / macOS: ~/Library/Logs/SsakSsakMacro.
    실기 시험에서는 SSAK_MACRO_CONFIG_DIR처럼 SSAK_MACRO_LOG_DIR로 분리할 수 있다.
    실패하면 EXE/스크립트 옆으로 폴백한다."""
    override = os.environ.get('SSAK_MACRO_LOG_DIR')
    if override:
        d = os.path.expanduser(override)
    elif IS_MACOS:
        d = os.path.expanduser('~/Library/Logs/SsakSsakMacro')
    else:
        base = os.environ.get('LOCALAPPDATA') or os.environ.get('APPDATA')
        if base:
            d = os.path.join(base, 'SsakSsakMacro')
        else:
            d = os.path.dirname(os.path.abspath(sys.argv[0]))
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        d = os.path.dirname(os.path.abspath(sys.argv[0]))
    return d


def setup_logging():
    log_dir = _log_dir()
    log_path = os.path.join(log_dir, 'macro_log.txt')
    try:
        handler = RotatingFileHandler(
            log_path, maxBytes=512 * 1024, backupCount=3, encoding='utf-8'
        )
    except OSError:
        handler = logging.NullHandler()  # 기록할 수 없는 폴더여도 앱은 켜져야 한다
    handler.setFormatter(logging.Formatter(
        '%(asctime)s [%(levelname)s] %(message)s', datefmt='%Y-%m-%d %H:%M:%S'
    ))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    # 중복 핸들러 방지 (재호출 대비)
    for h in list(root.handlers):
        root.removeHandler(h)
    root.addHandler(handler)
    logging.info('=== 싹싹매크로 시작 ===')
    return log_path


# ─── Settings & State Persistence (원자적 교체 + 손상 복구) ───
def _config_dir(override: str | os.PathLike[str] | None = None) -> Path:
    """사용자 설정 폴더 경로를 반환한다.
    Windows: %LOCALAPPDATA%\\SsakSsakMacro / macOS: ~/Library/Application Support/SsakSsakMacro.
    테스트 격리를 위해 SSAK_MACRO_CONFIG_DIR 환경변수 또는 override 인자를 지원한다."""
    if override is not None:
        return Path(override)
    env_dir = os.environ.get("SSAK_MACRO_CONFIG_DIR")
    if env_dir:
        return Path(env_dir)
    if IS_MACOS:
        return Path.home() / "Library" / "Application Support" / "SsakSsakMacro"
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if base:
        return Path(base) / "SsakSsakMacro"
    return Path(os.path.dirname(os.path.abspath(sys.argv[0])))


def _is_link_or_reparse(path: Path) -> bool:
    try:
        if os.path.islink(path):
            return True
    except OSError:
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if isjunction is not None:
        try:
            if isjunction(path):
                return True
        except OSError:
            return True
    try:
        st = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(getattr(st, "st_file_attributes", 0) & reparse_flag)


def _check_plain_settings_path(path: Path) -> None:
    candidate = path.absolute()
    for component in (candidate, *candidate.parents):
        if _is_link_or_reparse(component):
            raise OSError(f"Refusing to access symlink or reparse point: {component}")


def _clean_int(value: object, default: int, min_val: int, max_val: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return max(min_val, min(max_val, value))


def _clean_bool(value: object, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def default_macro_settings() -> dict:
    return {
        "schema_version": SETTINGS_SCHEMA_VERSION,
        "locked_coords": None,
        "use_locked": False,
        "active_tab": 0,
        "delay_h": 0,
        "delay_m": 0,
        "delay_s": 5,
        "schedule_ms": 0,
        "interval_val": 100,
        "interval_unit": 0,
        "interval_infinite": True,
        "click_count": 10,
        "click_type": 0,
        "corner_failsafe": True,
        "stop_on_move": True,
        "window_geometry": None,
    }


def normalize_macro_settings(data: object) -> dict:
    defaults = default_macro_settings()
    if not isinstance(data, dict):
        return defaults

    raw_coords = data.get("locked_coords")
    locked_coords = None
    if (
        isinstance(raw_coords, (list, tuple))
        and len(raw_coords) == 2
        and not isinstance(raw_coords[0], bool)
        and not isinstance(raw_coords[1], bool)
        and isinstance(raw_coords[0], int)
        and isinstance(raw_coords[1], int)
    ):
        # 범위를 넘는 값은 상한으로 잘라 두면 불러올 때 '화면 밖 좌표'로 안내된다.
        locked_coords = [max(-COORD_LIMIT, min(COORD_LIMIT, v)) for v in raw_coords]

    raw_geom = data.get("window_geometry")
    window_geometry = None
    if isinstance(raw_geom, dict):
        gx, gy = raw_geom.get("x"), raw_geom.get("y")
        gw, gh = raw_geom.get("width"), raw_geom.get("height")
        if (
            all(not isinstance(v, bool) and isinstance(v, int) for v in (gx, gy, gw, gh))
            and abs(gx) <= COORD_LIMIT
            and abs(gy) <= COORD_LIMIT
            and 0 < gw <= WINDOW_SIZE_LIMIT
            and 0 < gh <= WINDOW_SIZE_LIMIT
        ):
            window_geometry = {"x": int(gx), "y": int(gy), "width": int(gw), "height": int(gh)}

    return {
        "schema_version": SETTINGS_SCHEMA_VERSION,
        "locked_coords": locked_coords,
        "use_locked": _clean_bool(data.get("use_locked"), defaults["use_locked"]),
        "active_tab": _clean_int(data.get("active_tab"), defaults["active_tab"], 0, 2),
        "delay_h": _clean_int(data.get("delay_h"), defaults["delay_h"], 0, 99),
        "delay_m": _clean_int(data.get("delay_m"), defaults["delay_m"], 0, 59),
        "delay_s": _clean_int(data.get("delay_s"), defaults["delay_s"], 0, 59),
        "schedule_ms": _clean_int(data.get("schedule_ms"), defaults["schedule_ms"], 0, 999),
        "interval_val": _clean_int(data.get("interval_val"), defaults["interval_val"], 1, 999999),
        "interval_unit": _clean_int(data.get("interval_unit"), defaults["interval_unit"], 0, 1),
        "interval_infinite": _clean_bool(data.get("interval_infinite"), defaults["interval_infinite"]),
        "click_count": _clean_int(data.get("click_count"), defaults["click_count"], 1, 999999),
        "click_type": _clean_int(data.get("click_type"), defaults["click_type"], 0, 2),
        "corner_failsafe": _clean_bool(data.get("corner_failsafe"), defaults["corner_failsafe"]),
        "stop_on_move": _clean_bool(data.get("stop_on_move"), defaults["stop_on_move"]),
        "window_geometry": window_geometry,
    }


def load_macro_settings(path: str | os.PathLike[str]) -> tuple[dict, bool]:
    """설정 JSON을 읽는다. 파일이 없으면 기본값(recovered=False), 손상·오류 시 기본값(recovered=True)을 반환한다."""
    target = Path(path)
    try:
        _check_plain_settings_path(target)
        try:
            st = os.lstat(target)
        except FileNotFoundError:
            return default_macro_settings(), False
        if not stat.S_ISREG(st.st_mode) or st.st_size > _MAX_SETTINGS_BYTES:
            logging.warning("설정 파일이 비정상적이거나 너무 커서 기본값으로 복구합니다.")
            return default_macro_settings(), True
        with target.open("rb") as f:
            fst = os.fstat(f.fileno())
            if not stat.S_ISREG(fst.st_mode) or fst.st_size > _MAX_SETTINGS_BYTES:
                logging.warning("설정 파일 상태가 변경되어 기본값으로 복구합니다.")
                return default_macro_settings(), True
            raw = f.read(_MAX_SETTINGS_BYTES + 1)
        if len(raw) > _MAX_SETTINGS_BYTES:
            logging.warning("설정 파일 크기 상한 초과로 기본값으로 복구합니다.")
            return default_macro_settings(), True
        data = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(data, dict):
            logging.warning("설정 파일 루트가 객체가 아니어서 기본값으로 복구합니다.")
            return default_macro_settings(), True
        return normalize_macro_settings(data), False
    except (OSError, ValueError, TypeError, OverflowError, RecursionError, UnicodeDecodeError) as exc:
        logging.warning(f"설정 파일 읽기 실패로 기본값으로 복구합니다: {exc}")
        return default_macro_settings(), True


def _create_temp_file(folder: Path, prefix: str) -> tuple[int, str]:
    """folder에 새 임시 파일을 만든다. 만들 수 없는 폴더면 바로 OSError.

    tempfile.mkstemp는 Windows에서 쓰기 거부를 이름 충돌로 보고 거의 끝없이 다시 시도해 앱이 멈춘다.
    """
    for _ in range(10):
        name = os.path.join(folder, f"{prefix}{secrets.token_hex(8)}.tmp")
        try:
            return os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), name
        except FileExistsError:
            continue
    raise FileExistsError("임시 파일 이름을 정하지 못했습니다.")


def _check_can_save(folder: Path) -> None:
    """folder에 파일을 만들 수 없으면 OSError. ssak_update의 저장이 mkstemp에서 멈추지 않게 먼저 부른다."""
    _check_plain_settings_path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    fd, name = _create_temp_file(folder, ".probe.")
    os.close(fd)
    os.unlink(name)


def save_macro_settings(path: str | os.PathLike[str], data: dict, *, keep_previous: bool = False) -> dict:
    """설정을 임시 파일 + os.replace로 원자적 저장한다.

    keep_previous면 읽지 못한 기존 파일을 덮어쓰지 않고 .bak으로 옮겨 둔다. 옮기지 못하면 저장하지 않는다."""
    normalized = normalize_macro_settings(data)
    target = Path(path)
    _check_plain_settings_path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    _check_plain_settings_path(target)
    payload = json.dumps(normalized, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = _create_temp_file(target.parent, f".{target.name}.")
    f = None
    try:
        f = os.fdopen(fd, "w", encoding="utf-8", newline="\n")
        with f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        _check_plain_settings_path(target)
        if keep_previous:
            try:
                os.replace(target, target.with_name(target.name + ".bak"))
            except FileNotFoundError:
                pass
        os.replace(tmp_name, target)
    except BaseException:
        if f is None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return normalized


class _NoWheelUnlessFocusedFilter(QObject):
    """초점이 없는 입력 위젯 위에서 굴린 휠을 무시하고 페이지 스크롤로 넘긴다."""

    def __init__(self, scroll_area: QScrollArea | None, parent=None):
        super().__init__(parent)
        self._scroll_area = scroll_area

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel and not watched.hasFocus():
            event.ignore()
            if self._scroll_area is not None and self._scroll_area.viewport() is not None:
                QApplication.sendEvent(self._scroll_area.viewport(), event)
            return True
        return super().eventFilter(watched, event)


# ─── Signal Bridge (thread-safe UI updates) ───
class SignalBridge(QObject):
    log_signal = Signal(str, str)          # message, type
    status_signal = Signal(str)            # status text
    coord_locked_signal = Signal(int, int) # x, y
    countdown_tick = Signal(float, float)  # remaining, total
    click_done_signal = Signal(str)        # info
    interval_count_signal = Signal(int, int)  # done, max
    reset_ring_signal = Signal()           # ask GUI thread to clear the ring
    release_sleep_signal = Signal(object)  # run_id (or None) -> release sleep prevention on GUI thread
    update_signal = Signal(dict)           # ssak_update 결과 → GUI 스레드로 marshal
    ui_call = Signal(object)               # 일하는 스레드가 GUI 스레드에서 부를 함수를 넘긴다(앱 안 업데이트)
    failsafe_triggered_signal = Signal(int, int)  # corner failsafe (x, y)
    move_failsafe_triggered_signal = Signal(int, int, int, int)  # (cur_x, cur_y, anchor_x, anchor_y)
    worker_finished_signal = Signal(object)  # run_id (or None) -> restore GUI running state
    feedback_signal = Signal(str, str, str)  # level, title, body
    schedule_missed_signal = Signal(object)  # run_id (or None) -> 예약이 클릭 없이 끝났음을 창 알림으로 알린다
    hotkey_start_signal = Signal(int)      # F9 from pynput thread (stop_seq) -> GUI thread (QueuedConnection)
    hotkey_stop_signal = Signal()          # F10 from pynput thread -> GUI thread (QueuedConnection)


# ─── OFFCUT Horizontal Image Banner (always visible, offline bundled, HiDPI ratio-safe) ───
class OffcutBannerWidget(QFrame):
    clicked = Signal()
    focus_radius = 10.0

    def __init__(self, image_path: str, *, alt_text: str = OFFCUT_BANNER_ALT_TEXT, parent=None):
        super().__init__(parent)
        self.setObjectName("promoBanner")
        self._image_path = str(image_path or "")
        self.alt_text = str(alt_text)
        self._pixmap = QPixmap(self._image_path) if self._image_path and os.path.isfile(self._image_path) else QPixmap()
        self._aspect = (
            float(self._pixmap.width()) / float(self._pixmap.height())
            if (not self._pixmap.isNull() and self._pixmap.height() > 0)
            else OFFCUT_BANNER_ASPECT
        )
        self._scaled_cache_key: tuple[int, int, float] | None = None
        self._scaled_cache: QPixmap | None = None

        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(self.alt_text)
        self.setAccessibleDescription("클릭하면 기본 브라우저에서 https://www.offcut.dev/ 를 엽니다.")
        self.setToolTip(self.alt_text)
        self.setMinimumHeight(OFFCUT_BANNER_MIN_H)
        self.setMaximumHeight(OFFCUT_BANNER_MAX_H)

        # 이미지 로드 실패 시에만 보이는 오프라인 대체 텍스트 라벨
        lay = QHBoxLayout(self)
        lay.setContentsMargins(60, 6, 14, 6)
        lay.setSpacing(8)
        self.fallback_lbl = QLabel(self.alt_text, self)
        self.fallback_lbl.setObjectName("promoFallback")
        self.fallback_lbl.setTextFormat(Qt.PlainText)
        self.fallback_lbl.setWordWrap(True)
        self.fallback_lbl.setStyleSheet(f"color:{BANNER_FALLBACK_INK};font-size:12px;font-weight:700;background:transparent;")
        self.fallback_lbl.setVisible(self._pixmap.isNull())
        lay.addWidget(self.fallback_lbl, 1)

        # AD 표시는 이미지가 없어도 항상 보인다
        self.ad_badge = QLabel("AD", self)
        self.ad_badge.setObjectName("promoAdBadge")
        self.ad_badge.setTextFormat(Qt.PlainText)
        self.ad_badge.setAlignment(Qt.AlignCenter)
        self.ad_badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.ad_badge.adjustSize()
        self.ad_badge.show()
        self.ad_badge.raise_()

    @property
    def has_image(self) -> bool:
        return not self._pixmap.isNull()

    @property
    def aspect(self) -> float:
        return self._aspect

    @property
    def source_size(self) -> tuple[int, int]:
        if self._pixmap.isNull():
            return (0, 0)
        return (int(self._pixmap.width()), int(self._pixmap.height()))

    def target_height_for_width(self, width: int) -> int:
        w = max(1, int(width))
        ideal = int(round(w / self._aspect))
        return max(OFFCUT_BANNER_MIN_H, min(OFFCUT_BANNER_MAX_H, ideal))

    def image_draw_rect(self) -> QRect:
        room = self.ad_room()
        w, h = self.width() - room, self.height()
        if w <= 0 or h <= 0:
            return QRect()
        if (w / float(h)) > self._aspect:
            draw_h = h
            draw_w = max(1, int(round(h * self._aspect)))
        else:
            draw_w = w
            draw_h = max(1, int(round(w / self._aspect)))
        x = (w - draw_w) // 2
        y = (h - draw_h) // 2
        return QRect(room + x, y, draw_w, draw_h)

    AD_GAP = 8

    def ad_room(self) -> int:
        """AD 표시가 차지하는 폭. 표시는 배너 글자를 가리지 않게 그림 왼쪽에 둔다."""
        return self.ad_badge.sizeHint().width() + self.AD_GAP

    def _position_ad_badge(self):
        self.ad_badge.adjustSize()
        self.ad_badge.move(0, (self.height() - self.ad_badge.height()) // 2)
        self.ad_badge.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_ad_badge()

    def showEvent(self, event):
        super().showEvent(event)
        self._position_ad_badge()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        rect = QRectF(self.rect().adjusted(self.ad_room(), 0, 0, 0))
        clip = QPainterPath()
        clip.addRoundedRect(rect, 10.0, 10.0)
        p.setClipPath(clip)

        bg_color = QColor(OFFCUT_BANNER_BG) if self.has_image else QColor(BANNER_FALLBACK)
        p.fillRect(rect, bg_color)

        if self.has_image:
            target = self.image_draw_rect()
            if target.width() > 0 and target.height() > 0:
                dpr = max(1.0, float(self.devicePixelRatioF()))
                key = (target.width(), target.height(), round(dpr, 2))
                if self._scaled_cache_key != key or self._scaled_cache is None:
                    phys_w = max(1, int(round(target.width() * dpr)))
                    phys_h = max(1, int(round(target.height() * dpr)))
                    scaled = self._pixmap.scaled(
                        phys_w,
                        phys_h,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                    scaled.setDevicePixelRatio(dpr)
                    self._scaled_cache = scaled
                    self._scaled_cache_key = key
                p.drawPixmap(target.topLeft(), self._scaled_cache)

        p.end()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


def format_remaining(seconds: float) -> str:
    """남은 시간을 큰 글자로 보일 모양으로 바꾼다."""
    total = int(seconds)
    days, hours, minutes, secs = total // 86400, total % 86400 // 3600, total % 3600 // 60, total % 60
    if days:
        return f"{days}일 {hours}:{minutes:02d}:{secs:02d}"
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}.{int((seconds % 1) * 10)}"


# 화면의 기록에서는 개발용 영문 표식을 빼거나 우리말로 바꾼다 (파일 로그에는 그대로 남는다).


# ─── Main Window ───
class MacroWindow(KeyboardFocusMixin, QMainWindow):
    def __init__(
        self,
        *,
        enable_hotkeys: bool = True,
        check_updates: bool = True,
        mouse_controller=None,
        start_timers: bool = True,
        interactive_dialogs: bool = True,
        config_dir: str | os.PathLike[str] | None = None,
    ):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        # Windows 는 제목줄까지 앱 모양으로 그린다. macOS 는 시스템 제목줄을 그대로 쓴다.
        self._frameless = IS_WINDOWS
        if self._frameless:
            self.setWindowFlags(
                Qt.Window | Qt.FramelessWindowHint | Qt.WindowSystemMenuHint | Qt.WindowMinMaxButtonsHint
            )
        self.ui_theme = system_theme()
        self._ui_running = False
        self._run_mode = 0
        self._run_started_ts = 0.0
        self._run_target_ts = 0.0
        self._status_text = ""
        self._status_state = "idle"
        self._log_entries: deque[tuple[str, str, str]] = deque(maxlen=LOG_LINES)
        self.setMinimumSize(WINDOW_MIN_W, WINDOW_MIN_H)
        self.resize(WINDOW_DEFAULT_W, WINDOW_DEFAULT_H)

        self._config_path = _config_dir(config_dir)
        self._settings_path = self._config_path / "settings.json"
        self._update_prefs_path = self._config_path / "update_prefs.json"
        self._update_prefs = load_alert_prefs(self._update_prefs_path)
        self._loading_settings = False
        self._keep_unread_settings = False  # 읽지 못한 설정 파일은 다음 저장 때 .bak으로 남긴다
        self._settings_save_failure_reported = False
        self._saved_window_geometry: dict | None = None

        self.mouse = mouse_controller if mouse_controller is not None else MouseController()
        self.bridge = SignalBridge()
        self.macro_stop = threading.Event()
        self.macro_thread = None
        self.locked_coords = None  # (x, y)
        self._sleep_prevented = False
        self._sync_lock = False
        self._worker_join_timeout = 1.0
        self._failsafe_handled = False
        self._killswitch_active = False
        self._update_installing = False
        self._force_close = False
        self._interactive_dialogs = interactive_dialogs
        self._manual_update_check_requested = False
        self._last_update_info = {}
        self._current_manual_url = ""
        self._current_banner_version = ""
        self._update_banner_stage = ""
        self._run_seq = 0
        self._hotkey_lock = threading.Lock()
        self._f9_pressed = False
        self._stop_seq = 0
        # '마지막 확인 → 누름(또는 커서 이동)'만 묶는 잠금. 정지 요청은 반드시 이 잠금을 거쳐 돌아온다.
        # 오래 걸릴 수 있는 일(화면·창 조회, 버튼 해제, 기다리기)은 이 잠금 안에서 하지 않는다.
        self._press_lock = threading.RLock()
        # 눌린 버튼을 종류별로 모두 기록한다. 해제는 _release_lock 으로 한 번에 하나씩 하며,
        # GUI 스레드는 이 잠금을 직접 기다리지 않는다.
        self._held_buttons: set = set()
        self._release_lock = threading.Lock()
        self._release_thread: threading.Thread | None = None
        self._shutting_down = False
        self._native_hit_test = IS_WINDOWS and QGuiApplication.platformName() == "windows"
        self._screen_rects_cache: tuple[tuple[int, int, int, int], ...] = ()
        self._screen_signals_connected = False
        self._hotkeys_enabled = bool(enable_hotkeys)
        self._hotkey_available = False
        self._hotkey_failure_reported = False
        self._hotkey_error_detail = ""
        self._hotkey_started_at = 0.0
        self._hotkey_grace_seconds = 0.25
        self._active_move_failsafe = False
        self._start_timers = bool(start_timers)
        self._button_start_delay_seconds = BUTTON_START_DELAY_SECONDS
        self._own_window_rect: tuple[int, int, int, int] | None = None
        self.hotkey_listener = None
        self.hotkey_health_timer = None

        self._build_ui()
        self._apply_theme(self.ui_theme)
        self._load_and_apply_settings()
        self._connect_signals(check_updates=check_updates)
        if enable_hotkeys:
            self._start_hotkey_listener()
        self._start_live_cursor_timer(start=start_timers)
        logging.info('GUI 초기화 완료')

    # ─── 색 ───
    def _apply_theme(self, theme: Theme):
        """창 전체의 색을 바꾼다. 색 값은 ui_kit.py 한 곳에 있다."""
        self.ui_theme = theme
        QApplication.setPalette(make_palette(theme))
        self.setStyleSheet(build_stylesheet(theme))
        for button in self.findChildren(ThemedIconButton):
            button.refresh_icon()
        self._refresh_action_icons()
        self._render_log()
        self.update()

    def _on_color_scheme_changed(self, *_args):
        if not self._shutting_down:
            self._apply_theme(system_theme())

    def _refresh_action_icons(self):
        t = self.ui_theme
        self.start_btn.refresh_icon(t.point_ink)
        self.stop_btn.refresh_icon(t.solid_ink if self._ui_running else t.ink)

    @staticmethod
    def _fmt_coord(x, y):
        return f"X {x}   Y {y}"

    # ─── Build UI ───
    def _build_ui(self):
        """위에서 아래로: 제목줄, 상태 자리, 본문(설정 | 단축키와 기록), 광고 배너.

        제목줄, 상태 자리, 시작 · 정지 단추, 배너는 스크롤 밖에 있어 늘 보인다.
        """
        root = QWidget()
        root.setObjectName("rootContainer")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        root_layout.addWidget(self._build_header())
        root_layout.addWidget(self._build_hero())

        body = QWidget()
        self._body_row = QHBoxLayout(body)
        self._body_row.setSpacing(32)
        left = QWidget()
        left.setMinimumWidth(1)
        left_col = QVBoxLayout(left)
        left_col.setContentsMargins(0, 0, 0, 0)
        left_col.setSpacing(0)
        left_col.addWidget(self._build_settings_page(), 1)
        left_col.addWidget(self._build_action_footer())
        self._body_row.addWidget(left, 1)
        root_layout.addWidget(body, 1)

        self.side_panel = self._build_side_panel()
        self._page_layout.addWidget(self.side_panel)
        self._side_in_body = False

        self.promo_footer = QFrame()
        self.promo_footer.setObjectName("promoFooter")
        self._promo_layout = QHBoxLayout(self.promo_footer)
        self._promo_layout.setContentsMargins(16, 6, 16, 6)
        self.promo_banner = OffcutBannerWidget(
            resource_path(OFFCUT_BANNER_REL_PATH),
            alt_text=OFFCUT_BANNER_ALT_TEXT,
            parent=self.promo_footer,
        )
        self.promo_ad_badge = self.promo_banner.ad_badge
        self._promo_layout.addWidget(self.promo_banner, 0, Qt.AlignCenter)
        root_layout.addWidget(self.promo_footer)

        self._append_log("F8로 클릭할 위치를 고정하거나 F9로 바로 시작할 수 있어요.", "system")
        if IS_MACOS:
            self._append_log(
                "[macOS] 단축키와 클릭이 동작하려면 시스템 설정 > 개인정보 보호 및 보안에서 "
                "'손쉬운 사용'과 '입력 모니터링' 권한을 이 앱에 허용해 주세요.", "warning"
            )

        # 초점이 없는 입력 위젯 위에서 굴린 휠이 설정값을 바꾸지 않고 페이지를 스크롤하도록 보호한다.
        for inp, name in (
            (self.delay_h, "기다릴 시간, 시간"),
            (self.delay_m, "기다릴 시간, 분"),
            (self.delay_s, "기다릴 시간, 초"),
            (self.delay_slider, "기다릴 시간 간편 조절"),
            (self.schedule_dt, "클릭할 날짜와 시각"),
            (self.schedule_ms, "클릭할 시각, 밀리초"),
            (self.interval_val, "클릭 간격"),
            (self.interval_unit, "클릭 간격 단위"),
            (self.click_count, "클릭 횟수"),
            (self.click_type, "클릭 종류"),
        ):
            inp.setAccessibleName(name)
            inp.setFocusPolicy(Qt.StrongFocus)
            inp.installEventFilter(self._wheel_guard)

        self._edge_grips = EdgeGrips(self) if self._frameless else None
        self.init_focus_ring()
        self._update_status("대기 중 (IDLE)")

    def _build_header(self) -> QWidget:
        self.header = HeaderBar(movable=self._frameless)
        row = QHBoxLayout(self.header)
        row.setContentsMargins(16, 0, 8, 0)
        row.setSpacing(0)
        mark = QLabel()
        mark.setTextFormat(Qt.PlainText)
        mark.setPixmap(app_icon().pixmap(26, 26))
        row.addWidget(mark)
        row.addSpacing(8)
        row.addWidget(plain_label(APP_NAME, "appName"))
        row.addStretch(1)
        self.check_update_btn = ThemedIconButton("refresh", "업데이트 확인", label="업데이트 확인", size=16)
        row.addWidget(self.check_update_btn)
        if self._frameless:
            row.addSpacing(4)
            self.min_btn = ThemedIconButton("min", name="iconBtn", label="최소화")
            self.max_btn = ThemedIconButton("max", name="iconBtn", label="최대화", size=16)
            self.close_btn = ThemedIconButton("close", name="iconBtn", label="닫기")
            for button, handler in (
                (self.min_btn, self.showMinimized),
                (self.max_btn, self.toggle_maximized),
                (self.close_btn, self.close),
            ):
                button.setFixedSize(42, 36)
                button.clicked.connect(lambda _c=False, fn=handler: fn())
                row.addWidget(button)
        return self.header

    def _build_hero(self) -> QWidget:
        """지금 상태를 가장 크게 보여 주는 자리. 실행 중에는 방식 단추 자리에 멈추는 방법이 나온다."""
        self.hero = QFrame()
        self.hero.setObjectName("hero")
        self._hero_row = QHBoxLayout(self.hero)
        self._hero_row.setSpacing(16)
        col = QVBoxLayout()
        col.setSpacing(0)
        self._hero_col = col
        self._hero_row.addLayout(col, 1)

        self.hero_text = HeroText()
        col.addWidget(self.hero_text)
        # 앞은 '지금 벌어지는 일', 뒤는 '시작하면 할 일'. 한 번에 하나만 보인다.
        self.status_badge = plain_label(name="statusBadge", wrap=True)
        self.hero_sub = plain_label(name="heroSub", wrap=True)
        col.addWidget(self.status_badge)
        col.addWidget(self.hero_sub)
        self._hero_gap_a = QSpacerItem(0, 10)
        col.addItem(self._hero_gap_a)
        self.countdown_ring = RunProgress()
        col.addWidget(self.countdown_ring)
        self._hero_gap_b = QSpacerItem(0, 12)
        col.addItem(self._hero_gap_b)

        self.mode_bar = QWidget()
        self.mode_bar.setFixedHeight(40)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons: list[QPushButton] = []
        for index, name in enumerate(MODE_NAMES):
            button = QPushButton(name)
            button.setObjectName("modeBtn")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            self.mode_group.addButton(button, index)
            self.mode_buttons.append(button)
        self.mode_bar.setLayout(row_layout(*self.mode_buttons))
        col.addWidget(self.mode_bar)

        self.sticky_bar_wrap = QWidget()
        sticky = QVBoxLayout(self.sticky_bar_wrap)
        sticky.setContentsMargins(0, 0, 0, 0)
        sticky.setSpacing(10)

        self.panic_bar = QFrame()
        self.panic_bar.setObjectName("panicBar")
        self.panic_bar.setMinimumHeight(40)
        self.panic_key_lbl = plain_label("F10", "kbd")
        self.panic_desc_lbl = plain_label(name="keyDesc", wrap=True)
        panic_row = QHBoxLayout(self.panic_bar)
        panic_row.setContentsMargins(0, 0, 0, 0)
        panic_row.setSpacing(10)
        panic_row.addWidget(self.panic_key_lbl)
        panic_row.addWidget(self.panic_desc_lbl, 1)
        self.panic_bar.hide()
        sticky.addWidget(self.panic_bar)

        self.hotkey_banner = QFrame()
        self.hotkey_banner.setObjectName("hotkeyBanner")
        self.hotkey_banner.setProperty("level", "warning")
        hb = QVBoxLayout(self.hotkey_banner)
        hb.setContentsMargins(16, 6, 8, 6)
        hb.setSpacing(2)
        self.hotkey_title_lbl = plain_label("단축키 F8~F10을 쓸 수 없어요", "bannerTitle", wrap=True)
        self.hotkey_retry_btn = QPushButton("다시 연결")
        self.hotkey_retry_btn.setObjectName("bannerSecondaryBtn")
        self.hotkey_close_btn = ThemedIconButton("close", name="iconBtn", label="단축키 안내 닫기", size=16)
        self.hotkey_close_btn.setFixedSize(36, 36)
        hb_row = row_layout(self.hotkey_title_lbl, self.hotkey_retry_btn, self.hotkey_close_btn, spacing=4, stretch=False)
        hb_row.setStretch(0, 1)
        hb.addLayout(hb_row)
        self.hotkey_body_lbl = plain_label(name="bannerBody", wrap=True)
        self.hotkey_body_lbl.setContentsMargins(0, 0, 8, 6)
        hb.addWidget(self.hotkey_body_lbl)
        self.hotkey_banner.hide()
        sticky.addWidget(self.hotkey_banner)
        self.sticky_bar_wrap.hide()
        col.addWidget(self.sticky_bar_wrap)

        self.hero_picture = PictureLabel(resource_path(os.path.join("assets", "ui", "character.png")))
        self._hero_row.addWidget(self.hero_picture, 0, Qt.AlignVCenter)
        return self.hero

    def _build_notices(self, layout: QVBoxLayout):
        # ===== 업데이트 안내 =====
        self.update_banner = QFrame()
        self.update_banner.setObjectName("updateBanner")
        ub = QVBoxLayout(self.update_banner)
        ub.setContentsMargins(16, 12, 16, 14)
        ub.setSpacing(8)
        self.update_title_lbl = plain_label(name="bannerTitle", wrap=True)
        self.update_close_btn = ThemedIconButton("close", name="iconBtn", label="업데이트 안내 닫기", size=16)
        self.update_close_btn.setFixedSize(36, 36)
        head = row_layout(self.update_title_lbl, self.update_close_btn, stretch=False)
        head.setStretch(0, 1)
        ub.addLayout(head)
        self.update_reason_lbl = plain_label(name="bannerReason", wrap=True)
        ub.addWidget(self.update_reason_lbl)
        self.update_msg_lbl = plain_label(name="bannerBody", wrap=True)
        ub.addWidget(self.update_msg_lbl)
        self.update_notes_lbl = plain_label(name="bannerNotes", wrap=True)
        self.update_notes_lbl.hide()
        ub.addWidget(self.update_notes_lbl)

        # 앱 안 업데이트(설치판 + 서명된 목록이 이 버전을 가리킬 때만 보인다). 아니면 아래 '직접 받기'만 보인다.
        self.update_apply_btn = QPushButton("지금 업데이트")
        self.update_apply_btn.setObjectName("bannerPrimaryBtn")
        self.update_apply_btn.hide()
        ub.addWidget(self.update_apply_btn)
        self.update_open_btn = QPushButton("공식 릴리스 페이지에서 직접 받기")
        self.update_open_btn.setObjectName("bannerPrimaryBtn")
        ub.addWidget(self.update_open_btn)
        self.update_cancel_btn = QPushButton("취소")
        self.update_cancel_btn.setObjectName("bannerSecondaryBtn")
        self.update_cancel_btn.hide()
        ub.addWidget(self.update_cancel_btn)
        self.update_retry_btn = QPushButton("다시 확인")
        self.update_snooze_btn = QPushButton(f"{SNOOZE_DAYS}일 동안 안 보기")
        self.update_skip_btn = QPushButton("이 버전 건너뛰기")
        for button in (self.update_retry_btn, self.update_snooze_btn, self.update_skip_btn):
            button.setObjectName("bannerSecondaryBtn")
        # '다시 확인'은 늘 쓰는 줄, 쉬기와 건너뛰기는 미룰 수 있는 안내에서만 보이는 묶음이다.
        self.update_suppress_row = QWidget()
        self.update_suppress_row.setLayout(
            row_layout(self.update_snooze_btn, self.update_skip_btn, spacing=6, stretch=False)
        )
        self.update_suppress_row.layout().setContentsMargins(0, 0, 0, 0)
        ub.addLayout(row_layout(self.update_retry_btn, self.update_suppress_row, spacing=6))
        self.update_suppress_row.hide()
        self.update_banner.hide()
        layout.addWidget(self.update_banner)

        # ===== 오류 · 완료 · 안전 정지 안내 =====
        self.feedback_banner = QFrame()
        self.feedback_banner.setObjectName("feedbackBanner")
        fb = QVBoxLayout(self.feedback_banner)
        fb.setContentsMargins(16, 8, 10, 14)
        fb.setSpacing(2)
        self.feedback_title_lbl = plain_label(name="bannerTitle", wrap=True)
        self.feedback_close_btn = ThemedIconButton("close", name="iconBtn", label="안내 닫기", size=16)
        self.feedback_close_btn.setFixedSize(36, 36)
        fb_row = row_layout(self.feedback_title_lbl, self.feedback_close_btn, stretch=False)
        fb_row.setStretch(0, 1)
        fb.addLayout(fb_row)
        self.feedback_body_lbl = plain_label(name="bannerBody", wrap=True)
        fb.addWidget(self.feedback_body_lbl)
        self.feedback_action_btn = QPushButton("로그 폴더 열기")
        self.feedback_action_btn.setObjectName("bannerSecondaryBtn")
        self.feedback_action_btn.hide()
        action_row = row_layout(self.feedback_action_btn)
        action_row.setContentsMargins(0, 6, 0, 0)
        fb.addLayout(action_row)
        self.feedback_banner.hide()
        layout.addWidget(self.feedback_banner)

        for button in (
            self.update_open_btn, self.update_apply_btn, self.update_cancel_btn, self.update_retry_btn,
            self.update_snooze_btn, self.update_skip_btn,
            self.feedback_action_btn, self.hotkey_retry_btn,
        ):
            button.setCursor(Qt.PointingHandCursor)

    def _build_settings_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setObjectName("scroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFocusPolicy(Qt.NoFocus)
        scroll.setMinimumSize(1, 1)
        self.scroll_area = scroll
        self._wheel_guard = _NoWheelUnlessFocusedFilter(scroll, self)

        page = QWidget()
        page.setObjectName("page")
        scroll.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setSpacing(6)
        # 초점선(5px)이 잘리지 않게 왼쪽도 조금 띄운다.
        layout.setContentsMargins(6, 10, 12, 12)
        self._page_layout = layout
        self._build_notices(layout)

        # ===== 클릭 설정 =====
        title = plain_label("클릭 설정", "sectionTitle")
        title.setContentsMargins(0, 8, 0, 0)  # 위에 안내 카드가 떠도 붙어 보이지 않게
        layout.addWidget(title)
        self.lock_coord = plain_label("미설정", "coordVal")
        self.live_coord = plain_label("지금 커서 " + self._fmt_coord(0, 0), "liveVal")
        self.lock_empty_hint = plain_label("커서를 옮기고 F8 키를 눌러 고정하세요", "coordEmptyHint", wrap=True)
        self.lock_box = QWidget()
        names = QVBoxLayout()
        names.setSpacing(1)
        names.addWidget(plain_label("클릭할 위치", "fieldLabel"))
        names.addWidget(self.live_coord)
        pos_row = QHBoxLayout()
        pos_row.setContentsMargins(0, 0, 0, 0)
        pos_row.setSpacing(12)
        pos_row.addLayout(names, 1)
        pos_row.addWidget(self.lock_coord)
        key = plain_label("F8", "kbd")
        key.setProperty("onPage", True)
        pos_row.addWidget(key)
        lock_col = QVBoxLayout(self.lock_box)
        lock_col.setContentsMargins(0, 6, 0, 6)
        lock_col.setSpacing(2)
        lock_col.addLayout(pos_row)
        lock_col.addWidget(self.lock_empty_hint)
        layout.addWidget(self.lock_box)
        self.use_locked_cb = ToggleSwitch("고정한 좌표에 클릭해요", "끄면 커서가 있는 곳에 클릭해요")
        layout.addWidget(self.use_locked_cb)
        layout.addWidget(rule_line())

        self.tabs = PageStack()
        self.tabs.addPage(self._build_countdown_pane())
        self.tabs.addPage(self._build_schedule_pane())
        self.tabs.addPage(self._build_interval_pane())
        layout.addWidget(self.tabs)

        layout.addWidget(rule_line())
        self.click_type = QComboBox()
        self.click_type.addItems(["왼쪽 클릭", "오른쪽 클릭", "왼쪽 더블 클릭"])
        self.click_type.setMinimumWidth(156)
        layout.addLayout(self._field_row("클릭 종류", self.click_type))

        # ===== 멈추는 방법과 업데이트 =====
        # 넓고 높은 창에서는 오른쪽 빈 자리로 옮겨 스크롤 없이 다 보이게 한다 (_apply_responsive).
        self.safety_panel = QWidget()
        safety = self._safety_layout = QVBoxLayout(self.safety_panel)
        safety.setContentsMargins(0, 0, 0, 0)
        safety.setSpacing(4)
        safety.addWidget(plain_label("저절로 멈추기", "sectionTitle"))
        self.corner_failsafe_cb = ToggleSwitch(
            "모서리 비상 정지",
            f"커서를 화면 모서리로 밀면 바로 멈춰요 (시간 지정은 {SCHEDULE_CORNER_WINDOW_S}초 전부터)",
        )
        self.corner_failsafe_cb.setChecked(True)
        safety.addWidget(self.corner_failsafe_cb)
        safety.addWidget(rule_line())
        self.stop_on_move_cb = ToggleSwitch(
            "커서를 움직이면 정지",
            f"고정한 좌표에서 반복할 때 커서를 {CURSOR_MOVE_FAILSAFE_PX}px 이상 움직이면 바로 멈춰요",
        )
        self.stop_on_move_cb.setChecked(True)
        safety.addWidget(self.stop_on_move_cb)
        safety.addSpacing(10)
        version = plain_label(f"v{APP_VERSION}", "hint")
        safety.addLayout(row_layout(plain_label("업데이트", "sectionTitle"), version))
        self.auto_update_cb = ToggleSwitch("시작 시 업데이트 확인")
        self.auto_update_cb.setChecked(self._update_prefs.auto_check_enabled)
        self.auto_update_cb.setAccessibleDescription("꺼도 안전 확인을 위해 한 번 접속합니다")
        safety.addWidget(self.auto_update_cb)
        self.auto_update_note_lbl = plain_label("꺼도 안전 확인을 위해 한 번 접속합니다", "hint", wrap=True)
        safety.addWidget(self.auto_update_note_lbl)
        self._safety_index = layout.count()
        layout.addWidget(self.safety_panel)
        self._safety_in_side = False
        return scroll

    @staticmethod
    def _field_row(name: str, *widgets: QWidget, spacing: int = 8) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(0, 3, 0, 3)
        row.setSpacing(spacing)
        row.addWidget(plain_label(name, "fieldLabel"))
        row.addStretch(1)
        for w in widgets:
            row.addWidget(w)
        return row

    @staticmethod
    def _pane() -> tuple[QWidget, QVBoxLayout]:
        pane = QWidget()
        col = QVBoxLayout(pane)
        col.setContentsMargins(0, 2, 0, 2)
        col.setSpacing(6)
        return pane, col

    def _build_countdown_pane(self) -> QWidget:
        pane, col = self._pane()
        self.slider_cap = plain_label("간편 조절: 5초", "hint")
        col.addLayout(row_layout(plain_label("기다릴 시간", "fieldLabel"), stretch=True))
        self.delay_h = QSpinBox(); self.delay_h.setRange(0, 99); self.delay_h.setSuffix(" 시간")
        self.delay_m = QSpinBox(); self.delay_m.setRange(0, 59); self.delay_m.setSuffix(" 분")
        self.delay_s = QSpinBox(); self.delay_s.setRange(0, 59); self.delay_s.setValue(5); self.delay_s.setSuffix(" 초")
        col.addLayout(row_layout(self.delay_h, self.delay_m, self.delay_s, stretch=False))
        self.delay_slider = QSlider(Qt.Horizontal)
        self.delay_slider.setRange(1, 120)
        self.delay_slider.setValue(5)
        col.addWidget(self.delay_slider)
        col.addWidget(self.slider_cap)
        return pane

    def _build_schedule_pane(self) -> QWidget:
        pane, col = self._pane()
        col.addWidget(plain_label("클릭할 시각", "fieldLabel"))
        self.schedule_dt = QDateTimeEdit()
        self.schedule_dt.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        # Windows 는 1970년 전과 3000년 뒤를 시각으로 바꾸지 못해, 시작을 눌러도 아무 반응이 없게 된다.
        self.schedule_dt.setDateRange(QDate(2000, 1, 1), QDate(2999, 12, 31))
        self.schedule_dt.setDateTime(_whole_second_qdatetime(QDateTime.currentDateTime().addSecs(60)))
        self.schedule_dt.setCalendarPopup(True)
        self.schedule_ms = QSpinBox(); self.schedule_ms.setRange(0, 999); self.schedule_ms.setSuffix(" ms")
        self.schedule_ms.setFixedWidth(104)
        row = row_layout(self.schedule_dt, self.schedule_ms, stretch=False)
        row.setStretch(0, 1)
        col.addLayout(row)
        self.live_clock_label = plain_label(name="clockBox")
        col.addWidget(self.live_clock_label)
        col.addWidget(plain_label(
            "정해 둔 시각에 정확히 한 번 클릭해요. 정시에 열리는 신청·등록 페이지에 좋아요. "
            "이 PC의 시계가 기준이라 사이트 시각과 다를 수 있으니 시계를 먼저 맞춰 주세요.", "paneDesc", wrap=True
        ))
        return pane

    def _build_interval_pane(self) -> QWidget:
        pane, col = self._pane()
        self.interval_val = QSpinBox(); self.interval_val.setRange(1, 999999); self.interval_val.setValue(100)
        self.interval_val.setFixedWidth(112)
        self.interval_unit = QComboBox(); self.interval_unit.addItems(["밀리초", "초"])
        self.interval_unit.setFixedWidth(106)
        col.addLayout(self._field_row("클릭 간격", self.interval_val, self.interval_unit))
        col.addWidget(rule_line())
        self.radio_infinite = QRadioButton("무한 반복"); self.radio_infinite.setChecked(True)
        self.radio_finite = QRadioButton("지정 횟수")
        for radio in (self.radio_infinite, self.radio_finite):
            radio.setCursor(Qt.PointingHandCursor)
            radio.focus_radius = 18.0
        self.click_count = QSpinBox(); self.click_count.setRange(1, 999999); self.click_count.setValue(10)
        self.click_count.setEnabled(False); self.click_count.setFixedWidth(108)
        self.click_count.setSuffix(" 회")
        self.radio_infinite.toggled.connect(lambda c: self.click_count.setEnabled(not c))
        col.addLayout(self._field_row("클릭 횟수", self.radio_infinite, self.radio_finite, self.click_count, spacing=6))
        col.addWidget(plain_label(
            f"간격은 {MIN_INTERVAL_MS}ms부터. 횟수와 상관없이 {MAX_RUNTIME_SECONDS // 60}분이나 "
            f"{MAX_TOTAL_CLICKS:,}회에서 멈춰요.", "paneDesc", wrap=True
        ))
        return pane

    def _build_action_footer(self) -> QWidget:
        self.action_footer = QFrame()
        self.action_footer.setObjectName("actionFooter")
        self._action_row = QHBoxLayout(self.action_footer)
        self._action_row.setSpacing(10)
        self.start_btn = ThemedIconButton("play", "예약 · 시작   F9", name="startBtn", size=17)
        self.stop_btn = ThemedIconButton("stop", "비상 정지   F10", name="stopBtn", size=17)
        self.stop_btn.setProperty("running", False)
        # 정지 단추는 늘 같은 자리에 하나만 둔다. 실행 안내(panic_bar)가 가리키는 단추도 이것이다.
        self.panic_stop_btn = self.stop_btn
        self._action_row.addWidget(self.start_btn, 1)
        self._action_row.addWidget(self.stop_btn, 1)
        return self.action_footer

    def _build_side_panel(self) -> QWidget:
        """단축키 안내와 기록. 넓으면 오른쪽, 좁으면 설정 아래로 간다."""
        side = QWidget()
        col = self._side_layout = QVBoxLayout(side)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)

        guide = QFrame()
        guide.setObjectName("guideBox")
        gc = QVBoxLayout(guide)
        gc.setContentsMargins(16, 14, 16, 14)
        gc.setSpacing(10)
        keys = row_layout(spacing=6, stretch=False)
        for key, desc in (("F8", "위치 고정"), ("F9", "시작"), ("F10", "비상 정지")):
            keys.addWidget(plain_label(key, "kbd"))
            keys.addWidget(plain_label(desc, "keyDesc"))
            keys.addSpacing(6)
        keys.addStretch(1)
        gc.addLayout(keys)
        gc.addWidget(plain_label("다른 창을 쓰는 중에도 눌러요.", "hint", wrap=True))
        if IS_MACOS:
            gc.addWidget(plain_label(
                "macOS에서는 Fn 키와 함께 누르거나, 시스템 설정 > 키보드에서 "
                "'F1, F2 등의 키를 표준 기능 키로 사용'을 켜 주세요.", "hint", wrap=True
            ))
        col.addWidget(guide)

        self.open_log_btn = ThemedIconButton("folder", "폴더 열기", size=17)
        self.clear_btn = ThemedIconButton("trash", "비우기", size=17)
        head = row_layout(plain_label("실시간 로그", "sectionTitle"), spacing=2)
        head.addWidget(self.open_log_btn)
        head.addWidget(self.clear_btn)
        head.setContentsMargins(0, 8, 0, 0)
        col.addLayout(head)
        self.log_box = QTextEdit()
        self.log_box.setObjectName("logBox")
        self.log_box.setReadOnly(True)
        self.log_box.setAccessibleName("실시간 로그")
        self.log_box.setMinimumHeight(60)
        # 무한 반복 클릭 시 로그가 끝없이 쌓이지 않도록 최근 N줄만 유지
        self.log_box.document().setMaximumBlockCount(LOG_LINES)
        self.log_box.document().setDocumentMargin(0)
        col.addWidget(self.log_box, 1)
        return side

    # ─── 창 크기에 맞추기 ───
    def _apply_responsive(self):
        """넓으면 두 칸, 좁으면 한 칸. 낮아질수록 그림과 큰 글자부터 줄여 설정 자리를 지킨다."""
        root = self.centralWidget()
        if root is None or not hasattr(self, "promo_footer"):
            return
        cw, ch = root.width(), root.height()
        if cw <= 0 or ch <= 0:
            return
        wide = cw >= WIDE_LAYOUT_W
        # 좁으면 앱 이름이 잘리지 않게 업데이트 단추를 그림만 남긴다.
        self._refresh_update_btn()
        level = 2 if ch >= 640 else 1 if ch >= 470 else 0
        side = max(36 if wide else 18, (cw - CONTENT_MAX_W) // 2)

        self.header.setFixedHeight(52 if level else 42)
        self._hero_row.setContentsMargins(side, (2, 4, 10)[level], side, (6, 10, 18)[level])
        self.hero_text.set_size((20, 30, 44 if cw >= 560 else 34)[level])
        self._hero_gap_a.changeSize(0, (3, 6, 10)[level])
        self._hero_gap_b.changeSize(0, (4, 8, 12)[level])
        self._hero_col.invalidate()
        self.hero_picture.set_height((0, 92, 150 if wide else 112)[level] if cw >= 480 else (0, 64, 84)[level])
        self._low_window = level == 0
        self.hotkey_body_lbl.setVisible(level > 0)
        set_property(self.action_footer, "compact", level == 0)
        self._refresh_hero()

        if wide != self._side_in_body:
            self._side_in_body = wide
            if wide:
                self._page_layout.removeWidget(self.side_panel)
                self._body_row.addWidget(self.side_panel, 1)
            else:
                self._body_row.removeWidget(self.side_panel)
                self._page_layout.addWidget(self.side_panel)
            self.side_panel.setMinimumHeight(0 if wide else 320)
            self.side_panel.show()
        elif not wide:
            self.side_panel.setMinimumHeight(320)
        self.side_panel.layout().setContentsMargins(0, 18 if wide else 8, 0, 12 if wide else 0)
        # 넓고 높으면 왼쪽 스크롤에 있던 멈춤·업데이트 설정을 오른쪽 빈 자리(로그 아래)로 옮긴다.
        side_settings = wide and ch >= SIDE_SETTINGS_MIN_H
        if side_settings != self._safety_in_side:
            self._safety_in_side = side_settings
            if side_settings:
                self._page_layout.removeWidget(self.safety_panel)
                self._side_layout.addWidget(self.safety_panel)
            else:
                self._side_layout.removeWidget(self.safety_panel)
                self._page_layout.insertWidget(self._safety_index, self.safety_panel)
            self.safety_panel.show()
        self._safety_layout.setSpacing(2 if side_settings else 4)
        self.auto_update_note_lbl.setVisible(not side_settings or cw >= 900)
        self.log_box.setMinimumHeight(44 if side_settings else 60)
        # 스크롤 자리는 초점선과 막대 몫으로 왼쪽 6, 오른쪽 12를 안에 갖고 있다.
        self._body_row.setContentsMargins(side - 6, 0, side if wide else max(0, side - 12), 0)
        self._action_row.setContentsMargins(6, (4, 8, 12)[level], 22, (6, 10, 16)[level])
        self._update_promo_banner_height()

    def _refresh_update_btn(self):
        busy = not self.check_update_btn.isEnabled()
        text = "" if self.centralWidget().width() < 480 else "확인 중…" if busy else "업데이트 확인"
        if self.check_update_btn.text() != text:
            self.check_update_btn.setText(text)
            self.check_update_btn.refresh_icon()

    def _update_promo_banner_height(self):
        root = self.centralWidget()
        if not hasattr(self, "promo_banner") or root is None:
            return
        tall = root.height() >= 640
        self._promo_layout.setContentsMargins(16, 8 if tall else 4, 16, 8 if tall else 4)
        room = max(200, (root.width() or self.width()) - 32)
        # 낮은 화면에서는 배너를 가장 낮은 높이로 두어 설정 영역을 확보한다.
        h = self.promo_banner.target_height_for_width(room - self.promo_banner.ad_room()) if tall else OFFCUT_BANNER_MIN_H
        w = min(room, self.promo_banner.ad_room() + round(h * self.promo_banner.aspect))
        if (self.promo_banner.width(), self.promo_banner.height()) != (w, h):
            self.promo_banner.setFixedSize(w, h)

    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    # ─── 상태 자리 ───
    def _plan_text(self) -> str:
        """지금 설정으로 시작하면 무엇을 하는지 한 줄로 적는다."""
        kind = self.click_type.currentText()
        where = "고정한 위치" if self.use_locked_cb.isChecked() else "커서가 있는 곳"
        mode = self.tabs.currentIndex()
        if mode == 0:
            parts = [(self.delay_h.value(), "시간"), (self.delay_m.value(), "분"), (self.delay_s.value(), "초")]
            when = " ".join(f"{n}{unit}" for n, unit in parts if n) or "0초"
            return f"{when} 뒤 {where}에 {kind} 한 번"
        if mode == 1:
            at = self.schedule_dt.dateTime().toString("M월 d일 HH:mm:ss")
            ms = f".{self.schedule_ms.value():03d}" if self.schedule_ms.value() else ""
            return f"{at}{ms}에 {where}에 {kind} 한 번"
        unit = self.interval_unit.currentText()
        count = "계속" if self.radio_infinite.isChecked() else f"{self.click_count.value():,}번"
        return f"{self.interval_val.value():,}{unit}마다 {where}에 {kind} {count}"

    def _refresh_hero(self):
        """상태 글과 실행 여부로 큰 글자를 정한다. 동작에는 관여하지 않는다."""
        if not hasattr(self, "tabs") or not hasattr(self, "start_btn"):
            return
        text, state = self._status_text, self._status_state
        detail = ""
        if self._killswitch_active:
            title = "사용 중지"
        elif self._ui_running and self._run_mode == 0:
            title = "카운트다운"
        elif self._ui_running and self._run_mode == 1:
            title = "예약됨"
            detail = text if state == "armed" else ""
        elif self._ui_running:
            detail = text if state in ("armed", "clicking") else ""
            if "시작 대기" in text:
                title = text.split(" 뒤", 1)[0] + " 뒤 시작"
            else:
                title = "클릭 중" if state == "clicking" else "클릭 대기" if state == "armed" else "실행 중"
        elif state == "stopped":
            title = "오류" if "오류" in text or "실패" in text else "멈췄어요"
            detail = text if "(" in text else ""
        elif state == "done":
            title = "완료"
        else:
            title = "대기 중"
            detail = text if "단축키 비활성" in text else ""
        counter = self.countdown_ring.remaining_text if self._ui_running else ""
        self.hero_text.set_texts(title, counter, state if not self._ui_running else "running")
        low = getattr(self, "_low_window", False)
        self.status_badge.setVisible(bool(detail) and not low)
        self.hero_sub.setVisible(not detail and not low)
        self.hero_sub.setText("이 버전으로는 시작할 수 없어요" if self._killswitch_active else self._plan_text())

    def _click_imminent(self) -> bool:
        """예약한 시각 바로 앞뒤. 이때 화면을 다시 그리면 클릭이 몇 ms 늦어질 수 있어 그리지 않는다."""
        return self._ui_running and self._run_mode == 1 and abs(self._run_target_ts - time.time()) < 0.3

    def _refresh_schedule_progress(self):
        """예약한 시각까지 남은 시간. 화면 표시용이며 클릭 시각 판단은 작업 스레드가 따로 한다."""
        if not (self._ui_running and self._run_mode == 1 and self._run_target_ts) or self._click_imminent():
            return
        now = time.time()
        remaining = max(0.0, self._run_target_ts - now)
        total = max(0.001, self._run_target_ts - self._run_started_ts)
        self.countdown_ring.set_progress((now - self._run_started_ts) / total, format_remaining(remaining))

    def _on_interval_count(self, done: int, limit: int):
        self._append_log(f"[반복] 클릭 {done} / {'무한' if limit == -1 else limit}", "normal")
        if self._ui_running and self._run_mode == 2:
            text = f"{done:,}번" if limit == -1 else f"{done:,} / {limit:,}"
            self.countdown_ring.set_progress(0.0 if limit <= 0 else done / limit, text)

    # ─── Settings Load / Apply / Save ───
    def _apply_locked_coord_ui(self, x: int, y: int):
        self.locked_coords = (int(x), int(y))
        self.lock_coord.setText(self._fmt_coord(x, y))
        self.lock_empty_hint.hide()

    def _capture_window_geometry(self) -> dict | None:
        if self.isMinimized() or self.isMaximized():
            return dict(self._saved_window_geometry) if self._saved_window_geometry else None
        g = self.geometry()
        if g.width() > 0 and g.height() > 0:
            # 복원은 move()로 하므로 위치도 테두리 포함 좌표(pos)로 저장해야 실행할 때마다 밀리지 않는다.
            return {"x": int(self.x()), "y": int(self.y()), "width": int(g.width()), "height": int(g.height())}
        return dict(self._saved_window_geometry) if self._saved_window_geometry else None

    @staticmethod
    def _available_screen_rects() -> list[QRect]:
        """작업 표시줄을 뺀 화면 영역 목록. 주 모니터가 맨 앞이다."""
        rects = [s.availableGeometry() for s in QGuiApplication.screens()]
        primary = QGuiApplication.primaryScreen()
        if primary is not None:
            rects.insert(0, primary.availableGeometry())
        return [r for r in rects if r.isValid()]

    def _fit_window_to_area(
        self, area: QRect, x: int | None, y: int | None, w: int, h: int
    ) -> tuple[int, int, int, int]:
        """창 전체(제목 표시줄 포함)가 작업 영역 안에 들어오도록 최소 크기·크기·위치를 맞춘다."""
        max_w = max(1, area.width() - WINDOW_FRAME_W)
        max_h = max(1, area.height() - WINDOW_FRAME_H)
        min_w, min_h = min(WINDOW_MIN_W, max_w), min(WINDOW_MIN_H, max_h)
        self.setMinimumSize(min_w, min_h)
        w, h = max(min_w, min(w, max_w)), max(min_h, min(h, max_h))
        free_w, free_h = max_w - w, max_h - h
        x = area.left() + free_w // 2 if x is None else min(max(x, area.left()), area.left() + free_w)
        y = area.top() + free_h // 2 if y is None else min(max(y, area.top()), area.top() + free_h)
        self.resize(w, h)
        self.move(x, y)
        return x, y, w, h

    def _restore_window_geometry(self, geom: dict | None):
        areas = self._available_screen_rects()
        if not areas:
            return
        if not isinstance(geom, dict):
            self._fit_window_to_area(areas[0], None, None, self.width(), self.height())
            return
        x, y, w, h = (int(geom[k]) for k in ("x", "y", "width", "height"))
        area = next((a for a in areas if a.intersects(QRect(x, y, w, h))), None)
        if area is None:
            x, y, w, h = self._fit_window_to_area(areas[0], None, None, w, h)
        else:
            x, y, w, h = self._fit_window_to_area(area, x, y, w, h)
        self._saved_window_geometry = {"x": x, "y": y, "width": w, "height": h}

    def _on_screens_changed(self, *_args):
        """해상도·배율·작업 영역이 바뀌거나 다른 모니터로 옮겨지면 창이 넘치지 않게 다시 맞춘다."""
        if self._shutting_down or self.isMinimized() or self.isMaximized() or self.isFullScreen():
            return
        screen = self.screen()
        area = screen.availableGeometry() if screen is not None else QRect()
        if not area.isValid():
            return
        max_w, max_h = area.width() - WINDOW_FRAME_W, area.height() - WINDOW_FRAME_H
        frame = self.frameGeometry()
        if not frame.isValid() or frame.width() <= 0 or frame.height() <= 0:
            frame = self.geometry()
        # 제목 표시줄을 잡을 수 없을 만큼 벗어났으면 되돌린다. 모니터 사이로 끄는 중일 수 있어 모든 화면을 본다.
        grab = QRect(frame.x(), frame.y(), frame.width(), WINDOW_GRAB_H)
        visible = [a.intersected(grab) for a in [area, *self._available_screen_rects()]]
        unreachable = not any(v.width() >= WINDOW_GRAB_W and v.height() >= WINDOW_GRAB_H // 2 for v in visible)
        if unreachable or self.width() > max_w or self.height() > max_h:
            self._fit_window_to_area(area, self.x(), self.y(), self.width(), self.height())
        else:
            self.setMinimumSize(min(WINDOW_MIN_W, max_w), min(WINDOW_MIN_H, max_h))

    def _connect_screen_signals(self):
        handle = self.windowHandle()
        if self._screen_signals_connected or handle is None:
            return
        self._screen_signals_connected = True
        handle.screenChanged.connect(self._on_screens_changed, Qt.QueuedConnection)
        for screen in QGuiApplication.screens():
            self._on_screen_added(screen)
        QGuiApplication.instance().screenAdded.connect(self._on_screen_added)

    def _on_screen_added(self, screen):
        screen.availableGeometryChanged.connect(self._on_screens_changed, Qt.QueuedConnection)

    def _load_and_apply_settings(self):
        settings, recovered = load_macro_settings(self._settings_path)
        self._keep_unread_settings = recovered
        self._loading_settings = True
        offscreen_coord: tuple[int, int] | None = None
        try:
            self.tabs.setCurrentIndex(settings["active_tab"])
            self._sync_lock = True
            try:
                self.delay_h.setValue(settings["delay_h"])
                self.delay_m.setValue(settings["delay_m"])
                self.delay_s.setValue(settings["delay_s"])
            finally:
                self._sync_lock = False
            self._sync_slider_from_fields()

            self.schedule_ms.setValue(settings["schedule_ms"])
            self.interval_val.setValue(settings["interval_val"])
            self.interval_unit.setCurrentIndex(settings["interval_unit"])
            if settings["interval_infinite"]:
                self.radio_infinite.setChecked(True)
                self.click_count.setEnabled(False)
            else:
                self.radio_finite.setChecked(True)
                self.click_count.setEnabled(True)
            self.click_count.setValue(settings["click_count"])
            self.click_type.setCurrentIndex(settings["click_type"])
            self.corner_failsafe_cb.setChecked(settings["corner_failsafe"])
            self.stop_on_move_cb.setChecked(settings["stop_on_move"])

            saved_coords = settings["locked_coords"]
            if saved_coords is not None:
                sx, sy = int(saved_coords[0]), int(saved_coords[1])
                if is_point_in_geometries(sx, sy, self._get_screen_geometries()):
                    self._apply_locked_coord_ui(sx, sy)
                    self.use_locked_cb.setChecked(bool(settings["use_locked"]))
                else:
                    offscreen_coord = (sx, sy)
                    self.locked_coords = None
                    self.use_locked_cb.setChecked(False)
            else:
                self.use_locked_cb.setChecked(bool(settings["use_locked"]))

            self._restore_window_geometry(settings["window_geometry"])
        finally:
            self._loading_settings = False

        if recovered:
            self._append_log("[설정] 설정 파일을 읽지 못해 기본값으로 복구했어요. 원래 파일은 settings.json.bak으로 남겨요.", "warning")
            self._show_feedback(
                "warning",
                "설정 파일을 기본값으로 복구했어요",
                "저장된 설정 파일을 읽을 수 없어 안전한 기본값으로 시작했어요. 원래 파일은 settings.json.bak으로 남겨요.",
            )
        elif offscreen_coord is not None:
            ox, oy = offscreen_coord
            self._append_log(
                f"[설정] 저장된 고정 좌표({ox}, {oy})가 현재 모니터 범위 밖이라 복원하지 않았어요. F8로 다시 지정해 주세요.",
                "warning",
            )
            self._show_feedback(
                "warning",
                "저장된 고정 좌표가 현재 화면 밖이에요",
                f"이전에 저장된 고정 좌표({ox}, {oy})가 현재 화면 영역 밖에 있어 초기화했어요. F8 키로 다시 고정해 주세요.",
            )

    def _collect_settings_dict(self, *, include_geometry: bool = True) -> dict:
        geom = self._capture_window_geometry() if include_geometry else self._saved_window_geometry
        return {
            "schema_version": SETTINGS_SCHEMA_VERSION,
            "locked_coords": list(self.locked_coords) if self.locked_coords is not None else None,
            "use_locked": bool(self.use_locked_cb.isChecked()),
            "active_tab": int(self.tabs.currentIndex()),
            "delay_h": int(self.delay_h.value()),
            "delay_m": int(self.delay_m.value()),
            "delay_s": int(self.delay_s.value()),
            "schedule_ms": int(self.schedule_ms.value()),
            "interval_val": int(self.interval_val.value()),
            "interval_unit": int(self.interval_unit.currentIndex()),
            "interval_infinite": bool(self.radio_infinite.isChecked()),
            "click_count": int(self.click_count.value()),
            "click_type": int(self.click_type.currentIndex()),
            "corner_failsafe": bool(self.corner_failsafe_cb.isChecked()),
            "stop_on_move": bool(self.stop_on_move_cb.isChecked()),
            "window_geometry": geom,
        }

    def _save_current_settings(self, *_args, include_geometry: bool = True):
        if self._loading_settings:
            return
        try:
            saved = save_macro_settings(
                self._settings_path,
                self._collect_settings_dict(include_geometry=include_geometry),
                keep_previous=self._keep_unread_settings,
            )
            self._keep_unread_settings = False
            self._settings_save_failure_reported = False
            if saved.get("window_geometry"):
                self._saved_window_geometry = saved["window_geometry"]
        except OSError as exc:
            if self._settings_save_failure_reported:
                logging.warning(f"설정 저장 실패: {exc}")
            else:
                self._settings_save_failure_reported = True
                self._report_pref_save_failure("매크로 설정", exc)

    def _refresh_own_window_rect(self):
        if not self.isVisible() or self.isMinimized():
            self._own_window_rect = None
            return
        if IS_WINDOWS and QGuiApplication.platformName() == "windows" and _win_user32 is not None:
            try:
                rect = _WIN_RECT()
                if _win_user32.GetWindowRect(int(self.winId()), ctypes.byref(rect)):
                    if rect.right > rect.left and rect.bottom > rect.top:
                        self._own_window_rect = (
                            int(rect.left),
                            int(rect.top),
                            int(rect.right),
                            int(rect.bottom),
                        )
                        return
            except Exception:
                pass
        fg = self.frameGeometry()
        if fg.width() > 0 and fg.height() > 0:
            self._own_window_rect = (
                int(fg.left()),
                int(fg.top()),
                int(fg.left() + fg.width()),
                int(fg.top() + fg.height()),
            )
        else:
            self._own_window_rect = None

    def showEvent(self, event):
        super().showEvent(event)
        self._connect_screen_signals()
        soften_window_frame(self)
        self._apply_responsive()
        self._refresh_own_window_rect()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._own_window_rect = None

    def moveEvent(self, event):
        super().moveEvent(event)
        self._refresh_own_window_rect()
        if not self._loading_settings and self.isVisible() and not self.isMinimized() and not self.isMaximized():
            self._saved_window_geometry = self._capture_window_geometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply_responsive()
        if self._edge_grips is not None:
            self._edge_grips.place()
        self._refresh_own_window_rect()
        if not self._loading_settings and self.isVisible() and not self.isMinimized() and not self.isMaximized():
            self._saved_window_geometry = self._capture_window_geometry()

    # ─── Connect Signals ───
    def _connect_signals(self, *, check_updates: bool = True):
        self.start_btn.clicked.connect(lambda: self._on_start(from_button=True))
        self.stop_btn.clicked.connect(self._on_stop)
        self.clear_btn.clicked.connect(self._on_clear_log)
        self.open_log_btn.clicked.connect(self._open_log_dir)
        self.feedback_action_btn.clicked.connect(self._open_log_dir)
        self.feedback_close_btn.clicked.connect(self.feedback_banner.hide)
        self.hotkey_retry_btn.clicked.connect(self._start_hotkey_listener)
        self.hotkey_close_btn.clicked.connect(self._hide_hotkey_banner)

        self.update_open_btn.clicked.connect(self._open_manual_release_page)
        self.update_retry_btn.clicked.connect(lambda: self._start_update_check(user_initiated=True))
        self.update_apply_btn.clicked.connect(self._on_update_apply_clicked)
        self.update_cancel_btn.clicked.connect(self._on_update_cancel_clicked)
        self.update_close_btn.clicked.connect(self.update_banner.hide)
        self.update_snooze_btn.clicked.connect(self._on_snooze_update_clicked)
        self.update_skip_btn.clicked.connect(self._on_skip_update_clicked)
        self.check_update_btn.clicked.connect(lambda: self._start_update_check(user_initiated=True))
        self.auto_update_cb.toggled.connect(self._on_auto_update_toggled)

        self.promo_banner.clicked.connect(self._open_offcut_url)
        QApplication.styleHints().colorSchemeChanged.connect(self._on_color_scheme_changed)

        self.mode_buttons[self.tabs.currentIndex()].setChecked(True)
        self.mode_group.idClicked.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(lambda i: self.mode_buttons[i].setChecked(True))
        self.countdown_ring.text_changed.connect(self._refresh_hero)
        for changed in (
            self.tabs.currentChanged, self.use_locked_cb.toggled, self.click_type.currentIndexChanged,
            self.delay_h.valueChanged, self.delay_m.valueChanged, self.delay_s.valueChanged,
            self.schedule_dt.dateTimeChanged, self.schedule_ms.valueChanged, self.interval_val.valueChanged,
            self.interval_unit.currentIndexChanged, self.radio_infinite.toggled, self.click_count.valueChanged,
        ):
            changed.connect(self._refresh_hero)

        self.delay_slider.valueChanged.connect(self._on_slider)
        for sp in (self.delay_h, self.delay_m, self.delay_s):
            sp.valueChanged.connect(self._sync_slider_from_fields)

        self.corner_failsafe_cb.toggled.connect(lambda _c: self._refresh_panic_bar_text())

        # 설정 변경 즉시 원자적 저장
        self.tabs.currentChanged.connect(self._save_current_settings)
        self.use_locked_cb.toggled.connect(self._save_current_settings)
        self.corner_failsafe_cb.toggled.connect(self._save_current_settings)
        self.stop_on_move_cb.toggled.connect(self._save_current_settings)
        self.schedule_ms.valueChanged.connect(self._save_current_settings)
        self.interval_val.valueChanged.connect(self._save_current_settings)
        self.interval_unit.currentIndexChanged.connect(self._save_current_settings)
        self.radio_infinite.toggled.connect(self._save_current_settings)
        self.click_count.valueChanged.connect(self._save_current_settings)
        self.click_type.currentIndexChanged.connect(self._save_current_settings)

        self.bridge.log_signal.connect(self._append_log)
        self.bridge.status_signal.connect(self._update_status)
        self.bridge.coord_locked_signal.connect(self._on_coord_locked)
        self.bridge.countdown_tick.connect(self._on_tick)
        self.bridge.reset_ring_signal.connect(self.countdown_ring.reset)
        self.bridge.release_sleep_signal.connect(self._on_worker_release_sleep, Qt.QueuedConnection)
        self.bridge.worker_finished_signal.connect(self._on_worker_finished, Qt.QueuedConnection)
        self.bridge.failsafe_triggered_signal.connect(self._on_failsafe_triggered, Qt.QueuedConnection)
        self.bridge.move_failsafe_triggered_signal.connect(self._on_move_failsafe_triggered, Qt.QueuedConnection)
        self.bridge.feedback_signal.connect(self._show_feedback)
        self.bridge.schedule_missed_signal.connect(self._on_schedule_missed, Qt.QueuedConnection)
        self.bridge.hotkey_start_signal.connect(self._on_hotkey_start, Qt.QueuedConnection)
        self.bridge.hotkey_stop_signal.connect(self._on_hotkey_stop, Qt.QueuedConnection)
        self.bridge.click_done_signal.connect(lambda s: self._append_log(s, "success"))
        self.bridge.interval_count_signal.connect(self._on_interval_count)

        # 앱 안 업데이트: 설치판 + 공개키가 있을 때만 켜진다(update_controller.py). 아니면 지금처럼 공식 릴리스 페이지만 연다.
        self.bridge.ui_call.connect(lambda fn: fn())
        self._update = UpdateController(
            APP_VERSION,
            self._config_path / "updates" / "publisher",
            lambda fn: self._safe_emit(self.bridge.ui_call, fn),
            busy_reason=self._update_busy_reason,
        )
        self._update.listener = self._on_update_flow_state
        self._update.precheck = self._save_for_update
        self._update_target = ""  # 지금 받고 있거나 설치하려는 버전
        self._update_apply_mode = ""  # 'start'(받기) · 'install'(설치하고 다시 켜기) · 'resume'(끝나지 않은 설치 다시 하기)
        self.bridge.update_signal.connect(self._on_update_result)
        if check_updates:
            self._announce_update_outcome()
            self._start_update_check(user_initiated=False)

    # ─── Helpers ───
    def bring_to_front(self):
        """단일 인스턴스 재실행 요청 시 기존 창을 앞으로 가져온다."""
        if self._shutting_down:
            return
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()
        self._append_log("[알림] 이미 실행 중이라 기존 창을 앞으로 가져왔어요.", "system")

    def _is_macro_running(self) -> bool:
        return bool(self.macro_thread and self.macro_thread.is_alive())

    def _get_screen_geometries(self) -> list[tuple[int, int, int, int]]:
        return get_monitor_geometries()

    def _update_sticky_bar_visibility(self):
        visible = (not self.panic_bar.isHidden()) or (not self.hotkey_banner.isHidden())
        # 방식 단추 밑에 단축키 경고만 뜰 때는 사이를 띄운다.
        self.sticky_bar_wrap.layout().setContentsMargins(0, 10 if self.panic_bar.isHidden() else 0, 0, 0)
        self.sticky_bar_wrap.setVisible(visible)
        # 실행 중에는 방식을 바꿔도 소용없으므로 그 자리를 멈추는 방법에 내준다.
        self.mode_bar.setVisible(self.panic_bar.isHidden())

    def _hide_hotkey_banner(self):
        self.hotkey_banner.hide()
        self._update_sticky_bar_visibility()

    def _refresh_panic_bar_text(self):
        hotkey_failed = bool(self._hotkeys_enabled and not self._hotkey_available)
        hotkey_ok = bool(self._hotkeys_enabled and self._hotkey_available)
        corner_ok = bool(self.corner_failsafe_cb.isChecked())
        move_ok = bool(self._active_move_failsafe)

        methods: list[str] = []
        if hotkey_ok:
            methods.append("F10 키")
        if corner_ok:
            when = f"({SCHEDULE_CORNER_WINDOW_S}초 전부터)" if self._run_mode == 1 else ""
            methods.append("화면 모서리로 커서 이동" + when)
        if move_ok:
            methods.append("커서 크게 움직이기")

        self.panic_key_lbl.setVisible(hotkey_ok)
        prefix = "단축키 F10 비활성. " if hotkey_failed else ""
        self.panic_desc_lbl.setText(prefix + ", ".join([*methods, "아래 '비상 정지' 단추로 바로 멈춰요"]))

    def _set_running_ui(self, running: bool):
        if not running:
            self._active_move_failsafe = False
        self._ui_running = running
        if not running:
            self.countdown_ring.reset()
        self.start_btn.setEnabled(not running and not self._killswitch_active)
        self.start_btn.setText("실행 중…" if running else "예약 · 시작   F9")
        set_property(self.stop_btn, "running", running)
        self._refresh_action_icons()
        self._refresh_panic_bar_text()
        self.panic_bar.setVisible(running)
        self._update_sticky_bar_visibility()
        self._refresh_hero()
        self.hero.updateGeometry()

    def _on_worker_finished(self, run_id=None):
        if run_id is not None and run_id != self._run_seq:
            return
        self._set_running_ui(False)

    def _on_worker_release_sleep(self, run_id=None):
        if run_id is not None and run_id != self._run_seq:
            return
        self._release_sleep()

    def _on_clear_log(self):
        self.log_box.clear()
        self._log_entries.clear()
        self._append_log("로그를 비웠어요. F9 또는 시작 버튼으로 매크로를 실행할 수 있어요.", "system")

    def _open_log_dir(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(_log_dir()))

    def _open_offcut_url(self):
        if is_safe_offcut_url(OFFCUT_PROMO_URL):
            QDesktopServices.openUrl(QUrl(OFFCUT_PROMO_URL))

    def _open_manual_release_page(self):
        url = self._current_manual_url
        if url and is_safe_release_url(url):
            QDesktopServices.openUrl(QUrl(url))

    def _show_feedback(self, level: str, title: str, body: str, show_log_action: bool = False):
        known = ("error", "warning", "success", "info")
        set_property(self.feedback_banner, "level", level if level in known else "info")
        self.feedback_title_lbl.setText(str(title))
        self.feedback_body_lbl.setText(str(body))
        self.feedback_action_btn.setVisible(show_log_action or level == "success")
        self.feedback_banner.show()
        self.scroll_area.verticalScrollBar().setValue(0)  # 아래쪽을 보고 있어도 안내가 보이게

    def _show_update_banner(
        self,
        *,
        severity: str,
        title: str,
        reason: str,
        message: str,
        manual_url: str = "",
        release_notes: str = "",
        open_label: str = "공식 릴리스 페이지에서 직접 받기",
        allow_close: bool = True,
        show_retry: bool = True,
        allow_snooze: bool = False,
        skip_version: str = "",
        is_killswitch: bool = False,
        apply_label: str = "",
        apply_mode: str = "",
        cancel_label: str = "",
    ):
        if self._killswitch_active and not is_killswitch:
            # 사용 중지 안내는 어떤 업데이트 안내·오류로도 덮어쓰지 않는다.
            return
        # 내려받기 %만 바뀐 것은 같은 안내다: 그때마다 화면을 위로 끌어올리지 않는다
        stage = re.sub(r"\d+%", "", str(title))
        new_stage = self.update_banner.isHidden() or stage != self._update_banner_stage
        self._update_banner_stage = stage
        had_focus = self.update_banner.isAncestorOf(self.focusWidget() or self)
        set_property(self.update_banner, "level", severity if severity in ("error", "warning", "info") else "warning")
        self.update_title_lbl.setText(str(title))
        reason_text = UPDATE_REASON_LABELS.get(reason, reason) if reason else ""
        self.update_reason_lbl.setText(reason_text)
        self.update_reason_lbl.setVisible(bool(reason_text))
        self.update_msg_lbl.setText(str(message))

        notes = str(release_notes or "").strip()
        self.update_notes_lbl.setText(f"변경 내용: {notes}" if notes else "")
        self.update_notes_lbl.setVisible(bool(notes))

        safe_url = manual_url if is_safe_release_url(manual_url) else ""
        self._current_manual_url = safe_url
        self._current_banner_version = str(skip_version or "").strip()
        self.update_open_btn.setText(open_label)
        self.update_open_btn.setVisible(bool(safe_url) and not apply_label)  # 앱 안 업데이트 단추가 있으면 '직접 받기'는 실패했을 때만 보인다
        self._update_apply_mode = apply_mode if apply_label else ""
        self.update_apply_btn.setText(apply_label)
        self.update_apply_btn.setVisible(bool(apply_label))
        self.update_cancel_btn.setText(cancel_label or "취소")
        self.update_cancel_btn.setVisible(bool(cancel_label))
        self.update_retry_btn.setVisible(show_retry)
        self.update_close_btn.setVisible(allow_close)
        self.update_snooze_btn.setVisible(bool(allow_snooze))
        self.update_skip_btn.setVisible(bool(allow_snooze and self._current_banner_version))
        self.update_suppress_row.setVisible(bool(allow_snooze))
        self.update_banner.show()
        if had_focus and not self.update_banner.isAncestorOf(self.focusWidget() or self):
            # 누른 단추가 사라지면 Qt 가 초점을 아래 설정으로 넘기며 화면도 따라 내린다: 초점을 안내 안에 남긴다
            buttons = (self.update_cancel_btn, self.update_close_btn, self.update_apply_btn, self.update_open_btn)
            keep = next((b for b in buttons if b.isVisibleTo(self.update_banner)), None)
            if keep is not None:
                keep.setFocus()
        if new_stage:
            self.scroll_area.verticalScrollBar().setValue(0)  # 안내가 바뀌면 제목부터 보이게

    # ─── Delay slider <-> spinbox sync ───
    def _on_slider(self, v):
        if self._sync_lock:
            self.slider_cap.setText(f"간편 조절: {v}초")
            return
        self._sync_lock = True
        self.delay_h.setValue(0)
        self.delay_m.setValue(v // 60)
        self.delay_s.setValue(v % 60)
        self.slider_cap.setText(f"간편 조절: {v}초")
        self._sync_lock = False
        self._save_current_settings()

    def _sync_slider_from_fields(self):
        if self._sync_lock:
            return
        total = self.delay_h.value() * 3600 + self.delay_m.value() * 60 + self.delay_s.value()
        if 1 <= total <= 120:
            self._sync_lock = True
            self.delay_slider.setValue(total)
            self._sync_lock = False
            self.slider_cap.setText(f"간편 조절: {total}초")
        else:
            self.slider_cap.setText("간편 조절: 범위 밖")
        self._save_current_settings()

    # ─── 상태 ───
    def _update_status(self, text):
        # Substring match on the status string (see CLAUDE.md). Order matters:
        # idle text "대기 중 (IDLE)" also contains "대기", so check IDLE first.
        state = "idle"
        if "IDLE" in text or "단축키 비활성" in text:
            state = "idle"
        elif "중단" in text or "정지" in text or "오류" in text or "실패" in text:
            state = "stopped"
        elif "완료" in text:
            state = "done"
        elif "클릭" in text:
            state = "clicking"
        elif "대기" in text or "확인" in text or "준비" in text:
            state = "armed"
        self._status_text, self._status_state = text, state
        self.status_badge.setText(text)
        set_property(self.status_badge, "tone", {"stopped": "danger", "done": "success"}.get(state, ""))
        self._refresh_hero()

    # ─── Log ───
    def _append_log(self, msg, msg_type="normal"):
        text = str(msg)
        entry = (datetime.now().strftime("%H:%M:%S"), text, msg_type)
        self._log_entries.append(entry)
        self.log_box.append(self._log_html(entry))

    def _log_html(self, entry: tuple[str, str, str]) -> str:
        t = self.ui_theme
        ts, text, kind = entry
        colors = {"success": t.success, "warning": t.warning, "error": t.danger}
        return (
            f'<p style="margin:5px 0 5px 0;"><span style="color:{t.muted};">{ts}</span>&nbsp;&nbsp;'
            f'<span style="color:{colors.get(kind, t.ink)};">{html.escape(text)}</span></p>'
        )

    def _render_log(self):
        """색이 바뀌었을 때 남아 있는 기록을 새 색으로 다시 그린다."""
        self.log_box.clear()
        for entry in self._log_entries:
            self.log_box.append(self._log_html(entry))

    # ─── Update check (백그라운드 → update_signal → 여기 GUI 스레드) ───
    def _report_pref_save_failure(self, what: str, exc: object):
        logging.warning(f"{what} 저장 실패: {exc}")
        self._append_log(f"[ERROR] 저장 실패: {what} — 이번 실행에만 적용돼요.", "error")
        self._show_feedback(
            "error",
            "설정을 저장하지 못했어요",
            f"{what}: 이번 실행에만 적용되고 앱을 다시 열면 이전 상태로 돌아가요. "
            "설정 폴더의 쓰기 권한이나 남은 용량을 확인한 뒤 다시 시도해 주세요.",
        )

    def _on_auto_update_toggled(self, checked: bool):
        if self._loading_settings:
            return
        try:
            _check_can_save(self._config_path)
            self._update_prefs = set_auto_check_enabled(self._update_prefs_path, bool(checked))
        except OSError as exc:
            self._update_prefs.auto_check_enabled = bool(checked)
            self._report_pref_save_failure("시작 시 업데이트 확인", exc)
            return
        state_txt = "켰어요" if checked else "껐어요 (안전 확인은 시작 시 1회 유지)"
        self._append_log(f"[업데이트] 시작 시 업데이트 확인을 {state_txt}.", "system")

    def _on_snooze_update_clicked(self):
        if self._killswitch_active:
            return
        self.update_banner.hide()
        try:
            _check_can_save(self._config_path)
            self._update_prefs = snooze_update_alerts(self._update_prefs_path, days=SNOOZE_DAYS)
        except OSError as exc:
            self._update_prefs.snooze_until = time.time() + SNOOZE_DAYS * 86400.0
            self._report_pref_save_failure(f"{SNOOZE_DAYS}일 동안 안 보기", exc)
            return
        self._append_log(f"[업데이트] {SNOOZE_DAYS}일 동안 일반 업데이트 알림을 표시하지 않아요.", "system")

    def _on_skip_update_clicked(self):
        if self._killswitch_active:
            return
        version = self._current_banner_version
        self.update_banner.hide()
        if not version:
            return
        try:
            _check_can_save(self._config_path)
            self._update_prefs = skip_update_version(self._update_prefs_path, version)
        except OSError as exc:
            self._update_prefs.skipped_version = version
            self._report_pref_save_failure(f"v{version} 건너뛰기", exc)
            return
        self._append_log(f"[업데이트] v{version} 버전 알림을 건너뛰도록 저장했어요.", "system")

    def _start_update_check(self, *, user_initiated: bool = False):
        killswitch_only = (not user_initiated) and (not should_auto_check(self._update_prefs))
        if user_initiated:
            self._manual_update_check_requested = True
            self.check_update_btn.setEnabled(False)
            self._refresh_update_btn()
            self._append_log("[업데이트] 새 버전이 있는지 확인하는 중이에요…", "system")

        def _emit_result(result: dict, _manual: bool = user_initiated, _ks_only: bool = killswitch_only):
            payload = dict(result) if isinstance(result, dict) else {}
            payload["_manual"] = _manual
            payload["_killswitch_only"] = _ks_only
            self._safe_emit(self.bridge.update_signal, payload)

        # 자동 설치는 하지 않으므로 client는 전달하지 않는다.
        # 시작 시 업데이트 확인이 꺼져 있어도 기존 killswitch 안전 확인을 위해 version.json을 1회만 조회한다.
        worker = check_for_update(
            APP_VERSION,
            VERSION_INFO_URL,
            _emit_result,
            prefs=None if killswitch_only else self._update_prefs,
            manual=user_initiated,
        )
        if worker is None and user_initiated:
            self.check_update_btn.setEnabled(True)
            self._refresh_update_btn()
            self._manual_update_check_requested = False
        return worker

    def _show_plain_message_box(
        self,
        *,
        icon,
        title: str,
        text: str,
        manual_url: str = "",
        open_label: str = "공식 릴리스 페이지 열기",
        allow_retry: bool = False,
    ):
        if not self._interactive_dialogs:
            return
        box = MessageBox(self)
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.PlainText)
        box.setText(text)
        open_btn = None
        retry_btn = None
        if manual_url and is_safe_release_url(manual_url):
            open_btn = box.addButton(open_label, MessageBox.ActionRole)
        if allow_retry:
            retry_btn = box.addButton("다시 시도", MessageBox.ResetRole)
        close_btn = box.addButton("닫기", MessageBox.RejectRole)
        box.setDefaultButton(close_btn)
        box.exec()
        clicked = box.clickedButton()
        if open_btn is not None and clicked == open_btn:
            QDesktopServices.openUrl(QUrl(manual_url))
        elif retry_btn is not None and clicked == retry_btn:
            self._start_update_check(user_initiated=True)

    # ─── 앱 안 업데이트 (설치판 + 서명된 목록이 이 버전을 가리킬 때만) ───
    def _update_busy_reason(self) -> str:
        """매크로가 돌아가는 동안에는 받기도 설치도 시작하지 않는다. 이유를 한 문장으로 돌려준다."""
        if self._is_macro_running():
            return "매크로가 실행 중이라 업데이트를 시작하지 않았어요. 멈춘 뒤에 다시 눌러 주세요."
        return ""

    def _save_for_update(self) -> bool:
        """설치 프로그램을 띄우기 전에 설정을 저장한다. 저장하지 못하면 False (업데이트를 멈추고 앱을 켜 둔다)."""
        if self._loading_settings:
            return False
        try:
            save_macro_settings(
                self._settings_path,
                self._collect_settings_dict(include_geometry=True),
                keep_previous=self._keep_unread_settings,
            )
            self._keep_unread_settings = False
        except OSError as exc:
            logging.warning(f"업데이트 전 설정 저장 실패: {exc}")
            return False
        return True

    def _show_update_refused(self, reason: str):
        self._append_log(f"[업데이트] {reason}", "warning")
        self._show_feedback("warning", "업데이트를 시작하지 않았어요", reason)

    def _on_update_apply_clicked(self):
        if self._killswitch_active or self._shutting_down:
            return
        mode = self._update_apply_mode
        if mode == "start":
            reason = self._update.start(self._update_target)
        elif mode == "install":
            reason = self._update.confirm_install(minimized=False)
        elif mode == "resume":
            reason = self._update.resume()
            if not reason:
                self._update_installing = True
                QTimer.singleShot(0, self._quit_for_update)
        else:
            return
        if reason:
            self._show_update_refused(reason)

    def _on_update_cancel_clicked(self):
        self._update.cancel()
        if self.update_banner.isVisible() and self._update.state in ("idle", "cancelled"):
            self._show_pending_update_banner()

    def _show_pending_update_banner(self):
        """받기를 그만둔 뒤 '새 버전이 있어요' 안내로 돌아간다."""
        if self._last_update_info:
            self._on_update_result(dict(self._last_update_info))
        else:
            self.update_banner.hide()

    def _quit_for_update(self):
        """설치 프로그램이 떠 있는 것을 확인한 뒤에만 불린다. 설정은 그 전에 저장했으므로 확인창 없이 닫기만 한다."""
        if self._shutting_down:
            return
        self._force_close = True
        self.close()

    def _on_update_flow_state(self, state: str, info: dict):
        if self._shutting_down:
            return
        target = self._update_target
        label = f"v{target}" if target else "새 버전"
        if state == "checking":
            self._show_update_banner(
                severity="info", title=f"{label} 받을 준비를 해요", reason="",
                message="서명된 업데이트 정보를 확인하고 있어요.", show_retry=False, cancel_label="취소",
            )
        elif state == "downloading":
            total = int(info.get("total") or 0)
            pct = int(int(info.get("done") or 0) * 100 / total) if total > 0 else 0
            self._show_update_banner(
                severity="info", title=f"{label} 내려받는 중 {pct}%", reason="",
                message="내려받는 동안에는 앱을 그대로 쓸 수 있어요.", show_retry=False, cancel_label="취소",
            )
        elif state == "ready":
            self._show_update_banner(
                severity="warning", title=f"{label} 설치할 준비가 됐어요", reason="",
                message=str(info.get("blocked") or "설치하는 동안 앱이 닫혔다가 다시 열려요. 설정과 기록은 그대로예요."),
                show_retry=False, apply_label="설치하고 다시 켜기", apply_mode="install", cancel_label="나중에",
            )
        elif state == "installing":
            self._update_installing = True
            self._show_update_banner(
                severity="info", title="설치 프로그램을 여는 중이에요", reason="",
                message="잠시 뒤 앱이 닫혔다가 다시 열려요.", show_retry=False, allow_close=False,
            )
        elif state == "handed_off":
            QTimer.singleShot(0, self._quit_for_update)
        elif state == "cancelled":
            self._show_pending_update_banner()
        elif state == "failed":
            self._update_installing = False
            code = str(info.get("code") or "unknown")
            if code == "changed":
                # 받는 사이 서명된 목록이 바뀌었다: 오래된 안내는 버리고 새 안내를 다시 불러온다
                self._update.forget_signed()
                self._start_update_check(user_initiated=True)
                return
            message = str(info.get("message") or "업데이트를 마치지 못했어요.")
            self._append_log(f"[ERROR] 앱 안 업데이트 실패 ({code}): {message}", "error")
            self._show_update_banner(
                severity="error", title="업데이트를 완료하지 못했어요", reason="",
                message=f"{message}\n현재 앱은 계속 쓸 수 있어요.",
                manual_url=self._last_update_info.get("manual_url") or self._last_update_info.get("download_url") or "",
                open_label="공식 릴리스 페이지에서 직접 받기",
            )

    def _announce_update_outcome(self):
        """지난 앱 안 업데이트 시도의 결과를 한 번 알린다(설치판일 때만, 시도 기록이 있을 때만)."""
        outcome = self._update.announce_outcome()
        if outcome == "done":
            self._show_feedback(
                "success", "업데이트했어요", f"{APP_NAME}을 v{APP_VERSION}으로 업데이트했어요. 설정과 기록은 그대로예요."
            )
            self._append_log(f"[업데이트] v{APP_VERSION}으로 업데이트했어요.", "system")
        elif outcome == "unfinished":
            version = self._update.unfinished
            self._update_target = version
            self._show_update_banner(
                severity="warning", title=f"v{version} 업데이트가 끝나지 않았어요", reason="",
                message="받아 둔 설치 파일로 다시 설치할 수 있어요. 설치하는 동안 앱이 닫혔다가 다시 열려요. 설정과 기록은 그대로예요.",
                manual_url=f"https://github.com/{update_product.REPOSITORY}/releases/latest",
                open_label="공식 릴리스 페이지에서 직접 받기",
                show_retry=False, apply_label="다시 설치하기", apply_mode="resume",
            )
            self._append_log(f"[업데이트] v{version} 업데이트가 끝나지 않았어요. 다시 설치할 수 있어요.", "warning")

    def _on_update_result(self, d):
        if not isinstance(d, dict) or self._shutting_down:
            return
        kind = d.get("kind")
        was_manual_check = bool(d.get("_manual", self._manual_update_check_requested))
        killswitch_only = bool(d.get("_killswitch_only", False))
        if was_manual_check or not self.check_update_btn.isEnabled():
            self.check_update_btn.setEnabled(True)
            self._refresh_update_btn()
            self._manual_update_check_requested = False

        if kind == "killswitch":
            self._killswitch_active = True
            self._refresh_hero()
            if self._is_macro_running():
                self._on_stop()
                if self._run_mode == 1:
                    self._alert_window()
            self.start_btn.setEnabled(False)
            msg = d.get("message") or "중요한 문제가 발견되어 이 버전은 사용이 중지되었습니다."
            manual_url = d.get("manual_url") or d.get("download_url") or ""
            notes = d.get("release_notes") or ""
            self._show_update_banner(
                severity="error",
                title="이 버전은 사용이 중지되었습니다",
                reason="사용 중지 안내",
                message=msg,
                manual_url=manual_url,
                release_notes=notes,
                open_label="공식 릴리스 페이지 열기",
                allow_close=False,
                show_retry=False,
                allow_snooze=False,
                skip_version="",
                is_killswitch=True,
            )
            self._append_log(f"[업데이트] 사용 중지 안내: {msg}", "error")
            self._show_plain_message_box(
                icon=MessageBox.Critical,
                title="사용 중지 안내",
                text=msg + (f"\n\n변경 내용: {notes}" if notes else ""),
                manual_url=manual_url,
            )
            return

        if self._killswitch_active:
            # 사용 중지 안내가 항상 우선한다. 이후의 확인 결과는 로그에만 남긴다.
            if was_manual_check:
                self._append_log(
                    "[업데이트] 이 버전은 사용이 중지된 상태예요. 위쪽 사용 중지 안내를 확인해 주세요.",
                    "warning",
                )
            return

        if killswitch_only:
            # 시작 시 업데이트 확인이 꺼져 있으면 사용 중지(killswitch) 외에는 알리지도 내려받지도 않는다.
            return

        if kind in ("new_version", "force_update", "manual_update"):
            if not should_show_update_alert(d, self._update_prefs, manual=was_manual_check):
                return
            self._last_update_info = dict(d)
            latest = str(d.get("latest") or "").strip()
            if latest and in_app_update_available() and self._update.signed_result(latest) is None:
                # 서명된 목록이 이 버전을 가리키는지 먼저 조용히 본다. 만료·파일 없음이면 처음부터 '직접 받기'만 보인다.
                self._update.probe(latest, lambda r=dict(d): self._on_update_result(r))
                return
            in_app = self._update.usable_for(latest)
            required = bool(d.get("required")) or kind == "force_update"
            reason = str(d.get("reason") or ("필수 업데이트" if required else ""))
            manual_url = str(d.get("manual_url") or d.get("download_url") or "")
            notes = str(d.get("release_notes") or "").strip()
            notice_body = format_update_notice(
                APP_VERSION,
                {**d, "release_notes": ""},
                prefs=self._update_prefs if was_manual_check else None,
            )
            if required:
                title = (
                    f"지원 종료 — 새 버전 v{latest} 직접 설치 필요"
                    if latest
                    else "지원 종료 — 새 버전 직접 설치 필요"
                )
            else:
                title = f"새 버전 v{latest}이 있습니다" if latest else "새 버전이 있습니다"

            self._show_update_banner(
                severity="error" if required else "warning",
                title=title,
                reason=reason,
                message=notice_body,
                manual_url=manual_url,
                release_notes=notes,
                open_label="공식 릴리스 페이지에서 직접 받기",
                allow_close=True,
                show_retry=True,
                allow_snooze=not required,
                skip_version=latest if not required else "",
                apply_label="지금 업데이트" if in_app else "",
                apply_mode="start",
            )
            self._update_target = latest
            log_tag = f" ({reason})" if reason else ""
            ver_label = f"v{latest}" if latest else "새 버전"
            self._append_log(f"[업데이트] {ver_label} 안내{log_tag}", "warning" if required else "system")
            return

        if kind == "uptodate":
            if was_manual_check:
                self._show_feedback(
                    "success",
                    "최신 버전을 사용 중이에요",
                    f"현재 설치된 버전(v{APP_VERSION})이 가장 최신 버전이에요.",
                )
                self._append_log(f"[업데이트] 현재 최신 버전(v{APP_VERSION})입니다.", "system")
            return

        if kind == "error":
            reason = d.get("reason", "unknown")
            msg = d.get("message") or "업데이트 정보를 확인할 수 없습니다. 잠시 후 다시 시도해 주세요."
            manual_url = d.get("manual_url") or ""
            self._append_log(f"[업데이트] 확인 실패 ({reason}): {msg}", "warning")
            if was_manual_check:
                self._show_update_banner(
                    severity="error",
                    title="업데이트를 확인하지 못했습니다",
                    reason=reason,
                    message=msg,
                    manual_url=manual_url,
                    open_label="공식 릴리스 페이지 열기",
                    allow_close=True,
                    show_retry=True,
                    allow_snooze=False,
                    skip_version="",
                )

    # ─── Live Cursor Timer ───
    def _start_live_cursor_timer(self, *, start: bool = True):
        self.cursor_timer = QTimer(self)
        self.cursor_timer.timeout.connect(self._update_cursor_pos)
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self._update_clock)
        self.hotkey_health_timer = QTimer(self)
        self.hotkey_health_timer.timeout.connect(self._check_hotkey_listener_health)
        if start:
            self.cursor_timer.start(50)
            self.clock_timer.start(50)
            if self._hotkeys_enabled:
                self.hotkey_health_timer.start(1000)

    def _update_cursor_pos(self):
        try:
            pos = self.mouse.position
            x, y = int(pos[0]), int(pos[1])
        except Exception:
            return
        if not self._click_imminent():
            self.live_coord.setText("지금 커서 " + self._fmt_coord(x, y))
        if not IS_WINDOWS and self._is_macro_running():
            self._screen_rects_cache = tuple(self._get_screen_geometries())
        if (
            self._is_macro_running()
            and self.corner_failsafe_cb.isChecked()
            and (self._run_mode != 1 or self._schedule_corner_armed(self._run_target_ts))
            and is_cursor_in_failsafe_corner(x, y, self._get_screen_geometries())
        ):
            self._on_failsafe_triggered(x, y)

    def _update_clock(self):
        if self._click_imminent():
            return
        self._refresh_schedule_progress()
        if self.tabs.currentIndex() != 1:  # '시간 지정' 탭에서만 보이는 시계라 그 외엔 갱신 생략
            return
        now = datetime.now()
        self.live_clock_label.setText("지금 시각 " + now.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3])

    # ─── Coordinate Locking ───
    def _on_coord_locked(self, x, y):
        if self._run_in_progress():
            # 실행 중인 작업은 시작할 때의 좌표를 누른다. 화면만 새 좌표로 바뀌지 않게 한다.
            self._append_log("[알림] 실행 중이라 좌표를 바꾸지 않았어요. 멈춘 뒤 F8을 다시 눌러 주세요.", "warning")
            return
        self._apply_locked_coord_ui(x, y)
        self.use_locked_cb.setChecked(True)
        self.use_locked_cb.update()
        self._save_current_settings()
        self._append_log(f"[LOCK] 좌표 고정: X={x}, Y={y}", "system")

    # ─── Countdown Tick ───
    def _on_tick(self, remaining, total):
        if total > 0:
            progress = (total - remaining) / total
        else:
            progress = 1.0
        if self._ui_running and self._run_mode == 0:
            self.countdown_ring.set_progress(progress, format_remaining(remaining))

    # ─── Global Hotkeys via pynput ───
    @staticmethod
    def _safe_emit(sig, *args):
        """종료 중 Qt SignalBridge가 이미 파괴된 경우 RuntimeError를 안전하게 무시한다."""
        try:
            sig.emit(*args)
        except RuntimeError:
            pass

    def changeEvent(self, event):
        if event.type() == QEvent.ActivationChange and not self.isActiveWindow():
            with self._hotkey_lock:
                self._f9_pressed = False
        elif event.type() == QEvent.WindowStateChange and getattr(self, "_edge_grips", None) is not None:
            self._edge_grips.place()
            self.max_btn.icon_name = "restore" if self.isMaximized() else "max"
            name = "원래 크기로" if self.isMaximized() else "최대화"
            self.max_btn.setToolTip(name)
            self.max_btn.setAccessibleName(name)
            self.max_btn.refresh_icon()
        super().changeEvent(event)

    def _request_stop(self, *, bump_seq: bool = True, timeout: float = -1) -> bool:
        """어느 스레드에서든 즉시 정지를 요청한다.

        순번을 올려 대기열에 남은 시작 요청을 무효화한 뒤 _press_lock 을 한 번 거친다. 워커는 같은 잠금 안에서
        정지를 확인하고 바로 누르므로, 이 함수가 True로 돌아온 뒤에는 새 누름도 커서 이동도 시작되지 않는다.
        timeout은 전체 기한이 있는 종료 처리에서만 쓴다.
        """
        if bump_seq:
            with self._hotkey_lock:
                self._stop_seq += 1
        self.macro_stop.set()
        if not self._press_lock.acquire(timeout=timeout):
            return False
        self._press_lock.release()
        return True

    def _run_in_progress(self) -> bool:
        """정지 요청 없이 실행(예약 대기 포함) 중인지. pynput 스레드에서도 부른다."""
        return self._is_macro_running() and not self.macro_stop.is_set()

    def _handle_hotkey_press(self, key):
        """pynput 백그라운드 스레드에서 호출되는 전역 단축키 콜백.

        Qt 이벤트 루프가 없는 pynput 스레드에서는 QTimer.singleShot이 실행되지 않으므로
        SignalBridge의 QueuedConnection 시그널로 메인 스레드에 전달한다.
        특히 F10 비상 정지는 이벤트 루프를 기다리지 않고 즉시 정지 순번을 올리고 macro_stop.set()을 호출한다.
        """
        try:
            if key == keyboard.Key.f8:
                pos = self.mouse.position
                self._safe_emit(self.bridge.coord_locked_signal, int(pos[0]), int(pos[1]))
                if not self._run_in_progress():
                    self._safe_emit(self.bridge.log_signal, "[HOTKEY] F8: 좌표 고정됨", "system")
            elif key == keyboard.Key.f9:
                with self._hotkey_lock:
                    if self._f9_pressed or self._shutting_down:
                        return
                    self._f9_pressed = True
                    req_stop_seq = self._stop_seq
                if self._run_in_progress():
                    self._safe_emit(
                        self.bridge.log_signal, "[알림] 이미 실행 중이라 F9를 무시했어요. 멈추려면 F10을 눌러 주세요.", "warning"
                    )
                    return
                self._safe_emit(self.bridge.log_signal, "[HOTKEY] F9: 매크로 시작", "system")
                self._safe_emit(self.bridge.hotkey_start_signal, req_stop_seq)
            elif key == keyboard.Key.f10:
                self._request_stop()
                self._safe_emit(self.bridge.log_signal, "[HOTKEY] F10: 긴급 정지", "system")
                self._safe_emit(self.bridge.hotkey_stop_signal)
        except Exception as e:
            self._safe_emit(self.bridge.log_signal, f"[ERROR] Hotkey: {e}", "error")

    def _handle_hotkey_release(self, key):
        """F9 키를 떼었을 때 반복 억제 상태를 해제한다."""
        try:
            if key == keyboard.Key.f9:
                with self._hotkey_lock:
                    self._f9_pressed = False
        except Exception:
            pass

    def _on_hotkey_start(self, req_stop_seq: int) -> bool:
        with self._hotkey_lock:
            if req_stop_seq != self._stop_seq:
                return False
        if self._run_in_progress():
            return False
        return self._on_start(expected_stop_seq=req_stop_seq)

    def _on_hotkey_stop(self):
        self._on_stop(_increment_seq=False)

    def _report_hotkey_failure(self, reason: str = ""):
        self._hotkey_available = False
        self._hotkey_error_detail = str(reason or "").strip()
        self._refresh_panic_bar_text()

        extra_perm = (
            " macOS 시스템 설정 > 개인정보 보호 및 보안에서 '손쉬운 사용'과 '입력 모니터링' 권한을 확인해 주세요."
            if IS_MACOS else ""
        )
        detail = f" ({self._hotkey_error_detail})" if self._hotkey_error_detail else ""
        body = (
            f"단축키를 등록하지 못했어요{detail}. "
            f"아래 '비상 정지' 단추나 모서리 비상 정지로 멈춰 주세요.{extra_perm}"
        )
        self.hotkey_body_lbl.setText(body)
        self.hotkey_banner.show()
        self._update_sticky_bar_visibility()

        if not self._hotkey_failure_reported:
            self._hotkey_failure_reported = True
            logging.warning(f"전역 단축키 리스너 비활성: {self._hotkey_error_detail or 'unknown'}")
            self._append_log(f"[경고] {body}", "warning")
            if not self._is_macro_running():
                self._update_status("단축키 비활성 (버튼·모서리 정지 사용)")

    def _mark_hotkey_healthy(self):
        was_unavailable = (
            (not self._hotkey_available)
            or self._hotkey_failure_reported
            or (not self.hotkey_banner.isHidden())
        )
        self._hotkey_available = True
        self._hotkey_failure_reported = False
        self._hotkey_error_detail = ""
        if was_unavailable:
            self.hotkey_banner.hide()
            self._update_sticky_bar_visibility()
            self._refresh_panic_bar_text()
            if not self._is_macro_running() and "단축키 비활성" in self.status_badge.text():
                self._update_status("대기 중 (IDLE)")

    def _check_hotkey_listener_health(self) -> bool:
        if not self._hotkeys_enabled:
            return True
        listener = self.hotkey_listener
        if listener is None:
            self._report_hotkey_failure("리스너 시작 실패")
            return False
        try:
            alive = bool(listener.is_alive())
        except Exception as e:
            self._report_hotkey_failure(f"상태 확인 오류: {e}")
            return False
        if not alive:
            self._report_hotkey_failure("리스너 스레드가 예기치 않게 종료됨")
            return False

        elapsed = time.monotonic() - self._hotkey_started_at
        in_grace = elapsed < self._hotkey_grace_seconds

        # 리스너가 아직 초기화 중(_ready=False)이면 짧은 유예 기간 동안 성급히 실패 판정하지 않는다.
        # (macOS에서 IS_TRUSTED는 스레드 _run()이 실행된 뒤에야 갱신된다.)
        if getattr(listener, "_ready", True) is False:
            if in_grace:
                return True
            if getattr(listener, "IS_TRUSTED", True) is False:
                self._report_hotkey_failure("입력 모니터링/손쉬운 사용 권한 없음")
                return False
            self._report_hotkey_failure("리스너 초기화 지연")
            return False

        if getattr(listener, "IS_TRUSTED", True) is False:
            self._report_hotkey_failure("입력 모니터링/손쉬운 사용 권한 없음")
            return False

        hook_inspected, hook_handle = _get_windows_hook_handle(listener)
        if hook_inspected and not hook_handle:
            # 실제 pynput Win32 리스너는 _mark_ready() 직후 SystemHook.__enter__()가
            # SetWindowsHookExW를 호출하므로, 유예 기간 내에만 일시적 미등록을 허용한다.
            if in_grace and hasattr(listener, "_message_loop"):
                return True
            self._report_hotkey_failure("Windows 키보드 훅 등록 실패")
            return False

        self._mark_hotkey_healthy()
        return True

    def _start_hotkey_listener(self):
        if self._shutting_down:
            return
        self._hotkeys_enabled = True
        with self._hotkey_lock:
            self._f9_pressed = False
        if self.hotkey_listener is not None:
            try:
                self.hotkey_listener.stop()
            except Exception:
                pass
            self.hotkey_listener = None

        self._hotkey_failure_reported = False
        self._hotkey_started_at = time.monotonic()
        try:
            self.hotkey_listener = keyboard.Listener(
                on_press=self._handle_hotkey_press,
                on_release=self._handle_hotkey_release,
            )
            self.hotkey_listener.daemon = True
            self.hotkey_listener.start()
        except Exception as e:
            self.hotkey_listener = None
            self._report_hotkey_failure(str(e))
            return

        self._hotkey_available = True
        if not self._check_hotkey_listener_health():
            return

        self._mark_hotkey_healthy()
        if self._start_timers:
            # 비동기 훅 등록 실패(Windows NULL 훅 / start() 직후 종료 / macOS 권한 갱신)를 빠르게 감지한다.
            QTimer.singleShot(300, self._check_hotkey_listener_health)
            if self.hotkey_health_timer is not None and not self.hotkey_health_timer.isActive():
                self.hotkey_health_timer.start(1000)

    # ─── Failsafe check helpers (worker-thread safe) ───
    @staticmethod
    def _schedule_corner_armed(target_ts: float) -> bool:
        """예약 클릭의 모서리 비상 정지를 켤 때인지. 기다리는 동안은 쉬고 클릭 직전부터 끝날 때까지 켠다."""
        return target_ts - time.time() <= SCHEDULE_CORNER_WINDOW_S

    def _check_worker_failsafe(self, corner_failsafe: bool, screen_rects) -> bool:
        if not corner_failsafe or not screen_rects:
            return False
        try:
            pos = self.mouse.position
            x, y = int(pos[0]), int(pos[1])
        except Exception:
            return False
        if is_cursor_in_failsafe_corner(x, y, screen_rects):
            self._request_stop()
            self._safe_emit(self.bridge.failsafe_triggered_signal, x, y)
            return True
        return False

    def _hotkeys_down(self) -> bool:
        """F10 정지를 쓸 수 없는 상태인지 (시작 전이든 실행 중에 끊겼든)."""
        return self._hotkeys_enabled and not self._hotkey_available

    def _check_cursor_move_failsafe(
        self,
        stop_on_move: bool,
        anchor_x: int | None,
        anchor_y: int | None,
    ) -> bool:
        # F10이 끊기면 커서가 계속 고정 좌표로 끌려가 정지 단추에도 모서리에도 닿지 못하므로, 설정을 꺼 두었어도 멈춘다.
        if not (stop_on_move or self._hotkeys_down()) or anchor_x is None or anchor_y is None:
            return False
        try:
            pos = self.mouse.position
            cx, cy = int(pos[0]), int(pos[1])
        except Exception:
            return False
        if is_cursor_moved_away(cx, cy, anchor_x, anchor_y, CURSOR_MOVE_FAILSAFE_PX):
            self._request_stop()
            self._safe_emit(self.bridge.move_failsafe_triggered_signal, cx, cy, int(anchor_x), int(anchor_y))
            return True
        return False

    def _on_failsafe_triggered(self, x: int, y: int):
        if self._failsafe_handled:
            return
        self._failsafe_handled = True
        self._request_stop()
        self._update_status("비상 정지됨 (모서리 감지)")
        self._append_log(
            f"[비상 정지] 커서가 화면 모서리({x}, {y})에 닿아 매크로를 즉시 중단했어요.",
            "error",
        )
        self._show_feedback(
            "warning",
            "모서리 비상 정지가 작동했어요",
            f"커서가 화면 모서리({x}, {y})에 닿아 매크로를 멈췄어요. 다시 시작하려면 커서를 화면 안쪽으로 옮겨 주세요.",
        )
        self.countdown_ring.reset()
        self._set_running_ui(False)
        self._release_sleep()
        if self._run_mode == 1:
            self._alert_window()

    def _on_schedule_missed(self, run_id=None):
        if run_id is not None and run_id != self._run_seq:
            return
        self._alert_window()

    def _alert_window(self):
        """다른 창을 쓰고 있어도 알아채도록 작업 표시줄(macOS는 Dock) 아이콘을 창을 볼 때까지 깜빡인다.

        자동으로 띄우면 쓰던 창의 입력을 빼앗으므로 창을 앞으로 가져오지는 않는다. 이유는 안내 묶음에 남아 있다.
        """
        QApplication.alert(self, 0)

    def _on_move_failsafe_triggered(self, cx: int, cy: int, ax: int, ay: int):
        if self._failsafe_handled:
            return
        self._failsafe_handled = True
        self._request_stop()
        self._update_status("비상 정지됨 (커서 이동 감지)")
        self._append_log(
            f"[비상 정지] 커서가 고정 좌표({ax}, {ay})에서 ({cx}, {cy})로 {CURSOR_MOVE_FAILSAFE_PX}px 이상 벗어나 매크로를 즉시 중단했어요.",
            "error",
        )
        self._show_feedback(
            "warning",
            "커서 이동 비상 정지가 작동했어요",
            f"고정 좌표({ax}, {ay})에서 커서가 ({cx}, {cy})로 이동해 사용자 개입으로 판단하고 매크로를 멈췄어요.",
        )
        self.countdown_ring.reset()
        self._set_running_ui(False)
        self._release_sleep()

    # ─── Mouse Click (모든 모드가 거치는 단 하나의 경로) ───
    def _read_cursor(self) -> tuple[int, int] | None:
        try:
            pos = self.mouse.position
            return int(pos[0]), int(pos[1])
        except Exception:
            return None

    def _live_screen_geometries(self):
        """워커 스레드에서 쓰는 '지금' 모니터 목록. macOS는 Qt 화면 목록이라 GUI 스레드가 갱신한 값을 쓴다."""
        if IS_WINDOWS:
            return self._get_screen_geometries()
        return self._screen_rects_cache or self._get_screen_geometries()

    def _is_own_window_at(self, x: int, y: int) -> bool:
        if self._native_hit_test:
            try:
                # 다른 창에 가려진 매크로 창은 눌리지 않으므로 실제로 맨 위에 보이는 창만 본다.
                return _get_window_pid_at(x, y) == os.getpid()
            except Exception:
                pass
        return is_point_in_rect(x, y, self._own_window_rect)

    def _click_block_reason(self, tx, ty, *, cursor_placed: bool, corner_failsafe: bool, is_late=None) -> str:
        """지금 누르면 안 되는 이유를 반환한다. 눌러도 되면 빈 문자열."""
        if self.macro_stop.is_set() or self._shutting_down or self._killswitch_active:
            return "stopped"
        if is_late is not None and is_late():
            return "late"
        # 오래 걸릴 수 있는 화면 조회를 먼저 끝내고, 커서는 그 뒤의 위치로 판단한다.
        rects = self._live_screen_geometries()
        cursor = self._read_cursor()
        if cursor is None:
            return "cursor_unknown"
        if self._check_worker_failsafe(corner_failsafe, rects):
            return "stopped"
        fixed = tx is not None and ty is not None
        points = [(tx, ty)] if fixed else []
        if cursor_placed or not fixed:
            points.append(cursor)
        if not all(is_point_in_geometries(px, py, rects) for px, py in points):
            return "monitor"
        if fixed and cursor_placed and is_cursor_moved_away(*cursor, tx, ty):
            return "moved"
        if any(self._is_own_window_at(px, py) for px, py in points):
            return "own_window"
        return ""

    def _release_held_buttons(self) -> bool:
        """눌린 채 남은 버튼을 모두 뗀다. 해제 호출이 오래 걸릴 수 있어 GUI 스레드에서 직접 부르지 않는다."""
        with self._release_lock:
            for button in tuple(self._held_buttons):
                for _ in range(3):
                    try:
                        self.mouse.release(button)
                        self._held_buttons.discard(button)
                        break
                    except Exception as e:
                        logging.error(f"마우스 버튼 해제 실패 ({button}): {e}")
            return not self._held_buttons

    def _release_held_buttons_within(self, timeout: float) -> bool:
        """별도 스레드에서 남은 버튼을 떼고 최대 timeout초만 기다린다. 남은 버튼이 없으면 True."""
        if not self._held_buttons:
            return True
        if self._release_thread is None or not self._release_thread.is_alive():
            self._release_thread = threading.Thread(target=self._release_held_buttons, daemon=True)
            self._release_thread.start()
        self._release_thread.join(timeout=max(0.0, timeout))
        return not self._held_buttons

    def _move_cursor(self, x: int, y: int) -> bool:
        """정지·종료가 아닐 때만 커서를 옮긴다."""
        with self._press_lock:
            if self.macro_stop.is_set() or self._shutting_down:
                return False
            self.mouse.position = (x, y)
            return True

    def _press_and_release(self, button, count: int, is_late=None, at: tuple[int, int] | None = None) -> str:
        first_press = None
        with self.mouse:
            for _ in range(count):
                try:
                    with self._press_lock:
                        # 마지막 확인. 이 아래로 누르기 전에 오래 걸릴 수 있는 호출을 넣지 않는다.
                        if self._held_buttons:
                            return "button_held"
                        if first_press is None:
                            if is_late is not None and is_late():
                                return "late"
                            if at is not None:
                                # 앞선 검사 뒤에 사용자가 커서를 밀었으면 그 자리를 누르지 않는다.
                                cursor = self._read_cursor()
                                if cursor is None or is_cursor_moved_away(*cursor, *at):
                                    return "moved"
                            first_press = _steady_now()
                        elif _steady_now() - first_press > CLICK_LATE_TOLERANCE_S:
                            return "late"
                        if self.macro_stop.is_set() or self._killswitch_active or self._shutting_down:
                            return "stopped"
                        try:
                            self._held_buttons.add(button)
                            self.mouse.press(button)
                        finally:
                            # 누르는 사이 다른 스레드의 해제가 기록을 지웠어도 아래에서 반드시 다시 뗀다.
                            self._held_buttons.add(button)
                finally:
                    released = self._release_held_buttons()
                if not released:
                    raise RuntimeError("마우스 버튼을 떼지 못했어요")
        return "clicked"

    def _perform_click(
        self,
        click_type_str,
        x=None,
        y=None,
        *,
        corner_failsafe: bool = False,
        is_late=None,
        pre_positioned: bool = False,
        anchored: bool = False,
    ) -> str:
        """안전 검사를 통과했을 때만 누른다. 눌렀으면 "clicked", 아니면 누르지 않은 이유를 반환한다.

        anchored면 커서가 이미 고정 좌표에 있어야 한다. 벗어나 있으면 사용자가 민 것이므로 끌어오지 않고 "moved"를 반환한다."""
        button, count = Button.left, 1
        if "더블" in click_type_str or "Double" in click_type_str:
            count = 2
        elif "오른쪽" in click_type_str or "Right" in click_type_str:
            button = Button.right

        fixed = x is not None and y is not None
        reason = ""
        # 옮기는 사이 사용자가 커서를 움직였으면 최대 3번까지 다시 맞춘다.
        for _ in range(3 if fixed else 1):
            if fixed:
                if not pre_positioned:
                    reason = self._click_block_reason(
                        x, y, cursor_placed=False, corner_failsafe=corner_failsafe, is_late=is_late
                    )
                    if reason:
                        return reason
                if anchored:
                    cursor = self._read_cursor()
                    if cursor is not None and is_cursor_moved_away(*cursor, x, y):
                        return "moved"
                if not self._move_cursor(x, y):
                    return "stopped"
                if not pre_positioned:
                    # Event.wait(5ms)는 Windows 타이머 해상도 때문에 실제로는 약 15ms까지 늘어나
                    # 짧은 반복 간격을 계속 밀어냈다. 5ms 정착은 time.sleep이 더 정확하며,
                    # 이 짧은 대기가 끝난 직후 정지 상태를 다시 확인하므로 비상 정지 반응은 유지된다.
                    time.sleep(CURSOR_SETTLE_SECONDS)
                    if self.macro_stop.is_set():
                        return "stopped"
                pre_positioned = False

            reason = self._click_block_reason(
                x, y, cursor_placed=True, corner_failsafe=corner_failsafe, is_late=is_late
            )
            if not reason:
                reason = self._press_and_release(button, count, is_late, (x, y) if fixed else None)
                if reason == "clicked":
                    cursor = self._read_cursor()
                    where = f"({cursor[0]}, {cursor[1]}) " if cursor is not None else ""
                    self._safe_emit(self.bridge.click_done_signal, f"[딸깍] {where}클릭 완료")
                    return reason
            if reason != "moved" or anchored:
                break
        return reason

    def _report_click_blocked(self, reason: str):
        """클릭하지 않고 끝낸 이유를 화면에 알린다. 사용자가 멈춘 경우는 이미 안내했으므로 생략한다."""
        messages = {
            "late": (
                "예정 시각이 지나 클릭하지 않았어요",
                "시스템 시각이 바뀌었거나 절전에서 돌아와 예정 시각을 놓쳤어요. 시각을 확인한 뒤 다시 시작해 주세요.",
            ),
            "monitor": (
                "클릭할 위치가 화면 밖이라 클릭하지 않았어요",
                "실행 중에 모니터 구성이 바뀌었어요. F8 키로 좌표를 다시 고정한 뒤 시작해 주세요.",
            ),
            "own_window": (
                "클릭할 위치가 매크로 창 위라 클릭하지 않았어요",
                "매크로 창을 옮기거나 최소화하고, 커서나 고정 좌표를 창 밖에 둔 뒤 다시 시작해 주세요.",
            ),
            "moved": (
                "커서가 계속 움직여 클릭하지 않았어요",
                "고정 좌표로 커서를 옮기지 못했어요. 마우스를 놓은 상태에서 다시 시작해 주세요.",
            ),
            "cursor_unknown": (
                "커서 위치를 확인할 수 없어 클릭하지 않았어요",
                "화면 잠금이나 권한 요청 창이 떠 있는지 확인한 뒤 다시 시작해 주세요.",
            ),
        }
        if reason == "button_held":
            self._report_held_buttons()
        if reason not in messages:
            return
        title, body = messages[reason]
        logging.warning(f"클릭하지 않음: {reason}")
        self._safe_emit(self.bridge.status_signal, "중단됨 (누르지 않음)")
        self._safe_emit(self.bridge.log_signal, f"[보호] {title}. {body}", "warning")
        self._safe_emit(self.bridge.feedback_signal, "warning", title, body)
        self._safe_emit(self.bridge.reset_ring_signal)

    def _report_held_buttons(self):
        """떼지 못한 버튼이 있어 새 시작을 막는다고 알린다 (어느 스레드에서든 호출 가능)."""
        held = tuple(self._held_buttons)
        names = "·".join({Button.left: "왼쪽", Button.right: "오른쪽"}.get(b, str(b)) for b in held) or "마우스"
        title = "마우스 버튼이 눌린 채 남아 있어요"
        body = (
            f"{names} 버튼을 떼지 못해 매크로 시작을 막았어요. "
            "그 버튼을 직접 한 번 눌렀다 뗀 뒤 다시 시작해 주세요. 계속되면 앱을 다시 열어 주세요."
        )
        self._safe_emit(self.bridge.status_signal, "중단됨 (버튼 해제 실패)")
        self._safe_emit(self.bridge.log_signal, f"[ERROR] {title}. {body}", "error")
        self._safe_emit(self.bridge.feedback_signal, "error", title, body)

    # ─── Start Macro ───
    def _on_start(self, *, expected_stop_seq: int | None = None, from_button: bool = False) -> bool:
        if self._shutting_down or self._update_installing or self._killswitch_active:
            return False

        with self._hotkey_lock:
            if expected_stop_seq is None:
                expected_stop_seq = self._stop_seq
            elif self._stop_seq != expected_stop_seq:
                return False

        if self.macro_thread and self.macro_thread.is_alive():
            self._on_stop(_increment_seq=False)
            # 이전 워커가 완전히 끝난 뒤에 플래그를 비워야 중복 클릭 레이스가 안 생겨요.
            self.macro_thread.join(timeout=self._worker_join_timeout)
            if self.macro_thread.is_alive():
                self._update_status("중단 대기 중 (이전 작업 종료 필요)")
                self._append_log(
                    "[ERROR] 이전 매크로 작업이 아직 종료되지 않아 새로 시작하지 않았어요. "
                    "잠시 후 다시 시도하거나 앱을 재시작해 주세요.",
                    "error",
                )
                self._show_feedback(
                    "error",
                    "이전 작업이 아직 끝나지 않았어요",
                    "중복 클릭을 막기 위해 새 시작을 차단했어요. 잠시 기다린 뒤 다시 시작하거나 앱을 다시 열어 주세요.",
                )
                return False

        # 앞 실행에서 떼지 못한 버튼이 있으면, 뗄 때까지 시작하지 않는다.
        if not self._release_held_buttons_within(HELD_RELEASE_WAIT_S):
            self._report_held_buttons()
            return False

        self.feedback_banner.hide()
        self._refresh_own_window_rect()
        if self._hotkeys_enabled:
            self._check_hotkey_listener_health()
        tab_idx = self.tabs.currentIndex()
        click_type_str = self.click_type.currentText()
        use_locked = self.use_locked_cb.isChecked()
        corner_failsafe = self.corner_failsafe_cb.isChecked()
        stop_on_move = self.stop_on_move_cb.isChecked()
        screen_rects = tuple(self._get_screen_geometries())
        self._screen_rects_cache = screen_rects

        tx, ty = None, None
        if use_locked and self.locked_coords:
            tx, ty = self.locked_coords
        elif use_locked and not self.locked_coords:
            self._append_log("[ERROR] 좌표 고정 모드이나 고정된 좌표가 없어요. F8을 눌러주세요.", "error")
            self._show_feedback(
                "error",
                "고정된 클릭 좌표가 없어요",
                "클릭할 위치로 마우스를 옮긴 뒤 F8 키로 좌표를 고정하거나, '고정한 좌표에 클릭해요' 옵션을 꺼 주세요.",
            )
            return False

        if tx is not None and not is_point_in_geometries(tx, ty, screen_rects):
            # 그대로 시작하면 예약을 다 기다린 뒤에야 누르지 못했다고 알리게 된다.
            self._append_log(f"[ERROR] 고정 좌표({tx}, {ty})가 현재 모니터 범위 밖이에요. F8로 다시 지정해 주세요.", "error")
            self._show_feedback(
                "error",
                "고정 좌표가 현재 화면 밖이에요",
                "좌표를 고정한 모니터가 빠졌거나 배치가 바뀌었어요. 모니터를 다시 연결하거나 F8 키로 좌표를 다시 고정해 주세요.",
            )
            if self.tabs.currentIndex() == 1:
                self._alert_window()  # 다른 창을 보며 F9 로 시작했을 수 있다
            return False

        if corner_failsafe and tx is not None and ty is not None:
            if is_cursor_in_failsafe_corner(tx, ty, screen_rects):
                self._append_log(
                    f"[ERROR] 고정 좌표({tx}, {ty})가 모서리 비상 정지 구역 안쪽이에요.", "error"
                )
                self._show_feedback(
                    "warning",
                    "고정 좌표가 화면 모서리에 있어요",
                    "모서리 비상 정지가 켜져 있어 모서리 좌표를 클릭하면 즉시 중단돼요. 좌표를 다시 고정하거나 모서리 비상 정지를 꺼 주세요.",
                )
                return False

        next_run_id = self._run_seq + 1
        if tab_idx == 0:  # Countdown
            h = self.delay_h.value()
            m = self.delay_m.value()
            s = self.delay_s.value()
            total = h * 3600 + m * 60 + s
            if total <= 0:
                self._append_log("[ERROR] 카운트다운 시간은 0초보다 커야 해요.", "error")
                self._show_feedback(
                    "error",
                    "카운트다운 시간이 0초예요",
                    "최소 1초 이상의 딜레이 시간을 설정한 뒤 다시 시작해 주세요.",
                )
                return False
            worker = threading.Thread(
                target=self._worker_countdown,
                args=(total, click_type_str, tx, ty, corner_failsafe, screen_rects),
                kwargs={"run_id": next_run_id},
                daemon=True,
            )
        elif tab_idx == 1:  # Scheduled
            dt = _truncate_datetime_ms(self.schedule_dt.dateTime().toPython())
            ms_offset = self.schedule_ms.value()
            target_ts = dt.timestamp() + ms_offset / 1000.0
            if target_ts <= time.time():
                self._append_log("[ERROR] 예약 시각은 현재보다 미래여야 해요.", "error")
                self._show_feedback(
                    "error",
                    "예약 시각이 이미 지났어요",
                    "현재 로컬 시각보다 미래의 날짜와 시각을 선택한 뒤 다시 시작해 주세요.",
                )
                self._alert_window()  # 다른 창을 보며 F9 로 시작했을 수 있다
                return False
            worker = threading.Thread(
                target=self._worker_scheduled,
                args=(target_ts, click_type_str, tx, ty, corner_failsafe, screen_rects),
                kwargs={"run_id": next_run_id},
                daemon=True,
            )
        elif tab_idx == 2:  # Interval
            val = self.interval_val.value()
            unit_idx = self.interval_unit.currentIndex()
            interval_ms = val if unit_idx == 0 else val * 1000
            # 폭주 방지: 간격 하한을 강제한다.
            if interval_ms < MIN_INTERVAL_MS:
                self._append_log(
                    f"[알림] 클릭 간격이 너무 짧아 최소 {MIN_INTERVAL_MS}ms로 조정했어요.", "warning"
                )
                interval_ms = MIN_INTERVAL_MS
            max_clicks = -1 if self.radio_infinite.isChecked() else self.click_count.value()
            start_delay_s = self._button_start_delay_seconds if from_button else 0.0
            worker = threading.Thread(
                target=self._worker_interval,
                args=(interval_ms, max_clicks, click_type_str, tx, ty, corner_failsafe, screen_rects),
                kwargs={
                    "stop_on_move": stop_on_move,
                    "run_id": next_run_id,
                    "start_delay_s": start_delay_s,
                },
                daemon=True,
            )
        else:
            return False

        # join·검증 도중 F10 정지가 들어왔다면 macro_stop.clear()로 정지를 덮어쓰지 않고 즉시 중단한다.
        with self._hotkey_lock:
            if self._shutting_down or self._stop_seq != expected_stop_seq:
                return False
            self._run_seq = next_run_id
            self.macro_stop.clear()

        self._failsafe_handled = False
        self._active_move_failsafe = bool(tab_idx == 2 and tx is not None and ty is not None and stop_on_move)
        self.macro_thread = worker
        self._run_mode = tab_idx
        self._run_started_ts = time.time()
        self._run_target_ts = target_ts if tab_idx == 1 else 0.0
        self._set_running_ui(True)
        notices = []
        if tab_idx == 2 and tx is not None and not stop_on_move and self._hotkeys_down():
            self._append_log("[알림] F10을 쓸 수 없어 이번 실행은 커서를 크게 움직이면 멈춰요.", "warning")
            notices.append((
                "이번 실행은 커서를 크게 움직이면 멈춰요",
                "단축키 F10을 쓸 수 없고 커서가 고정 좌표로 계속 돌아가서, 멈출 수 있도록 커서 이동 정지를 켰어요.",
            ))
        if tab_idx == 2 and max_clicks != -1 and (max_clicks - 1) * interval_ms >= MAX_RUNTIME_SECONDS * 1000:
            limit_min = MAX_RUNTIME_SECONDS // 60
            reachable = -(-MAX_RUNTIME_SECONDS * 1000 // interval_ms)
            self._append_log(
                f"[알림] 최대 실행시간이 {limit_min}분이라 {max_clicks}회 중 약 {reachable}회에서 멈춰요.", "warning"
            )
            notices.append((
                f"{limit_min}분이 지나면 횟수를 다 채우지 못하고 멈춰요",
                f"지금 간격으로는 {max_clicks:,}회 중 약 {reachable:,}회까지만 클릭해요. "
                "다 채우려면 간격이나 횟수를 줄여 주세요.",
            ))
        if notices:
            # 안내 칸은 하나뿐이라 따로 띄우면 뒤의 것이 멈추는 방법을 덮는다.
            title, body = notices[0]
            self._show_feedback("warning", title, "\n".join([body, *(f"{t}. {b}" for t, b in notices[1:])]))
        self.macro_thread.start()

        # Windows / macOS 절전 모드 방지
        prevent_sleep()
        self._sleep_prevented = True
        logging.info('매크로 시작 - 절전 방지 활성화')
        return True

    def _on_stop(self, *, _increment_seq: bool = True):
        self._request_stop(bump_seq=_increment_seq)
        self._update_status("중단됨")
        self._append_log("[STATUS] 매크로를 중단했어요.", "error")
        self.countdown_ring.reset()
        self._set_running_ui(False)
        self._release_sleep()

    def _release_sleep(self):
        if self._sleep_prevented:
            allow_sleep()
            self._sleep_prevented = False
            logging.info('절전 방지 해제')

    # ─── Workers ───
    def _worker_countdown(self, total, click_type, tx, ty, corner_failsafe=False, screen_rects=(), *, run_id=None):
        try:
            h = int(total // 3600)
            m = int((total % 3600) // 60)
            s = int(total % 60)
            logging.info(f'카운트다운 시작: {h}시간 {m}분 {s}초 (총 {total}초)')
            self._safe_emit(self.bridge.status_signal, f"카운트다운 {h}시간 {m}분 {s}초 대기 중...")
            # 시스템 시각이 바뀌어도 정해진 만큼만 기다리도록 벽시계 대신 경과 시간을 쓴다.
            target = _steady_now() + total

            # 긴 타이머는 업데이트 빈도를 줄여서 안정성 확보
            update_interval = 0.5 if total > 600 else 0.1

            while _steady_now() < target:
                if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                    logging.info('카운트다운 사용자 중단')
                    return
                remaining = max(0.0, target - _steady_now())
                self._safe_emit(self.bridge.countdown_tick, remaining, total)
                if self.macro_stop.wait(min(update_interval, remaining)):
                    logging.info('카운트다운 사용자 중단')
                    return

            if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                return

            self._safe_emit(self.bridge.countdown_tick, 0, total)
            outcome = self._perform_click(
                click_type,
                tx,
                ty,
                corner_failsafe=corner_failsafe,
                is_late=lambda: _steady_now() - target > CLICK_LATE_TOLERANCE_S,
            )
            if outcome != "clicked":
                self._report_click_blocked(outcome)
                return
            logging.info('카운트다운 완료 - 클릭 실행')
            self._safe_emit(self.bridge.status_signal, "완료")
            self._safe_emit(self.bridge.log_signal, "[완료] 카운트다운 클릭을 실행했어요.", "success")
            self._safe_emit(
                self.bridge.feedback_signal,
                "success",
                "카운트다운 클릭을 완료했어요",
                "실행 기록은 로그 폴더에 자동 저장됐어요.",
            )
            self._safe_emit(self.bridge.reset_ring_signal)
        except Exception as e:
            logging.error(f'카운트다운 에러: {e}', exc_info=True)
            self._safe_emit(self.bridge.log_signal, f"[ERROR] {e}", "error")
            self._safe_emit(self.bridge.status_signal, "오류 발생")
        finally:
            if not self._release_held_buttons():
                self._report_held_buttons()
            # SetThreadExecutionState는 호출 스레드 기준이므로 GUI 스레드에서 해제 요청.
            self._safe_emit(self.bridge.release_sleep_signal, run_id)
            self._safe_emit(self.bridge.worker_finished_signal, run_id)

    def _worker_scheduled(self, target_ts, click_type, tx, ty, corner_failsafe=False, screen_rects=(), *, run_id=None):
        clicked = False
        try:
            dt_str = datetime.fromtimestamp(target_ts).strftime("%H:%M:%S.%f")[:-3]
            logging.info(f'예약 클릭 시작: {dt_str}')
            self._safe_emit(self.bridge.status_signal, f"예약 대기 중: {dt_str}")

            clock_offset = time.time() - _steady_now()
            pre_positioned = False
            while True:
                if self.macro_stop.is_set() or (
                    self._schedule_corner_armed(target_ts)
                    and self._check_worker_failsafe(corner_failsafe, screen_rects)
                ):
                    logging.info('예약 클릭 사용자 중단')
                    return
                now = time.time()
                offset = now - _steady_now()
                if abs(offset - clock_offset) > 1.0:
                    self._safe_emit(
                        self.bridge.log_signal,
                        f"[알림] 시스템 시각이 {offset - clock_offset:+.1f}초 바뀌었어요. 바뀐 시각을 기준으로 판단해요.",
                        "warning",
                    )
                    clock_offset = offset
                remaining = target_ts - now
                if remaining <= 0:
                    break
                if remaining > 0.05:
                    pre_positioned = False
                    if self.macro_stop.wait(min(remaining - 0.02, 0.1)):
                        logging.info('예약 클릭 사용자 중단')
                        return
                    continue
                if tx is not None and ty is not None and not pre_positioned:
                    # 커서를 미리 옮겨 두어 정각에 이동 대기(5ms)가 더해지지 않게 한다.
                    reason = self._click_block_reason(
                        tx, ty, cursor_placed=False, corner_failsafe=corner_failsafe
                    )
                    if reason:
                        self._report_click_blocked(reason)
                        return
                    if not self._move_cursor(tx, ty):
                        return
                    pre_positioned = True
                # 정밀 대기. 시각이 뒤로 가도 경과 시간 기준 50ms 안에 빠져나와 위에서 다시 판단한다.
                spin_end = _steady_now() + remaining
                while time.time() < target_ts and _steady_now() < spin_end:
                    if self.macro_stop.is_set():
                        return

            outcome = self._perform_click(
                click_type,
                tx,
                ty,
                corner_failsafe=corner_failsafe,
                is_late=lambda: time.time() - target_ts > CLICK_LATE_TOLERANCE_S,
                pre_positioned=pre_positioned,
            )
            if outcome != "clicked":
                self._report_click_blocked(outcome)
                return
            clicked = True
            logging.info('예약 시각 도달 - 클릭 실행')
            actual = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            self._safe_emit(self.bridge.status_signal, "완료")
            self._safe_emit(self.bridge.log_signal, f"[완료] 예약 클릭을 실행했어요 ({actual})", "success")
            self._safe_emit(
                self.bridge.feedback_signal,
                "success",
                "예약 클릭을 완료했어요",
                f"{actual}에 클릭을 마쳤어요.",
            )
        except Exception as e:
            logging.error(f'예약 클릭 에러: {e}', exc_info=True)
            self._safe_emit(self.bridge.log_signal, f"[ERROR] {e}", "error")
            self._safe_emit(self.bridge.status_signal, "오류 발생")
            self._safe_emit(
                self.bridge.feedback_signal,
                "error",
                "예약 클릭 중 오류가 났어요",
                "예약한 클릭을 끝내지 못했어요. 기록에서 오류 내용을 확인한 뒤 다시 시작해 주세요.",
            )
        finally:
            if not self._release_held_buttons():
                self._report_held_buttons()
            # 정지 요청(F10·단추·종료)이면 사용자가 이미 안다. 모서리 정지는 _on_failsafe_triggered 가 알린다.
            if not clicked and not self.macro_stop.is_set():
                self._safe_emit(self.bridge.schedule_missed_signal, run_id)
            # SetThreadExecutionState는 호출 스레드 기준이므로 GUI 스레드에서 해제 요청.
            self._safe_emit(self.bridge.release_sleep_signal, run_id)
            self._safe_emit(self.bridge.worker_finished_signal, run_id)

    def _worker_interval(
        self,
        interval_ms,
        max_clicks,
        click_type,
        tx,
        ty,
        corner_failsafe=False,
        screen_rects=(),
        *,
        stop_on_move=True,
        run_id=None,
        start_delay_s: float = 0.0,
    ):
        try:
            interval_s = interval_ms / 1000.0
            logging.info(f'반복 클릭 시작: 간격={interval_ms}ms, 횟수={"무한" if max_clicks == -1 else max_clicks}')

            if start_delay_s and start_delay_s > 0:
                delay_end = time.monotonic() + float(start_delay_s)
                shown_sec = None
                guide = (
                    "클릭할 위치로 커서를 옮겨 주세요."
                    if tx is None
                    else "고정한 좌표를 클릭하니 마우스에서 손을 떼 주세요."
                )
                self._safe_emit(
                    self.bridge.log_signal,
                    f"[대기] 시작 버튼으로 실행해 {start_delay_s:g}초 뒤 반복 클릭을 시작해요. {guide}",
                    "system",
                )
                while True:
                    if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                        logging.info('반복 클릭 시작 대기 중 사용자 중단')
                        return
                    rem_delay = delay_end - time.monotonic()
                    if rem_delay <= 0:
                        break
                    sec_left = max(1, int(rem_delay + 0.999))
                    if sec_left != shown_sec:
                        shown_sec = sec_left
                        self._safe_emit(
                            self.bridge.status_signal,
                            f"{sec_left}초 뒤 반복 클릭 시작 대기 중...",
                        )
                    if self.macro_stop.wait(min(0.05, rem_delay)):
                        logging.info('반복 클릭 시작 대기 중 사용자 중단')
                        return

            self._safe_emit(self.bridge.status_signal, f"반복 클릭 중 (매 {interval_ms}ms)")
            clicks = 0
            run_start = _steady_now()
            next_click_at = run_start
            has_locked_anchor = False
            last_own_warn_ts = -10.0

            def wait_for_next_click(deadline: float) -> str:
                """다음 클릭 시각까지 정확하면서도 즉시 멈출 수 있게 기다린다.

                threading.Event.wait()는 Windows에서 10~15ms씩 늦게 깨어나지만
                정지 신호 즉시 깨어나고, time.sleep()은 정확하지만 신호로 깨울 수 없다.
                그래서 긴 구간은 마감보다 약간 일찍 끝나는 Event.wait로 기다리고,
                마지막 20ms만 짧은 time.sleep으로 나눠 정밀하게 맞춘다.
                반환값은 "due"(시각 도달), "stopped"(정지), "runtime"(최대 실행 시간)이다.
                """
                coarse_margin = 0.020
                while True:
                    if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                        return "stopped"
                    if has_locked_anchor and self._check_cursor_move_failsafe(stop_on_move, tx, ty):
                        return "stopped"
                    if _steady_now() - run_start >= MAX_RUNTIME_SECONDS:
                        return "runtime"
                    remaining = deadline - _steady_now()
                    if remaining <= 0:
                        return "due"
                    coarse_wait = remaining - coarse_margin
                    if coarse_wait > 0:
                        if self.macro_stop.wait(min(0.01, coarse_wait)):
                            return "stopped"
                    else:
                        time.sleep(min(0.002, remaining))

            while max_clicks == -1 or clicks < max_clicks:
                # 매 클릭 직전(커서를 고정 좌표로 옮기기 전)에 정지·모서리·커서 이동을 검사한다.
                if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                    logging.info(f'반복 클릭 사용자 중단 ({clicks}회 완료)')
                    return
                if has_locked_anchor and self._check_cursor_move_failsafe(stop_on_move, tx, ty):
                    logging.info(f'반복 클릭 커서 이동 비상 정지 ({clicks}회 완료)')
                    return

                # ── 폭주 방지 안전 상한 ── 무한 모드에서도 강제 정지한다.
                if clicks >= MAX_TOTAL_CLICKS:
                    logging.warning(f'반복 클릭 안전 상한 도달: {clicks}회')
                    self._safe_emit(self.bridge.status_signal, "완료")
                    self._safe_emit(
                        self.bridge.log_signal,
                        f"[완료] 안전 상한({MAX_TOTAL_CLICKS}회)에 도달해 자동 정지했어요.",
                        "warning",
                    )
                    self._safe_emit(
                        self.bridge.feedback_signal,
                        "warning",
                        "안전 상한에 도달해 자동 정지했어요",
                        f"최대 클릭 횟수({MAX_TOTAL_CLICKS:,}회)에 도달해 안전하게 멈췄어요.",
                    )
                    return
                if _steady_now() - run_start >= MAX_RUNTIME_SECONDS:
                    logging.warning(f'반복 클릭 최대 실행시간 도달: {clicks}회')
                    if max_clicks != -1:
                        # 정한 횟수를 못 채웠으므로 완료라고 하지 않는다.
                        self._safe_emit(
                            self.bridge.status_signal, f"시간 상한으로 정지 ({clicks:,} / {max_clicks:,}회)"
                        )
                        self._safe_emit(
                            self.bridge.log_signal,
                            f"[정지] 최대 실행시간({MAX_RUNTIME_SECONDS // 60}분)에 도달해 "
                            f"{max_clicks}회 중 {clicks}회만 클릭하고 멈췄어요.",
                            "warning",
                        )
                        self._safe_emit(
                            self.bridge.feedback_signal,
                            "warning",
                            "정한 횟수를 채우지 못하고 멈췄어요",
                            f"최대 실행시간({MAX_RUNTIME_SECONDS // 60}분)이 지나 "
                            f"{max_clicks:,}회 중 {clicks:,}회만 클릭했어요.",
                        )
                        return
                    self._safe_emit(self.bridge.status_signal, "완료")
                    self._safe_emit(
                        self.bridge.log_signal,
                        f"[완료] 최대 실행시간({MAX_RUNTIME_SECONDS // 60}분)에 도달해 자동 정지했어요.",
                        "warning",
                    )
                    self._safe_emit(
                        self.bridge.feedback_signal,
                        "warning",
                        "최대 실행시간에 도달해 자동 정지했어요",
                        f"최대 실행시간({MAX_RUNTIME_SECONDS // 60}분)이 지나 안전하게 멈췄어요.",
                    )
                    return

                wait_state = wait_for_next_click(next_click_at)
                if wait_state == "stopped":
                    logging.info(f'반복 클릭 사용자 중단 ({clicks}회 완료)')
                    return
                if wait_state == "runtime":
                    # 루프 처음의 공통 최대 실행 시간 처리로 보내 같은 안내를 남긴다.
                    continue

                # 클릭 시작 시각 기준으로 판단해야 절전·긴 멈춤 뒤에 늦게 누르지 않는다.
                # 안전 검사와 누름에 걸린 시간은 다음 차례에서 빼서 평균 간격을 유지한다.
                due = next_click_at
                late_after = due + INTERVAL_LATE_TOLERANCE_S

                outcome = self._perform_click(
                    click_type,
                    tx,
                    ty,
                    corner_failsafe=corner_failsafe,
                    is_late=lambda limit=late_after: _steady_now() > limit,
                    anchored=has_locked_anchor and (stop_on_move or self._hotkeys_down()),
                )
                if outcome == "own_window":
                    now_mono = time.monotonic()
                    if now_mono - last_own_warn_ts >= 2.0:
                        last_own_warn_ts = now_mono
                        if tx is None:
                            status = "대기 중 (커서를 매크로 창 밖으로 옮겨 주세요)"
                            detail = "커서가 매크로 창 위에 있어 클릭을 건너뛰었어요. 창 밖으로 커서를 옮겨 주세요."
                        else:
                            status = "대기 중 (매크로 창을 고정 좌표 밖으로 옮겨 주세요)"
                            detail = "고정 좌표가 매크로 창 위에 있어 클릭을 건너뛰었어요. 매크로 창을 옮기거나 최소화해 주세요."
                        self._safe_emit(self.bridge.status_signal, status)
                        self._safe_emit(self.bridge.log_signal, f"[보호] {detail}", "warning")
                    # 매크로 창 보호 대기는 사용자가 위치를 고치는 시간이므로 새 주기를 지금부터 시작한다.
                    # 기다리기 전에 정해야, 기다리는 사이 절전에 들어갔다 깨어난 것을 늦은 클릭으로 잡는다.
                    next_click_at = _steady_now()
                    if self.macro_stop.wait(0.05):
                        return
                    continue
                if outcome == "moved" and has_locked_anchor and self._check_cursor_move_failsafe(stop_on_move, tx, ty):
                    # 누르기 직전(좌표를 맞추는 사이)에 민 것도 놓치지 않고 멈춘다.
                    logging.info(f'반복 클릭 커서 이동 비상 정지 ({clicks}회 완료)')
                    return
                if outcome == "moved" and (has_locked_anchor or not (stop_on_move or self._hotkeys_down())):
                    # 커서 이동 중지를 끈 경우: 빗나간 위치는 누르지 않고 다음 차례에 다시 맞춘다.
                    # 주기를 새로 잡지 않으면 5초 넘게 움직일 때 '늦은 클릭'으로 보고 멈춰 버린다.
                    next_click_at = _steady_now()
                    if self.macro_stop.wait(0.01):
                        return
                    continue
                if outcome != "clicked":
                    self._report_click_blocked(outcome)
                    return
                if tx is not None and ty is not None:
                    has_locked_anchor = True
                clicks += 1
                self._safe_emit(self.bridge.interval_count_signal, clicks, max_clicks)

                next_click_at += interval_s
                now_after_click = _steady_now()
                lateness = now_after_click - next_click_at
                if 0 < lateness <= INTERVAL_LATE_TOLERANCE_S:
                    # 짧은 멈춤 뒤 몰아치기를 막는다. 이미 놓친 클릭은 건너뛰되
                    # 원래 간격의 위상은 유지해 평균 간격이 흔들리지 않게 한다.
                    missed_intervals = int(lateness // interval_s)
                    if missed_intervals:
                        next_click_at += missed_intervals * interval_s

            self._safe_emit(self.bridge.status_signal, "완료")
            self._safe_emit(self.bridge.log_signal, f"[완료] 반복 클릭을 끝냈어요 ({clicks}회)", "success")
            self._safe_emit(
                self.bridge.feedback_signal,
                "success",
                "반복 클릭을 완료했어요",
                f"총 {clicks:,}회 클릭을 마쳤어요.",
            )
            logging.info(f'반복 클릭 완료: {clicks}회')
        except Exception as e:
            logging.error(f'반복 클릭 에러: {e}', exc_info=True)
            self._safe_emit(self.bridge.log_signal, f"[ERROR] {e}", "error")
            self._safe_emit(self.bridge.status_signal, "오류 발생")
        finally:
            if not self._release_held_buttons():
                self._report_held_buttons()
            # SetThreadExecutionState는 호출 스레드 기준이므로 GUI 스레드에서 해제 요청.
            self._safe_emit(self.bridge.release_sleep_signal, run_id)
            self._safe_emit(self.bridge.worker_finished_signal, run_id)

    def closeEvent(self, event):
        if (
            self._is_macro_running()
            and not self._update_installing
            and not self._force_close
            and self._interactive_dialogs
        ):
            box = MessageBox(self)
            box.setIcon(MessageBox.Question)
            box.setWindowTitle("매크로 실행 중 종료")
            box.setTextFormat(Qt.PlainText)
            box.setText("매크로가 아직 실행 중이에요.\n지금 중단하고 앱을 종료할까요?")
            stop_and_quit = box.addButton("매크로 중단하고 종료", MessageBox.DestructiveRole)
            keep_running = box.addButton("계속 실행", MessageBox.RejectRole)
            box.setDefaultButton(keep_running)
            box.exec()
            if box.clickedButton() != stop_and_quit:
                event.ignore()
                return

        # 저장보다 먼저 멈춘다. 여기서부터 새 시작은 모두 거부되고, 대기열에 남은 F9 요청은 무효가 된다.
        # 워커가 어디서 멈춰 있든 전체 기한 안에 닫는다. 늦게 깨어난 워커는 _shutting_down 을 보고
        # 커서를 옮기지도 누르지도 않는다.
        deadline = time.monotonic() + SHUTDOWN_DEADLINE_S

        def remaining() -> float:
            return max(0.0, deadline - time.monotonic())

        with self._hotkey_lock:
            self._shutting_down = True
            self._f9_pressed = False
        stopped = self._request_stop(timeout=remaining())
        if self._is_macro_running():
            self.macro_thread.join(timeout=min(self._worker_join_timeout, remaining()))
        released = self._release_held_buttons_within(remaining())
        if not (stopped and released):
            logging.error("종료 기한 안에 진행 중인 클릭을 정리하지 못했습니다.")
        self._save_current_settings(include_geometry=True)
        self._release_sleep()
        if getattr(self, 'hotkey_health_timer', None) is not None:
            self.hotkey_health_timer.stop()
        if getattr(self, 'hotkey_listener', None) is not None:
            try:
                self.hotkey_listener.stop()
            except Exception:
                pass
        logging.info('프로그램 종료')
        event.accept()


def set_app_user_model_id():
    """작업 표시줄이 이 앱을 파이썬과 따로 묶게 한다. 창을 만들기 전에 한 번 부른다."""
    if not IS_WINDOWS:
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(APP_USER_MODEL_ID))
    except (AttributeError, OSError) as exc:
        logging.warning(f"작업 표시줄 이름을 정하지 못했습니다: {exc}")


def main():
    log_path = setup_logging()
    instance_server = None

    try:
        set_app_user_model_id()
        app = QApplication(sys.argv)
        if already_running():
            logging.info('이미 실행 중인 인스턴스를 활성화하고 종료합니다.')
            sys.exit(0)

        app.setApplicationName(APP_NAME)
        app.setWindowIcon(app_icon())
        app.setStyle("Fusion")
        load_app_fonts()  # 실패하면 시스템 한글 글꼴로 보인다.
        app.setFont(ui_font(15))
        app.setPalette(make_palette(system_theme()))

        # 단일 인스턴스 뮤텍스/서버를 MacroWindow 생성 전에 먼저 선점한다.
        # (기존 창이 응답 없는 상태일 때 새 단축키 리스너·업데이트 복구가 생성되는 것을 방지)
        window_holder: list[MacroWindow | None] = [None]
        instance_server = InstanceServer(
            lambda _msg: window_holder[0].bring_to_front() if window_holder[0] is not None else None,
            parent=app,
        )
        if not instance_server.is_listening and getattr(instance_server, "already_locked", False):
            if already_running(retries=1):
                logging.info('동시 실행 감지로 기존 인스턴스를 활성화하고 종료합니다.')
            else:
                as_admin = getattr(instance_server, "locked_by_admin", False)
                if not as_admin:
                    logging.warning('기존 인스턴스가 응답하지 않아 안내 후 종료합니다.')
                box = MessageBox()
                box.setIcon(MessageBox.Information)
                box.setWindowTitle(APP_NAME)
                box.setTextFormat(Qt.PlainText)
                box.setText(
                    "싹싹매크로가 이미 관리자 권한으로 실행 중이에요." if as_admin else
                    "싹싹매크로가 이미 실행 중이지만 응답하지 않고 있어요.\n"
                    "기존 창을 닫거나 작업 관리자에서 종료한 뒤 다시 실행해 주세요."
                )
                box.exec()
            sys.exit(0)

        app.aboutToQuit.connect(instance_server.close)
        window = MacroWindow()
        window_holder[0] = window
        window.show()
        # 전체 절대경로(민감정보)는 기록하지 않고 파일명만 남긴다.
        logging.info(f'로그 파일: {os.path.basename(log_path)}')
        sys.exit(app.exec())
    except Exception as e:
        if instance_server is not None:
            try:
                instance_server.close()
            except Exception:
                pass
        logging.critical(f'치명적 에러: {e}', exc_info=True)
        allow_sleep()
        raise


if __name__ == "__main__":
    main()
