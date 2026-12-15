"""
싹싹김치 매크로 (SsakSsak Macro)
Native PySide6 Desktop Application — Windows / macOS

UI: 싹싹김치 디자인 시스템 (라이트 카드-온-그레이, 플랫, Pretendard, 김치 주황 #E85D2C).

macOS 참고: pynput 전역 단축키/마우스 제어는 시스템 설정 > 개인정보 보호 및 보안에서
'손쉬운 사용'과 '입력 모니터링' 권한을 앱(또는 터미널/Python)에 허용해야 동작한다.
"""
import html
import sys
import os
import time
import logging
import threading
import subprocess
from logging.handlers import RotatingFileHandler
from datetime import datetime
from urllib.parse import urlsplit

IS_WINDOWS = sys.platform.startswith("win")
IS_MACOS = sys.platform == "darwin"

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as _wintypes

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QSpinBox, QComboBox, QTabWidget,
    QRadioButton, QCheckBox, QTextEdit, QDateTimeEdit,
    QFrame, QSlider, QScrollArea, QSizePolicy, QMessageBox
)
from PySide6.QtCore import Qt, QEvent, QTimer, Signal, QObject, QDateTime, QSize, QRectF, QUrl
from PySide6.QtGui import (
    QIcon, QFont, QFontDatabase, QColor, QPalette,
    QPainter, QPen, QDesktopServices, QGuiApplication
)

from pynput import keyboard
from pynput.mouse import Button, Controller as MouseController


# ─── SsakSsak Design System — tokens ───
ACCENT          = "#e85d2c"   # 김치 주황 (primary)
ACCENT_HOVER    = "#d9521f"
ACCENT_PRESSED  = "#c2481b"
ACCENT_SOFT     = "#fdeee5"
BG              = "#f4f5f7"    # 페이지 배경
BG_2            = "#fafbfc"    # inset surfaces
CARD            = "#ffffff"
BORDER          = "#e5e7eb"
BORDER_STRONG   = "#d1d5db"
TEXT            = "#111827"
TEXT_2          = "#1f2328"
MUTED           = "#6b7280"
SUBTLE          = "#9ca3af"
SUCCESS         = "#059669"
SUCCESS_SOFT    = "#ecfdf5"
DANGER          = "#dc2626"
DANGER_HOVER    = "#b91c1c"
DANGER_SOFT     = "#fef2f2"
WARNING         = "#d97706"
WARNING_SOFT    = "#fffbeb"
INFO            = "#2f6feb"
INFO_SOFT       = "#eff6ff"
DISABLED_BG     = "#d6dbe4"

# ─── 버전 / 자동 업데이트 ───
# 배포 시 APP_VERSION 과 릴리스 태그를 맞출 것 (CI 가 tag==APP_VERSION 검증).
APP_VERSION = "1.0.1"
UPDATE_REPO = "ssakssak-mouse-macro"
# 이 앱의 공개 저장소 루트에 둔 version.json. CI 가 태그 릴리스 때 자동 갱신한다.
VERSION_INFO_URL = f"https://raw.githubusercontent.com/gyqls051-arch/{UPDATE_REPO}/main/version.json"
OFFCUT_PROMO_URL = "https://www.offcut.dev/?utm_source=ssakssak_macro&utm_medium=app_banner"

from ssak_update import check_for_update, _is_safe_http_url
from ssak_installer import Client as UpdateClient, Config as UpdateConfig
from single_instance import InstanceServer, already_running

# 플랫폼별 폴백 폰트 (Pretendard 번들 로드 실패 시)
if IS_MACOS:
    FALLBACK_SANS = "Apple SD Gothic Neo"
    MONO_FAMILY = "Menlo"
else:
    FALLBACK_SANS = "Malgun Gothic"
    MONO_FAMILY = "Consolas"

FONT_SANS = f"'Pretendard', '{FALLBACK_SANS}', 'Segoe UI', sans-serif"
FONT_MONO = f"'{MONO_FAMILY}', 'D2Coding', monospace"


# ─── Safety limits (폭주 클릭 / 비상 정지) ───
# 반복 클릭 간격의 합리적 하한. 1ms는 사실상 시스템을 마비시킬 수 있어 막는다.
MIN_INTERVAL_MS = 10
# 무한 반복 모드에서도 적용되는 안전 상한. 둘 중 하나라도 도달하면 자동 정지한다.
MAX_RUNTIME_SECONDS = 60 * 60        # 최대 실행 시간 (1시간)
MAX_TOTAL_CLICKS = 1_000_000         # 최대 총 클릭 횟수
# 마우스 커서를 화면 네 모서리 안쪽(px 이내)으로 밀면 즉시 비상 정지한다.
CORNER_FAILSAFE_MARGIN_PX = 2
# 고정 좌표 반복 클릭 중 커서가 직전 고정 좌표에서 이 거리(px) 이상 벗어나면 즉시 비상 정지한다.
CURSOR_MOVE_FAILSAFE_PX = 25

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
    """OFFCUT 배너 링크는 HTTPS offcut.dev / www.offcut.dev만 허용한다."""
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
            _caffeinate_proc = subprocess.Popen(["/usr/bin/caffeinate", "-dims"])

def allow_sleep():
    """절전 방지 해제"""
    global _caffeinate_proc
    if IS_WINDOWS:
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    elif IS_MACOS:
        if _caffeinate_proc is not None:
            _caffeinate_proc.terminate()
            _caffeinate_proc = None


