"""설치 파일을 조용히 설치 → 실행 → 닫기 → 다시 실행 → 덮어 설치 → 제거 → 다시 설치까지 실제로 해 본다.

사용: python check_install.py <Setup.exe> [--leave-installed]
"""
import os
import subprocess
import sys
import time
import winreg
from pathlib import Path

import desk

LOCAL = Path(os.environ["LOCALAPPDATA"])
APP_DIR = LOCAL / "Programs" / "SsakSsakMacro"
EXE = APP_DIR / "SsakSsakMacro.exe"
DATA = LOCAL / "SsakSsakMacro"
MENU = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/싹싹매크로.lnk"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{D3A7B2E4-6C1F-4E9A-B5D2-8A4F1C7E2B90}_is1"
failed = 0


def check(name: str, ok: bool, detail: object = ""):
    global failed
    failed += not ok
    print(f"RESULT|{'PASS' if ok else 'FAIL'}|설치|{name}|{detail}", flush=True)


def run(command: list[str], timeout: float = 240) -> int:
    proc = subprocess.Popen(command)
    try:
        return proc.wait(timeout)
    except subprocess.TimeoutExpired:
        screen = desk.Screen()
        for window in desk.windows_of():
            print("막힌 창:", window["title"], desk.text_of(screen.dump(window["hwnd"]))[:800])
        proc.kill()
        return -1


def registered() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            return winreg.QueryValueEx(k, "DisplayVersion")[0]
    except FileNotFoundError:
        return ""


def install(setup: str, label: str):
    log = Path(os.environ["RUNNER_TEMP"]) / "macro-setup.log"
    code = run([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", f"/LOG={log}"])
    files = sum(p.is_file() for p in APP_DIR.rglob("*")) if APP_DIR.exists() else 0
    ok = code == 0 and EXE.exists() and bool(registered()) and MENU.exists()
    check(label, ok, f"종료 코드 {code}, 파일 {files}개, 등록 버전 {registered()!r}, 시작 메뉴 {MENU.exists()}")
    built = Path(setup).parent / "SsakSsakMacro" / "SsakSsakMacro.exe"
    if built.exists():
        check(f"{label}: 이번에 만든 실행 파일로 바뀜", EXE.exists() and EXE.read_bytes() == built.read_bytes())
    if not ok and log.exists():
        print("\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]))


def start(label: str, seconds: float):
    app = desk.App([str(EXE)], DATA, deadline=seconds + 60)
    try:
        time.sleep(seconds)
        titles = [x["title"] for x in desk.windows_of(app.proc.pid)]
        ok = app.proc.poll() is None and titles == [desk.APP_TITLE] and desk.responds(app.window["hwnd"])
        bad = [line for line in app.log().splitlines() if "[ERROR]" in line or "[CRITICAL]" in line]
        check(label, ok and not bad, f"창까지 {app.window_after:.1f}초, {seconds:g}초 뒤 창 {titles}, 오류 기록 {bad}")
        code = app.close()
        check(f"{label} 후 닫기", code == 0, f"종료 코드 {code}")
    finally:
        app.kill()


def main():
    setup = sys.argv[1]
    install(setup, "처음 설치")
    start("설치한 앱 실행", 20)
    if "--leave-installed" not in sys.argv:
        start("다시 실행", 3)
        (DATA / "표시.txt").write_text("남아야 함", encoding="utf-8")
        install(setup, "덮어 설치")
        start("덮어 설치 뒤 실행", 3)
        remover = next(iter(sorted(APP_DIR.glob("unins*.exe"))), None)
        check("제거기 하나만 있음", len(list(APP_DIR.glob("unins*.exe"))) == 1, [p.name for p in APP_DIR.glob("unins*")])
        code = run([str(remover), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        end = time.time() + 20
        while time.time() < end and APP_DIR.exists():
            time.sleep(0.5)
        left = [str(p.relative_to(APP_DIR)) for p in APP_DIR.rglob("*")] if APP_DIR.exists() else []
        check("제거", code == 0 and not EXE.exists() and not registered() and not MENU.exists() and not left,
              f"종료 코드 {code}, 남은 파일 {left[:10]}")
        check("제거해도 설정은 남음", (DATA / "settings.json").exists() and (DATA / "표시.txt").exists(),
              sorted(p.name for p in DATA.iterdir()))
        install(setup, "제거 뒤 다시 설치")
        start("다시 설치한 앱 실행", 3)
    print(f"실패 {failed}건")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
