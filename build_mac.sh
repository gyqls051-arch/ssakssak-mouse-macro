#!/bin/bash
# ====================================================================
#   SSAKSSAK MOUSE MACRO - macOS .app Builder
#   사용법: chmod +x build_mac.sh && ./build_mac.sh
# ====================================================================
set -e
cd "$(dirname "$0")"

VENV_DIR=".venv"
if [ ! -x "$VENV_DIR/bin/python" ]; then
    echo "[1/4] 로컬 가상환경(.venv) 생성 중..."
    python3 -m venv "$VENV_DIR"
else
    echo "[1/4] 기존 로컬 가상환경(.venv) 사용..."
fi

echo "[2/4] 고정 빌드 의존성 설치 (requirements-build.txt)..."
"$VENV_DIR/bin/python" -m pip install --upgrade "pip>=24,<26"
"$VENV_DIR/bin/python" -m pip install -r requirements-build.txt

echo ""
echo "[3/4] 단위 테스트 실행..."
PYTHONDONTWRITEBYTECODE=1 QT_QPA_PLATFORM=offscreen "$VENV_DIR/bin/python" -m pytest -o cache_dir="${TMPDIR:-/tmp}/pytest_macro"

echo ""
echo "[4/4] 앱 컴파일 및 ad-hoc 코드 서명... (Pretendard 폰트 포함)"
# macOS에서는 --add-data 구분자가 ':' (Windows는 ';')
"$VENV_DIR/bin/pyinstaller" --noconfirm --onefile --windowed \
    --name "SsakSsakMacro" \
    --osx-bundle-identifier "com.ssakkimchi.macro" \
    --icon "assets/brand/app.icns" --add-data "assets/brand:assets/brand" --add-data "assets/promo:assets/promo" --add-data "assets/ui:assets/ui" --add-data "fonts:fonts" \
    app.py

# 서명이 없으면 macOS가 실행 시마다 다른 앱으로 인식해
# 손쉬운 사용/입력 모니터링 권한을 매번 다시 요구할 수 있다.
codesign --force --deep -s - "dist/SsakSsakMacro.app" || true

echo ""
echo "===================================================================="
echo "  빌드 완료: dist/SsakSsakMacro.app"
echo ""
echo "  첫 실행 시 필요한 권한 (시스템 설정 > 개인정보 보호 및 보안):"
echo "   - 손쉬운 사용(Accessibility): 마우스 클릭 제어"
echo "   - 입력 모니터링(Input Monitoring): F8/F9/F10 전역 단축키"
echo "  앱을 다시 빌드하면 권한을 다시 허용해야 할 수 있습니다."
echo "===================================================================="
