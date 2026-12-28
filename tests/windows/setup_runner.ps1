# Windows 실행기 준비: release.yml 과 같은 고정 파이썬·고정 의존성·고정 Inno Setup.
param([switch]$Inno)
$ErrorActionPreference = 'Stop'
$pin = Get-Content tools/release-python.json -Raw | ConvertFrom-Json
$archive = Join-Path $env:RUNNER_TEMP 'ssak-macro-python.tar.gz'
$install = Join-Path $env:RUNNER_TEMP 'ssak-macro-python'
Invoke-WebRequest -Uri $pin.source -OutFile $archive
if ((Get-FileHash $archive -Algorithm SHA256).Hash.ToLowerInvariant() -cne $pin.sha256) { throw 'Python runtime SHA-256 mismatch' }
New-Item -ItemType Directory -Path $install | Out-Null
tar.exe -xzf $archive -C $install
if ($LASTEXITCODE -ne 0) { throw 'Python runtime extraction failed' }
$pythonDir = Join-Path $install 'python'
$python = Join-Path $pythonDir 'python.exe'
$pythonDir | Out-File $env:GITHUB_PATH -Append -Encoding utf8
& $python -m pip install --quiet --upgrade "pip>=24,<26"
& $python -m pip install --quiet -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw 'pip install failed' }
if ($Inno) {
  $expected = '4d11e8050b6185e0d49bd9e8cc661a7a59f44959a621d31d11033124c4e8a7b0'
  $setup = Join-Path $env:RUNNER_TEMP 'innosetup-6.7.1.exe'
  Invoke-WebRequest -Uri 'https://github.com/jrsoftware/issrc/releases/download/is-6_7_1/innosetup-6.7.1.exe' -OutFile $setup
  if ((Get-FileHash -LiteralPath $setup -Algorithm SHA256).Hash.ToLowerInvariant() -ne $expected) { throw 'Inno Setup SHA-256 mismatch' }
  Start-Process -FilePath $setup -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-' -Wait
  if (-not (Test-Path 'C:\Program Files (x86)\Inno Setup 6\ISCC.exe')) { throw 'Inno Setup was not installed' }
}