# ─── Resource / Font loading ───
def resource_path(rel):
    """소스 실행 / PyInstaller onefile(_MEIPASS) 양쪽에서 동작하는 경로."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)

def load_app_fonts():
    """번들된 Pretendard TTF를 등록한다. 하나라도 등록되면 True."""
    loaded = False
    for weight in ("Regular", "Medium", "SemiBold", "Bold", "Black"):
        path = resource_path(os.path.join("fonts", f"Pretendard-{weight}.ttf"))
        if os.path.exists(path):
            if QFontDatabase.addApplicationFont(path) != -1:
                loaded = True
    return loaded


# ─── File Logging ───
def _log_dir():
    """사용자별 앱데이터 폴더를 우선 사용.
    Windows: %LOCALAPPDATA%\\SsakSsakMacro / macOS: ~/Library/Logs/SsakSsakMacro.
    실패하면 EXE/스크립트 옆으로 폴백한다."""
    if IS_MACOS:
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
    handler = RotatingFileHandler(
        log_path, maxBytes=512 * 1024, backupCount=3, encoding='utf-8'
    )
    handler.setFormatter(logging.Formatter(
        '%(asctime)s [%(levelname)s] %(message)s', datefmt='%Y-%m-%d %H:%M:%S'
    ))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    # 중복 핸들러 방지 (재호출 대비)
    for h in list(root.handlers):
        root.removeHandler(h)
    root.addHandler(handler)
    logging.info('=== 싹싹김치 매크로 시작 ===')
    return log_path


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
    failsafe_triggered_signal = Signal(int, int)  # corner failsafe (x, y)
    move_failsafe_triggered_signal = Signal(int, int, int, int)  # (cur_x, cur_y, anchor_x, anchor_y)
    worker_finished_signal = Signal(object)  # run_id (or None) -> restore GUI running state
    feedback_signal = Signal(str, str, str)  # level, title, body
    hotkey_start_signal = Signal(int)      # F9 from pynput thread (stop_seq) -> GUI thread (QueuedConnection)
    hotkey_stop_signal = Signal()          # F10 from pynput thread -> GUI thread (QueuedConnection)


# ─── Pill Toggle (keeps the QCheckBox API: isChecked / setChecked / toggled) ───
class ToggleSwitch(QCheckBox):
    _TRACK_W = 38
    _TRACK_H = 22
    _GAP = 10

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.PointingHandCursor)

    def sizeHint(self):
        fm = self.fontMetrics()
        tw = fm.horizontalAdvance(self.text())
        return QSize(self._TRACK_W + self._GAP + tw + 6,
                     max(self._TRACK_H + 6, fm.height() + 6))

    def minimumSizeHint(self):
        return self.sizeHint()

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        th = self._TRACK_H
        ty = (self.height() - th) / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACCENT) if on else QColor(BORDER_STRONG))
        p.drawRoundedRect(QRectF(0, ty, self._TRACK_W, th), th / 2, th / 2)
        d = th - 6
        kx = (self._TRACK_W - d - 3) if on else 3
        p.setBrush(QColor("#ffffff"))
        p.drawEllipse(QRectF(kx, ty + 3, d, d))
        if self.text():
            p.setPen(QColor(TEXT) if on else QColor(MUTED))
            p.setFont(self.font())
            tx = self._TRACK_W + self._GAP
            p.drawText(QRectF(tx, 0, self.width() - tx, self.height()),
                       Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap, self.text())
        p.end()


# ─── Circular Countdown Widget ───
class CountdownRing(QWidget):
    def __init__(self):
        super().__init__()
        self.progress = 0.0
        self.remaining_text = "00:00.0"
        self.setFixedSize(148, 148)

    def set_progress(self, p, text):
        self.progress = max(0.0, min(1.0, p))
        self.remaining_text = text
        self.repaint()

    def reset(self):
        self.progress = 0.0
        self.remaining_text = "00:00.0"
        self.repaint()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()
        cx, cy = w // 2, h // 2
        radius = min(w, h) // 2 - 10

        # Background ring
        pen = QPen(QColor(BORDER), 8)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.drawArc(cx - radius, cy - radius, radius * 2, radius * 2, 0, 360 * 16)

        # Progress ring (sweeps clockwise from 12 o'clock)
        if self.progress > 0:
            pen2 = QPen(QColor(ACCENT), 8)
            pen2.setCapStyle(Qt.RoundCap)
            painter.setPen(pen2)
            span = int(self.progress * 360 * 16)
            painter.drawArc(cx - radius, cy - radius, radius * 2, radius * 2, 90 * 16, -span)

        # Center text
        painter.setPen(QColor(TEXT))
        font = QFont(MONO_FAMILY, 13, QFont.Bold)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignCenter, self.remaining_text)
        painter.end()


# ─── Main Window ───
class MacroWindow(QMainWindow):
    def __init__(
        self,
        *,
        enable_hotkeys: bool = True,
        check_updates: bool = True,
        mouse_controller=None,
        start_timers: bool = True,
        interactive_dialogs: bool = True,
    ):
        super().__init__()
        self.setWindowTitle("싹싹김치 매크로")
        self.setMinimumSize(540, 640)
        self.resize(620, 940)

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
        self._run_seq = 0
        self._hotkey_lock = threading.Lock()
        self._f9_pressed = False
        self._stop_seq = 0
        self._hotkeys_enabled = bool(enable_hotkeys)
        self._hotkey_available = False
        self._hotkey_failure_reported = False
        self._hotkey_error_detail = ""
        self._hotkey_started_at = 0.0
        self._hotkey_grace_seconds = 0.25
        self._active_move_failsafe = False
        self._start_timers = bool(start_timers)
        self.hotkey_listener = None
        self.hotkey_health_timer = None

        self._setup_style()
        self._build_ui()
        self._connect_signals(check_updates=check_updates)
        if enable_hotkeys:
            self._start_hotkey_listener()
        self._start_live_cursor_timer(start=start_timers)
        logging.info('GUI 초기화 완료')

    # ─── SsakSsak light theme ───
    def _setup_style(self):
        self.setStyleSheet(f"""
            QMainWindow {{ background: {BG}; }}
            QScrollArea#scroll {{ border: none; background: {BG}; }}
            QWidget#page {{ background: {BG}; }}
            QWidget {{ color: {TEXT}; font-family: {FONT_SANS}; font-size: 13px; }}

            /* ===== Cards ===== */
            QFrame#card {{
                background: {CARD};
                border: 1px solid {BORDER};
                border-radius: 16px;
            }}
            QFrame#brand {{ background: #0f0f0f; border-radius: 16px; }}

            QLabel#cardTitle {{ font-size: 15px; font-weight: 600; color: {TEXT}; }}
            QLabel#hint      {{ font-size: 12px; color: {MUTED}; }}
            QLabel#fieldLabel{{ font-size: 13px; font-weight: 600; color: {TEXT}; }}
            QLabel#paneDesc  {{ font-size: 13px; color: {MUTED}; }}

            /* ===== Banners (Update / Feedback / Panic) ===== */
            QFrame#updateBanner {{
                background: {WARNING_SOFT};
                border: 1px solid #f59e0b;
                border-radius: 14px;
            }}
            QFrame#feedbackBanner {{
                background: {INFO_SOFT};
                border: 1px solid #93c5fd;
                border-radius: 14px;
            }}
            QFrame#hotkeyBanner {{
                background: {WARNING_SOFT};
                border: 1px solid #f59e0b;
                border-radius: 14px;
            }}
            QFrame#panicBar {{
                background: {DANGER_SOFT};
                border: 2px solid {DANGER};
                border-radius: 14px;
            }}
            QLabel#bannerTitle {{ font-size: 14px; font-weight: 700; color: {TEXT}; }}
            QLabel#bannerReason {{
                background: #ffffff;
                border: 1px solid {BORDER};
                border-radius: 10px;
                padding: 2px 9px;
                font-size: 11px;
                font-weight: 600;
                color: {TEXT_2};
            }}
            QLabel#bannerBody {{ font-size: 12.5px; color: {TEXT_2}; }}
            QLabel#bannerNotes {{
                background: #ffffff;
                border: 1px solid {BORDER};
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 12px;
                color: {TEXT_2};
            }}
            QPushButton#bannerPrimaryBtn {{
                background: {ACCENT};
                color: #ffffff;
                border: none;
                border-radius: 10px;
                padding: 7px 14px;
                font-size: 12.5px;
                font-weight: 600;
            }}
            QPushButton#bannerPrimaryBtn:hover {{ background: {ACCENT_HOVER}; }}
            QPushButton#bannerSecondaryBtn {{
                background: #ffffff;
                color: {TEXT_2};
                border: 1px solid {BORDER_STRONG};
                border-radius: 10px;
                padding: 6px 12px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#bannerSecondaryBtn:hover {{ background: {BG}; }}
            QPushButton#panicStopBtn {{
                background: {DANGER};
                color: #ffffff;
                border: none;
                border-radius: 10px;
                padding: 9px 16px;
                font-size: 13px;
                font-weight: 700;
            }}
            QPushButton#panicStopBtn:hover {{ background: {DANGER_HOVER}; }}

            /* ===== Coordinate boxes ===== */
            QFrame#coordBox  {{ background: {BG_2}; border: 1px solid {BORDER}; border-radius: 12px; }}
            QLabel#coordLabel{{ font-size: 12px; font-weight: 600; color: {MUTED}; }}
            QLabel#coordVal  {{ font-family: {FONT_MONO}; font-size: 18px; font-weight: 700; color: {TEXT}; }}
            QLabel#coordEmptyHint {{ font-size: 11.5px; color: {MUTED}; }}

            /* ===== Tabs (segmented control) ===== */
            QTabWidget::pane {{ border: none; background: transparent; top: 6px; }}
            QTabBar {{
                background: {BG};
                border: 1px solid {BORDER};
                border-radius: 10px;
                padding: 4px;
            }}
            QTabBar::tab {{
                background: transparent;
                color: {MUTED};
                font-size: 13px;
                font-weight: 600;
                padding: 8px 18px;
                border: 1px solid transparent;
                border-radius: 8px;
                margin: 0 2px;
            }}
            QTabBar::tab:hover {{ color: {TEXT}; }}
            QTabBar::tab:selected {{
                background: {CARD};
                color: {TEXT};
                border: 1px solid {BORDER};
            }}

            /* ===== Inputs ===== */
            QSpinBox, QDateTimeEdit {{
                background: {CARD};
                border: 1px solid {BORDER};
                border-radius: 8px;
                padding: 8px 10px;
                color: {TEXT};
                font-family: {FONT_MONO};
                font-size: 14px;
                font-weight: 600;
                selection-background-color: {ACCENT};
                selection-color: #ffffff;
            }}
            QComboBox {{
                background: {CARD};
                border: 1px solid {BORDER};
                border-radius: 8px;
                padding: 8px 12px;
                color: {TEXT};
                font-family: {FONT_SANS};
                font-size: 14px;
                font-weight: 600;
            }}
            QSpinBox:focus, QComboBox:focus, QDateTimeEdit:focus {{ border: 1px solid {ACCENT}; }}
            QSpinBox:disabled {{ background: {BG}; color: {SUBTLE}; }}
            QSpinBox::up-button, QSpinBox::down-button {{ width: 18px; border: none; background: transparent; }}
            QComboBox::drop-down {{ border: none; width: 22px; }}
            QComboBox QAbstractItemView {{
                background: {CARD};
                color: {TEXT};
                border: 1px solid {BORDER};
                border-radius: 8px;
                outline: none;
                selection-background-color: {ACCENT_SOFT};
                selection-color: {TEXT};
            }}
            QDateTimeEdit::drop-down {{ border: none; width: 22px; }}

            /* ===== Slider ===== */
            QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
            QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
            QSlider::handle:horizontal {{
                width: 16px; height: 16px; margin: -7px 0;
                border-radius: 9px; background: {ACCENT}; border: 2px solid #ffffff;
            }}

            /* ===== Radios ===== */
            QRadioButton {{ spacing: 6px; color: {MUTED}; font-size: 13px; }}
            QRadioButton:checked {{ color: {TEXT}; }}
            QRadioButton::indicator {{ width: 15px; height: 15px; }}

            /* ===== Buttons ===== */
            QPushButton {{
                border-radius: 12px;
                padding: 13px 18px;
                font-weight: 600;
                font-size: 15px;
            }}
            QPushButton#startBtn {{ background: {ACCENT}; color: #ffffff; border: 1px solid transparent; }}
            QPushButton#startBtn:hover {{ background: {ACCENT_HOVER}; }}
            QPushButton#startBtn:pressed {{ background: {ACCENT_PRESSED}; }}
            QPushButton#startBtn:disabled {{ background: {DISABLED_BG}; color: #ffffff; }}
            QPushButton#stopBtn {{ background: {CARD}; border: 1px solid {BORDER}; color: {DANGER}; }}
            QPushButton#stopBtn:hover {{ background: {DANGER_SOFT}; border: 1px solid {DANGER}; }}
            QPushButton#stopBtn:disabled {{ color: {SUBTLE}; }}
            QPushButton#stopBtn[running="true"] {{
                background: {DANGER};
                border: 1px solid {DANGER};
                color: #ffffff;
                font-weight: 700;
            }}
            QPushButton#stopBtn[running="true"]:hover {{ background: {DANGER_HOVER}; border: 1px solid {DANGER_HOVER}; }}

            /* ===== Console / log ===== */
            QTextEdit#logBox {{
                background: {BG_2};
                border: 1px solid {BORDER};
                border-radius: 12px;
                font-family: {FONT_MONO};
                font-size: 12px;
                color: {TEXT_2};
                padding: 8px 10px;
            }}
            QPushButton#clearBtn {{
                background: transparent; border: none; padding: 2px 6px;
                color: {MUTED}; font-size: 12px; font-weight: 500;
            }}
            QPushButton#clearBtn:hover {{ color: {TEXT}; }}

            /* ===== Hotkey guide ===== */
            QLabel#kbd {{
                background: {BG};
                border: 1px solid {BORDER_STRONG};
                border-radius: 8px;
                padding: 3px 8px;
                font-family: {FONT_MONO};
                font-size: 12px;
                font-weight: 600;
                color: {TEXT};
            }}
            QLabel#keyDesc {{ color: {TEXT_2}; font-size: 13px; }}
            QLabel#clockBox {{
                background: {ACCENT_SOFT};
                border-radius: 12px;
                padding: 11px 14px;
                color: {TEXT};
                font-size: 13px;
            }}

            /* ===== Scrollbars ===== */
            QScrollBar:vertical {{ width: 8px; background: transparent; margin: 2px; }}
            QScrollBar::handle:vertical {{ background: {BORDER_STRONG}; border-radius: 4px; min-height: 28px; }}
            QScrollBar::handle:vertical:hover {{ background: {MUTED}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)

    # ─── Card helpers ───
    def _card(self):
        frame = QFrame()
        frame.setObjectName("card")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)
        return frame, lay

    def _card_header(self, title, hint=None):
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        t = QLabel(title)
        t.setObjectName("cardTitle")
        t.setTextFormat(Qt.PlainText)
        row.addWidget(t)
        if hint:
            row.addStretch()
            h = QLabel(hint)
            h.setObjectName("hint")
            h.setTextFormat(Qt.PlainText)
            row.addWidget(h)
        return row

    @staticmethod
    def _fmt_coord(x, y):
        em = f'<span style="color:{SUBTLE};font-weight:500;">'
        return (f'{em}X</span> {html.escape(str(x))}&nbsp;&nbsp;&nbsp;&nbsp;'
                f'{em}Y</span> {html.escape(str(y))}')

    # ─── Build UI ───
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("rootContainer")
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        # ===== Sticky top area (always visible regardless of scroll position) =====
        self.sticky_bar_wrap = QWidget()
        sticky_lay = QVBoxLayout(self.sticky_bar_wrap)
        sticky_lay.setContentsMargins(18, 12, 18, 0)
        sticky_lay.setSpacing(8)

        # ===== Panic Stop Bar (pinned outside scroll area while macro is running) =====
        self.panic_bar = QFrame()
        self.panic_bar.setObjectName("panicBar")
        pb = QHBoxLayout(self.panic_bar)
        pb.setContentsMargins(14, 10, 14, 10)
        pb.setSpacing(12)
        self.panic_desc_lbl = QLabel(
            "매크로 실행 중 — F10 키, 화면 모서리로 커서 이동, 또는 오른쪽 버튼으로 즉시 멈출 수 있어요."
        )
        self.panic_desc_lbl.setObjectName("bannerBody")
        self.panic_desc_lbl.setTextFormat(Qt.PlainText)
        self.panic_desc_lbl.setWordWrap(True)
        pb.addWidget(self.panic_desc_lbl, 1)

        self.panic_stop_btn = QPushButton("비상 정지")
        self.panic_stop_btn.setObjectName("panicStopBtn")
        self.panic_stop_btn.setCursor(Qt.PointingHandCursor)
        pb.addWidget(self.panic_stop_btn)
        self.panic_bar.hide()
        sticky_lay.addWidget(self.panic_bar)

        # ===== Hotkey Failure Warning Banner (pinned outside scroll area when listener fails) =====
        self.hotkey_banner = QFrame()
        self.hotkey_banner.setObjectName("hotkeyBanner")
        hb = QVBoxLayout(self.hotkey_banner)
        hb.setContentsMargins(14, 10, 14, 10)
        hb.setSpacing(6)

        hb_row = QHBoxLayout()
        hb_row.setContentsMargins(0, 0, 0, 0)
        hb_row.setSpacing(8)
        self.hotkey_title_lbl = QLabel("전역 단축키(F8~F10)를 사용할 수 없어요")
        self.hotkey_title_lbl.setObjectName("bannerTitle")
        self.hotkey_title_lbl.setTextFormat(Qt.PlainText)
        hb_row.addWidget(self.hotkey_title_lbl)
        hb_row.addStretch()
        self.hotkey_retry_btn = QPushButton("다시 연결")
        self.hotkey_retry_btn.setObjectName("bannerSecondaryBtn")
        self.hotkey_retry_btn.setCursor(Qt.PointingHandCursor)
        hb_row.addWidget(self.hotkey_retry_btn)
        self.hotkey_close_btn = QPushButton("닫기")
        self.hotkey_close_btn.setObjectName("clearBtn")
        self.hotkey_close_btn.setCursor(Qt.PointingHandCursor)
        hb_row.addWidget(self.hotkey_close_btn)
        hb.addLayout(hb_row)

        self.hotkey_body_lbl = QLabel()
        self.hotkey_body_lbl.setObjectName("bannerBody")
        self.hotkey_body_lbl.setTextFormat(Qt.PlainText)
        self.hotkey_body_lbl.setWordWrap(True)
        hb.addWidget(self.hotkey_body_lbl)
        self.hotkey_banner.hide()
        sticky_lay.addWidget(self.hotkey_banner)

        self.sticky_bar_wrap.hide()
        root_layout.addWidget(self.sticky_bar_wrap)

        scroll = QScrollArea()
        scroll.setObjectName("scroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root_layout.addWidget(scroll, 1)

        page = QWidget()
        page.setObjectName("page")
        scroll.setWidget(page)

        layout = QVBoxLayout(page)
        layout.setSpacing(14)
        layout.setContentsMargins(18, 20, 18, 28)

        # ===== Brand header (the one loud surface) =====
        brand = QFrame()
        brand.setObjectName("brand")
        bl = QVBoxLayout(brand)
        bl.setContentsMargins(24, 22, 24, 18)
        bl.setSpacing(12)

        mark = QLabel(f'<span style="color:#f4f5f7;">싹싹</span>'
                      f'<span style="color:{ACCENT};">김치</span>')
        mark_font = QFont()
        mark_font.setFamily("Pretendard")
        mark_font.setPointSize(28)
        mark_font.setWeight(QFont.Black)
        mark_font.setItalic(True)
        mark_font.setLetterSpacing(QFont.AbsoluteSpacing, 1)
        mark.setFont(mark_font)
        mark.setAlignment(Qt.AlignCenter)
        bl.addWidget(mark)

        sub_row = QHBoxLayout()
        sub_row.setContentsMargins(0, 0, 0, 0)
        sub_row.setSpacing(12)
        sub_row.addStretch()
        line_l = QFrame(); line_l.setFixedSize(26, 3)
        line_l.setStyleSheet("background:#f4f5f7; border-radius:2px;")
        sub_row.addWidget(line_l)
        sub = QLabel("MOUSE MACRO")
        sub.setTextFormat(Qt.PlainText)
        sub_font = QFont(); sub_font.setFamily("Pretendard"); sub_font.setPointSize(9)
        sub_font.setWeight(QFont.Bold); sub_font.setLetterSpacing(QFont.AbsoluteSpacing, 5)
        sub.setFont(sub_font)
        sub.setStyleSheet("color:#c9cdd4;")
        sub_row.addWidget(sub)
        line_r = QFrame(); line_r.setFixedSize(26, 3)
        line_r.setStyleSheet("background:#f4f5f7; border-radius:2px;")
        sub_row.addWidget(line_r)
        sub_row.addStretch()
        bl.addLayout(sub_row)
        layout.addWidget(brand)

        # ===== Update Notice Banner (hidden unless manual_update / install_error / killswitch) =====
        self.update_banner = QFrame()
        self.update_banner.setObjectName("updateBanner")
        ub = QVBoxLayout(self.update_banner)
        ub.setContentsMargins(14, 12, 14, 12)
        ub.setSpacing(8)

        ub_head = QHBoxLayout()
        ub_head.setContentsMargins(0, 0, 0, 0)
        ub_head.setSpacing(8)
        self.update_title_lbl = QLabel()
        self.update_title_lbl.setObjectName("bannerTitle")
        self.update_title_lbl.setTextFormat(Qt.PlainText)
        ub_head.addWidget(self.update_title_lbl)
        self.update_reason_lbl = QLabel()
        self.update_reason_lbl.setObjectName("bannerReason")
        self.update_reason_lbl.setTextFormat(Qt.PlainText)
        ub_head.addWidget(self.update_reason_lbl)
        ub_head.addStretch()
        ub.addLayout(ub_head)

        self.update_msg_lbl = QLabel()
        self.update_msg_lbl.setObjectName("bannerBody")
        self.update_msg_lbl.setTextFormat(Qt.PlainText)
        self.update_msg_lbl.setWordWrap(True)
        ub.addWidget(self.update_msg_lbl)

        self.update_notes_lbl = QLabel()
        self.update_notes_lbl.setObjectName("bannerNotes")
        self.update_notes_lbl.setTextFormat(Qt.PlainText)
        self.update_notes_lbl.setWordWrap(True)
        self.update_notes_lbl.hide()
        ub.addWidget(self.update_notes_lbl)

        ub_actions = QHBoxLayout()
        ub_actions.setContentsMargins(0, 2, 0, 0)
        ub_actions.setSpacing(8)
        self.update_open_btn = QPushButton("공식 릴리스 페이지에서 직접 받기")
        self.update_open_btn.setObjectName("bannerPrimaryBtn")
        self.update_open_btn.setCursor(Qt.PointingHandCursor)
        ub_actions.addWidget(self.update_open_btn)

        self.update_retry_btn = QPushButton("다시 확인")
        self.update_retry_btn.setObjectName("bannerSecondaryBtn")
        self.update_retry_btn.setCursor(Qt.PointingHandCursor)
        ub_actions.addWidget(self.update_retry_btn)

        ub_actions.addStretch()
        self.update_close_btn = QPushButton("닫기")
        self.update_close_btn.setObjectName("bannerSecondaryBtn")
        self.update_close_btn.setCursor(Qt.PointingHandCursor)
        ub_actions.addWidget(self.update_close_btn)
        ub.addLayout(ub_actions)
        self.update_banner.hide()
        layout.addWidget(self.update_banner)

        # ===== Inline Feedback Banner (validation error / completion / failsafe) =====
        self.feedback_banner = QFrame()
        self.feedback_banner.setObjectName("feedbackBanner")
        fb = QVBoxLayout(self.feedback_banner)
        fb.setContentsMargins(14, 10, 14, 10)
        fb.setSpacing(6)

        fb_row = QHBoxLayout()
        fb_row.setContentsMargins(0, 0, 0, 0)
        fb_row.setSpacing(8)
        self.feedback_title_lbl = QLabel()
        self.feedback_title_lbl.setObjectName("bannerTitle")
        self.feedback_title_lbl.setTextFormat(Qt.PlainText)
        fb_row.addWidget(self.feedback_title_lbl)
        fb_row.addStretch()
        self.feedback_action_btn = QPushButton("로그 폴더 열기")
        self.feedback_action_btn.setObjectName("bannerSecondaryBtn")
        self.feedback_action_btn.setCursor(Qt.PointingHandCursor)
        self.feedback_action_btn.hide()
        fb_row.addWidget(self.feedback_action_btn)

        self.feedback_close_btn = QPushButton("닫기")
        self.feedback_close_btn.setObjectName("clearBtn")
        self.feedback_close_btn.setCursor(Qt.PointingHandCursor)
        fb_row.addWidget(self.feedback_close_btn)
        fb.addLayout(fb_row)

        self.feedback_body_lbl = QLabel()
        self.feedback_body_lbl.setObjectName("bannerBody")
        self.feedback_body_lbl.setTextFormat(Qt.PlainText)
        self.feedback_body_lbl.setWordWrap(True)
        fb.addWidget(self.feedback_body_lbl)
        self.feedback_banner.hide()
        layout.addWidget(self.feedback_banner)

        # ===== Coordinate & Safety card =====
        coord_card, cc = self._card()
        cc.addLayout(self._card_header("마우스 좌표 · 안전장치", "F8 키로 현재 위치 고정"))

        coord_grid = QHBoxLayout()
        coord_grid.setSpacing(12)

        self.live_box = self._coord_box("현재 커서 위치", self._fmt_coord(0, 0))
        self.live_coord = self.live_box.findChild(QLabel, "coordVal")
        coord_grid.addWidget(self.live_box)

        self.lock_box = self._coord_box(
            "클릭할 위치",
            '<span style="color:#9ca3af;font-weight:600;">미설정</span>',
            empty_hint="F8 키로 현재 커서 위치를 고정하세요",
        )
        self.lock_coord = self.lock_box.findChild(QLabel, "coordVal")
        self.lock_empty_hint = self.lock_box.findChild(QLabel, "coordEmptyHint")
        coord_grid.addWidget(self.lock_box)
        cc.addLayout(coord_grid)

        self.use_locked_cb = ToggleSwitch("고정한 좌표에 클릭해요 (끄면 현재 커서 위치에 클릭해요)")
        self.use_locked_cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        cc.addWidget(self.use_locked_cb)

        self.corner_failsafe_cb = ToggleSwitch(
            "모서리 비상 정지 (실행 중 커서를 화면 네 모서리로 밀면 즉시 중지)"
        )
        self.corner_failsafe_cb.setChecked(True)
        self.corner_failsafe_cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        cc.addWidget(self.corner_failsafe_cb)

        self.stop_on_move_cb = ToggleSwitch(
            f"고정 좌표 반복 중 커서 이동 시 즉시 중지 ({CURSOR_MOVE_FAILSAFE_PX}px 이상 이동 시)"
        )
        self.stop_on_move_cb.setChecked(True)
        self.stop_on_move_cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        cc.addWidget(self.stop_on_move_cb)
        layout.addWidget(coord_card)

        # ===== Mode card =====
        mode_card, mc = self._card()
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        # --- Countdown ---
        tab1 = QWidget()
        t1 = QHBoxLayout(tab1)
        t1.setContentsMargins(2, 12, 2, 2)
        t1.setSpacing(22)
        self.countdown_ring = CountdownRing()
        t1.addWidget(self.countdown_ring, alignment=Qt.AlignTop)

        right_col = QVBoxLayout()
        right_col.setSpacing(12)
        lbl_delay = QLabel("딜레이 시간"); lbl_delay.setObjectName("fieldLabel"); lbl_delay.setTextFormat(Qt.PlainText)
        right_col.addWidget(lbl_delay)
        delay_row = QHBoxLayout(); delay_row.setSpacing(10)
        self.delay_h = QSpinBox(); self.delay_h.setRange(0, 99); self.delay_h.setSuffix(" 시간")
        self.delay_m = QSpinBox(); self.delay_m.setRange(0, 59); self.delay_m.setSuffix(" 분")
        self.delay_s = QSpinBox(); self.delay_s.setRange(0, 59); self.delay_s.setValue(5); self.delay_s.setSuffix(" 초")
        for sp in (self.delay_h, self.delay_m, self.delay_s):
            sp.setAlignment(Qt.AlignCenter)
            delay_row.addWidget(sp)
        right_col.addLayout(delay_row)

        self.delay_slider = QSlider(Qt.Horizontal)
        self.delay_slider.setRange(1, 120)
        self.delay_slider.setValue(5)
        right_col.addWidget(self.delay_slider)
        self.slider_cap = QLabel("간편 조절: 5초")
        self.slider_cap.setObjectName("hint")
        self.slider_cap.setTextFormat(Qt.PlainText)
        right_col.addWidget(self.slider_cap)
        right_col.addStretch()
        t1.addLayout(right_col, 1)
        self.tabs.addTab(tab1, "카운트다운")

        # --- Scheduled ---
        tab2 = QWidget()
        t2 = QVBoxLayout(tab2); t2.setContentsMargins(2, 12, 2, 2); t2.setSpacing(12)
        desc2 = QLabel("정해둔 시각에 정확히 한 번 클릭해요. 정시에 열리는 신청·등록 페이지에 좋아요.")
        desc2.setObjectName("paneDesc"); desc2.setWordWrap(True); desc2.setTextFormat(Qt.PlainText)
        t2.addWidget(desc2)
        dt_row = QHBoxLayout(); dt_row.setSpacing(12)
        self.schedule_dt = QDateTimeEdit()
        self.schedule_dt.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.schedule_dt.setDateTime(QDateTime.currentDateTime().addSecs(60))
        self.schedule_dt.setCalendarPopup(True)
        dt_row.addWidget(self.schedule_dt, 3)
        self.schedule_ms = QSpinBox(); self.schedule_ms.setRange(0, 999); self.schedule_ms.setSuffix(" ms")
        self.schedule_ms.setAlignment(Qt.AlignCenter)
        dt_row.addWidget(self.schedule_ms, 1)
        t2.addLayout(dt_row)
        self.live_clock_label = QLabel()
        self.live_clock_label.setObjectName("clockBox")
        t2.addWidget(self.live_clock_label)
        t2.addStretch()
        self.tabs.addTab(tab2, "시간 지정")

        # --- Interval ---
        tab3 = QWidget()
        t3 = QVBoxLayout(tab3); t3.setContentsMargins(2, 12, 2, 2); t3.setSpacing(14)
        desc3 = QLabel(
            f"멈추거나 지정한 횟수에 도달할 때까지 계속 클릭해요. "
            f"(안전을 위해 간격 최소 {MIN_INTERVAL_MS}ms, "
            f"무한 모드도 {MAX_RUNTIME_SECONDS // 60}분 또는 {MAX_TOTAL_CLICKS:,}회에서 자동 정지)"
        )
        desc3.setObjectName("paneDesc"); desc3.setWordWrap(True); desc3.setTextFormat(Qt.PlainText)
        t3.addWidget(desc3)

        intv_row = QHBoxLayout(); intv_row.setSpacing(12)
        lbl_intv = QLabel("클릭 간격"); lbl_intv.setObjectName("fieldLabel"); lbl_intv.setTextFormat(Qt.PlainText)
        intv_row.addWidget(lbl_intv, 1)
        self.interval_val = QSpinBox(); self.interval_val.setRange(1, 999999); self.interval_val.setValue(100)
        self.interval_val.setAlignment(Qt.AlignCenter)
        intv_row.addWidget(self.interval_val, 2)
        self.interval_unit = QComboBox(); self.interval_unit.addItems(["밀리초", "초"])
        intv_row.addWidget(self.interval_unit, 1)
        t3.addLayout(intv_row)

        count_row = QHBoxLayout(); count_row.setSpacing(14)
        lbl_count = QLabel("클릭 횟수"); lbl_count.setObjectName("fieldLabel"); lbl_count.setTextFormat(Qt.PlainText)
        count_row.addWidget(lbl_count)
        self.radio_infinite = QRadioButton("무한 반복"); self.radio_infinite.setChecked(True)
        self.radio_finite = QRadioButton("지정 횟수")
        self.click_count = QSpinBox(); self.click_count.setRange(1, 999999); self.click_count.setValue(10)
        self.click_count.setEnabled(False); self.click_count.setFixedWidth(96)
        self.click_count.setAlignment(Qt.AlignCenter)
        self.radio_infinite.toggled.connect(lambda c: self.click_count.setEnabled(not c))
        count_row.addWidget(self.radio_infinite)
        count_row.addWidget(self.radio_finite)
        count_row.addWidget(self.click_count)
        count_row.addStretch()
        t3.addLayout(count_row)
        t3.addStretch()
        self.tabs.addTab(tab3, "반복 클릭")

        mc.addWidget(self.tabs)
        layout.addWidget(mode_card)

        # ===== Click type card =====
        click_card, clc = self._card()
        lbl_click = QLabel("마우스 클릭 종류"); lbl_click.setObjectName("fieldLabel"); lbl_click.setTextFormat(Qt.PlainText)
        clc.addWidget(lbl_click)
        self.click_type = QComboBox()
        self.click_type.addItems(["왼쪽 클릭", "오른쪽 클릭", "왼쪽 더블 클릭"])
        clc.addWidget(self.click_type)
        layout.addWidget(click_card)

        # ===== Action buttons =====
        btn_row = QHBoxLayout(); btn_row.setSpacing(12)
        self.start_btn = QPushButton("예약 · 시작   F9")
        self.start_btn.setObjectName("startBtn")
        self.start_btn.setCursor(Qt.PointingHandCursor)
        self.stop_btn = QPushButton("비상 정지   F10")
        self.stop_btn.setObjectName("stopBtn")
        self.stop_btn.setProperty("running", False)
        self.stop_btn.setCursor(Qt.PointingHandCursor)
        btn_row.addWidget(self.start_btn, 2)
        btn_row.addWidget(self.stop_btn, 1)
        layout.addLayout(btn_row)

        # ===== Status row =====
        status_card, sc = self._card()
        sc.setContentsMargins(16, 12, 16, 12)
        status_row = QHBoxLayout()
        lbl_status = QLabel("상태"); lbl_status.setObjectName("fieldLabel"); lbl_status.setTextFormat(Qt.PlainText)
        status_row.addWidget(lbl_status)
        ver_lbl = QLabel(f"v{APP_VERSION}")
        ver_lbl.setObjectName("hint")
        ver_lbl.setTextFormat(Qt.PlainText)
        status_row.addWidget(ver_lbl)
        status_row.addStretch()
        self.check_update_btn = QPushButton("업데이트 확인")
        self.check_update_btn.setObjectName("clearBtn")
        self.check_update_btn.setCursor(Qt.PointingHandCursor)
        status_row.addWidget(self.check_update_btn)
        self.status_badge = QLabel()
        self.status_badge.setObjectName("statusBadge")
        self.status_badge.setTextFormat(Qt.PlainText)
        self._update_status("대기 중 (IDLE)")
        status_row.addWidget(self.status_badge)
        sc.addLayout(status_row)
        layout.addWidget(status_card)

        # ===== Console / log =====
        log_card, lg = self._card()
        log_head = QHBoxLayout(); log_head.setContentsMargins(0, 0, 0, 0)
        lbl_log = QLabel("실시간 로그"); lbl_log.setObjectName("cardTitle"); lbl_log.setTextFormat(Qt.PlainText)
        lbl_log.setStyleSheet("font-size:13px; font-weight:600;")
        log_head.addWidget(lbl_log)
        log_head.addStretch()
        self.open_log_btn = QPushButton("폴더 열기"); self.open_log_btn.setObjectName("clearBtn")
        self.open_log_btn.setCursor(Qt.PointingHandCursor)
        log_head.addWidget(self.open_log_btn)
        self.clear_btn = QPushButton("비우기"); self.clear_btn.setObjectName("clearBtn")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        log_head.addWidget(self.clear_btn)
        lg.addLayout(log_head)
        self.log_box = QTextEdit()
        self.log_box.setObjectName("logBox")
        self.log_box.setReadOnly(True)
        self.log_box.setMinimumHeight(140)
        # 무한 반복 클릭 시 로그가 끝없이 쌓이지 않도록 최근 N줄만 유지
        self.log_box.document().setMaximumBlockCount(500)
        lg.addWidget(self.log_box)
        layout.addWidget(log_card)
        self._append_log("싹싹김치 매크로를 불러왔어요. F8로 좌표를 고정하거나 F9로 바로 시작할 수 있어요.", "system")
        if IS_MACOS:
            self._append_log(
                "[macOS] 단축키와 클릭이 동작하려면 시스템 설정 > 개인정보 보호 및 보안에서 "
                "'손쉬운 사용'과 '입력 모니터링' 권한을 이 앱에 허용해 주세요.", "warning"
            )

        # ===== Hotkey & Failsafe guide =====
        keys_card, kc = self._card()
        lbl_keys = QLabel("단축키 · 비상 정지"); lbl_keys.setObjectName("cardTitle"); lbl_keys.setTextFormat(Qt.PlainText)
        lbl_keys.setStyleSheet("font-size:13px; font-weight:600;")
        kc.addWidget(lbl_keys)
        for key, desc in (("F8", "현재 커서 위치로 좌표 고정"),
                          ("F9", "매크로 예약 · 실행"),
                          ("F10", "매크로 비상 정지"),
                          ("모서리", f"실행 중 커서를 화면 네 모서리({CORNER_FAILSAFE_MARGIN_PX}px 이내)로 밀면 즉시 정지"),
                          ("커서 이동", f"고정 좌표 반복 중 커서를 {CURSOR_MOVE_FAILSAFE_PX}px 이상 움직이면 즉시 정지")):
            kc.addLayout(self._key_row(key, desc))
        if IS_MACOS:
            mac_hint = QLabel("macOS에서는 Fn 키와 함께 누르거나, 시스템 설정 > 키보드에서 "
                              "'F1, F2 등의 키를 표준 기능 키로 사용'을 켜 주세요.")
            mac_hint.setObjectName("hint")
            mac_hint.setTextFormat(Qt.PlainText)
            mac_hint.setWordWrap(True)
            kc.addWidget(mac_hint)
        layout.addWidget(keys_card)

        # ===== Recommended tool inline banner (neutral tone, HTTPS offcut.dev only) =====
        self.promo_banner = QFrame()
        self.promo_banner.setObjectName("promoBanner")
        self.promo_banner.setStyleSheet(
            "QFrame#promoBanner{background:#1b2230;border:1px solid #2d3748;border-radius:12px;}"
        )
        al = QHBoxLayout(self.promo_banner)
        al.setContentsMargins(14, 11, 14, 11)
        al.setSpacing(11)
        badge = QLabel("O")
        badge.setTextFormat(Qt.PlainText)
        badge.setFixedSize(34, 34)
        badge.setAlignment(Qt.AlignCenter)
        badge.setStyleSheet(
            "background:#ff6b35;color:#fff;border-radius:9px;font-size:17px;font-weight:900;"
        )
        al.addWidget(badge)
        ad_txt = QVBoxLayout()
        ad_txt.setSpacing(3)
        ad_head = QHBoxLayout()
        ad_head.setContentsMargins(0, 0, 0, 0)
        ad_head.setSpacing(6)
        self.promo_title_lbl = QLabel("OFFCUT STUDIO")
        self.promo_title_lbl.setTextFormat(Qt.PlainText)
        self.promo_title_lbl.setStyleSheet("color:#ffffff;font-size:12.5px;font-weight:800;background:transparent;")
        ad_head.addWidget(self.promo_title_lbl)
        self.promo_tag_lbl = QLabel("추천 도구")
        self.promo_tag_lbl.setTextFormat(Qt.PlainText)
        self.promo_tag_lbl.setStyleSheet(
            "color:#ffd3bd;background:#2b354b;border-radius:6px;padding:1px 6px;font-size:10px;font-weight:600;"
        )
        ad_head.addWidget(self.promo_tag_lbl)
        ad_head.addStretch()
        ad_txt.addLayout(ad_head)
        self.promo_desc_lbl = QLabel("긴 영상, 컷만 빠르게 뽑는 프리미어 편집 가속기")
        self.promo_desc_lbl.setTextFormat(Qt.PlainText)
        self.promo_desc_lbl.setStyleSheet("color:#cdd3e2;font-size:11.5px;background:transparent;")
        ad_txt.addWidget(self.promo_desc_lbl)
        al.addLayout(ad_txt, 1)

        self.promo_open_btn = QPushButton("보러가기")
        self.promo_open_btn.setCursor(Qt.PointingHandCursor)
        self.promo_open_btn.setStyleSheet(
            "background:#ff6b35;color:#fff;border:none;border-radius:13px;"
            "padding:7px 14px;font-size:12px;font-weight:700;"
        )
        al.addWidget(self.promo_open_btn)

        self.promo_hide_btn = QPushButton("숨기기")
        self.promo_hide_btn.setCursor(Qt.PointingHandCursor)
        self.promo_hide_btn.setToolTip("이번 실행에서 추천 배너 숨기기")
        self.promo_hide_btn.setStyleSheet(
            "background:transparent;color:#9ca3af;border:none;padding:4px 6px;font-size:11px;font-weight:500;"
        )
        al.addWidget(self.promo_hide_btn)
        layout.addWidget(self.promo_banner)

        layout.addStretch()

    def _coord_box(self, label, value_html, empty_hint=None):
        box = QFrame(); box.setObjectName("coordBox")
        v = QVBoxLayout(box); v.setContentsMargins(13, 11, 13, 11); v.setSpacing(6)
        lab = QLabel(label); lab.setObjectName("coordLabel"); lab.setTextFormat(Qt.PlainText)
        val = QLabel(value_html); val.setObjectName("coordVal"); val.setTextFormat(Qt.RichText)
        v.addWidget(lab); v.addWidget(val)
        if empty_hint:
            eh = QLabel(empty_hint)
            eh.setObjectName("coordEmptyHint")
            eh.setTextFormat(Qt.PlainText)
            eh.setWordWrap(True)
            v.addWidget(eh)
        return box

    def _key_row(self, key, desc):
        row = QHBoxLayout(); row.setSpacing(12)
        k = QLabel(key); k.setObjectName("kbd"); k.setAlignment(Qt.AlignCenter); k.setTextFormat(Qt.PlainText)
        k.setMinimumWidth(52)
        d = QLabel(desc); d.setObjectName("keyDesc"); d.setTextFormat(Qt.PlainText); d.setWordWrap(True)
        row.addWidget(k); row.addWidget(d, 1)
        return row

    # ─── Connect Signals ───
    def _connect_signals(self, *, check_updates: bool = True):
        self.start_btn.clicked.connect(self._on_start)
        self.stop_btn.clicked.connect(self._on_stop)
        self.panic_stop_btn.clicked.connect(self._on_stop)
        self.clear_btn.clicked.connect(self._on_clear_log)
        self.open_log_btn.clicked.connect(self._open_log_dir)
        self.feedback_action_btn.clicked.connect(self._open_log_dir)
        self.feedback_close_btn.clicked.connect(self.feedback_banner.hide)
        self.hotkey_retry_btn.clicked.connect(self._start_hotkey_listener)
        self.hotkey_close_btn.clicked.connect(self._hide_hotkey_banner)

        self.update_open_btn.clicked.connect(self._open_manual_release_page)
        self.update_retry_btn.clicked.connect(lambda: self._start_update_check(user_initiated=True))
        self.update_close_btn.clicked.connect(self.update_banner.hide)
        self.check_update_btn.clicked.connect(lambda: self._start_update_check(user_initiated=True))

        self.promo_open_btn.clicked.connect(self._open_offcut_url)
        self.promo_hide_btn.clicked.connect(self.promo_banner.hide)

        self.delay_slider.valueChanged.connect(self._on_slider)
        for sp in (self.delay_h, self.delay_m, self.delay_s):
            sp.valueChanged.connect(self._sync_slider_from_fields)

        self.corner_failsafe_cb.toggled.connect(lambda _c: self._refresh_panic_bar_text())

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
        self.bridge.hotkey_start_signal.connect(self._on_hotkey_start, Qt.QueuedConnection)
        self.bridge.hotkey_stop_signal.connect(self._on_hotkey_stop, Qt.QueuedConnection)
        self.bridge.click_done_signal.connect(lambda s: self._append_log(s, "success"))
        self.bridge.interval_count_signal.connect(
            lambda d, m: self._append_log(f"[반복] 클릭 {d} / {'무한' if m == -1 else m}", "normal")
        )

        self._update_client = UpdateClient(
            UpdateConfig(UPDATE_REPO, "SsakSsakMacro.exe", "portable", "SsakSsak Macro"),
            APP_VERSION,
            lambda data: self._safe_emit(self.bridge.update_signal, data),
        )
        self.bridge.update_signal.connect(self._on_update_result)
        if check_updates:
            self._update_client.recover()
            self._start_update_check(user_initiated=False)

    # ─── Helpers ───
    def bring_to_front(self):
        """단일 인스턴스 재실행 요청 시 기존 창을 앞으로 가져온다."""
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
        self.sticky_bar_wrap.setVisible(visible)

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
            methods.append("화면 모서리로 커서 이동")
        if move_ok:
            methods.append("커서 크게 움직이기")

        prefix = (
            "매크로 실행 중 (단축키 F10 비활성) — "
            if hotkey_failed
            else "매크로 실행 중 — "
        )
        if methods:
            body = f"{', '.join(methods)}, 또는 오른쪽 '비상 정지' 버튼으로 즉시 멈출 수 있어요."
        else:
            body = "오른쪽 '비상 정지' 버튼으로 즉시 멈출 수 있어요."
        self.panic_desc_lbl.setText(prefix + body)

    def _set_running_ui(self, running: bool):
        if not running:
            self._active_move_failsafe = False
        self.start_btn.setEnabled(not running and not self._killswitch_active)
        self.start_btn.setText("실행 중…" if running else "예약 · 시작   F9")
        self.stop_btn.setProperty("running", running)
        self.stop_btn.style().unpolish(self.stop_btn)
        self.stop_btn.style().polish(self.stop_btn)
        self._refresh_panic_bar_text()
        self.panic_bar.setVisible(running)
        self._update_sticky_bar_visibility()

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
        palettes = {
            "error":   (DANGER_SOFT,  DANGER),
            "warning": (WARNING_SOFT, "#f59e0b"),
            "success": (SUCCESS_SOFT, SUCCESS),
            "info":    (INFO_SOFT,    "#93c5fd"),
        }
        bg, border = palettes.get(level, palettes["info"])
        self.feedback_banner.setStyleSheet(
            f"QFrame#feedbackBanner {{ background:{bg}; border:1px solid {border}; border-radius:14px; }}"
        )
        self.feedback_title_lbl.setText(str(title))
        self.feedback_body_lbl.setText(str(body))
        self.feedback_action_btn.setVisible(show_log_action or level == "success")
        self.feedback_banner.show()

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
    ):
        palettes = {
            "error":   (DANGER_SOFT,  DANGER),
            "warning": (WARNING_SOFT, "#f59e0b"),
            "info":    (INFO_SOFT,    "#93c5fd"),
        }
        bg, border = palettes.get(severity, palettes["warning"])
        self.update_banner.setStyleSheet(
            f"QFrame#updateBanner {{ background:{bg}; border:1px solid {border}; border-radius:14px; }}"
        )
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
        self.update_open_btn.setText(open_label)
        self.update_open_btn.setVisible(bool(safe_url))
        self.update_retry_btn.setVisible(show_retry)
        self.update_close_btn.setVisible(allow_close)
        self.update_banner.show()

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

    # ─── Status Badge ───
    def _set_status_style(self, state):
        styles = {
            "idle":     (BG,           "#374151"),
            "armed":    (ACCENT_SOFT,  ACCENT_PRESSED),
            "clicking": (INFO_SOFT,    INFO),
            "stopped":  (DANGER_SOFT,  DANGER),
            "done":     (SUCCESS_SOFT, SUCCESS),
        }
        bg, fg = styles.get(state, styles["idle"])
        self.status_badge.setStyleSheet(
            f"QLabel#statusBadge {{ background:{bg}; color:{fg}; border-radius:12px; "
            f"padding:5px 13px; font-size:12px; font-weight:600; }}"
        )

    def _update_status(self, text):
        # Substring match on the status string (see CLAUDE.md). Order matters:
        # idle text "대기 중 (IDLE)" also contains "대기", so check IDLE first.
        state = "idle"
        if "IDLE" in text:
            state = "idle"
        elif "중단" in text or "정지" in text or "오류" in text or "실패" in text:
            state = "stopped"
        elif "완료" in text:
            state = "done"
        elif "클릭" in text:
            state = "clicking"
        elif "대기" in text or "확인" in text or "준비" in text:
            state = "armed"
        self._set_status_style(state)
        self.status_badge.setText(f"●  {text}")

    # ─── Log ───
    def _append_log(self, msg, msg_type="normal"):
        colors = {"system": INFO, "success": SUCCESS, "warning": WARNING,
                  "error": DANGER, "normal": TEXT_2}
        c = colors.get(msg_type, TEXT_2)
        ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        safe_msg = html.escape(str(msg))
        self.log_box.append(
            f'<span style="color:{SUBTLE};">[{ts}]</span> '
            f'<span style="color:{c};">{safe_msg}</span>'
        )

    # ─── Update check (백그라운드 → update_signal → 여기 GUI 스레드) ───
    def _start_update_check(self, *, user_initiated: bool = False):
        self._manual_update_check_requested = user_initiated
        self.check_update_btn.setEnabled(False)
        self.check_update_btn.setText("확인 중…")
        if user_initiated:
            self._append_log("[업데이트] 새 버전이 있는지 확인하는 중이에요…", "system")
        check_for_update(
            APP_VERSION,
            VERSION_INFO_URL,
            lambda d: self.bridge.update_signal.emit(d),
            client=self._update_client,
        )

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
        box = QMessageBox(self)
        box.setIcon(icon)
        box.setWindowTitle(title)
        box.setTextFormat(Qt.PlainText)
        box.setText(text)
        open_btn = None
        retry_btn = None
        if manual_url and is_safe_release_url(manual_url):
            open_btn = box.addButton(open_label, QMessageBox.ActionRole)
        if allow_retry:
            retry_btn = box.addButton("다시 시도", QMessageBox.ResetRole)
        close_btn = box.addButton("닫기", QMessageBox.RejectRole)
        box.setDefaultButton(close_btn)
        box.exec()
        clicked = box.clickedButton()
        if open_btn is not None and clicked == open_btn:
            QDesktopServices.openUrl(QUrl(manual_url))
        elif retry_btn is not None and clicked == retry_btn:
            self._start_update_check(user_initiated=True)

    def _on_update_result(self, d):
        if not isinstance(d, dict):
            return
        kind = d.get("kind")
        was_manual_check = self._manual_update_check_requested
        if kind not in ("new_version", "force_update"):
            self.check_update_btn.setEnabled(True)
            self.check_update_btn.setText("업데이트 확인")
            self._manual_update_check_requested = False

        if kind == "killswitch":
            self._killswitch_active = True
            if self._is_macro_running():
                self._on_stop()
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
            )
            self._append_log(f"[업데이트] 사용 중지 안내: {msg}", "error")
            self._show_plain_message_box(
                icon=QMessageBox.Critical,
                title="사용 중지 안내",
                text=msg + (f"\n\n변경 내용: {notes}" if notes else ""),
                manual_url=manual_url,
            )
            return

        if kind in ("new_version", "force_update"):
            self._last_update_info = dict(d)
            latest = d.get("latest", "")
            release_tag = d.get("release_tag") or None
            sha256 = d.get("sha256") or None
            self._append_log(f"[업데이트] 새 버전 v{latest} 서명 검증 및 준비 중…", "system")
            if d.get("required") or kind == "force_update":
                self._show_update_banner(
                    severity="warning",
                    title=f"지원 종료 — 새 버전 v{latest} 준비 중…",
                    reason="필수 업데이트",
                    message=d.get("message") or "이 버전은 지원이 종료되었습니다. 새 버전을 준비하는 중이에요.",
                    manual_url=d.get("manual_url") or "",
                    release_notes=d.get("release_notes") or "",
                    allow_close=True,
                    show_retry=False,
                )
            self._update_client.begin(latest, release_tag=release_tag, sha256=sha256)
            return

        if kind == "manual_update":
            latest = d.get("latest", "")
            reason = d.get("reason", "unknown")
            message = d.get("message") or "자동 업데이트를 진행할 수 없습니다. 공식 릴리스 페이지에서 직접 받아 주세요."
            manual_url = d.get("manual_url") or ""
            notes = d.get("release_notes") or ""
            required = bool(d.get("required"))
            if required:
                title = f"지원 종료 — 새 버전 v{latest} 직접 설치 필요" if latest else "지원 종료 — 새 버전 직접 설치 필요"
                body = f"현재 버전은 지원이 종료되었습니다. {message}"
            else:
                title = f"새 버전 v{latest}이 있습니다" if latest else "새 버전이 있습니다"
                body = message
            self._show_update_banner(
                severity="error" if required else "warning",
                title=title,
                reason=reason,
                message=body,
                manual_url=manual_url,
                release_notes=notes,
                open_label="공식 릴리스 페이지에서 직접 받기",
                allow_close=True,
                show_retry=True,
            )
            self._append_log(f"[업데이트] 수동 업데이트 안내 ({reason}): {body}", "warning")
            return

        if kind == "install_ready":
            if self._is_macro_running():
                self._update_client.cancel()
                self._show_feedback(
                    "info",
                    "업데이트 설치를 잠시 미뤘어요",
                    "매크로 실행 중이라 자동 설치를 중단했어요. 작업이 끝나면 '업데이트 확인'을 눌러 다시 진행해 주세요.",
                )
                self._append_log("[업데이트] 매크로 실행 중이라 업데이트 설치를 보류했어요.", "warning")
                return

            notes = str(self._last_update_info.get("release_notes") or "").strip()
            latest = str(self._last_update_info.get("latest") or "").strip()
            prompt = (
                f"새 버전 v{latest}의 서명 검증이 끝났습니다.\n지금 앱을 닫고 업데이트할까요?"
                if latest else
                "새 버전의 서명 검증이 끝났습니다.\n지금 앱을 닫고 업데이트할까요?"
            )
            if notes:
                prompt += f"\n\n변경 내용: {notes}"

            proceed = False
            if self._interactive_dialogs:
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Question)
                box.setWindowTitle("업데이트 준비 완료")
                box.setTextFormat(Qt.PlainText)
                box.setText(prompt)
                install_btn = box.addButton("지금 업데이트하기", QMessageBox.AcceptRole)
                later_btn = box.addButton("나중에 하기", QMessageBox.RejectRole)
                box.setDefaultButton(later_btn)
                box.exec()
                proceed = box.clickedButton() == install_btn

            if proceed:
                if self._is_macro_running():
                    self._update_client.cancel()
                    return
                self._update_installing = True
                self.setEnabled(False)
                if not self._update_client.install():
                    self._update_installing = False
                    self.setEnabled(True)
            else:
                self._update_client.cancel()
            return

        if kind == "install_started":
            self._force_close = True
            self.close()
            return

        if kind == "install_error":
            self._update_installing = False
            self.setEnabled(True)
            reason = d.get("reason", "unknown")
            msg = d.get("message") or "업데이트를 완료하지 못했습니다."
            manual_url = d.get("manual_url") or ""
            full_msg = f"{msg}\n현재 앱은 계속 사용할 수 있어요."
            self._show_update_banner(
                severity="error",
                title="업데이트를 완료하지 못했습니다",
                reason=reason,
                message=full_msg,
                manual_url=manual_url,
                open_label="공식 릴리스 페이지 열기",
                allow_close=True,
                show_retry=True,
            )
            self._append_log(f"[ERROR] 업데이트 실패 ({reason}): {msg}", "error")
            self._show_plain_message_box(
                icon=QMessageBox.Warning,
                title="업데이트 보류",
                text=full_msg,
                manual_url=manual_url,
                allow_retry=True,
            )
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
        self.live_coord.setText(self._fmt_coord(x, y))
        if (
            self._is_macro_running()
            and self.corner_failsafe_cb.isChecked()
            and is_cursor_in_failsafe_corner(x, y, self._get_screen_geometries())
        ):
            self._on_failsafe_triggered(x, y)

    def _update_clock(self):
        if self.tabs.currentIndex() != 1:  # '시간 지정' 탭에서만 보이는 시계라 그 외엔 갱신 생략
            return
        now = datetime.now()
        ts = now.strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]
        self.live_clock_label.setText(
            f'현재 로컬 시각&nbsp;&nbsp;&nbsp;'
            f'<span style="font-family:{FONT_MONO};font-weight:700;color:{ACCENT_PRESSED};">{ts}</span>'
        )

    # ─── Coordinate Locking ───
    def _on_coord_locked(self, x, y):
        self.locked_coords = (x, y)
        self.lock_coord.setText(self._fmt_coord(x, y))
        if self.lock_empty_hint is not None:
            self.lock_empty_hint.hide()
        self.lock_box.setStyleSheet(
            f"QFrame#coordBox {{ background:{ACCENT_SOFT}; border:1px solid {ACCENT}; border-radius:12px; }}"
        )
        self.lock_coord.setStyleSheet(
            f"QLabel#coordVal {{ font-family:{FONT_MONO}; font-size:18px; font-weight:700; color:{ACCENT_PRESSED}; }}"
        )
        self.use_locked_cb.setChecked(True)
        self.use_locked_cb.update()
        self._append_log(f"[LOCK] 좌표 고정: X={x}, Y={y}", "system")

    # ─── Countdown Tick ───
    def _on_tick(self, remaining, total):
        if total > 0:
            progress = (total - remaining) / total
        else:
            progress = 1.0
        hours = int(remaining // 3600)
        minutes = int((remaining % 3600) // 60)
        seconds = int(remaining % 60)
        tenths = int((remaining % 1) * 10)

        if hours > 0:
            ring_text = f"{hours}:{minutes:02d}:{seconds:02d}"
        else:
            ring_text = f"{minutes:02d}:{seconds:02d}.{tenths}"
        self.countdown_ring.set_progress(progress, ring_text)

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
        super().changeEvent(event)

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
                self._safe_emit(self.bridge.log_signal, "[HOTKEY] F8: 좌표 고정됨", "system")
            elif key == keyboard.Key.f9:
                with self._hotkey_lock:
                    if self._f9_pressed:
                        return
                    self._f9_pressed = True
                    req_stop_seq = self._stop_seq
                self._safe_emit(self.bridge.log_signal, "[HOTKEY] F9: 매크로 시작", "system")
                self._safe_emit(self.bridge.hotkey_start_signal, req_stop_seq)
            elif key == keyboard.Key.f10:
                with self._hotkey_lock:
                    self._stop_seq += 1
                self.macro_stop.set()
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
            f"전역 단축키 리스너가 정상 동작하지 않아 F8~F10 키를 사용할 수 없어요{detail}. "
            f"화면 상단의 '비상 정지' 버튼, 모서리 비상 정지, 고정 좌표 커서 이동 중지를 사용해 주세요.{extra_perm}"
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
    def _check_worker_failsafe(self, corner_failsafe: bool, screen_rects) -> bool:
        if not corner_failsafe or not screen_rects:
            return False
        try:
            pos = self.mouse.position
            x, y = int(pos[0]), int(pos[1])
        except Exception:
            return False
        if is_cursor_in_failsafe_corner(x, y, screen_rects):
            self.macro_stop.set()
            self._safe_emit(self.bridge.failsafe_triggered_signal, x, y)
            return True
        return False

    def _check_cursor_move_failsafe(
        self,
        stop_on_move: bool,
        anchor_x: int | None,
        anchor_y: int | None,
    ) -> bool:
        if not stop_on_move or anchor_x is None or anchor_y is None:
            return False
        try:
            pos = self.mouse.position
            cx, cy = int(pos[0]), int(pos[1])
        except Exception:
            return False
        if is_cursor_moved_away(cx, cy, anchor_x, anchor_y, CURSOR_MOVE_FAILSAFE_PX):
            self.macro_stop.set()
            self._safe_emit(self.bridge.move_failsafe_triggered_signal, cx, cy, int(anchor_x), int(anchor_y))
            return True
        return False

    def _on_failsafe_triggered(self, x: int, y: int):
        if self._failsafe_handled:
            return
        self._failsafe_handled = True
        self.macro_stop.set()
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

    def _on_move_failsafe_triggered(self, cx: int, cy: int, ax: int, ay: int):
        if self._failsafe_handled:
            return
        self._failsafe_handled = True
        self.macro_stop.set()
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

    # ─── Mouse Click ───
    def _perform_click(self, click_type_str, x=None, y=None) -> bool:
        if self.macro_stop.is_set():
            return False
        if x is not None and y is not None:
            self.mouse.position = (x, y)
            if self.macro_stop.wait(0.005):
                return False

        btn = Button.left
        if "오른쪽" in click_type_str or "Right" in click_type_str:
            btn = Button.right

        if "더블" in click_type_str or "Double" in click_type_str:
            self.mouse.click(Button.left, 2)
        else:
            self.mouse.click(btn, 1)

        cx, cy = self.mouse.position
        self._safe_emit(self.bridge.click_done_signal, f"[딸깍] ({int(cx)}, {int(cy)}) 클릭 완료")
        return True

    # ─── Start Macro ───
    def _on_start(self, *, expected_stop_seq: int | None = None) -> bool:
        if self._update_installing or self._killswitch_active:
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

        self.feedback_banner.hide()
        if self._hotkeys_enabled:
            self._check_hotkey_listener_health()
        tab_idx = self.tabs.currentIndex()
        click_type_str = self.click_type.currentText()
        use_locked = self.use_locked_cb.isChecked()
        corner_failsafe = self.corner_failsafe_cb.isChecked()
        stop_on_move = self.stop_on_move_cb.isChecked()
        screen_rects = tuple(self._get_screen_geometries())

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
            dt = self.schedule_dt.dateTime().toPython()
            ms_offset = self.schedule_ms.value()
            target_ts = dt.timestamp() + ms_offset / 1000.0
            if target_ts <= time.time():
                self._append_log("[ERROR] 예약 시각은 현재보다 미래여야 해요.", "error")
                self._show_feedback(
                    "error",
                    "예약 시각이 이미 지났어요",
                    "현재 로컬 시각보다 미래의 날짜와 시각을 선택한 뒤 다시 시작해 주세요.",
                )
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
            worker = threading.Thread(
                target=self._worker_interval,
                args=(interval_ms, max_clicks, click_type_str, tx, ty, corner_failsafe, screen_rects),
                kwargs={"stop_on_move": stop_on_move, "run_id": next_run_id},
                daemon=True,
            )
        else:
            return False

        # join·검증 도중 F10 정지가 들어왔다면 macro_stop.clear()로 정지를 덮어쓰지 않고 즉시 중단한다.
        with self._hotkey_lock:
            if self._stop_seq != expected_stop_seq:
                return False
            self._run_seq = next_run_id
            self.macro_stop.clear()

        self._failsafe_handled = False
        self._active_move_failsafe = bool(tab_idx == 2 and tx is not None and ty is not None and stop_on_move)
        self.macro_thread = worker
        self._set_running_ui(True)
        self.macro_thread.start()

        # Windows / macOS 절전 모드 방지
        prevent_sleep()
        self._sleep_prevented = True
        logging.info('매크로 시작 - 절전 방지 활성화')
        return True

    def _on_stop(self, *, _increment_seq: bool = True):
        if _increment_seq:
            with self._hotkey_lock:
                self._stop_seq += 1
        self.macro_stop.set()
        self._update_status("중단됨 (STOPPED)")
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
            start = time.time()
            target = start + total

            # 긴 타이머는 업데이트 빈도를 줄여서 안정성 확보
            update_interval = 0.5 if total > 600 else 0.1

            while time.time() < target:
                if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                    logging.info('카운트다운 사용자 중단')
                    return
                remaining = max(0.0, target - time.time())
                self._safe_emit(self.bridge.countdown_tick, remaining, total)
                if self.macro_stop.wait(min(update_interval, remaining)):
                    logging.info('카운트다운 사용자 중단')
                    return

            if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                return

            self._safe_emit(self.bridge.countdown_tick, 0, total)
            logging.info('카운트다운 완료 - 클릭 실행')
            if not self._perform_click(click_type, tx, ty):
                return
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
            # SetThreadExecutionState는 호출 스레드 기준이므로 GUI 스레드에서 해제 요청.
            self._safe_emit(self.bridge.release_sleep_signal, run_id)
            self._safe_emit(self.bridge.worker_finished_signal, run_id)

    def _worker_scheduled(self, target_ts, click_type, tx, ty, corner_failsafe=False, screen_rects=(), *, run_id=None):
        try:
            dt_str = datetime.fromtimestamp(target_ts).strftime("%H:%M:%S.%f")[:-3]
            logging.info(f'예약 클릭 시작: {dt_str}')
            self._safe_emit(self.bridge.status_signal, f"예약 대기 중: {dt_str}")

            while True:
                if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                    logging.info('예약 클릭 사용자 중단')
                    return
                now = time.time()
                remaining = target_ts - now
                if remaining <= 0:
                    break
                if remaining > 0.05:
                    if self.macro_stop.wait(min(remaining - 0.02, 0.5)):
                        logging.info('예약 클릭 사용자 중단')
                        return
                else:
                    while time.time() < target_ts:
                        if self.macro_stop.is_set():
                            return
                    break

            if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                return

            logging.info('예약 시각 도달 - 클릭 실행')
            if not self._perform_click(click_type, tx, ty):
                return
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
        finally:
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
    ):
        try:
            interval_s = interval_ms / 1000.0
            logging.info(f'반복 클릭 시작: 간격={interval_ms}ms, 횟수={"무한" if max_clicks == -1 else max_clicks}')
            self._safe_emit(self.bridge.status_signal, f"반복 클릭 중 (매 {interval_ms}ms)")
            clicks = 0
            run_start = time.time()
            has_locked_anchor = False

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
                if time.time() - run_start >= MAX_RUNTIME_SECONDS:
                    logging.warning(f'반복 클릭 최대 실행시간 도달: {clicks}회')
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

                if not self._perform_click(click_type, tx, ty):
                    return
                if tx is not None and ty is not None:
                    has_locked_anchor = True
                clicks += 1
                self._safe_emit(self.bridge.interval_count_signal, clicks, max_clicks)

                sleep_start = time.time()
                while True:
                    if self.macro_stop.is_set() or self._check_worker_failsafe(corner_failsafe, screen_rects):
                        return
                    if has_locked_anchor and self._check_cursor_move_failsafe(stop_on_move, tx, ty):
                        return
                    rem = interval_s - (time.time() - sleep_start)
                    if rem <= 0:
                        break
                    if self.macro_stop.wait(min(0.01, rem)):
                        return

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
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Question)
            box.setWindowTitle("매크로 실행 중 종료")
            box.setTextFormat(Qt.PlainText)
            box.setText("매크로가 아직 실행 중이에요.\n지금 중단하고 앱을 종료할까요?")
            stop_and_quit = box.addButton("매크로 중단하고 종료", QMessageBox.DestructiveRole)
            keep_running = box.addButton("계속 실행", QMessageBox.RejectRole)
            box.setDefaultButton(keep_running)
            box.exec()
            if box.clickedButton() != stop_and_quit:
                event.ignore()
                return

        with self._hotkey_lock:
            self._f9_pressed = False
        self.macro_stop.set()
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


