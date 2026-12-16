"""2단계 실기 입력 시험용 표적 창.

이 도구는 입력을 만들지 않는다. 창 안으로 들어온 마우스·키보드·IME 이벤트만
시각과 좌표와 함께 JSONL로 기록하고, Windows에서는 GetAsyncKeyState로 눌린
버튼/키가 남았는지 조회만 한다. 전역 후크는 등록하지 않는다.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

BUTTON_NAMES = {
    Qt.LeftButton: "left",
    Qt.RightButton: "right",
    Qt.MiddleButton: "middle",
    Qt.BackButton: "back",
    Qt.ForwardButton: "forward",
}

MODIFIER_NAMES = (
    (Qt.ShiftModifier, "shift"),
    (Qt.ControlModifier, "ctrl"),
    (Qt.AltModifier, "alt"),
    (Qt.MetaModifier, "meta"),
)


def _enum_value(value) -> int:
    raw = getattr(value, "value", None)
    return int(raw if raw is not None else value)


def _button_name(button) -> str:
    if button in BUTTON_NAMES:
        return BUTTON_NAMES[button]
    return f"button_{_enum_value(button)}"


def _buttons_names(buttons) -> list[str]:
    names = []
    for button, name in BUTTON_NAMES.items():
        if buttons & button:
            names.append(name)
    return names


def _modifier_names(modifiers) -> list[str]:
    return [name for modifier, name in MODIFIER_NAMES if modifiers & modifier]


def _point_pair(pos: QPointF) -> list[float]:
    return [round(float(pos.x()), 2), round(float(pos.y()), 2)]


class EventRecorder:
    """JSONL 시험 기록기. 파일은 UTF-8 LF로 쓰고 매 행 바로 flush 한다."""

    def __init__(self, path: str | os.PathLike[str]):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("a", encoding="utf-8", newline="\n")
        self.seq = 0
        self.closed = False

    def record(self, event_type: str, **payload) -> dict:
        if self.closed:
            raise RuntimeError("기록 파일이 이미 닫혔습니다")
        self.seq += 1
        row = {
            "seq": self.seq,
            "type": event_type,
            "mono": time.perf_counter(),
            "wall": datetime.now().isoformat(timespec="milliseconds"),
            **payload,
        }
        self._fh.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        self._fh.flush()
        return row

    def close(self):
        if not self.closed:
            self.closed = True
            self._fh.close()


class TargetArea(QWidget):
    """마우스·키보드·IME를 받는 표적 영역."""

    def __init__(
        self,
        recorder: EventRecorder,
        line_callback: Callable[[str], None] | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.recorder = recorder
        self.line_callback = line_callback
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_InputMethodEnabled, True)
        self.setContextMenuPolicy(Qt.NoContextMenu)
        self.setMinimumSize(700, 500)
        self._last_move_mono = 0.0
        self._last_click_mono = 0.0
        self._last_click_local: QPointF | None = None
        self._cursor_inside = False

    def _line(self, text: str):
        if self.line_callback is not None:
            self.line_callback(text)

    def _common_mouse_payload(self, event) -> dict:
        return {
            "local": _point_pair(event.position()),
            "global": _point_pair(event.globalPosition()),
            "buttons": _buttons_names(event.buttons()),
            "modifiers": _modifier_names(event.modifiers()),
        }

    def _record_mouse(self, event_type: str, event, **extra):
        payload = self._common_mouse_payload(event)
        payload.update(extra)
        row = self.recorder.record(event_type, **payload)
        self._line(
            f"#{row['seq']} {event_type} local={payload['local']} global={payload['global']} "
            f"button={payload.get('button', '-')} buttons={','.join(payload['buttons']) or '-'}"
        )

    def mousePressEvent(self, event):
        self.setFocus(Qt.MouseFocusReason)
        self._last_click_mono = time.perf_counter()
        self._last_click_local = event.position()
        self._record_mouse("mouse_press", event, button=_button_name(event.button()))
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        self._record_mouse("mouse_release", event, button=_button_name(event.button()))
        event.accept()

    def mouseDoubleClickEvent(self, event):
        self._last_click_mono = time.perf_counter()
        self._last_click_local = event.position()
        self._record_mouse("mouse_double_click", event, button=_button_name(event.button()))
        self.update()
        event.accept()

    def mouseMoveEvent(self, event):
        now = time.perf_counter()
        # 드래그 궤적은 남기되 빠른 이동이 파일을 무한정 부풀리지 않도록 5ms 간격으로 제한한다.
        if now - self._last_move_mono >= 0.005:
            self._last_move_mono = now
            self._record_mouse("mouse_move", event)
        event.accept()

    def wheelEvent(self, event):
        payload = self._common_mouse_payload(event)
        payload.update(
            {
                "angle_delta": [event.angleDelta().x(), event.angleDelta().y()],
                "pixel_delta": [event.pixelDelta().x(), event.pixelDelta().y()],
                "phase": _enum_value(event.phase()),
                "inverted": bool(event.inverted()),
            }
        )
        row = self.recorder.record("wheel", **payload)
        self._line(
            f"#{row['seq']} wheel local={payload['local']} angle={payload['angle_delta']} pixel={payload['pixel_delta']}"
        )
        event.accept()

    def keyPressEvent(self, event):
        payload = {
            "key": int(event.key()),
            "key_name": event.text() if event.text() else Qt.Key(event.key()).name,
            "text": event.text(),
            "autorepeat": bool(event.isAutoRepeat()),
            "modifiers": _modifier_names(event.modifiers()),
        }
        row = self.recorder.record("key_press", **payload)
        self._line(f"#{row['seq']} key_press key={payload['key']} text={payload['text']!r}")
        event.accept()

    def keyReleaseEvent(self, event):
        payload = {
            "key": int(event.key()),
            "key_name": event.text() if event.text() else Qt.Key(event.key()).name,
            "text": event.text(),
            "autorepeat": bool(event.isAutoRepeat()),
            "modifiers": _modifier_names(event.modifiers()),
        }
        row = self.recorder.record("key_release", **payload)
        self._line(f"#{row['seq']} key_release key={payload['key']} text={payload['text']!r}")
        event.accept()

    def inputMethodEvent(self, event):
        payload = {
            "commit": event.commitString(),
            "preedit": event.preeditString(),
            "replacement_start": event.replacementStart(),
            "replacement_length": event.replacementLength(),
        }
        row = self.recorder.record("ime", **payload)
        self._line(f"#{row['seq']} ime commit={payload['commit']!r} preedit={payload['preedit']!r}")
        event.accept()

    def enterEvent(self, event):
        self._cursor_inside = True
        global_pos = self.mapToGlobal(self.rect().center())
        row = self.recorder.record("target_enter", center_global=[global_pos.x(), global_pos.y()])
        self._line(f"#{row['seq']} target_enter")
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._cursor_inside = False
        row = self.recorder.record("target_leave")
        self._line(f"#{row['seq']} target_leave")
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f8fafc"))

        # 50px 격자: 시험 중 좌표를 눈으로 읽기 쉽게 한다.
        grid_pen = QPen(QColor("#dbe3ea"), 1)
        major_pen = QPen(QColor("#b8c4ce"), 1)
        for x in range(0, self.width() + 1, 50):
            painter.setPen(major_pen if x % 100 == 0 else grid_pen)
            painter.drawLine(x, 0, x, self.height())
            if x % 100 == 0:
                painter.setPen(QColor("#64748b"))
                painter.drawText(x + 4, 14, str(x))
        for y in range(0, self.height() + 1, 50):
            painter.setPen(major_pen if y % 100 == 0 else grid_pen)
            painter.drawLine(0, y, self.width(), y)
            if y % 100 == 0:
                painter.setPen(QColor("#64748b"))
                painter.drawText(4, y + 14, str(y))

        center = self.rect().center()
        painter.setPen(QPen(QColor("#dc2626"), 3))
        painter.drawLine(center.x() - 22, center.y(), center.x() + 22, center.y())
        painter.drawLine(center.x(), center.y() - 22, center.x(), center.y() + 22)
        painter.drawEllipse(center, 12, 12)
        painter.setPen(QPen(QColor("#dc2626"), 1))
        painter.drawEllipse(center, 34, 34)

        label_rect = QRect(center.x() + 42, center.y() - 18, 300, 36)
        painter.setPen(QColor("#7f1d1d"))
        font = QFont(self.font())
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(label_rect, Qt.AlignLeft | Qt.AlignVCenter, "고정 좌표는 이 십자 안에 두세요")

        # 최근 클릭은 500ms 동안 주황색 원으로 표시한다.
        if self._last_click_local is not None and time.perf_counter() - self._last_click_mono <= 0.5:
            painter.setPen(QPen(QColor("#f97316"), 4))
            painter.drawEllipse(self._last_click_local, 18, 18)

        painter.setPen(QPen(QColor("#dc2626" if not self._cursor_inside else "#16a34a"), 5))
        painter.drawRect(self.rect().adjusted(2, 2, -3, -3))
        painter.end()


class InputStateMonitor:
    """Windows GetAsyncKeyState 기반 눌림 상태 조회기. 입력을 만들거나 후크하지 않는다."""

    WATCHED_KEYS = (
        (0x01, "mouse_left"),
        (0x02, "mouse_right"),
        (0x04, "mouse_middle"),
        (0x10, "shift"),
        (0x11, "ctrl"),
        (0x12, "alt"),
        (0x78, "F8"),
        (0x79, "F9"),
        (0x7A, "F10"),
    )

    def __init__(self):
        self.available = os.name == "nt"
        self._user32 = ctypes.windll.user32 if self.available else None
        self._last_pressed: tuple[str, ...] = ()

    def pressed(self) -> list[str]:
        if not self.available:
            return []
        pressed = []
        for vk, name in self.WATCHED_KEYS:
            try:
                if self._user32.GetAsyncKeyState(vk) & 0x8000:
                    pressed.append(name)
            except Exception:
                continue
        return pressed

    def poll(self) -> tuple[list[str], bool]:
        current = self.pressed()
        current_key = tuple(current)
        changed = current_key != self._last_pressed
        self._last_pressed = current_key
        return current, changed


def _screen_snapshot() -> list[dict]:
    """배율·모니터 해석을 위한 화면 정보. 조회만 하고 입력이나 창 상태를 바꾸지 않는다."""
    app = QGuiApplication.instance()
    if app is None:
        return []
    rows = []
    for screen in QGuiApplication.screens():
        geom = screen.geometry()
        avail = screen.availableGeometry()
        rows.append(
            {
                "name": screen.name(),
                "geometry": [geom.x(), geom.y(), geom.width(), geom.height()],
                "available": [avail.x(), avail.y(), avail.width(), avail.height()],
                "device_pixel_ratio": round(float(screen.devicePixelRatio()), 4),
                "logical_dpi": round(float(screen.logicalDotsPerInch()), 2),
                "physical_dpi": round(float(screen.physicalDotsPerInch()), 2),
            }
        )
    return rows


class InputTestWindow(QMainWindow):
    def __init__(
        self,
        output_path: str | os.PathLike[str],
        *,
        always_on_top: bool = True,
        start_state_monitor: bool = True,
    ):
        super().__init__()
        self.setWindowTitle("싹싹김치 매크로 2단계 입력 시험 창")
        if always_on_top:
            self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.recorder = EventRecorder(output_path)
        self._closed = False
        self._event_lines = 0

        self.recorder.record(
            "session_start",
            pid=os.getpid(),
            output=str(self.recorder.path),
            screens=_screen_snapshot(),
            note="이 창은 입력을 생성하지 않고 창 안 이벤트만 기록합니다.",
        )

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        title = QLabel("2단계 입력 시험 창 — 입력은 이 창 안에서만 받으세요")
        title.setTextFormat(Qt.PlainText)
        title_font = QFont(title.font())
        title_font.setPointSize(13)
        title_font.setBold(True)
        title.setFont(title_font)
        root.addWidget(title)

        guide = QLabel(
            "1) 매크로 앱에서 F8로 고정할 때는 표적 영역 중앙의 빨간 십자 위에 커서를 두세요. "
            "2) 고정 좌표 반복 시험은 이 십자 안 좌표만 사용하세요. 시작/정지하러 잠시 나가는 target_leave는 정상입니다. "
            "3) 현재 커서 위치를 누르는 시험에서는 실행 중 커서가 표적 밖으로 나가면 무효입니다. "
            "4) 비상 시에는 매크로 앱의 F10 또는 비상 정지 버튼을 사용하세요."
        )
        guide.setWordWrap(True)
        guide.setTextFormat(Qt.PlainText)
        root.addWidget(guide)

        splitter = QSplitter(Qt.Horizontal)
        self.target_area = TargetArea(self.recorder, self._append_event_line)
        splitter.addWidget(self.target_area)

        side = QFrame()
        side.setFrameShape(QFrame.StyledPanel)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(10, 10, 10, 10)
        side_layout.setSpacing(8)

        self.path_lbl = QLabel(f"기록 파일: {self.recorder.path}")
        self.path_lbl.setWordWrap(True)
        self.path_lbl.setTextFormat(Qt.PlainText)
        side_layout.addWidget(self.path_lbl)

        self.state_lbl = QLabel()
        self.state_lbl.setTextFormat(Qt.PlainText)
        self.state_lbl.setWordWrap(True)
        side_layout.addWidget(self.state_lbl)

        self.count_lbl = QLabel("기록 1건")
        self.count_lbl.setTextFormat(Qt.PlainText)
        side_layout.addWidget(self.count_lbl)

        self.on_top_cb = QCheckBox("시험 창을 항상 위에 둠")
        self.on_top_cb.setChecked(always_on_top)
        self.on_top_cb.toggled.connect(self._set_always_on_top)
        side_layout.addWidget(self.on_top_cb)

        rotate_btn = QPushButton("새 기록 파일 시작")
        rotate_btn.clicked.connect(self.rotate_log)
        side_layout.addWidget(rotate_btn)

        clear_view_btn = QPushButton("화면 로그만 비우기")
        clear_view_btn.clicked.connect(self.log_view_clear)
        side_layout.addWidget(clear_view_btn)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.document().setMaximumBlockCount(800)
        side_layout.addWidget(self.log_view, 1)

        splitter.addWidget(side)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)
        self.setCentralWidget(central)
        self.resize(1120, 720)

        self.input_monitor = InputStateMonitor()
        self.state_timer = QTimer(self)
        self.state_timer.timeout.connect(self._poll_input_state)
        if start_state_monitor:
            self.state_timer.start(100)
            self._poll_input_state()
        else:
            self.state_lbl.setText("눌림 상태 자동 조회는 꺼져 있습니다.")

    def _append_event_line(self, text: str):
        self.log_view.appendPlainText(text)
        self._event_lines += 1
        self.count_lbl.setText(f"기록 {self.recorder.seq}건")

    def _poll_input_state(self):
        pressed, changed = self.input_monitor.poll()
        if not self.input_monitor.available:
            self.state_lbl.setText("이 플랫폼에서는 눌림 상태 자동 조회를 지원하지 않습니다.")
            return
        if pressed:
            self.state_lbl.setText("눌림 감지: " + ", ".join(pressed))
            self.state_lbl.setStyleSheet("color:#b91c1c;font-weight:700;")
        else:
            self.state_lbl.setText("눌린 마우스 버튼/감시 키 없음")
            self.state_lbl.setStyleSheet("color:#15803d;font-weight:700;")
        if changed:
            row = self.recorder.record("input_state", pressed=pressed)
            self._append_event_line(f"#{row['seq']} input_state pressed={','.join(pressed) or '-'}")

    def _set_always_on_top(self, checked: bool):
        self.setWindowFlag(Qt.WindowStaysOnTopHint, checked)
        # Qt는 window flag 변경 후 다시 show 해야 한다. 시험 중 사용자가 누른 선택이므로 여기서만 적용한다.
        self.show()

    def rotate_log(self):
        old_path = self.recorder.path
        self.recorder.record("session_end", reason="rotate_log")
        self.recorder.close()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        new_path = old_path.with_name(f"{old_path.stem}-{stamp}{old_path.suffix}")
        self.recorder = EventRecorder(new_path)
        self.target_area.recorder = self.recorder
        self.recorder.record(
            "session_start",
            pid=os.getpid(),
            output=str(new_path),
            rotated_from=str(old_path),
            screens=_screen_snapshot(),
        )
        self.path_lbl.setText(f"기록 파일: {new_path}")
        self._append_event_line(f"새 기록 파일: {new_path}")

    def log_view_clear(self):
        self.log_view.clear()
        self._append_event_line("화면 로그만 비웠습니다. 파일 기록은 계속됩니다.")

    def closeEvent(self, event):
        if not self._closed:
            self._closed = True
            try:
                self.recorder.record("session_end", reason="close")
            except Exception:
                pass
            self.recorder.close()
        super().closeEvent(event)


def default_output_path() -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    root = Path(__file__).resolve().parent.parent / "test-artifacts" / "phase2"
    return root / f"input-events-{stamp}.jsonl"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="싹싹김치 매크로 2단계 입력 시험 창")
    parser.add_argument("--output", type=Path, default=default_output_path(), help="JSONL 기록 파일 경로")
    parser.add_argument("--no-on-top", action="store_true", help="항상 위에 두기를 끈다")
    args = parser.parse_args(argv)

    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = InputTestWindow(args.output, always_on_top=not args.no_on_top)
    window.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
