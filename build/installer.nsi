; Майстер встановлення Jarvis. Збирається з build_windows.py
Unicode true
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!include "WinVer.nsh"

Name "Jarvis"
OutFile "${OUT}"
SetCompressor /SOLID lzma
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\Jarvis"
InstallDirRegKey HKCU "Software\Jarvis" "InstallDir"
BrandingText "Jarvis ${VERSION}"
VIProductVersion "${VERSION4}"
VIAddVersionKey /LANG=0 "ProductName" "Jarvis"
VIAddVersionKey /LANG=0 "FileDescription" "Jarvis Setup"
VIAddVersionKey /LANG=0 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "ProductVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "LegalCopyright" ""

!define UNINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\Jarvis"
!define MUI_ICON "jarvis.ico"
!define MUI_UNICON "jarvis.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEFINISHPAGE_BITMAP "wizard.bmp"
!define MUI_WELCOMEPAGE_TEXT "$(M_WELCOME)"
!define MUI_COMPONENTSPAGE_SMALLDESC
; через Провідник, щоб після встановлення від адміністратора сам Jarvis працював зі звичайними правами
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION StartJarvis
!define MUI_FINISHPAGE_RUN_TEXT "$(M_RUN)"

!insertmacro MUI_PAGE_WELCOME
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE DirLeave
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_COMPONENTS
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Ukrainian"
!insertmacro MUI_LANGUAGE "English"

LangString S_MAIN ${LANG_UKRAINIAN} "Jarvis (обов'язково)"
LangString S_MAIN ${LANG_ENGLISH} "Jarvis (required)"
LangString S_DESK ${LANG_UKRAINIAN} "Ярлик на робочому столі"
LangString S_DESK ${LANG_ENGLISH} "Desktop shortcut"
LangString S_AUTO ${LANG_UKRAINIAN} "Запускати разом із Windows"
LangString S_AUTO ${LANG_ENGLISH} "Start with Windows"
LangString S_DATA ${LANG_UKRAINIAN} "Мої команди, пам'ять, налаштування і моделі (до 6 ГБ)"
LangString S_DATA ${LANG_ENGLISH} "My commands, memory, settings and models (up to 6 GB)"
LangString M_RUN ${LANG_UKRAINIAN} "Запустити Jarvis"
LangString M_RUN ${LANG_ENGLISH} "Start Jarvis"
LangString M_WELCOME ${LANG_UKRAINIAN} "Далі можна обрати папку, ярлики та автозапуск.$\r$\n$\r$\nПісля першого запуску Jarvis запропонує завантажити моделі мовлення, близько 620 МБ. Це потрібно один раз."
LangString M_WELCOME ${LANG_ENGLISH} "Next you can choose the folder, shortcuts and startup.$\r$\n$\r$\nOn first launch Jarvis offers to download its speech models, about 620 MB. This happens once."
LangString M_WIN ${LANG_UKRAINIAN} "Потрібна 64-бітна Windows 10 (версія 1809) або новіша."
LangString M_WIN ${LANG_ENGLISH} "64-bit Windows 10 (version 1809) or newer is required."
LangString M_ADMIN ${LANG_UKRAINIAN} "У цю папку можна встановлювати лише з правами адміністратора.$\r$\n$\r$\nПерезапустити майстер із ними? «Ні»: обрати іншу папку."
LangString M_ADMIN ${LANG_ENGLISH} "This folder needs administrator rights.$\r$\n$\r$\nRestart the installer with them? Choose No to pick another folder."
LangString M_BUSY ${LANG_UKRAINIAN} "Jarvis ще працює. Закрий його (правою кнопкою на іконці біля годинника) і натисни «Повторити»."
LangString M_BUSY ${LANG_ENGLISH} "Jarvis is still running. Close it from the icon near the clock and press Retry."

Var Update

Function StartJarvis
  Exec '"$WINDIR\explorer.exe" "$INSTDIR\Jarvis.exe"'
FunctionEnd

!macro CloseJarvis un
Function ${un}CloseJarvis
  IfFileExists "$INSTDIR\Jarvis.exe" 0 done
  nsExec::Exec '"$INSTDIR\Jarvis.exe" --quit'
  Pop $0
  StrCpy $1 0
  again:
    ClearErrors
    FileOpen $0 "$INSTDIR\Jarvis.exe" a      ; працюючу програму відкрити на запис не можна
    IfErrors 0 free
    IntOp $1 $1 + 1
    Sleep 500
    IntCmp $1 30 0 again
    IfSilent fail
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(M_BUSY)" IDRETRY retry
  fail:
    SetErrorLevel 2
    Quit
  retry:
    StrCpy $1 0
    Goto again
  free:
    FileClose $0
  done:
