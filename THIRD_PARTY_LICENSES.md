# Third-Party Licenses (제3자 오픈소스 라이선스 고지)

**싹싹매크로 (SsakSsak Macro)** 본체는 [싹싹김치 프리웨어 라이선스](LICENSE)에 따라 배포됩니다.  
배포 실행 파일(`SsakSsakMacro.exe` / `SsakSsakMacro.app`) 및 저장소에는 아래 제3자 오픈소스 구성요소가 포함되거나 빌드 도구로 사용되며, 각 구성요소에는 해당 오픈소스 라이선스가 적용됩니다. 제3자 라이선스가 프리웨어 라이선스와 충돌하는 경우 해당 구성요소에는 제3자 라이선스가 우선합니다.

---

## 1. Python 런타임 및 표준 라이브러리

- **라이선스**: Python Software Foundation License 2.0 (`PSF-2.0`)
- **버전 (Windows 실행 파일)**: CPython 3.12.16
- **소스**: https://www.python.org/ftp/python/3.12.16/Python-3.12.16.tar.xz
- **Windows 런타임**: [python-build-standalone 20261215](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215). 전문은 licenses/PYTHON-RUNTIME-DISTRIBUTION.txt.
- **함께 둔 전문**: `licenses/PSF-2.0.txt`(Windows 배포본의 추가 조건 포함), `licenses/PYTHON-INCORPORATED.txt`(함께 든 구성요소)
- **저작권**: Copyright (c) Python Software Foundation
- **출처**: https://www.python.org/
- **라이선스 전문**: https://docs.python.org/3/license.html
- **포함 방식**: PyInstaller 빌드 시 Python 인터프리터 및 표준 라이브러리가 실행 파일 번들에 포함됩니다.

---

## 2. PySide6 & shiboken6 (Qt for Python / Qt 6)

- **라이선스**: GNU Lesser General Public License v3.0 (`LGPL-3.0-only`)
  - *참고*: Qt 6 / PySide6 / shiboken6에는 별도의 Qt 예외 조항(Qt Exception)이 적용되지 않으며, 표준 LGPL-3.0 조건이 그대로 적용됩니다.
- **저작권**: Copyright (c) The Qt Company Ltd. and other contributors
- **출처**: https://www.qt.io/qt-for-python
- **버전**: PySide6 6.11.1, shiboken6 6.11.1, Qt 6.11.1 (고치지 않은 공식 배포본)
- **소스 (이 배포본과 같은 버전)**:
  - PySide6 · shiboken6: https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.11.1-src/pyside-setup-everywhere-src-6.11.1.tar.xz
  - Qt Base: https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qtbase-everywhere-src-6.11.1.tar.xz
  - Qt SVG: https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qtsvg-everywhere-src-6.11.1.tar.xz
  - Qt Image Formats: https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qtimageformats-everywhere-src-6.11.1.tar.xz
  - Qt Translations: https://download.qt.io/official_releases/qt/6.11/6.11.1/submodules/qttranslations-everywhere-src-6.11.1.tar.xz
- **함께 둔 전문**: `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt`, Qt 안에 든 제3자 구성요소는 `licenses/QT-THIRD-PARTY.txt`
- This software is based in part on the work of the Independent JPEG Group.
- Portions of this software are copyright (c) The FreeType Project (www.freetype.org). All rights reserved.
- **교체와 분석**: 이 LGPL 라이브러리를 고친 것으로 바꿔 쓰거나, 그 수정본을 디버깅하려고 역분석하는 것은 본 앱의 라이선스가 막지 않습니다.
- **라이선스 전문**: https://www.gnu.org/licenses/lgpl-3.0.html
- **번들 방식 (`--onefile` vs `--onedir`) 및 사용자 교체 권리 (LGPL-3.0 제4조)**:
  - **Windows 배포본**(설치판 `SsakSsakMacro-Setup.exe`, 무설치판 `SsakSsakMacro-Portable.zip`)은 **PyInstaller `--onedir`**(폴더형)입니다. 설치 폴더의 `_internal/` 안 `.pyd`/`.dll` 파일을 호환되는 버전으로 직접 바꿔 넣을 수 있습니다(앱 안 업데이트가 `keep-list.txt` 로 옛 파일을 정리하므로, 직접 바꾼 파일은 다음 업데이트 때 새 버전 파일로 되돌아갑니다).
  - **macOS 배포본**(`SsakSsakMacro.app`)은 **PyInstaller `--onefile`** 모드입니다. 이 경우 내부 `.pyd`/`.dll`/`.so` 파일이 실행 파일 아카이브 안에 압축되어 있어, 설치 폴더에서 파일을 직접 덮어쓰는 방식으로는 라이브러리를 교체할 수 없습니다.
  - 대신 LGPL-3.0에 따른 라이브러리 교체 권리를 행사하려면 아래 두 가지 방법을 사용할 수 있습니다:
    1. **소스에서 직접 실행**: 공식 저장소의 `app.py`와 `requirements.txt`를 사용해 원하는 호환 버전의 `PySide6`/`shiboken6`를 설치한 가상환경에서 `python app.py`로 실행
    2. **원하는 라이브러리로 재빌드 (`--onedir` 또는 `--onefile`)**: 가상환경에 호환 버전의 `PySide6`/`shiboken6`를 설치한 뒤 `build.bat`/`build_mac.sh` 또는 `pyinstaller --onedir ... app.py`로 재빌드 (`--onedir`로 빌드하면 `_internal/` 폴더 내 `.pyd`/`.dll` 파일을 직접 교체할 수 있습니다)