def main():
    log_path = setup_logging()
    instance_server = None

    try:
        app = QApplication(sys.argv)
        if already_running():
            logging.info('이미 실행 중인 인스턴스를 활성화하고 종료합니다.')
            sys.exit(0)

        icon_root = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
        app.setWindowIcon(QIcon(os.path.join(icon_root, "assets", "brand", "app.png")))
        app.setStyle("Fusion")

        # Pretendard (번들). 실패 시 시스템 한글 폰트로 폴백.
        sans = "Pretendard" if load_app_fonts() else FALLBACK_SANS
        app.setFont(QFont(sans, 10))

        # Light palette (SsakSsak)
        palette = QPalette()
        palette.setColor(QPalette.Window, QColor(BG))
        palette.setColor(QPalette.WindowText, QColor(TEXT))
        palette.setColor(QPalette.Base, QColor(CARD))
        palette.setColor(QPalette.AlternateBase, QColor(BG))
        palette.setColor(QPalette.Text, QColor(TEXT))
        palette.setColor(QPalette.Button, QColor(CARD))
        palette.setColor(QPalette.ButtonText, QColor(TEXT))
        palette.setColor(QPalette.Highlight, QColor(ACCENT))
        palette.setColor(QPalette.HighlightedText, QColor("#ffffff"))
        palette.setColor(QPalette.PlaceholderText, QColor(SUBTLE))
        app.setPalette(palette)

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
                logging.warning('기존 인스턴스가 응답하지 않아 안내 후 종료합니다.')
                box = QMessageBox()
                box.setIcon(QMessageBox.Information)
                box.setWindowTitle("싹싹김치 매크로")
                box.setTextFormat(Qt.PlainText)
                box.setText(
                    "싹싹김치 매크로가 이미 실행 중이지만 응답하지 않고 있어요.\n"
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
