"""2단계 실기 시험 창 자체의 회귀 시험.

실제 OS 입력은 보내지 않고 Qt offscreen 위젯에만 합성 이벤트를 전달한다.
"""
import json

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QInputMethodEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from tools.phase2_input_test_window import InputStateMonitor, InputTestWindow


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def make_test_window(tmp_path, qapp):
    path = tmp_path / "input-events.jsonl"
    win = InputTestWindow(path, always_on_top=False, start_state_monitor=False)
    win.show()
    qapp.processEvents()
    return win, path


def close_test_window(win, qapp):
    win.close()
    qapp.processEvents()


def test_phase2_harness_records_mouse_click_types_positions_and_times(tmp_path, qapp):
    win, path = make_test_window(tmp_path, qapp)
    try:
        area = win.target_area
        QTest.mouseClick(area, Qt.LeftButton, Qt.NoModifier, QPoint(120, 130))
        QTest.mouseClick(area, Qt.RightButton, Qt.NoModifier, QPoint(122, 132))
        QTest.mousePress(area, Qt.LeftButton, Qt.NoModifier, QPoint(125, 135))
        QTest.mouseDClick(area, Qt.LeftButton, Qt.NoModifier, QPoint(125, 135))
        QTest.mouseRelease(area, Qt.LeftButton, Qt.NoModifier, QPoint(125, 135))
        qapp.processEvents()

        rows = read_jsonl(path)
        types = [row["type"] for row in rows]
        assert "session_start" in types
        session = rows[0]
        assert "screens" in session
        assert session["screens"]
        assert types.count("mouse_press") >= 3
        assert types.count("mouse_release") >= 3
        assert "mouse_double_click" in types

        first_press = next(row for row in rows if row["type"] == "mouse_press")
        assert first_press["button"] == "left"
        assert first_press["local"] == [120.0, 130.0]
        assert "global" in first_press
        assert isinstance(first_press["mono"], float)
        assert "wall" in first_press

        right_press = next(row for row in rows if row["type"] == "mouse_press" and row["button"] == "right")
        assert right_press["local"] == [122.0, 132.0]
        double_click = next(row for row in rows if row["type"] == "mouse_double_click")
        assert double_click["button"] == "left"
    finally:
        close_test_window(win, qapp)

    rows = read_jsonl(path)
    assert rows[-1]["type"] == "session_end"


def test_phase2_harness_records_drag_wheel_keyboard_and_korean_ime(tmp_path, qapp):
    win, path = make_test_window(tmp_path, qapp)
    try:
        area = win.target_area
        QTest.mousePress(area, Qt.LeftButton, Qt.NoModifier, QPoint(100, 100))
        QTest.mouseMove(area, QPoint(150, 140))
        QTest.mouseMove(area, QPoint(200, 180))
        QTest.mouseRelease(area, Qt.LeftButton, Qt.NoModifier, QPoint(200, 180))
        qapp.processEvents()

        wheel = QWheelEvent(
            QPointF(200, 180),
            QPointF(200, 180),
            QPoint(0, 0),
            QPoint(0, -120),
            Qt.NoButton,
            Qt.NoModifier,
            Qt.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(area, wheel)

        QTest.keyClick(area, Qt.Key_A)
        ime = QInputMethodEvent("", [])
        ime.setCommitString("한글", 0, 0)
        QApplication.sendEvent(area, ime)
        qapp.processEvents()

        rows = read_jsonl(path)
        types = [row["type"] for row in rows]
        assert "mouse_move" in types
        assert "wheel" in types
        assert "key_press" in types
        assert "key_release" in types
        assert "ime" in types

        moves = [row for row in rows if row["type"] == "mouse_move"]
        assert moves[-1]["buttons"] == ["left"]
        assert moves[-1]["local"][0] >= 150
        wheel_row = next(row for row in rows if row["type"] == "wheel")
        assert wheel_row["angle_delta"] == [0, -120]
        key_row = next(row for row in rows if row["type"] == "key_press")
        assert key_row["text"].lower() == "a"
        ime_row = next(row for row in rows if row["type"] == "ime")
        assert ime_row["commit"] == "한글"
    finally:
        close_test_window(win, qapp)


def test_phase2_harness_rotate_log_starts_unique_new_file(tmp_path, qapp):
    win, path = make_test_window(tmp_path, qapp)
    try:
        win.rotate_log()
        qapp.processEvents()
        new_path = win.recorder.path
        assert new_path != path
        assert new_path.exists()
        assert path.exists()
        old_rows = read_jsonl(path)
        new_rows = read_jsonl(new_path)
        assert old_rows[-1]["type"] == "session_end"
        assert old_rows[-1]["reason"] == "rotate_log"
        assert new_rows[0]["type"] == "session_start"
    finally:
        close_test_window(win, qapp)


def test_phase2_harness_is_receive_only_and_has_no_global_hook_dependency():
    import tools.phase2_input_test_window as harness

    source = open(harness.__file__, encoding="utf-8").read()
    assert "pynput" not in source
    assert "mouse.Controller" not in source
    assert "keyboard.Listener" not in source
    assert "SetWindowsHook" not in source


def test_phase2_state_monitor_uses_windows_function_key_codes():
    codes = {name: vk for vk, name in InputStateMonitor.WATCHED_KEYS}
    # Windows 가상 키 번호: F1 = 0x70
    assert {name: codes[name] - 0x6F for name in ("F8", "F9", "F10")} == {"F8": 8, "F9": 9, "F10": 10}