---

## 3. pynput

- **라이선스**: GNU Lesser General Public License v3.0 (`LGPL-3.0-only`)
- **저작권**: Copyright (c) Moses Palmér
- **출처**: https://github.com/moses-palmer/pynput
- **라이선스 전문**: https://www.gnu.org/licenses/lgpl-3.0.html
- **용도**: 전역 단축키(`F8`/`F9`/`F10`) 감지 및 마우스 위치 조회·클릭 제어
- **번들 방식 및 교체 권리**: `PySide6`와 마찬가지로 Windows는 폴더형(`_internal/`)으로, macOS는 `--onefile` 안에 번들됩니다. 호환 버전으로 교체하려면 Windows는 `_internal/` 안 파일을 바꾸고, 그 밖에는 소스 실행(`python app.py`) 또는 재빌드(`--onedir`/`--onefile`)를 쓰면 됩니다.

---

## 4. Pretendard (번들 폰트)

- **라이선스**: SIL Open Font License 1.1 (`OFL-1.1`)
- **저작권**: Copyright (c) 2021 Kil Hyung-jin (orioncactus)
- **출처**: https://github.com/orioncactus/pretendard
- **라이선스 전문**: https://scripts.sil.org/OFL
- **포함 파일**: `fonts/PretendardVariable.ttf`, 라이선스 전문 [fonts/LICENSE](fonts/LICENSE). 파일은 원본 그대로이며, 앱이 켜질 때 메모리에서 쓰는 굵기(600·700·800)만 고릅니다.
- **고지**: 본 폰트는 SIL Open Font License 1.1 조건에 따라 앱 UI 표시 용도로 번들되며, 폰트 파일 자체의 단독 유료 판매는 금지됩니다.

---

## 5. PyInstaller

- **라이선스**: GNU General Public License v2.0 or later WITH PyInstaller Bootloader Exception (`GPL-2.0-or-later WITH Bootloader-exception`)
- **저작권**: Copyright (c) PyInstaller Development Team
- **출처**: https://pyinstaller.org/
- **라이선스 전문**: https://github.com/pyinstaller/pyinstaller/blob/develop/COPYING.txt
- **용도**: Python 애플리케이션 패키징 도구 및 실행 파일 부트로더
- **고지**: 배포 실행 파일에는 PyInstaller 전체가 아니라 부트로더만 포함됩니다. PyInstaller의 명시적 부트로더 예외 조항에 따라, 부트로더를 사용해 빌드한 실행 파일에는 GPL 라이선스가 전파되지 않습니다.

---

## 6. Lucide Icons / Feather Icons (화면 안 작은 아이콘)

- **라이선스**: ISC License (Lucide Icons) / MIT License (Feather Icons 파생 아이콘)
- **저작권**: Copyright (c) Lucide Icons and Contributors / Copyright (c) 2013-present Cole Bemis
- **출처**: https://lucide.dev/
- **쓰는 곳**: `ui_kit.py`의 단추 그림과 `assets/ui/`의 위아래 화살표. 앱 아이콘과 캐릭터 그림은 싹싹김치가 만든 그림입니다.
- **전문 위치**: [assets/brand/LUCIDE-LICENSE.txt](assets/brand/LUCIDE-LICENSE.txt)

---

## 7. six (`pynput` 런타임 의존성)

