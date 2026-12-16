"""싹싹김치 매크로의 겉모습: 색, 글꼴, 아이콘, 공통 부품.

색을 바꿀 때는 아래 LIGHT 와 DARK 의 값만 고친다. 바탕은 흰색과 옅은 중간색이고,
청록(point)은 시작 단추, 고른 것, 켜진 것, 진행 표시, 초점선에만 쓴다.
이 파일은 매크로 동작(클릭, 스레드, 설정 저장)을 전혀 모른다.
"""
from __future__ import annotations

import os
import struct
import sys
from dataclasses import dataclass

from PySide6.QtCore import QByteArray, QEvent, QObject, QPoint, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

IS_WINDOWS = sys.platform.startswith("win")
FALLBACK_SANS = "Apple SD Gothic Neo" if sys.platform == "darwin" else "Malgun Gothic"


def resource_path(rel: str) -> str:
    """소스 실행 / PyInstaller onefile(_MEIPASS) 양쪽에서 동작하는 경로."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


# ─── 색 ───
@dataclass(frozen=True)
class Theme:
    name: str
    bg: str            # 본문
    band: str          # 제목줄, 상태 자리, 안내 묶음, 배너 자리
    chip: str          # 단축키 글자판
    field: str         # 입력 칸
    pill: str          # 보조 단추
    pill_hover: str
    line: str
    border: str        # 입력 칸 테두리
    ink: str
    muted: str
    faint: str         # 쓸 수 없는 단추의 글자
    solid: str         # 실행 중 정지 단추
    solid_hover: str
    solid_ink: str
    point: str         # 시작 단추, 고른 방식
    point_hover: str
    point_ink: str
    point_soft: str    # 고른 칸과 완료 안내의 옅은 바탕
    point_strong: str  # 켜진 스위치, 진행 막대, 초점선 (바탕과 대비 3 이상)
    point_text: str    # 글자로 쓰는 청록 (대비 4.5 이상)
    knob: str
    switch_off: str
    danger: str
    danger_soft: str
    warning: str
    warning_soft: str
    success: str


LIGHT = Theme(
    name="light", bg="#ffffff", band="#f5f3ee", chip="#ffffff", field="#ffffff",
    pill="#f0eee8", pill_hover="#e5e2da", line="#eceae4", border="#908d86",
    ink="#1d1c1e", muted="#64615b", faint="#726e67",
    solid="#1d1c1e", solid_hover="#3a383b", solid_ink="#ffffff",
    point="#79cfc6", point_hover="#65c2b8", point_ink="#12211f", point_soft="#e3f3f0",
    point_strong="#1b877d", point_text="#12695f",
    knob="#ffffff", switch_off="#8d8a83",
    danger="#ad2524", danger_soft="#fbeceb", warning="#7c4a03", warning_soft="#fbf1dc", success="#115732",
)

DARK = Theme(
    name="dark", bg="#1b1b1d", band="#242426", chip="#38383c", field="#242426",
    pill="#303033", pill_hover="#3d3d41", line="#2f2f32", border="#7c7b80",
    ink="#f4f3f1", muted="#b4b2ae", faint="#9b999e",
    solid="#f4f3f1", solid_hover="#dcdad6", solid_ink="#1b1b1d",
    point="#74c7be", point_hover="#88d4cb", point_ink="#12211f", point_soft="#25403d",
    point_strong="#74c7be", point_text="#8fd8cf",
    knob="#1b1b1d", switch_off="#7c7b80",
    danger="#ffb0a8", danger_soft="#3d2624", warning="#f0cd8a", warning_soft="#39301f", success="#93d6ad",
)

# 광고 그림이 없을 때만 보이는 바탕 (테마와 무관)
BANNER_FALLBACK = "#1b2230"
BANNER_FALLBACK_INK = "#ffffff"


def contrast(a: str, b: str) -> float:
    """두 색의 밝기 대비 (WCAG). 글자는 4.5, 그림과 표시는 3 이상이어야 한다."""

    def light(value: str) -> float:
        c = QColor(value)
        parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def system_theme() -> Theme:
    """Windows / macOS 의 앱 색 설정을 따른다."""
    hints = QApplication.styleHints()
    return DARK if hints is not None and hints.colorScheme() == Qt.ColorScheme.Dark else LIGHT


def theme_of(widget: QWidget | None) -> Theme:
    """부품이 놓인 창의 색. 창이 정하지 않았으면 밝은 색."""
    while widget is not None:
        found = getattr(widget, "ui_theme", None)
        if isinstance(found, Theme):
            return found
        widget = widget.parentWidget()
    return LIGHT


def make_palette(t: Theme) -> QPalette:
    palette = QPalette()
    for role, value in (
        (QPalette.Window, t.bg), (QPalette.WindowText, t.ink), (QPalette.Base, t.field),
        (QPalette.AlternateBase, t.band), (QPalette.Text, t.ink), (QPalette.Button, t.pill),
        (QPalette.ButtonText, t.ink), (QPalette.Highlight, t.point), (QPalette.HighlightedText, t.point_ink),
        (QPalette.PlaceholderText, t.muted), (QPalette.ToolTipBase, t.field), (QPalette.ToolTipText, t.ink),
    ):
        palette.setColor(role, QColor(value))
    return palette


# ─── 글꼴 ───
# Windows 의 Qt 는 글꼴에 적힌 굵기마다 파일 전체를 메모리에 올린다(한 벌에 약 7MB). 화면은 이 셋만 쓴다.
_USED_WEIGHTS = (600, 700, 800)
_font_family = FALLBACK_SANS


def _font_with_used_weights(path: str) -> bytes:
    """글자 모양은 그대로 두고, 메모리에 읽은 글꼴의 굵기 목록(fvar)만 쓰는 것으로 줄인다."""
    with open(path, "rb") as f:
        data = bytearray(f.read())
    tables = int.from_bytes(data[4:6], "big")
    fvar = next((int.from_bytes(data[r + 8:r + 12], "big") for r in range(12, 12 + 16 * tables, 16)
                 if data[r:r + 4] == b"fvar"), 0)
    if fvar:
        axes_at, _reserved, axes, axis_size, count, size = struct.unpack(">6H", data[fvar + 4:fvar + 16])
        first = fvar + axes_at + axes * axis_size
        listed = [bytes(data[first + size * i:first + size * (i + 1)]) for i in range(count)]
        used = [item for item in listed if int.from_bytes(item[4:6], "big") in _USED_WEIGHTS]
        if len(used) == len(_USED_WEIGHTS):
            data[first:first + size * len(used)] = b"".join(used)
            data[fvar + 12:fvar + 14] = struct.pack(">H", len(used))
    return bytes(data)


def load_app_fonts() -> bool:
    """앱에 들어 있는 Pretendard 를 이 프로세스에만 등록한다 (설치, 내려받기 없음)."""
    global _font_family
    if _font_family != FALLBACK_SANS:
        return True
    try:
        font_id = QFontDatabase.addApplicationFontFromData(
            _font_with_used_weights(resource_path(os.path.join("fonts", "PretendardVariable.ttf")))
        )
    except (OSError, struct.error, IndexError):
        return False
    families = QFontDatabase.applicationFontFamilies(font_id) if font_id >= 0 else []
    if families:
        _font_family = families[0]
    return bool(families)


def ui_font(px: int = 15, weight: int = 600) -> QFont:
    """글자 크기는 논리 px, 굵기는 100~900."""
    font = QFont(_font_family)
    font.setPixelSize(max(1, int(px)))
    font.setWeight(QFont.Weight(int(weight)))
    font.setLetterSpacing(QFont.PercentageSpacing, 97.0)
    font.setFeature(QFont.Tag("tnum"), 1)  # 숫자가 바뀌어도 폭이 흔들리지 않게
    return font


# ─── 아이콘 (Lucide, ISC: assets/brand/LUCIDE-LICENSE.txt) ───
_ICONS = {
    "play": '<path d="M7 4.5v15a1 1 0 0 0 1.5.86l12-7.5a1 1 0 0 0 0-1.72l-12-7.5A1 1 0 0 0 7 4.5z" fill="C"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2.5" fill="C"/>',
    "refresh": '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    "folder": '<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>',
    "trash": '<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M10 11v6M14 11v6"/>',
    "min": '<path d="M5 12h14"/>',
    "max": '<rect x="5" y="5" width="14" height="14" rx="1.5"/>',
    "restore": '<rect x="4" y="8" width="12" height="12" rx="1.5"/><path d="M8 4h10a2 2 0 0 1 2 2v10"/>',
    "close": '<path d="M18 6 6 18M6 6l12 12"/>',
}


def icon_pixmap(name: str, color: str, size: int, ratio: float, gap: int = 0) -> QPixmap:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="C" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{_ICONS[name]}</svg>'
    ).replace('"C"', f'"{color}"')
    px = max(1, round(size * ratio))
    pixmap = QPixmap(px + round(gap * ratio), px)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, px, px))
    painter.end()
    pixmap.setDevicePixelRatio(ratio)
    return pixmap


def make_icon(name: str, color: str, size: int = 18, disabled: str | None = None, gap: int = 0) -> QIcon:
    """gap 은 그림 오른쪽에 두는 빈 자리. QSS 로는 그림과 글자 사이를 벌릴 수 없어 그림에 넣는다."""
    icon = QIcon()
    for ratio in (1.0, 1.25, 1.5, 2.0):
        icon.addPixmap(icon_pixmap(name, color, size, ratio, gap))
        if disabled:
            icon.addPixmap(icon_pixmap(name, disabled, size, ratio, gap), QIcon.Disabled)
    return icon


def app_icon() -> QIcon:
    """창과 작업 표시줄 그림. Windows 는 크기별로 다듬은 그림이 든 ICO 를 쓴다."""
    return QIcon(resource_path(os.path.join("assets", "brand", "app.ico" if IS_WINDOWS else "app.png")))


# ─── QSS ───
def build_stylesheet(t: Theme) -> str:
    def ui(name: str) -> str:
        return resource_path(os.path.join("assets", "ui", f"{name}-{t.name}.svg")).replace("\\", "/")

    # 글꼴은 하나만 적는다. 예비 글꼴을 같이 적으면 Qt 가 PC 의 모든 글꼴을 읽어 메모리를 크게 쓴다.
    return f"""
    * {{
        font-family: "{_font_family}"; color: {t.ink}; outline: none;
        selection-background-color: {t.point}; selection-color: {t.point_ink};
    }}
    QMainWindow, QWidget#rootContainer, QWidget#page {{ background: {t.bg}; }}
    QScrollArea#scroll {{ border: none; background: {t.bg}; }}
    QFrame#header, QFrame#hero, QFrame#promoFooter {{ background: {t.band}; border: none; }}
    QFrame#actionFooter {{ background: {t.bg}; border: none; }}

    QLabel {{ background: transparent; font-size: 15px; font-weight: 600; }}
    QLabel#appName {{ font-size: 15px; font-weight: 800; }}
    QLabel#sectionTitle {{ font-size: 19px; font-weight: 800; }}
    QLabel#fieldLabel {{ font-size: 15px; font-weight: 700; }}
    QLabel#hint, QLabel#paneDesc, QLabel#coordEmptyHint {{ font-size: 13px; color: {t.muted}; }}
    QLabel#coordVal {{ font-size: 16px; font-weight: 700; }}
    QLabel#liveVal {{ font-size: 13px; color: {t.muted}; }}
    QLabel#heroSub, QLabel#statusBadge {{ font-size: 15px; color: {t.muted}; }}
    QLabel#statusBadge[tone="danger"] {{ color: {t.danger}; }}
    QLabel#statusBadge[tone="success"] {{ color: {t.success}; }}
    QLabel#kbd {{
        background: {t.chip}; border-radius: 8px; padding: 0 9px; min-height: 28px;
        font-size: 14px; font-weight: 800;
    }}
    QLabel#kbd[onPage="true"] {{ background: {t.pill}; }}
    QLabel#keyDesc {{ font-size: 14px; }}
    QLabel#clockBox {{ font-size: 14px; color: {t.muted}; }}
    QLabel#promoAdBadge {{
        color: {t.muted}; border: 1px solid {t.border}; border-radius: 5px; padding: 1px 6px;
        font-size: 11px; font-weight: 700;
    }}
    QFrame#rule {{ background: {t.line}; border: none; min-height: 1px; max-height: 1px; }}
    QFrame#guideBox {{ background: {t.band}; border: none; border-radius: 20px; }}

    /* 안내 묶음 */
    QFrame#updateBanner, QFrame#feedbackBanner, QFrame#hotkeyBanner {{ border: none; border-radius: 20px; }}
    QFrame[level="error"] {{ background: {t.danger_soft}; }}
    QFrame[level="warning"] {{ background: {t.warning_soft}; }}
    QFrame[level="success"], QFrame[level="info"] {{ background: {t.point_soft}; }}
    QLabel#bannerTitle {{ font-size: 16px; font-weight: 800; }}
    QFrame[level="error"] QLabel#bannerTitle {{ color: {t.danger}; }}
    QFrame[level="warning"] QLabel#bannerTitle {{ color: {t.warning}; }}
    QLabel#bannerReason {{ font-size: 13px; color: {t.muted}; }}
    QLabel#bannerBody {{ font-size: 14px; }}
    QLabel#bannerNotes {{ background: {t.field}; border-radius: 12px; padding: 9px 12px; font-size: 14px; }}

    /* 단추 */
    QPushButton {{
        background: {t.pill}; border: none; border-radius: 18px; min-height: 36px; padding: 0 16px;
        font-size: 14px; font-weight: 700;
    }}
    QPushButton:hover {{ background: {t.pill_hover}; }}
    QPushButton:disabled {{ color: {t.faint}; }}
    QPushButton#startBtn, QPushButton#stopBtn {{
        min-height: 52px; max-height: 52px; border-radius: 26px; padding: 0 12px; font-size: 16px;
    }}
    QPushButton#startBtn {{ background: {t.point}; color: {t.point_ink}; }}
    QPushButton#startBtn:hover {{ background: {t.point_hover}; }}
    QPushButton#startBtn:disabled {{ background: {t.pill}; color: {t.faint}; }}
    QPushButton#stopBtn {{
        background: transparent; border: 1px solid {t.border}; min-height: 50px; max-height: 50px;
    }}
    QPushButton#stopBtn:hover {{ background: {t.pill}; }}
    QPushButton#stopBtn[running="true"] {{
        background: {t.solid}; color: {t.solid_ink}; border: 1px solid {t.solid};
    }}
    QPushButton#stopBtn[running="true"]:hover {{ background: {t.solid_hover}; }}
    QFrame[compact="true"] QPushButton#startBtn {{ min-height: 40px; max-height: 40px; border-radius: 20px; }}
    QFrame[compact="true"] QPushButton#stopBtn {{ min-height: 38px; max-height: 38px; border-radius: 20px; }}
    QPushButton#bannerPrimaryBtn {{ background: {t.point}; color: {t.point_ink}; }}
    QPushButton#bannerPrimaryBtn:hover {{ background: {t.point_hover}; }}
    QPushButton#bannerSecondaryBtn {{ background: {t.field}; padding: 0 13px; }}
    QPushButton#bannerSecondaryBtn:hover {{ background: {t.pill_hover}; }}
    QPushButton#bareBtn {{ background: transparent; padding: 0 8px; }}
    QPushButton#bareBtn:hover {{ background: {t.pill_hover}; }}
    QPushButton#modeBtn {{ background: transparent; border: 1px solid {t.border}; min-height: 34px; padding: 0 15px; }}
    QPushButton#modeBtn:hover {{ background: {t.pill_hover}; }}
    QPushButton#modeBtn:checked {{ background: {t.point}; border-color: {t.point}; color: {t.point_ink}; }}
    QPushButton#iconBtn {{ background: transparent; border-radius: 12px; padding: 0; }}
    QPushButton#iconBtn:hover {{ background: {t.pill_hover}; }}
    QPushButton#dialogPrimary, QPushButton#dialogStop, QPushButton#dialogBtn {{
        min-height: 44px; border-radius: 22px; font-size: 15px;
    }}
    QPushButton#dialogPrimary {{ background: {t.point}; color: {t.point_ink}; }}
    QPushButton#dialogPrimary:hover {{ background: {t.point_hover}; }}
    QPushButton#dialogStop {{ background: {t.solid}; color: {t.solid_ink}; }}
    QPushButton#dialogStop:hover {{ background: {t.solid_hover}; }}

    /* 입력 */
    QSpinBox, QDateTimeEdit, QComboBox {{
        background: {t.field}; border: 1px solid {t.border}; border-radius: 13px; min-height: 40px;
        padding: 0 4px 0 12px; font-size: 15px; font-weight: 700;
    }}
    QComboBox {{ background: {t.pill}; border-color: {t.pill}; border-radius: 21px; padding-left: 16px; }}
    QComboBox:hover {{ background: {t.pill_hover}; border-color: {t.pill_hover}; }}
    QSpinBox:disabled {{ background: {t.pill}; border-color: {t.pill}; color: {t.faint}; }}
    QSpinBox::up-button, QSpinBox::down-button {{
        width: 22px; height: 18px; border: none; background: transparent; subcontrol-origin: border;
    }}
    QSpinBox::up-button {{ subcontrol-position: top right; margin: 3px 4px 0 0; }}
    QSpinBox::down-button {{ subcontrol-position: bottom right; margin: 0 4px 3px 0; }}
    QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {t.pill_hover}; border-radius: 6px; }}
    QSpinBox::up-arrow {{ image: url("{ui('up')}"); width: 12px; height: 12px; }}
    QSpinBox::down-arrow {{ image: url("{ui('down')}"); width: 12px; height: 12px; }}
    QComboBox::drop-down, QDateTimeEdit::drop-down {{ border: none; width: 32px; background: transparent; }}
    QComboBox::down-arrow, QDateTimeEdit::down-arrow {{ image: url("{ui('down')}"); width: 16px; height: 16px; }}
    QComboBox QAbstractItemView {{
        background: {t.field}; border: 1px solid {t.border}; padding: 4px;
        selection-background-color: {t.point_soft}; selection-color: {t.ink};
    }}
    QComboBox QAbstractItemView::item {{ min-height: 36px; padding: 0 10px; }}
    QRadioButton {{
        background: {t.pill}; border-radius: 18px; min-height: 36px; padding: 0 14px; spacing: 0;
        font-size: 14px; font-weight: 700;
    }}
    QRadioButton:hover {{ background: {t.pill_hover}; }}
    QRadioButton:checked {{ background: {t.point}; color: {t.point_ink}; }}
    QRadioButton::indicator {{ width: 0; height: 0; image: none; border: none; }}

    QSlider {{ min-height: 28px; }}
    QSlider::groove:horizontal {{ height: 8px; background: {t.pill_hover}; border-radius: 4px; }}
    QSlider::sub-page:horizontal {{ background: {t.point_strong}; border-radius: 4px; }}
    QSlider::handle:horizontal {{
        width: 14px; height: 14px; margin: -6px 0; border-radius: 10px;
        background: {t.bg}; border: 3px solid {t.point_strong};
    }}

    QTextEdit#logBox {{ background: transparent; border: none; font-size: 14px; font-weight: 600; padding: 0; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {t.border}; border-radius: 3px; min-height: 28px; }}
    QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {t.border}; border-radius: 3px; min-width: 28px; }}
    QScrollBar::handle:hover {{ background: {t.muted}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QToolTip {{
        background: {t.field}; color: {t.ink}; border: 1px solid {t.border}; padding: 5px 9px; font-size: 13px;
    }}

    QCalendarWidget QWidget {{ background: {t.field}; alternate-background-color: {t.band}; }}
    QCalendarWidget QToolButton {{
        background: {t.field}; border-radius: 8px; padding: 6px 10px; font-size: 14px; font-weight: 700;
    }}
    QCalendarWidget QToolButton:hover {{ background: {t.pill_hover}; }}
    QCalendarWidget QToolButton::menu-indicator {{ image: none; }}
    QCalendarWidget QSpinBox {{ min-height: 26px; border-radius: 8px; }}
    QCalendarWidget QAbstractItemView {{
        font-size: 13px; selection-background-color: {t.point}; selection-color: {t.point_ink};
    }}
    QCalendarWidget QAbstractItemView:disabled {{ color: {t.faint}; }}
    QMenu {{ background: {t.field}; border: 1px solid {t.border}; padding: 4px; }}
    QMenu::item {{ padding: 6px 18px; font-size: 14px; }}
    QMenu::item:selected {{ background: {t.point_soft}; }}
    """


# ─── 작은 부품 ───
def plain_label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    """서식을 해석하지 않는 글자."""
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setText(text)
    if name:
        label.setObjectName(name)
    label.setWordWrap(wrap)
    return label


def rule_line() -> QFrame:
    line = QFrame()
    line.setObjectName("rule")
    return line


def set_property(widget: QWidget, name: str, value):
    """QSS 가 보는 속성을 바꾸고 모양을 다시 읽힌다."""
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    for w in (widget, *widget.findChildren(QWidget)):
        w.style().unpolish(w)
        w.style().polish(w)


def row_layout(*widgets: QWidget, spacing: int = 8, stretch: bool = True) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(spacing)
    for w in widgets:
        row.addWidget(w)
    if stretch:
        row.addStretch(1)
    return row


class ThemedIconButton(QPushButton):
    """색이 바뀌면 그림도 같이 바뀌는 단추."""

    def __init__(self, icon: str, text: str = "", *, name: str = "bareBtn", label: str = "", size: int = 18):
        super().__init__(text)
        self.icon_name = icon
        self._size = size
        self.setObjectName(name)
        self.setCursor(Qt.PointingHandCursor)
        if label:
            self.setAccessibleName(label)
            self.setToolTip(label)

    def refresh_icon(self, color: str | None = None):
        t = theme_of(self)
        gap = 4 if self.text() else 0
        self.setIconSize(QSize(self._size + gap, self._size))
        self.setIcon(make_icon(self.icon_name, color or t.ink, self._size, t.faint, gap))


class ToggleSwitch(QCheckBox):
    """왼쪽에 글과 설명, 오른쪽 끝에 스위치가 있는 한 줄. 좁으면 글이 줄을 바꾼다."""

    TRACK_W, TRACK_H, GAP = 44, 25, 18
    focus_radius = 13.0

    def __init__(self, text: str = "", caption: str = "", parent=None):
        super().__init__(text, parent)
        self.caption = caption
        if caption:
            self.setAccessibleDescription(caption)
        self.setCursor(Qt.PointingHandCursor)
        policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def _heights(self, width: int) -> tuple[int, int]:
        box = QRect(0, 0, max(60, width - self.TRACK_W - self.GAP), 10_000)
        flags = int(Qt.TextWordWrap | Qt.AlignLeft)
        title = QFontMetrics(ui_font(15, 700)).boundingRect(box, flags, self.text()).height()
        caption = QFontMetrics(ui_font(13, 600)).boundingRect(box, flags, self.caption).height() if self.caption else 0
        return title, caption

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        title, caption = self._heights(width)
        return max(44, title + caption + (3 if caption else 0) + 16)

    def sizeHint(self) -> QSize:
        return QSize(280, self.heightForWidth(max(200, self.width())))

    def minimumSizeHint(self) -> QSize:
        return QSize(180, 44)

    def hitButton(self, pos: QPoint) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event):
        t = theme_of(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        title_h, caption_h = self._heights(self.width())
        gap = 3 if caption_h else 0
        text_w = self.width() - self.TRACK_W - self.GAP
        y = (self.height() - title_h - caption_h - gap) / 2
        flags = int(Qt.TextWordWrap | Qt.AlignLeft)
        p.setFont(ui_font(15, 700))
        p.setPen(QColor(t.ink))
        p.drawText(QRectF(0, y, text_w, title_h), flags, self.text())
        if self.caption:
            p.setFont(ui_font(13, 600))
            p.setPen(QColor(t.muted))
            p.drawText(QRectF(0, y + title_h + gap, text_w, caption_h + 2), flags, self.caption)
        on = self.isChecked()
        track = QRectF(self.width() - self.TRACK_W, (self.height() - self.TRACK_H) / 2, self.TRACK_W, self.TRACK_H)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t.point_strong if on else t.switch_off))
        p.drawRoundedRect(track, self.TRACK_H / 2, self.TRACK_H / 2)
        p.setBrush(QColor(t.knob))
        p.drawEllipse(QRectF(track.right() - 21 if on else track.left() + 4, track.top() + 4, 17, 17))
        p.end()


class RunProgress(QWidget):
    """상태 자리의 얇은 진행 막대. 큰 글자로 보일 남은 시간이나 횟수도 함께 알린다."""

    text_changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.progress = 0.0
        self.remaining_text = ""
        self.setFixedHeight(8)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName("진행")

    def set_progress(self, progress: float, text: str):
        self.progress = max(0.0, min(1.0, progress))
        self.remaining_text = text
        self.text_changed.emit(text)
        self.update()

    def reset(self):
        self.set_progress(0.0, "")

    def paintEvent(self, _event):
        t = theme_of(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t.pill_hover))
        p.drawRoundedRect(QRectF(self.rect()), 4, 4)
        if self.progress > 0:
            p.setBrush(QColor(t.point_strong))
            p.drawRoundedRect(QRectF(0, 0, max(8.0, self.width() * self.progress), self.height()), 4, 4)
        p.end()


class HeroText(QWidget):
    """지금 상태와 남은 시간을 나란히 크게 그린다. 자리가 좁으면 글자를 줄여 한 줄을 지킨다."""

    def __init__(self):
        super().__init__()
        self.title, self.counter, self.state = "", "", "idle"
        self._px = 44
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.set_size(44)

    def set_size(self, px: int):
        self._px = px
        self.setFixedHeight(round(px * 1.3))
        self.update()

    def set_texts(self, title: str, counter: str, state: str):
        if (title, counter, state) == (self.title, self.counter, self.state):
            return
        if (title, state) != (self.title, self.state):
            self.setAccessibleName(f"지금 상태: {title}")
        self.title, self.counter, self.state = title, counter, state
        self.update()

    def fitted_size(self) -> int:
        """한 줄에 들어가는 가장 큰 글자 크기."""
        px = self._px
        while px > 14 and self._needed(px) > self.width():
            px -= 1
        return px

    def _needed(self, px: int) -> int:
        fm = QFontMetrics(ui_font(px, 800))
        dot = round(px * 0.55)
        return dot + fm.horizontalAdvance(self.title) + (round(px * 0.4) + fm.horizontalAdvance(self.counter) if self.counter else 0) + 2

    def paintEvent(self, _event):
        t = theme_of(self)
        px = self.fitted_size()
        font = ui_font(px, 800)
        fm = QFontMetrics(font)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        tone = {"running": t.point_strong, "stopped": t.danger, "done": t.success}.get(self.state, t.switch_off)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(tone))
        dot = px * 0.3
        p.drawEllipse(QRectF(0, self.height() / 2 - dot / 2 + px * 0.03, dot, dot))
        x = round(px * 0.55)
        p.setFont(font)
        p.setPen(QColor(t.danger if self.state == "stopped" else t.ink))
        p.drawText(QRectF(x, 0, self.width() - x, self.height()), int(Qt.AlignVCenter | Qt.AlignLeft), self.title)
        if self.counter:
            x += fm.horizontalAdvance(self.title) + round(px * 0.4)
            p.setPen(QColor(t.point_text))
            p.drawText(QRectF(x, 0, self.width() - x, self.height()), int(Qt.AlignVCenter | Qt.AlignLeft), self.counter)
        p.end()


class PageStack(QWidget):
    """한 번에 한 쪽만 보이는 묶음. 높이는 보이는 쪽에 맞춘다."""

    currentChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self._pages: list[QWidget] = []
        self._index = 0
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(0, 0, 0, 0)

    def addPage(self, page: QWidget):
        self._pages.append(page)
        self._column.addWidget(page)
        page.setVisible(len(self._pages) - 1 == self._index)

    def currentIndex(self) -> int:
        return self._index

    def setCurrentIndex(self, index: int):
        if index == self._index or not 0 <= index < len(self._pages):
            return
        self._pages[self._index].hide()
        self._index = index
        self._pages[index].show()
        self.currentChanged.emit(index)


class PictureLabel(QWidget):
    """크기에 맞춰 선명하게 그리는 장식 그림."""

    def __init__(self, path: str):
        super().__init__()
        self._source = QPixmap(path)
        self._scaled = QPixmap()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_height(self, height: int):
        if height <= 0 or self._source.isNull():
            self.hide()
            return
        self.setFixedSize(round(height * self._source.width() / self._source.height()), height)
        self.show()

    def paintEvent(self, _event):
        ratio = self.devicePixelRatioF()
        want = QSize(round(self.width() * ratio), round(self.height() * ratio))
        if self._scaled.size() != want:
            self._scaled = self._source.scaled(want, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(self.rect(), self._scaled)
        p.end()


# ─── 키보드 초점선 ───
class FocusRing(QWidget):
    """키보드로 옮긴 초점을 3px 선과 2px 간격으로 두른다. 마우스로 누른 초점에는 그리지 않는다."""

    PAD = 5

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.target: QWidget | None = None
        self._watched: list[QWidget] = []
        self.hide()

    def follow(self, target: QWidget | None):
        for w in self._watched:
            try:
                w.removeEventFilter(self)
            except RuntimeError:
                pass
        self._watched = []
        self.target = target
        current = target
        while current is not None and current is not self.parentWidget():
            current.installEventFilter(self)
            self._watched.append(current)
            current = current.parentWidget()
        self._sync()

    def eventFilter(self, _obj: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.Hide):
            self._sync()
        return False

    def _sync(self):
        target, window = self.target, self.parentWidget()
        if target is None or not target.isVisible() or target.visibleRegion().isEmpty():
            self.hide()
            return
        rect = QRect(target.mapTo(window, QPoint(0, 0)), target.size())
        self.setGeometry(rect.adjusted(-self.PAD, -self.PAD, self.PAD, self.PAD))
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _event):
        if self.target is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        inner = min(self.target.width(), self.target.height()) / 2
        radius = min(inner, getattr(self.target, "focus_radius", inner if isinstance(self.target, QPushButton) else 14.0))
        p.setPen(QPen(QColor(theme_of(self).point_strong), 3.0))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), radius + 3.5, radius + 3.5)
        p.end()


class KeyboardFocusMixin:
    """창에 섞어 쓰는 초점선 (QWidget 과 함께 상속한다)."""

    def init_focus_ring(self):
        self._by_keyboard = False
        self.focus_ring = FocusRing(self)
        QApplication.instance().focusChanged.connect(self._on_focus_changed)

    def focusNextPrevChild(self, forward: bool) -> bool:
        self._by_keyboard = True
        return super().focusNextPrevChild(forward)

    def _on_focus_changed(self, _old, new):
        try:
            if QApplication.mouseButtons() != Qt.NoButton:
                self._by_keyboard = False
            inside = new is not None and new is not self and new.window() is self
            if inside and self._by_keyboard:
                # 스크롤 밖 단추에서 안쪽으로 넘어올 때 Qt 는 화면을 따라 내려 주지 않는다.
                area = new.parentWidget()
                while area is not None and not isinstance(area, QScrollArea):
                    area = area.parentWidget()
                if area is not None:
                    area.ensureWidgetVisible(new, 0, 24)
            self.focus_ring.follow(new if inside and self._by_keyboard else None)
        except RuntimeError:
            pass  # 창이 이미 사라진 뒤에 온 신호


# ─── 테두리 없는 창 (Windows) ───
def soften_window_frame(window: QWidget):
    """Windows 11 이 테두리 없는 창의 모서리를 둥글게 그리고 그림자를 붙이게 한다. 다른 OS 에서는 하는 일이 없다."""
    if not IS_WINDOWS or QApplication.platformName() != "windows":
        return
    try:
        import ctypes

        corner = ctypes.c_int(2)  # DWMWCP_ROUND
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(int(window.winId())), 33, ctypes.byref(corner), ctypes.sizeof(corner)
        )
    except (OSError, AttributeError):
        pass


class _EdgeGrip(QWidget):
    def __init__(self, window: QWidget, edges, cursor):
        super().__init__(window)
        self.edges = edges
        self.setCursor(cursor)
        self.setFocusPolicy(Qt.NoFocus)

    def mousePressEvent(self, event):
        handle = self.window().windowHandle()
        if event.button() == Qt.LeftButton and handle is not None:
            handle.startSystemResize(self.edges)
        event.accept()


class EdgeGrips:
    """창 가장자리를 덮는 투명한 크기 조절 손잡이 여덟 개."""

    SIDE, CORNER = 5, 12

    def __init__(self, window: QWidget):
        left, right, top, bottom = Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge
        self._window = window
        self.grips = [
            _EdgeGrip(window, edges, cursor) for edges, cursor in (
                (left, Qt.SizeHorCursor), (right, Qt.SizeHorCursor), (top, Qt.SizeVerCursor), (bottom, Qt.SizeVerCursor),
                (top | left, Qt.SizeFDiagCursor), (bottom | right, Qt.SizeFDiagCursor),
                (top | right, Qt.SizeBDiagCursor), (bottom | left, Qt.SizeBDiagCursor),
            )
        ]

    def place(self):
        s, k, w, h = self.SIDE, self.CORNER, self._window.width(), self._window.height()
        rects = [
            (0, k, s, h - 2 * k), (w - s, k, s, h - 2 * k), (k, 0, w - 2 * k, s), (k, h - s, w - 2 * k, s),
            (0, 0, k, s), (w - k, h - s, k, s), (w - k, 0, k, s), (0, h - s, k, s),
        ]
        usable = not (self._window.isMaximized() or self._window.isFullScreen())
        for grip, rect in zip(self.grips, rects):
            grip.setGeometry(*rect)
            grip.setVisible(usable)
            grip.raise_()


class HeaderBar(QFrame):
    """제목줄. 빈 곳을 끌면 창이 움직이고 두 번 누르면 최대화된다."""

    def __init__(self, movable: bool):
        super().__init__()
        self.setObjectName("header")
        self.movable = movable

    def mousePressEvent(self, event):
        handle = self.window().windowHandle()
        if self.movable and event.button() == Qt.LeftButton and handle is not None:
            handle.startSystemMove()

    def mouseDoubleClickEvent(self, event):
        if self.movable and event.button() == Qt.LeftButton:
            self.window().toggle_maximized()


# ─── 대화상자 ───
class MessageBox(KeyboardFocusMixin, QDialog):
    """앱 모양에 맞춘 알림 창. 쓰는 방법은 QMessageBox 와 같다."""

    Question, Information = QMessageBox.Question, QMessageBox.Information
    Warning, Critical = QMessageBox.Warning, QMessageBox.Critical
    ActionRole, ResetRole = QMessageBox.ActionRole, QMessageBox.ResetRole
    RejectRole, DestructiveRole = QMessageBox.RejectRole, QMessageBox.DestructiveRole
    SHADOW, WIDTH = 16, 420

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.ui_theme = theme_of(parent) if parent is not None else system_theme()
        self.setStyleSheet(build_stylesheet(self.ui_theme))
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self._clicked: QPushButton | None = None
        self._default: QPushButton | None = None
        edge = self.SHADOW + 24
        self._column = QVBoxLayout(self)
        self._column.setContentsMargins(edge, edge, edge, edge)
        self._column.setSpacing(10)
        self._title = plain_label(wrap=True)
        self._title.setStyleSheet("font-size:24px; font-weight:800;")
        self._text = plain_label(wrap=True)
        self._column.addWidget(self._title)
        self._column.addWidget(self._text)
        self._column.addSpacing(8)
        self._buttons = QVBoxLayout()
        self._buttons.setSpacing(8)
        self._column.addLayout(self._buttons)
        self.setFixedWidth(self.WIDTH + 2 * self.SHADOW)
        self.init_focus_ring()

    def setIcon(self, icon):
        """그림 대신 제목 색으로 심각한 알림을 구분한다."""
        color = f" color:{self.ui_theme.danger};" if icon == self.Critical else ""
        self._title.setStyleSheet(f"font-size:24px; font-weight:800;{color}")

    def setWindowTitle(self, title: str):
        super().setWindowTitle(title)
        self._title.setText(title)

    def setTextFormat(self, text_format):
        self._text.setTextFormat(text_format)

    def setText(self, text: str):
        self._text.setText(text)

    def text(self) -> str:
        return self._text.text()

    def addButton(self, text: str, role) -> QPushButton:
        names = {self.ActionRole: "dialogPrimary", self.DestructiveRole: "dialogStop"}
        button = QPushButton(text)
        button.setObjectName(names.get(role, "dialogBtn"))
        button.setAutoDefault(False)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(lambda: self._finish(button))
        self._buttons.addWidget(button)
        return button

    def _finish(self, button: QPushButton):
        self._clicked = button
        self.accept()

    def setDefaultButton(self, button: QPushButton):
        self._default = button

    def clickedButton(self) -> QPushButton | None:
        return self._clicked

    def exec(self) -> int:
        if self._buttons.count() == 0:
            self.setDefaultButton(self.addButton("확인", self.ActionRole))
        return super().exec()

    def showEvent(self, event):
        height = self.layout().totalHeightForWidth(self.width())
        if height > 0:
            self.setFixedHeight(height)
        if self._default is not None:
            self._by_keyboard = True
            self._default.setFocus()
        super().showEvent(event)

    def keyPressEvent(self, event):
        focused = self.focusWidget()
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and isinstance(focused, QPushButton):
            focused.click()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        handle = self.windowHandle()
        if event.button() == Qt.LeftButton and handle is not None:
            handle.startSystemMove()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.SHADOW
        card = QRectF(self.rect()).adjusted(s, s, -s, -s)
        p.setPen(Qt.NoPen)
        shade = QColor("#000000")
        shade.setAlpha(6)
        p.setBrush(shade)
        for i in range(s - 4, 0, -2):
            p.drawRoundedRect(card.adjusted(-i, -i + 4, i, i + 3), 24 + i, 24 + i)
        p.setBrush(QColor(self.ui_theme.bg))
        p.setPen(QPen(QColor(self.ui_theme.line), 1.0))
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), 24, 24)
        p.end()
