# 싹싹매크로 (SsakSsak Macro)

정해진 좌표에 자동으로 마우스 클릭을 보내는 가벼운 데스크톱 매크로.
**v1.0.7** · **Windows + macOS** · 무료 · 싹싹김치 프리웨어 라이선스 · [변경 이력](CHANGELOG.md).

## 기능 — 3가지 모드

| 모드 | 설명 |
|---|---|
| **카운트다운** | N초 뒤에 클릭 (슬라이더로 간편 조절) |
| **예약 클릭** | 정해둔 날짜·시각에 정확히 한 번 클릭 (50ms 이내 정밀도) |
| **반복 클릭** | 일정 간격으로 계속 클릭 (간격·횟수 지정, 최소 간격 10ms · 안전 상한 내장) |

- `F8` 현재 커서 위치 좌표 고정 · `F9` 시작 · `F10` 비상 정지 (리스너 시작 실패·스레드 종료·Windows 훅 등록 실패·macOS 권한 미허용 감지 시 상단 경고 배너로 안내; OS가 느린 훅을 조용히 해제하는 경우까지 완전히 감지할 수는 없어 모서리·버튼 비상 정지를 함께 제공)
- **모서리 비상 정지(기본 ON)** · **고정 좌표 커서 이동 중지(기본 ON)**: 실행 중 커서를 화면 네 모서리(2px 이내)로 밀거나, 고정 좌표 반복 중 커서를 25px 이상 움직이면 전역 단축키 없이 즉시 중지 (10ms 초단기 간격에서는 클릭 사이에 25px 이상 세게 밀어야 감지되며, 매우 천천히 밀면 다음 클릭에 좌표가 되돌아갈 수 있어 `F10`·비상 정지 버튼을 함께 사용)
- **예약은 기다리는 동안 모서리에 닿아도 취소되지 않음**: 예약 클릭의 모서리 비상 정지는 클릭 5초 전부터 작동하고, `F10`과 비상 정지 버튼은 기다리는 내내 작동. 예약이 클릭 없이 끝나면(모서리 정지·오류·절전 등으로 예정 시각을 놓침) 이유를 창에 남기고 작업 표시줄(macOS는 Dock) 아이콘을 깜빡여 알림
- **항상 보이는 상태와 정지**: 스크롤 위치와 무관하게 창 위쪽에 지금 상태·남은 시간·멈추는 방법이, 설정 아래쪽에 비상 정지 버튼이 항상 표시됨
- **밝은 화면 · 어두운 화면**: Windows / macOS 설정을 따라 바뀜
- **단일 인스턴스 가드**: 중복 실행을 막고 이미 실행 중인 창을 앞으로 활성화
- 클릭 종류 선택: 좌클릭 / 우클릭 / 더블클릭
- 매크로 실행 중 **절전 자동 방지** (Windows `SetThreadExecutionState` / macOS `caffeinate`)
- 로그 자동 저장: `%LOCALAPPDATA%\SsakSsakMacro\macro_log.txt` (macOS `~/Library/Logs/SsakSsakMacro/`)

## 설치 / 실행

### 배포본
- **설치판(Windows)**: `SsakSsakMacro-Setup.exe` — 관리자 권한 없이 사용자 폴더(`%LOCALAPPDATA%\Programs\SsakSsakMacro`)에 설치하고 시작 메뉴·바탕 화면에 `싹싹매크로` 바로 가기를 만듭니다. 제거할 때 설정은 기본으로 남겨 둡니다.
- **무설치판(Windows)**: `SsakSsakMacro.exe` — 파이썬 설치 불필요, 실행하면 바로 씁니다.
- **macOS**: `SsakSsakMacro.app`

설치판과 무설치판은 같은 설정 폴더(`%LOCALAPPDATA%\SsakSsakMacro`)를 쓰므로 무설치판에서 쓰던 설정과 기록이 설치판에도 그대로 이어집니다.

> 코드 서명이 없는 배포본은 처음 실행 시 Windows SmartScreen / macOS Gatekeeper 경고가 뜰 수 있으며, 자동 업데이트 대신 공식 릴리스 페이지 직접 다운로드 안내로 전환됩니다.

### 소스로 실행

```bash
pip install -r requirements.txt
python app.py
```

### 로컬 빌드 (`.venv` 격리)

전역 Python을 건드리지 않고 로컬 `.venv`에 고정 의존성(`requirements-build.txt`)을 설치한 뒤 테스트와 빌드를 수행합니다.

```powershell
.\build.bat        # Windows → dist/SsakSsakMacro.exe
./build_mac.sh     # macOS  → dist/SsakSsakMacro.app (ad-hoc 서명 포함)
```

macOS는 **손쉬운 사용 + 입력 모니터링** 권한을 허용해야 클릭/단축키가 동작합니다
(앱 첫 화면에 안내 표시됨).

### 공용 설치 조각 사본 확인

`installer_common.iss`와 `tools/inno_sign.ps1`은 두 저장소에 같은 사본으로 둡니다. 릴리스 전에 두 저장소를 나란히 복제한 상위 폴더에서 아래 PowerShell 한 줄로 줄바꿈 차이를 무시해 비교하세요.

```powershell
$ErrorActionPreference='Stop'; $m='ssakssak-mouse-macro'; $c='ssakssak-chord-analyzer'; 'installer_common.iss','tools/inno_sign.ps1' | ForEach-Object { $a=(Get-Content -Raw (Join-Path $m $_)) -replace "`r`n","`n"; $b=(Get-Content -Raw (Join-Path $c $_)) -replace "`r`n","`n"; if ($a -ne $b) { throw "공용 사본이 다릅니다: $_" } }; '공용 사본이 같습니다'
```

## 테스트

```powershell
$env:PYTHONDONTWRITEBYTECODE = "1"
$env:QT_QPA_PLATFORM = "offscreen"
pytest -o cache_dir=$env:TEMP/pytest_macro
```

## 사용 시 주의

자동 클릭 도구의 사용 책임은 사용자 본인에게 있습니다. 각 서비스의 이용약관·
관련 법규를 확인하고 사용하세요.

## 라이선스

- 본 프로그램: 싹싹김치 프리웨어 라이선스 — 무료 사용 가능, 유료 재판매·변조 배포·사칭 금지. [LICENSE](LICENSE)
- 제3자 오픈소스 구성요소(PySide6/shiboken6, pynput, Pretendard, Python, PyInstaller 등): [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)