- **라이선스**: MIT License (`MIT`)
- **저작권**: Copyright (c) 2010-2024 Benjamin Peterson
- **출처**: https://github.com/benjaminp/six
- **라이선스 전문**: https://github.com/benjaminp/six/blob/master/LICENSE
- **포함 방식**: `pynput`의 전이 의존성으로 PyInstaller 번들에 포함됩니다.

---

## 7-1. cryptography 51.0.1 · cffi 2.1.1 · pycparser 3.12 (앱 안 업데이트의 서명 확인)
- **라이선스:** cryptography `Apache-2.0 OR BSD-3-Clause`(전문: `licenses/CRYPTOGRAPHY-APACHE-2.0.txt`, `licenses/CRYPTOGRAPHY-BSD-3.txt`) · cffi `MIT-0`(`licenses/CFFI-LICENSE.txt`) · pycparser `BSD-3-Clause`(`licenses/PYCPARSER-BSD-3.txt`)
- **출처**: https://pypi.org/project/cryptography/ · https://pypi.org/project/cffi/ · https://pypi.org/project/pycparser/
- **용도**: 업데이트 안내에 붙은 게시자의 Ed25519 서명을 확인할 때만 불러옵니다(앱을 켤 때는 불러오지 않습니다). Windows 폴더형 묶음에 들어갑니다.

---

## 8. PyObjC (`pyobjc-core`, `pyobjc-framework-Cocoa`, `pyobjc-framework-Quartz` — macOS 전용)

- **라이선스**: MIT License (`MIT`)
- **저작권**: Copyright (c) 2002-2025 Ronald Oussoren and contributors
- **출처**: https://github.com/ronaldoussoren/pyobjc
- **라이선스 전문**: https://github.com/ronaldoussoren/pyobjc/blob/master/pyobjc-core/License.txt
- **포함 방식**: macOS 빌드(`SsakSsakMacro.app`)에서 `pynput`의 macOS 백엔드 의존성으로 번들에 포함됩니다. (Windows 빌드에는 포함되지 않습니다.)

---

## 9. OpenSSL (3.0.16, 3.5.9)

- **라이선스**: Apache License 2.0 (전문: `licenses/PSF-2.0.txt` 안의 Apache License 2.0)
- **소스**: https://github.com/openssl/openssl/releases
- **포함 방식**: `libssl-3*.dll`, `libcrypto-3*.dll` (Python 의 `ssl` 과 Qt 의 TLS 플러그인용, Windows 실행 파일)

---

## 10. Microsoft Visual C++ 런타임 / Universal CRT

- **라이선스**: Microsoft Distributable Code (`licenses/PSF-2.0.txt` 의 Windows 추가 조건)
- **포함 방식**: `VCRUNTIME140*.dll`, `MSVCP140*.dll`, `ucrtbase.dll`, `api-ms-win-*.dll` 을 고치지 않고 포함

---

## 요약 표

| 구성요소 | 라이선스 | 포함/사용 방식 | LGPL 교체 방법 |
|---|---|---|---|
| Python | PSF-2.0 | 런타임 번들 | 해당 없음 |
| PySide6 / shiboken6 | LGPL-3.0-only | `--onefile` 내부 동적 라이브러리 번들 | 소스 실행 또는 `--onedir`/`--onefile` 재빌드 |
| pynput | LGPL-3.0-only | `--onefile` 내부 모듈 번들 | 소스 실행 또는 `--onedir`/`--onefile` 재빌드 |
| Pretendard | SIL OFL-1.1 | `fonts/*.ttf` 리소스 번들 | 해당 없음 |
| PyInstaller | GPL-2.0-or-later + Bootloader Exception | 빌드 도구 / 부트로더 | 해당 없음 (예외 적용) |
| Lucide / Feather | ISC / MIT | `ui_kit.py`, `assets/ui/` 아이콘 | 해당 없음 |
| six | MIT | `pynput` 전이 의존성 번들 | 해당 없음 |
| cryptography / cffi / pycparser | Apache-2.0 OR BSD-3-Clause / MIT-0 / BSD-3-Clause | 앱 안 업데이트 서명 확인(Windows 폴더형) | 해당 없음 |
| PyObjC (macOS 전용) | MIT | macOS `.app` 내 `pynput` 백엔드 번들 | 해당 없음 |

---

## 라이선스 문의

제3자 라이선스 고지 또는 준수와 관련해 보완이 필요한 사항이 있으면 공식 GitHub 저장소의 [Issues](https://github.com/gyqls051-arch/ssakssak-mouse-macro/issues)로 알려 주세요.
