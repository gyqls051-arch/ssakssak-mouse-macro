# -*- mode: python -*-
# Windows 배포용 단일 exe. build.bat 과 release.yml 이 이 파일로 만든다. macOS 는 build_mac.sh.
import os

a = Analysis(
    ['app.py'],
    datas=[('assets/brand', 'assets/brand'), ('assets/promo', 'assets/promo'),
           ('assets/ui', 'assets/ui'), ('fonts', 'fonts'), ('licenses', 'licenses')],
)

# 쓰지 않는 Qt 부품은 넣지 않는다. Qt Virtual Keyboard 는 GPL 전용(LGPL 아님)이라 배포할 수 없고,
# Qml/Quick 은 그 부품만 쓰며, Qt PDF 와 opengl32sw(Mesa)는 이 앱이 쓰지 않는다.
_DROP = ("qt6virtualkeyboard", "qtvirtualkeyboardplugin", "qt6qml", "qt6quick",
         "qt6pdf", "qpdf.dll", "opengl32sw")


def _keep(entry):
    return not os.path.basename(entry[0]).lower().startswith(_DROP)


a.binaries = [e for e in a.binaries if _keep(e)]
a.datas = [e for e in a.datas if _keep(e)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='SsakSsakMacro',
    console=False,
    upx=False,
    version='version_info.txt',
    icon='assets/brand/app.ico',
)
