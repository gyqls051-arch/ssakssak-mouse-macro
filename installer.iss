; 싹싹매크로 설치본 (Inno Setup 6)
; 컴파일: ISCC.exe installer.iss
; 시험 빌드(다른 앱 ID·이름·폴더): ISCC.exe /DTestBuild=1 installer.iss
; 서명 빌드(앱 exe 를 먼저 서명한 뒤 제거기·설치 파일도 서명): ISCC.exe /DSigned=1 /Sssak=<서명 명령> installer.iss
; 공용 설치 규칙과 [Code] 는 installer_common.iss 에 있다. 이 파일은 앱마다 다른 값과 파일 목록만 적는다.
; ※ 한글이 깨지지 않도록 이 파일은 UTF-8(BOM)으로 저장한다.

#ifdef TestBuild
  ; 시험용 설치는 실제 앱과 겹치지 않도록 앱 ID·이름·설치 폴더·바로가기를 모두 다르게 쓴다.
  #define MyAppId "{{6F2C1B9A-7D4E-4A3C-8B51-9E2D0F7A6C34}"
  #define MyAppName "싹싹매크로 시험"
  #define MyDirName "SsakSsakMacro-Test"
  #define MyOutputBaseFilename "SsakSsakMacro-Test-Setup"
  #define MyAppUserModelID "SsakKimchi.MouseMacro.Test"
  #define MySettingsDirName "SsakSsakMacro-Test"
  ; 앱의 단일 실행 잠금 이름(single_instance.py 의 INSTANCE_KEY 앞에 Local\). 앱 안 업데이트 때 앱이 끝나기를 기다리는 데 쓴다.
  ; 시험용은 오너가 쓰는 실제 앱을 기다리지 않도록 이름이 다르다. 시험 앱은 SSAK_MACRO_INSTANCE_KEY 로 같은 이름을 쓴다.
  #define MyAppMutex "Local\SSAKSSAK_MACRO_SINGLE_INSTANCE_v1_Test"
#else
  ; AppId 는 앱 고유 식별자. 한 번 정한 뒤 바꾸지 않는다(바꾸면 업데이트가 아니라 별도 앱으로 설치된다).
  #define MyAppId "{{D3A7B2E4-6C1F-4E9A-B5D2-8A4F1C7E2B90}"
  #define MyAppName "싹싹매크로"
  #define MyDirName "SsakSsakMacro"
  #define MyOutputBaseFilename "SsakSsakMacro-Setup"
  #define MyAppUserModelID "SsakKimchi.MouseMacro"
  ; 앱이 설정과 기록을 저장하는 폴더(%LOCALAPPDATA%\SsakSsakMacro). 무설치판과 같은 폴더를 이어 쓴다.
  #define MySettingsDirName "SsakSsakMacro"
  #define MyAppMutex "Local\SSAKSSAK_MACRO_SINGLE_INSTANCE_v1"
#endif

#define MyAppVersion "1.0.7"
#define MyAppExeName "SsakSsakMacro.exe"
; 폴더형 빌드 결과(dist\SsakSsakMacro\). 빌드 점검용 파일 목록(keep-list.txt)도 그 안에 있다(tools\make_keep_list.py).
#define MyDistDir "SsakSsakMacro"
#define MyRepoURL "https://github.com/gyqls051-arch/ssakssak-mouse-macro"
; 제거 확인 문구에 쓰는 기록 이름. 앱이 %LOCALAPPDATA% 에 저장하는 것.
#define MyDataName "기록"

#include "installer_common.iss"

[Files]
Source: "dist\{#MyDistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs uninsneveruninstall
; 라이선스·제3자 고지·소스 안내는 설치 폴더에도 함께 둔다.
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion uninsneveruninstall
Source: "THIRD_PARTY_LICENSES.md"; DestDir: "{app}"; Flags: ignoreversion uninsneveruninstall
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion uninsneveruninstall
Source: "CHANGELOG.md"; DestDir: "{app}"; Flags: ignoreversion uninsneveruninstall
Source: "licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs createallsubdirs uninsneveruninstall
Source: "fonts\LICENSE"; DestDir: "{app}\fonts"; Flags: ignoreversion uninsneveruninstall
Source: "assets\brand\LUCIDE-LICENSE.txt"; DestDir: "{app}\assets\brand"; Flags: ignoreversion uninsneveruninstall
