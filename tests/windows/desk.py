"""실제 Windows 바탕 화면에서 앱을 다루는 도구 모음 (표준 라이브러리만 쓴다).

- target: 받은 마우스·키 이벤트를 시각과 함께 적는 시험 창 (이 파일을 직접 실행)
- 실제 키·마우스 입력은 SendInput 으로 보낸다.
- 앱은 작업 개체에 묶어 두어, 이 스크립트가 어떻게 끝나든 앱도 함께 끝난다.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes as w
from pathlib import Path

HERE = Path(__file__).resolve().parent
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
ENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.restype = w.HWND
user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [
    w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, ctypes.c_void_p]
user32.EnumWindows.argtypes = [ENUMPROC, w.LPARAM]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.SetForegroundWindow.argtypes = [w.HWND]
user32.GetForegroundWindow.restype = w.HWND
user32.LoadCursorW.restype = w.HANDLE
user32.LoadCursorW.argtypes = [w.HINSTANCE, ctypes.c_void_p]
kernel32.GetModuleHandleW.restype = w.HMODULE
kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.CreateJobObjectW.restype = w.HANDLE
kernel32.CreateJobObjectW.argtypes = [w.LPVOID, w.LPCWSTR]
kernel32.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
kernel32.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]

F8, F9, F10 = 0x77, 0x78, 0x79
VK_BUTTONS = {"left": 1, "right": 2, "middle": 4}
APP_TITLE = "싹싹매크로"


def wall() -> float:
    """컴퓨터 시계를 1µs 아래로 읽는다 (time.time 은 최대 15.6ms 늦게 바뀐다)."""
    ft = w.FILETIME()
    kernel32.GetSystemTimePreciseAsFileTime(ctypes.byref(ft))
    return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7 - 11644473600


# ─── 시험 창 ───
MESSAGES = {
    0x0201: ("down", "left"), 0x0202: ("up", "left"), 0x0203: ("dbl", "left"),
    0x0204: ("down", "right"), 0x0205: ("up", "right"), 0x0206: ("dbl", "right"),
    0x0207: ("down", "middle"), 0x0208: ("up", "middle"), 0x0209: ("dbl", "middle"),
    0x0100: ("keydown", ""), 0x0101: ("keyup", ""), 0x0104: ("keydown", ""), 0x0105: ("keyup", ""),
}


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", WNDPROC), ("a", ctypes.c_int), ("b", ctypes.c_int),
                ("inst", w.HINSTANCE), ("icon", w.HICON), ("cursor", w.HANDLE), ("brush", w.HBRUSH),
                ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


def run_target(path: str, x: int, y: int, cx: int, cy: int) -> None:
    out = open(path, "a", encoding="utf-8", newline="\n")

    def write(**row):
        out.write(json.dumps(row) + "\n")
        out.flush()

    def proc(hwnd, msg, wp, lp):
        if msg in MESSAGES:
            t, now = time.perf_counter(), wall()
            kind, button = MESSAGES[msg]
            if button:
                pt = w.POINT(ctypes.c_short(lp & 0xFFFF).value, ctypes.c_short((lp >> 16) & 0xFFFF).value)
                user32.ClientToScreen(w.HWND(hwnd), ctypes.byref(pt))
                write(k=kind, b=button, x=pt.x, y=pt.y, t=t, wall=now)
            else:
                write(k=kind, vk=int(wp), t=t, wall=now)
            return 0
        if msg == 0x0002:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    callback = WNDPROC(proc)
    inst = kernel32.GetModuleHandleW(None)
    cls = WNDCLASS(0x0008, callback, 0, 0, inst, None, user32.LoadCursorW(None, ctypes.c_void_p(32512)), 6, None,
                   "MacroCheckTarget")
    if not user32.RegisterClassW(ctypes.byref(cls)):
        raise ctypes.WinError(ctypes.get_last_error())
    # 늘 위에 있는 테두리 없는 창: 클릭을 다른 창이 가로채지 않는다.
    hwnd = user32.CreateWindowExW(0x8, "MacroCheckTarget", "입력 기록 창", 0x90000000, x, y, cx, cy, None, None, inst, None)
    user32.SetForegroundWindow(hwnd)
    write(k="ready", hwnd=int(hwnd))
    msg = w.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.DispatchMessageW(ctypes.byref(msg))


class Target:
    def __init__(self, folder: Path, rect):
        self.path = folder / f"입력 {time.time_ns()}.jsonl"
        self.path.touch()
        self.rect = rect
        self.proc = subprocess.Popen([sys.executable, str(HERE / "desk.py"), str(self.path), *map(str, rect)])
        self._pos, self.events = 0, []
        end = time.time() + 15
        while time.time() < end and not any(e["k"] == "ready" for e in self.read()):
            time.sleep(0.05)
        self.hwnd = next(e["hwnd"] for e in self.events if e["k"] == "ready")

    def read(self) -> list[dict]:
        with self.path.open("rb") as f:
            f.seek(self._pos)
            data = f.read()
        cut = data.rfind(b"\n") + 1
        self._pos += cut
        self.events += [json.loads(line) for line in data[:cut].splitlines()]
        return self.events

    def clear(self):
        self.read()
        self.events = []

    def presses(self, button=None) -> list[dict]:
        return [e for e in self.read() if e["k"] in ("down", "dbl") and (button is None or e["b"] == button)]

    def releases(self) -> list[dict]:
        return [e for e in self.read() if e["k"] == "up"]

    def wait_presses(self, count: int, timeout: float) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            if len(self.presses()) >= count:
                return True
            time.sleep(0.01)
        return False

    def focus(self):
        user32.SetForegroundWindow(self.hwnd)

    def close(self):
        user32.PostMessageW(self.hwnd, 0x0010, 0, 0)
        try:
            self.proc.wait(3)
        except subprocess.TimeoutExpired:
            self.proc.kill()


# ─── 실제 입력 ───
class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                ("extra", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _U)]


def _send(item: INPUT):
    if user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(INPUT)) != 1:
        raise ctypes.WinError(ctypes.get_last_error())


def key(vk: int, up: bool = False):
    item = INPUT(type=1)
    extended = 1 if vk in (0x24, 0x23, 0x25, 0x26, 0x27, 0x28, 0x2E) else 0
    item.u.ki = KEYBDINPUT(vk, user32.MapVirtualKeyW(vk, 0), extended | (2 if up else 0), 0, 0)
    _send(item)


def tap(vk: int, hold: float = 0.03) -> float:
    t = time.perf_counter()
    key(vk)
    time.sleep(hold)
    key(vk, up=True)
    return t


def type_digits(text: str):
    for ch in text:
        tap(ord(ch), 0.01)
        time.sleep(0.02)


def select_all():
    key(0x11)
    tap(0x41, 0.01)
    key(0x11, up=True)


def move(x: int, y: int):
    sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    item = INPUT(type=0)
    item.u.mi = MOUSEINPUT((x * 65536 + 32768) // sw, (y * 65536 + 32768) // sh, 0, 0x8001, 0, 0)
    _send(item)


def cursor() -> tuple[int, int]:
    pt = w.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def mouse_click(x: int, y: int):
    move(x, y)
    time.sleep(0.05)
    for flag in (0x0002, 0x0004):
        item = INPUT(type=0)
        item.u.mi = MOUSEINPUT(0, 0, 0, flag, 0, 0)
        _send(item)
        time.sleep(0.03)


def held_buttons() -> list[str]:
    return [name for name, vk in VK_BUTTONS.items() if user32.GetAsyncKeyState(vk) & 0x8000]


def release_all():
    for name, flag in (("left", 0x0004), ("right", 0x0010)):
        if name in held_buttons():
            item = INPUT(type=0)
            item.u.mi = MOUSEINPUT(0, 0, 0, flag, 0, 0)
            _send(item)


def set_resolution(cx: int, cy: int) -> tuple[int, int]:
    mode = (ctypes.c_byte * 220)()
    ctypes.memmove(ctypes.addressof(mode) + 68, (220).to_bytes(2, "little"), 2)
    for offset, value in ((72, 0x80000 | 0x100000), (172, cx), (176, cy)):
        ctypes.memmove(ctypes.addressof(mode) + offset, value.to_bytes(4, "little"), 4)
    user32.ChangeDisplaySettingsW(ctypes.byref(mode), 0)
    time.sleep(1.5)
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


# ─── 창 ───
def windows_of(pid: int | None = None, title: str | None = None) -> list[dict]:
    found = []

    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            owner = w.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            text = ctypes.create_unicode_buffer(300)
            user32.GetWindowTextW(hwnd, text, 300)
            if (pid is None or owner.value == pid) and (title is None or text.value == title):
                r = w.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                found.append({"hwnd": hwnd, "pid": owner.value, "title": text.value,
                              "rect": (r.left, r.top, r.right, r.bottom)})
        return True

    user32.EnumWindows(ENUMPROC(each), 0)
    return found


def responds(hwnd: int) -> bool:
    return bool(user32.SendMessageTimeoutW(hwnd, 0, 0, 0, 2, 3000, None))


class Screen:
    """창 안의 글과 단추를 화면 읽기 기능(UI Automation)으로 읽는다."""

    def __init__(self):
        self.proc = subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "uia_dump.ps1")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8")
        assert self.proc.stdout.readline().strip() == "ready"

    def dump(self, hwnd: int) -> list[dict]:
        self.proc.stdin.write(f"{int(hwnd)}\n")
        self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline())

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(5)


def text_of(items: list[dict]) -> str:
    return "\n".join(f"{i['name']} {i.get('value', '')}" for i in items)


def pick(items: list[dict], name: str, kind: str | None = None) -> dict:
    hits = [i for i in items if name in i["name"] and (kind is None or i["type"] == kind)]
    if not hits:
        raise LookupError(f"화면에 '{name}' 이(가) 없음: {[(i['type'], i['name']) for i in items]}")
    return hits[0]


def center(item: dict) -> tuple[int, int]:
    left, top, right, bottom = item["rect"]
    return (left + right) // 2, (top + bottom) // 2


# ─── 앱 ───
_job = None


def _bind_to_me(proc: subprocess.Popen):
    """이 스크립트가 끝나면 앱도 끝나도록 작업 개체(KILL_ON_JOB_CLOSE)에 묶는다."""
    global _job
    if _job is None:
        _job = kernel32.CreateJobObjectW(None, None)
        info = (ctypes.c_byte * 144)()
        ctypes.memmove(ctypes.addressof(info) + 16, (0x2000).to_bytes(4, "little"), 4)
        if not kernel32.SetInformationJobObject(_job, 9, ctypes.byref(info), 144):
            raise ctypes.WinError(ctypes.get_last_error())
    if not kernel32.AssignProcessToJobObject(_job, int(proc._handle)):
        raise ctypes.WinError(ctypes.get_last_error())


class App:
    def __init__(self, command: list[str], folder: Path, settings: dict | None = None, deadline: float = 60,
                 cwd: str | None = None):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.settings_path = folder / "settings.json"
        self.log_path = folder / "macro_log.txt"
        if settings is not None:
            self.settings_path.write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "SSAK_MACRO_CONFIG_DIR": str(folder), "SSAK_MACRO_LOG_DIR": str(folder)}
        self.env = env
        self.started = time.time()
        self.proc = subprocess.Popen(command, env=env, cwd=cwd)
        _bind_to_me(self.proc)
        # 시험이 어디서 멈춰도 클릭이 계속되지 않게 하는 마지막 안전장치.
        self._watchdog = threading.Timer(deadline, self.kill)
        self._watchdog.daemon = True
        self._watchdog.start()
        end = time.time() + 40
        while time.time() < end and not self.main_window(check=False):
            if self.proc.poll() is not None:
                raise RuntimeError(f"앱이 바로 끝남 (코드 {self.proc.returncode})")
            time.sleep(0.05)
        self.window = self.main_window()
        self.window_after = time.time() - self.started
        time.sleep(1.0)  # 키보드 후크가 붙을 시간

    def main_window(self, check=True) -> dict | None:
        found = windows_of(self.proc.pid, APP_TITLE)
        if not found and check:
            raise RuntimeError(f"앱 창이 없음: {windows_of(self.proc.pid)}")
        return found[0] if found else None

    def log(self) -> str:
        return self.log_path.read_text(encoding="utf-8") if self.log_path.exists() else ""

    def saved(self) -> dict:
        return json.loads(self.settings_path.read_text(encoding="utf-8"))

    def ask_close(self):
        user32.PostMessageW(self.window["hwnd"], 0x0010, 0, 0)

    def close(self, timeout: float = 8) -> int | None:
        self.ask_close()
        try:
            return self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            return None

    def kill(self):
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(5)
        self._watchdog.cancel()


if __name__ == "__main__":
    run_target(sys.argv[1], *map(int, sys.argv[2:6]))