FunctionEnd
!macroend
!insertmacro CloseJarvis ""
!insertmacro CloseJarvis "un."

Function .onInit
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "$(M_WIN)" /SD IDOK
    Abort
  ${EndIf}
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/UPDATE" $1
  ${IfNot} ${Errors}
    StrCpy $Update 1
  ${EndIf}
FunctionEnd

!macro TryWrite result
  StrCpy ${result} 0
  CreateDirectory "$INSTDIR"
  ClearErrors
  FileOpen $9 "$INSTDIR\.jarvis_test" w
  ${IfNot} ${Errors}
    FileClose $9
    Delete "$INSTDIR\.jarvis_test"
    StrCpy ${result} 1
  ${EndIf}
!macroend

; Обрали наявну папку з чужими файлами: створюємо в ній власну, щоб нічого не зачепити
!macro OwnFolder
  ${IfNot} ${FileExists} "$INSTDIR\Jarvis.exe"
    ${DirState} "$INSTDIR" $0
    ${If} $0 == 1
      StrCpy $INSTDIR "$INSTDIR\Jarvis"
    ${EndIf}
  ${EndIf}
!macroend

Function DirLeave
  !insertmacro OwnFolder
  !insertmacro TryWrite $0
  RMDir "$INSTDIR"                              ; прибирає лише порожню папку
  ${If} $0 == 0
    MessageBox MB_YESNO|MB_ICONQUESTION "$(M_ADMIN)" IDYES elevate
    Abort
    elevate:
    ExecShell "runas" "$EXEPATH" '/D=$INSTDIR'
    Quit
  ${EndIf}
FunctionEnd

Section "$(S_MAIN)" SecMain
  SectionIn RO
  !insertmacro OwnFolder
  Call CloseJarvis
  SetOutPath "$INSTDIR"
  ${If} ${FileExists} "$INSTDIR\Jarvis.exe"      ; стара версія прибирається повністю
    RMDir /r "$INSTDIR\app\jarvis"
    RMDir /r "$INSTDIR\runtime"
    RMDir /r "$INSTDIR\models"
  ${EndIf}
  File /r "${STAGE}\*.*"
  File "jarvis.ico"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortCut "$SMPROGRAMS\Jarvis.lnk" "$INSTDIR\Jarvis.exe" "" "$INSTDIR\jarvis.ico"
  WriteRegStr HKCU "Software\Jarvis" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINST}" "DisplayName" "Jarvis"
  WriteRegStr HKCU "${UNINST}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINST}" "DisplayIcon" "$INSTDIR\jarvis.ico"
  WriteRegStr HKCU "${UNINST}" "Publisher" "Jarvis"
  WriteRegStr HKCU "${UNINST}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINST}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNINST}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINST}" "EstimatedSize" ${SIZE_KB}
  WriteRegDWORD HKCU "${UNINST}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINST}" "NoRepair" 1
SectionEnd

Section "$(S_DESK)" SecDesk
  ${If} $Update != 1
    CreateShortCut "$DESKTOP\Jarvis.lnk" "$INSTDIR\Jarvis.exe" "" "$INSTDIR\jarvis.ico"
  ${EndIf}
SectionEnd

Section /o "$(S_AUTO)" SecAuto
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Jarvis" '"$INSTDIR\Jarvis.exe" --tray'
SectionEnd

Section "-після оновлення"
  ${If} $Update == 1
    Call StartJarvis
  ${EndIf}
SectionEnd

Function un.onInit
  Nop
FunctionEnd

Section "un.Jarvis" UnMain
  SectionIn RO
  Call un.CloseJarvis
  RMDir /r "$INSTDIR\app\jarvis"
  RMDir "$INSTDIR\app"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\models"
  Delete "$INSTDIR\Jarvis.exe"
  Delete "$INSTDIR\jarvis.ico"
  Delete "$INSTDIR\THIRD_PARTY.md"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"                              ; лишиться, якщо там є щось чуже
  Delete "$SMPROGRAMS\Jarvis.lnk"
  Delete "$DESKTOP\Jarvis.lnk"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "Jarvis"
  DeleteRegKey HKCU "${UNINST}"
  DeleteRegKey HKCU "Software\Jarvis"
SectionEnd

Section /o "un.$(S_DATA)" UnData
  RMDir /r "$APPDATA\Jarvis"
  RMDir /r "$LOCALAPPDATA\Jarvis"
SectionEnd
