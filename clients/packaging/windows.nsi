Unicode True
!include "MUI2.nsh"
Name "Agent Hub"
OutFile "${DEST}"
InstallDir "$LOCALAPPDATA\Programs\Agent Hub"
RequestExecutionLevel user
SetCompressor /SOLID lzma
!define MUI_ICON "${BUILD}\agent.ico"
!define MUI_UNICON "${BUILD}\agent.ico"
VIProductVersion "4.3.0.0"
VIAddVersionKey "ProductName" "Agent Hub"
VIAddVersionKey "FileDescription" "Agent Hub 桌面客户端"
VIAddVersionKey "FileVersion" "4.3.0"
VIAddVersionKey "LegalCopyright" "Agent Hub"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\AgentHub.exe"
!define MUI_FINISHPAGE_RUN_NOTCHECKED
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
Section
 SetShellVarContext current
 SetOutPath "$INSTDIR"
 File "/oname=AgentHub.exe" "${BUILD}\windows-amd64.exe"
 File "/oname=SKILL.md" "${SRC}\agent-team\SKILL.md"
 File "/oname=NOTICE.txt" "${SRC}\clients\desktop\NOTICE.txt"
 WriteUninstaller "$INSTDIR\Uninstall.exe"
 CreateShortcut "$SMPROGRAMS\Agent Hub.lnk" "$INSTDIR\AgentHub.exe"
 CreateShortcut "$DESKTOP\Agent Hub.lnk" "$INSTDIR\AgentHub.exe"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AgentHub" "DisplayName" "Agent Hub"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AgentHub" "DisplayVersion" "4.3.0"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AgentHub" "DisplayIcon" "$INSTDIR\AgentHub.exe"
 WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AgentHub" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
SectionEnd
Section "Uninstall"
 SetShellVarContext current
 Delete "$INSTDIR\AgentHub.exe"
 Delete "$INSTDIR\SKILL.md"
 Delete "$INSTDIR\NOTICE.txt"
 Delete "$INSTDIR\Uninstall.exe"
 Delete "$SMPROGRAMS\Agent Hub.lnk"
 Delete "$DESKTOP\Agent Hub.lnk"
 DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AgentHub"
 RMDir "$INSTDIR"
SectionEnd
