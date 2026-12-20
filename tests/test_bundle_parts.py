"""GPL 전용이거나 쓰지 않는 Qt 부품이 배포 파일에 들어가지 않는지 본다. 빌드하지 않고 spec 만 돌린다."""
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_bundle  # noqa: E402

BANNED = ["PySide6/Qt6VirtualKeyboard.dll", "PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll",
          "PySide6/Qt6Qml.dll", "PySide6/Qt6QmlModels.dll", "PySide6/Qt6Quick.dll", "PySide6/Qt6Pdf.dll",
          "PySide6/plugins/imageformats/qpdf.dll", "PySide6/opengl32sw.dll"]
NEEDED = ["PySide6/Qt6Core.dll", "PySide6/Qt6Gui.dll", "PySide6/Qt6Widgets.dll", "PySide6/Qt6Svg.dll",
          "PySide6/plugins/platforms/qwindows.dll"]
TEXTS = [f"licenses/{name}" for name in check_bundle.LICENSES]
SIGNATURE = ["cryptography/hazmat/bindings/_rust.pyd", "_cffi_backend.cp313-win_amd64.pyd"]


def test_spec_drops_unused_qt_parts():
    entries = [(name, "src", "BINARY") for name in BANNED + NEEDED]
    built, shipped = {}, []

    def analysis(*args, **kwargs):
        built["datas"] = kwargs["datas"]
        return SimpleNamespace(binaries=list(entries), datas=list(entries), pure=[], scripts=[])

    def exe(pyz, scripts, binaries, *args, **kwargs):
        assert kwargs.get("exclude_binaries") is True  # 폴더형: 부품은 exe 가 아니라 COLLECT 가 모은다
        return "exe"

    def collect(exe_part, binaries, datas, *args, **kwargs):
        assert exe_part == "exe"
        shipped.extend([binaries, datas])

    code = (ROOT / "SsakSsakMacro.spec").read_text(encoding="utf-8")
    exec(compile(code, "SsakSsakMacro.spec", "exec"), {"Analysis": analysis, "PYZ": lambda *a: None, "EXE": exe, "COLLECT": collect})
    assert [[e[0] for e in part] for part in shipped] == [NEEDED, NEEDED]
    assert ("licenses", "licenses") in built["datas"]
    for name in check_bundle.LICENSES:
        assert (ROOT / "licenses" / name).stat().st_size > 1000, name


def test_built_exe_check_reports_banned_parts_and_missing_texts():
    windows = [name.replace("/", "\\") for name in NEEDED + TEXTS + SIGNATURE]
    assert check_bundle.problems(windows) == []
    for name in BANNED:
        assert check_bundle.problems(windows + [name]), name
    assert check_bundle.problems(NEEDED + TEXTS[1:] + SIGNATURE)
    for missing in SIGNATURE:  # 서명 확인 부품이 하나라도 빠지면 막는다
        assert check_bundle.problems([n for n in windows if n.replace("\\", "/") != missing]), missing
