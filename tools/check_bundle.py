"""빌드한 폴더(dist/SsakSsakMacro/)의 파일 목록을 읽어, 빼야 할 Qt 부품이 있거나 라이선스 전문이 빠졌으면 실패한다. 앱은 실행하지 않는다.

  python tools/check_bundle.py dist/SsakSsakMacro
"""
import re
import sys
from pathlib import Path

# Qt Virtual Keyboard 는 GPL 전용이라 배포할 수 없고, 나머지는 앱이 쓰지 않는다. SsakSsakMacro.spec 이 뺀다.
BANNED = re.compile(r"virtualkeyboard|qt6qml|qt6quick|qt6pdf|qpdf\.dll|opengl32sw", re.I)
LICENSES = ("LGPL-3.0.txt", "GPL-3.0.txt", "QT-THIRD-PARTY.txt", "PSF-2.0.txt", "PYTHON-INCORPORATED.txt")


# 앱 안 업데이트의 서명 확인에 필요한 부품. 빠지면 업데이트 확인이 조용히 실패하므로 빌드에서 막는다.
SIGNATURE_PARTS = {
    "cryptography(서명 확인)": re.compile(r"^cryptography/hazmat/bindings/_rust.*\.pyd$"),
    "_cffi_backend": re.compile(r"^_cffi_backend.*\.pyd$"),
}


def problems(names):
    names = [n.replace("\\", "/") for n in names]
    found = [f"들어가면 안 되는 부품: {n}" for n in names if BANNED.search(n)]
    found += [f"서명 확인 부품 없음: {label}" for label, pattern in SIGNATURE_PARTS.items()
              if not any(pattern.search(n) for n in names)]
    found += [f"라이선스 전문 없음: {n}" for n in LICENSES if f"licenses/{n}" not in names]
    return found


def folder_names(folder):
    """폴더 안 모든 파일의 경로(폴더 기준, 슬래시). PyInstaller 6 은 부품을 _internal 안에 두므로 그 접두사는 뗀다."""
    root = Path(folder)
    names = [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()]
    return [n[len("_internal/"):] if n.startswith("_internal/") else n for n in names]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not Path(sys.argv[1]).is_dir():
        print(f"폴더가 아닙니다: {sys.argv[1]}")
        raise SystemExit(1)
    found = problems(folder_names(sys.argv[1]))
    print("\n".join(found) or "bundle ok")
    raise SystemExit(1 if found else 0)
