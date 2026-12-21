"""설치판(Inno Setup) 스크립트와 릴리스 워크플로가 약속한 값을 지키는지 본다. 설치는 하지 않는다."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
COMMON_NAME = "installer_common.iss"
SIGN_ADAPTER = Path("tools") / "inno_sign.ps1"


def _read_utf8_bom(path: Path) -> str:
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf"), f"{path.name} 는 UTF-8(BOM)이어야 한글이 안 깨진다"
    return raw.decode("utf-8-sig")


def _iss_text() -> str:
    return _read_utf8_bom(ROOT / "installer.iss")


def _common_text() -> str:
    return _read_utf8_bom(ROOT / COMMON_NAME)


def _full_text() -> str:
    return _iss_text() + "\n" + _common_text()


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


def _uses_actions(workflow: str) -> list:
    return [line.strip() for line in workflow.splitlines() if re.match(r"\s*-?\s*uses:", line)]


def _sibling_copies(rel: str) -> list:
    copies = []
    for path in ROOT.parent.glob(f"*/{rel}"):
        if path.resolve() != (ROOT / rel).resolve() and path.is_file():
            copies.append(path)
    common = ROOT.parent / "공용" / rel
    if common.is_file() and common.resolve() != (ROOT / rel).resolve():
        copies.append(common)
    return copies


def test_installer_identity_is_fixed_and_korean():
    text = _iss_text()
    full = _full_text()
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
    assert 'AppId={#MyAppId}' in full and 'AppName={#MyAppName}' in full
    version = re.search(r'APP_VERSION = "([^"]+)"', (ROOT / "app.py").read_text(encoding="utf-8"))[1]
    assert shared["MyAppVersion"] == version
    workflow = _workflow()
    verify = workflow.split("Verify tag matches", 1)[1].split("- name:", 1)[0]
    assert "installer.iss" in verify and "MyAppVersion" in verify


def test_installer_is_per_user_korean_with_shortcuts_and_keeps_settings():
    full = _full_text()
    assert "PrivilegesRequired=lowest" in full
    assert "PrivilegesRequiredOverridesAllowed" not in full
    assert "DefaultDirName={autopf}\\{#MyDirName}" in full
    assert 'Name: "korean"; MessagesFile: "compiler:Languages\\Korean.isl"' in full
    assert "AppName={#MyAppName}" in full
    assert "UninstallDisplayName={#MyAppName}" in full
    assert "VersionInfoProductName={#MyAppName}" in full
    assert "VersionInfoDescription={#MyAppName} 설치" in full
    assert 'Name: "{autoprograms}\\{#MyAppName}"' in full
    assert 'Name: "{autodesktop}\\{#MyAppName}"' in full
    assert "AppUserModelID: \"{#MyAppUserModelID}\"" in full
    # 설정 폴더(%LOCALAPPDATA%\SsakSsakMacro)는 앱과 같은 이름이고, 제거 기본값은 보존이다.
    assert prod_settings_dir() == "SsakSsakMacro"
    # 제거는 해시가 일치하는 소유 파일만 지운다(설정 폴더는 묻지도 지우지도 않는다).
    assert "[UninstallDelete]" not in full
    assert "DeleteUserData" not in full and "DelTree" not in full and "SweepStale" not in full
    assert "GetSHA256OfFile(" in full and "'# ssak-owned-v1'" in full and "CurUninstallStepChanged" in full
    assert "kept changed file" in full and "PathChainHasReparse" in full and "TreeHasReparse" in full
    assert "keep-list.txt" in full
    assert "설정 폴더에도 사용자가 저장한" in full


def prod_settings_dir() -> str:
    return _prod_defines(_iss_text())["MySettingsDirName"]


def test_uninstall_does_not_delete_the_settings_folder():
    full = _full_text()
    assert "DeleteUserData" not in full and "DelTree" not in full and "SweepStale" not in full
    assert "InitializeUninstall" not in full and "CurUninstallStepChanged" in full
    assert "GetSHA256OfFile(" in full and "'# ssak-owned-v1'" in full


def test_installer_ships_license_and_source_notice_files():
    text = _iss_text()
    files = text.split("[Files]", 1)[1]
    for entry in ('Source: "dist\\{#MyDistDir}\\*"', 'Source: "LICENSE"', 'Source: "THIRD_PARTY_LICENSES.md"',
                  'Source: "README.md"', 'Source: "CHANGELOG.md"', 'Source: "licenses\\*"',
                  'Source: "fonts\\LICENSE"', 'Source: "assets\\brand\\LUCIDE-LICENSE.txt"'):
        assert entry in files, entry
    for rel in ("LICENSE", "THIRD_PARTY_LICENSES.md", "README.md", "CHANGELOG.md",
                "fonts/LICENSE", "assets/brand/LUCIDE-LICENSE.txt"):
        assert (ROOT / rel).is_file(), rel
    for name in ("GPL-3.0.txt", "LGPL-3.0.txt", "PSF-2.0.txt", "PYTHON-INCORPORATED.txt", "QT-THIRD-PARTY.txt"):
        assert (ROOT / "licenses" / name).stat().st_size > 1000, name


def test_installer_closes_only_the_exact_exe_gracefully_without_path_in_command():
    code = _common_text()
    assert "function PrepareToInstall(var NeedsRestart: Boolean): String;" in code
    assert "function RunCloseScript(const AppDir: String; var ResultCode: Integer): Boolean;" in code
    # 경로는 명령 문자열에 붙이지 않고 작업 폴더로 넘긴다.
    assert "$dir = $PWD.ProviderPath" in code
    assert "Join-Path $dir ''{#MyAppExeName}''" in code
    assert "Exec(PsExe, Params, AppDir, SW_HIDE, ewWaitUntilTerminated, ResultCode)" in code
    assert "EscapedDir" not in code and "StringChangeEx" not in code
    assert "GetFullPath(''' +" not in code and "GetFullPath('''" not in code
    # 설치 폴더의 그 exe 하나만 대상으로 한다(폴더 접두사 비교 아님).
    assert "[string]::Equals([IO.Path]::GetFullPath($_.Path), $exe, [StringComparison]::OrdinalIgnoreCase)" in code
    assert "StartsWith($d" not in code
    # 강제 종료하지 않고 정상 종료를 먼저 요청하며, Exec 결과와 종료 코드를 모두 확인한다.
    assert "Stop-Process" not in code and "-Force" not in code
    assert "CloseMainWindow()" in code and "WaitForExit(20000)" in code
    assert "Launched := RunCloseScript(AppDir, ResultCode);" in code
    assert re.search(r"if not \(Launched and \(ResultCode = 0\)\) then\s+begin\s+if Launched and \(ResultCode = 2\) then\s+Result := [^;]+;\s+Exit;\s+end;\s+end;\s+SnapshotUninstallRegistration;", code)
    assert "if Launched and (ResultCode = 2) then" in code
    assert "앱을 닫은 뒤 다시 설치해 주세요." in code
    assert "Flags: nowait postinstall skipifsilent" in _full_text()


def test_installer_refuses_folders_with_user_files_and_keeps_ownership_check():
    code = _common_text()
    assert "function CheckInstallDir(const Dir: String): String;" in code
    assert "function DirHasEntries(const Dir: String): Boolean;" in code
    assert "function InstalledByUs(const Dir: String): Boolean;" in code
    assert "RegQueryStringValue(HKEY_CURRENT_USER, Key, 'InstallLocation', Value)" in code
    assert "RegQueryStringValue(HKEY_CURRENT_USER, Key, 'UninstallString', Value)" in code
    assert "PathSame(NormalizedDir(Value), NormalizedDir(Dir))" in code
    assert "DirExists(Dir) and DirHasEntries(Dir) and (not InstalledByUs(Dir))" in code
    assert "새 폴더를 선택해 주세요." in code
    assert "function NextButtonClick(CurPageID: Integer): Boolean;" in code
    assert "if CurPageID = wpSelectDir then" in code
    assert "WizardForm.DirEdit.Text" in code
    assert "Problem := CheckInstallDir(AppDir);" in code


def _inno_expanded(value: str) -> str:
    # [Setup] AppId 와 ExpandConstant 은 {{ 를 리터럴 { 하나로 확장한다.
    return value.replace("{{", "{", 1)


def test_uninstall_lookup_key_matches_registered_key():
    text = _iss_text()
    code = _common_text()
    assert "AppId={#MyAppId}" in _full_text()
    assert "function UninstallRegistryKey: String;" in code
    assert "ExpandConstant('{#MyAppId}_is1')" in code
    assert "Key := UninstallRegistryKey;" in code
    assert "Uninstall\\{#MyAppId}_is1'" not in code
    prod = _prod_defines(text)
    test = _test_defines(text)
    for defines in (prod, test):
        registered = _inno_expanded(defines["MyAppId"]) + "_is1"
        lookup = _inno_expanded(defines["MyAppId"] + "_is1")
        assert registered == lookup
        assert registered.startswith("{") and not registered.startswith("{{")
    assert _inno_expanded(prod["MyAppId"]) != _inno_expanded(test["MyAppId"])


def test_update_product_name_matches_exe_and_signing():
    info = (ROOT / "version_info.txt").read_text(encoding="utf-8")
    fields = dict(re.findall(r"StringStruct\('([^']+)','([^']+)'\)", info))
    workflow = _workflow()
    product = re.search(r'-Product "([^"]+)"', workflow).group(1)
    assert fields["ProductName"] == product == "싹싹매크로"
    assert fields["InternalName"] == "싹싹매크로"
    import update_product
    assert update_product.PRODUCT == "SsakSsakMacro" and update_product.EXE_NAME == "SsakSsakMacro.exe"
    assert update_product.ASSET_NAME == _prod_defines(_iss_text())["MyOutputBaseFilename"] + ".exe"


def test_signing_happens_before_installer_and_verifies_bundled_app_and_uninstaller():
    workflow = _workflow()
    common = _common_text()
    assert "Sign and verify app executable" in workflow
    assert workflow.index("Sign and verify app executable") < workflow.index("Build installer")
    assert workflow.index("Build installer") < workflow.index("Verify signed installer and bundled app")
    sign_app = workflow.split("Sign and verify app executable", 1)[1].split("- name:", 1)[0]
    assert './tools/sign_release.ps1 -Artifact "dist/SsakSsakMacro/SsakSsakMacro.exe"' in sign_app
    assert "app_sha256" in sign_app
    build = workflow.split("Build installer", 1)[1].split("- name:", 1)[0]
    assert "/DSigned=1" in build and "/Sssak=" in build and "tools\\inno_sign.ps1" in build
    assert "installer.iss" in build
    verify = workflow.split("Verify signed installer and bundled app", 1)[1].split("- name:", 1)[0]
    assert '-Artifact "dist/SsakSsakMacro-Setup.exe"' in verify and "-VerifyOnly" in verify
    assert "dist/SsakSsakMacro/SsakSsakMacro.exe" in verify and "APP_SHA256" in verify
    # ISCC 는 설치 파일과 제거기를 서명한다.
    assert "#ifdef Signed" in common and "SignTool=ssak" in common and "SignedUninstaller=yes" in common
    adapter = (ROOT / SIGN_ADAPTER).read_text(encoding="utf-8")
    assert "sign_release.ps1" in adapter and "SSAK_SIGN_PRODUCT" in adapter and "SSAK_SIGN_VERSION" in adapter


def test_release_workflow_builds_installer_and_lists_it_in_hashes_and_assets():
    workflow = _workflow()
    assert "choco install innosetup" not in workflow
    assert "innosetup-6.7.1.exe" in workflow
    assert "4d11e8050b6185e0d49bd9e8cc661a7a59f44959a621d31d11033124c4e8a7b0" in workflow
    assert 'Inno Setup 6\\ISCC.exe' in workflow
    assert workflow.index("Build app folder (onedir)") < workflow.index("Write keep-list.txt") < workflow.index("Build installer")
    assert workflow.index("Build installer") < workflow.index("Generate SHA256SUMS.txt")
    assert workflow.index("Generate SHA256SUMS.txt") < workflow.index("Publish release")
    hashes = workflow.split("Generate SHA256SUMS.txt", 1)[1].split("- name:", 1)[0]
    assert "dist/SsakSsakMacro-Portable.zip" in hashes and "dist/SsakSsakMacro-Setup.exe" in hashes
    publish = workflow.split("Publish release", 1)[1]
    assert '"dist/SsakSsakMacro-Portable.zip"' in publish
    assert '"dist/SsakSsakMacro-Setup.exe"' in publish
    # 설치 파일 이름은 앱 안 업데이트가 받는 고정 이름과 같다(update_product.ASSET_NAME).
    import update_product
    assert f'"dist/{update_product.ASSET_NAME}"' in publish


def test_release_workflow_limits_permissions_and_pins_tools():
    workflow = _workflow()
    assert workflow.count("\npermissions:\n  contents: read\n") == 1
    build = workflow.split("  build:\n", 1)[1].split("  publish:\n", 1)[0]
    publish = workflow.split("  publish:\n", 1)[1]
    assert "permissions:\n      contents: read" in build
    assert "permissions:\n      contents: write" in publish
    assert "contents: write" not in build
    assert "needs: build" in publish
    actions = _uses_actions(workflow)
    assert actions, "actions 가 있어야 한다"
    for line in actions:
        assert re.search(r"@[0-9a-f]{40}\b", line), line
    assert "${{ github.ref_name }}" not in workflow
    assert "$env:GITHUB_REF_NAME" in workflow
    assert "v(0|[1-9][0-9]{0,5})(\\.(0|[1-9][0-9]{0,5})){2}" in workflow


def test_installer_common_fragment_is_included_and_matches_other_app():
    assert '#include "installer_common.iss"' in _iss_text()
    copies = _sibling_copies(COMMON_NAME)
    if not copies:
        pytest.skip("다른 앱 저장소의 installer_common.iss 가 없는 환경 (CI)")
    current = (ROOT / COMMON_NAME).read_bytes().replace(b"\r\n", b"\n")
    for other in copies:
        data = other.read_bytes()
        if b"procedure SweepStale" in data:
            continue
        assert data.replace(b"\r\n", b"\n") == current, other
    current_adapter = (ROOT / SIGN_ADAPTER).read_bytes().replace(b"\r\n", b"\n")
    for other in _sibling_copies(str(SIGN_ADAPTER).replace("\\", "/")):
        assert other.read_bytes().replace(b"\r\n", b"\n") == current_adapter, other


def test_window_has_the_in_app_update_controller_for_the_installed_edition_only(make_window):
    win = make_window()
    assert win._update.current == macro_app_version()
    assert win._update.cache_dir == win._config_path / "updates" / "publisher"
    assert not hasattr(win, "_update_client")


def macro_app_version() -> str:
    import app as macro_app
    return macro_app.APP_VERSION


def test_settings_folder_does_not_depend_on_install_location(monkeypatch, tmp_path):
    import app as macro_app
    monkeypatch.delenv("SSAK_MACRO_CONFIG_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(macro_app.sys, "argv", [str(tmp_path / "Programs" / "SsakSsakMacro" / "SsakSsakMacro.exe")])
    assert macro_app._config_dir() == tmp_path / "SsakSsakMacro"
