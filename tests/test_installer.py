"""설치판(Inno Setup) 스크립트와 릴리스 워크플로가 약속한 값을 지키는지 본다. 설치는 하지 않는다."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _iss_text() -> str:
    raw = (ROOT / "installer.iss").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), "installer.iss 는 UTF-8(BOM)이어야 한글이 안 깨진다"
    return raw.decode("utf-8-sig")


def _test_defines(text: str) -> dict:
    section = text.split("#ifdef TestBuild", 1)[1].split("#else", 1)[0]
    return dict(re.findall(r'#define\s+(\w+)\s+"([^"]*)"', section))


def _prod_defines(text: str) -> dict:
    section = text.split("#else", 1)[1].split("#endif", 1)[0]
    return dict(re.findall(r'#define\s+(\w+)\s+"([^"]*)"', section))


def _defines(text: str) -> dict:
    return dict(re.findall(r'^#define\s+(\w+)\s+"([^"]*)"', text, re.M))


def _workflow() -> str:
    return (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


def test_installer_identity_is_fixed_and_korean():
    text = _iss_text()
    prod = _prod_defines(text)
    test = _test_defines(text)
    shared = _defines(text)

    assert prod["MyAppId"] == "{{D3A7B2E4-6C1F-4E9A-B5D2-8A4F1C7E2B90}"
    assert test["MyAppId"] != prod["MyAppId"]
    assert prod["MyAppName"] == "싹싹매크로"
    assert test["MyAppName"] != prod["MyAppName"] and "시험" in test["MyAppName"]
    assert test["MyDirName"] != prod["MyDirName"]
    assert test["MyOutputBaseFilename"] != prod["MyOutputBaseFilename"]
    assert test["MySettingsDirName"] != prod["MySettingsDirName"]
    assert prod["MyOutputBaseFilename"] == "SsakSsakMacro-Setup"
    assert prod["MyAppUserModelID"] == "SsakKimchi.MouseMacro"
    assert shared["MyAppExeName"] == "SsakSsakMacro.exe"
    version = re.search(r'APP_VERSION = "([^"]+)"', (ROOT / "app.py").read_text(encoding="utf-8"))[1]
    assert shared["MyAppVersion"] == version
    workflow = _workflow()
    verify = workflow.split("Verify tag matches", 1)[1].split("- name:", 1)[0]
    assert "installer.iss" in verify and "MyAppVersion" in verify


def test_installer_is_per_user_korean_with_shortcuts_and_keeps_settings():
    text = _iss_text()
    assert "PrivilegesRequired=lowest" in text
    assert "PrivilegesRequiredOverridesAllowed" not in text
    assert "DefaultDirName={autopf}\\{#MyDirName}" in text
    assert 'Name: "korean"; MessagesFile: "compiler:Languages\\Korean.isl"' in text
    assert "AppName={#MyAppName}" in text
    assert "UninstallDisplayName={#MyAppName}" in text
    assert "VersionInfoProductName={#MyAppName}" in text
    assert "VersionInfoDescription={#MyAppName} 설치" in text
    assert 'Name: "{autoprograms}\\{#MyAppName}"' in text
    assert 'Name: "{autodesktop}\\{#MyAppName}"' in text
    assert "AppUserModelID: \"{#MyAppUserModelID}\"" in text
    # 설정 폴더(%LOCALAPPDATA%\SsakSsakMacro)는 앱과 같은 이름이고, 제거 기본값은 보존이다.
    assert prod_settings_dir() == "SsakSsakMacro"
    assert "UninstallDelete" not in text
    assert "MB_DEFBUTTON2" in text and "MB_YESNO" in text
    assert "if not UninstallSilent then" in text
    assert "DeleteUserData := False;" in text
    assert "DelTree(ExpandConstant('{localappdata}\\{#MySettingsDirName}'), True, True, True);" in text


def prod_settings_dir() -> str:
    return _prod_defines(_iss_text())["MySettingsDirName"]


def test_installer_ships_license_and_source_notice_files():
    text = _iss_text()
    files = text.split("[Files]", 1)[1].split("[Icons]", 1)[0]
    for entry in ('Source: "dist\\{#MyAppExeName}"', 'Source: "LICENSE"', 'Source: "THIRD_PARTY_LICENSES.md"',
                  'Source: "README.md"', 'Source: "CHANGELOG.md"', 'Source: "licenses\\*"',
                  'Source: "fonts\\LICENSE"', 'Source: "assets\\brand\\LUCIDE-LICENSE.txt"'):
        assert entry in files, entry
    for rel in ("LICENSE", "THIRD_PARTY_LICENSES.md", "README.md", "CHANGELOG.md",
                "fonts/LICENSE", "assets/brand/LUCIDE-LICENSE.txt"):
        assert (ROOT / rel).is_file(), rel
    for name in ("GPL-3.0.txt", "LGPL-3.0.txt", "PSF-2.0.txt", "PYTHON-INCORPORATED.txt", "QT-THIRD-PARTY.txt"):
        assert (ROOT / "licenses" / name).stat().st_size > 1000, name


def test_installer_stops_only_this_app_inside_install_dir_before_overwrite():
    text = _iss_text()
    code = text.split("[Code]", 1)[1]
    assert "function PrepareToInstall(var NeedsRestart: Boolean): String;" in code
    assert "Get-Process -Name ''SsakSsakMacro''" in code
    assert "StartsWith($d, [StringComparison]::OrdinalIgnoreCase)" in code
    assert "Stop-Process -Force" in code
    assert "AppDir := ExpandConstant('{app}');" in code
    # 바로 가기는 앱을 제거하면 Inno 가 함께 정리한다. 실행 중이면 설치 전에 {app} 안의 이 앱만 멈춘다.
    assert 'Flags: nowait postinstall skipifsilent' in text


def test_update_product_name_matches_exe_and_signing():
    info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
    fields = dict(re.findall(r"StringStruct\('([^']+)','([^']+)'\)", info))
    workflow = _workflow()
    product = re.search(r'-Product "([^"]+)"', workflow).group(1)
    assert fields["ProductName"] == product == "싹싹매크로"
    assert fields["InternalName"] == "싹싹매크로"
    assert 'UpdateConfig(UPDATE_REPO, "SsakSsakMacro.exe", "portable", APP_NAME)' in (
        ROOT / "app.py").read_text(encoding="utf-8")


def test_release_workflow_builds_installer_and_lists_it_in_hashes_and_assets():
    workflow = _workflow()
    assert "choco install innosetup --version=6.7.1" in workflow
    assert 'ISCC.exe" installer.iss' in workflow
    assert workflow.index("Build exe") < workflow.index("Build installer") < workflow.index("Sign and verify")
    assert workflow.index("Build installer") < workflow.index("Generate SHA256SUMS.txt") < workflow.index("Publish release")
    hashes = workflow.split("Generate SHA256SUMS.txt", 1)[1].split("- name:", 1)[0]
    assert "dist/SsakSsakMacro.exe" in hashes and "dist/SsakSsakMacro-Setup.exe" in hashes
    publish = workflow.split("Publish release", 1)[1]
    assert '"dist/SsakSsakMacro.exe"' in publish
    assert '"dist/SsakSsakMacro-Setup.exe"' in publish
    # 무설치판 파일 이름과 업데이트 자산 이름은 그대로 둔다.
    assert 'UpdateConfig(UPDATE_REPO, "SsakSsakMacro.exe"' in (ROOT / "app.py").read_text(encoding="utf-8")


def test_update_client_uses_the_korean_product_name(make_window):
    win = make_window()
    assert win._update_client.config.product == "싹싹매크로"
    assert win._update_client.config.asset == "SsakSsakMacro.exe"
    assert win._update_client.config.mode == "portable"


def test_settings_folder_does_not_depend_on_install_location(monkeypatch, tmp_path):
    import app as macro_app
    monkeypatch.delenv("SSAK_MACRO_CONFIG_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(macro_app.sys, "argv", [str(tmp_path / "Programs" / "SsakSsakMacro" / "SsakSsakMacro.exe")])
    assert macro_app._config_dir() == tmp_path / "SsakSsakMacro"
