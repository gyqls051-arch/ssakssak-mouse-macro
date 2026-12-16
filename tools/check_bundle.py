"""빌드한 exe 안의 목록을 읽어, 빼야 할 Qt 부품이 있거나 라이선스 전문이 빠졌으면 실패한다. exe 는 실행하지 않는다.

  python tools/check_bundle.py dist/SsakSsakMacro.exe
"""
import re
import sys

# Qt Virtual Keyboard 는 GPL 전용이라 배포할 수 없고, 나머지는 앱이 쓰지 않는다. SsakSsakMacro.spec 이 뺀다.
BANNED = re.compile(r"virtualkeyboard|qt6qml|qt6quick|qt6pdf|qpdf\.dll|opengl32sw", re.I)
LICENSES = ("LGPL-3.0.txt", "GPL-3.0.txt", "QT-THIRD-PARTY.txt", "PSF-2.0.txt", "PYTHON-INCORPORATED.txt")


def problems(names):
    names = [n.replace("\\", "/") for n in names]
    found = [f"들어가면 안 되는 부품: {n}" for n in names if BANNED.search(n)]
    found += [f"라이선스 전문 없음: {n}" for n in LICENSES if f"licenses/{n}" not in names]
    return found


if __name__ == "__main__":
    from PyInstaller.archive.readers import CArchiveReader

    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    found = problems(CArchiveReader(sys.argv[1]).toc)
    print("\n".join(found) or "bundle ok")
    raise SystemExit(1 if found else 0)
