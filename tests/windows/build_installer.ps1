# release.yml 과 같은 순서로 앱 폴더와 설치 파일을 만든다 (서명 없음).
$ErrorActionPreference = 'Stop'
python -m PyInstaller --noconfirm --log-level WARN SsakSsakMacro.spec
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
python tools/check_bundle.py dist/SsakSsakMacro
if ($LASTEXITCODE -ne 0) { throw 'check_bundle failed' }
python tools/make_keep_list.py dist/SsakSsakMacro
if ($LASTEXITCODE -ne 0) { throw 'make_keep_list failed' }
& 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe' /Q installer.iss
if ($LASTEXITCODE -ne 0) { throw "ISCC failed with exit code $LASTEXITCODE" }
Get-Item dist/SsakSsakMacro-Setup.exe | Select-Object Name, Length
