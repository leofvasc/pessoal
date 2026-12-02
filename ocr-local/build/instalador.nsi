; Instalador do OCR Local
; Compilar com: makensis -DORIGEM=<pasta montada> -DSAIDA=<arquivo.exe> instalador.nsi
Unicode true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
RequestExecutionLevel user
ManifestDPIAware true

!define NOME "OCR Local"
!define VERSAO "1.0.1"
!define AUTOR "Leonardo Fontes Vasconcelos"
!define CHAVE_DESINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\OCRLocal"
; Mesmo nome usado pelo programa (app.py) para indicar que está aberto
!define MUTEX "Local\OCRLocal_Executando"

!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "LogicLib.nsh"
!include "WinVer.nsh"
!include "x64.nsh"

Var VersaoAnterior
Var TextoBoasVindas

Name "${NOME} ${VERSAO}"
OutFile "${SAIDA}"
InstallDir "$LOCALAPPDATA\Programs\OCR Local"
InstallDirRegKey HKCU "Software\OCRLocal" "Pasta"
BrandingText "${NOME} ${VERSAO} — ${AUTOR}"
VIProductVersion "1.0.1.0"
VIAddVersionKey /LANG=1046 "ProductName" "${NOME}"
VIAddVersionKey /LANG=1046 "FileDescription" "Instalador do ${NOME}"
VIAddVersionKey /LANG=1046 "LegalCopyright" "${AUTOR} — código próprio em CC0 1.0"
VIAddVersionKey /LANG=1046 "CompanyName" "${AUTOR}"
VIAddVersionKey /LANG=1046 "FileVersion" "${VERSAO}"
VIAddVersionKey /LANG=1046 "ProductVersion" "${VERSAO}"

!define MUI_ICON "${ORIGEM}\icone.ico"
!define MUI_UNICON "${ORIGEM}\icone.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Instalação do ${NOME}"
!define MUI_WELCOMEPAGE_TEXT "$TextoBoasVindas"
!define MUI_FINISHPAGE_RUN "$INSTDIR\python\pythonw.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS "-m ocrlocal"
!define MUI_FINISHPAGE_RUN_TEXT "Abrir o ${NOME} agora"
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\LEIA-ME.txt"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "Ler o arquivo LEIA-ME"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${ORIGEM}\LICENCA.txt"
!define MUI_PAGE_CUSTOMFUNCTION_PRE PularPastaNaAtualizacao
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "PortugueseBR"

Function .onInit
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "O ${NOME} exige Windows 10 ou 11.$\r$\n$\r$\nA instalação foi cancelada." /SD IDOK
    Abort
  ${EndIf}
  ${IfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "O ${NOME} exige Windows de 64 bits.$\r$\n$\r$\nA instalação foi cancelada." /SD IDOK
    Abort
  ${EndIf}
  ; Memória física (GlobalMemoryStatusEx; ullTotalPhys no deslocamento 8)
  System::Alloc 64
  Pop $1
  System::Call "*$1(i 64)"
  System::Call "kernel32::GlobalMemoryStatusEx(p r1) i .r2"
  System::Call "*$1(i, i, l .r3)"
  System::Free $1
  ${If} $2 <> 0
    System::Int64Op $3 / 1048576
    Pop $4
    ${If} $4 < 3584
      MessageBox MB_YESNO|MB_ICONEXCLAMATION|MB_DEFBUTTON2 "Este computador tem $4 MB de memória (RAM). O ${NOME} funciona com 4 GB, usando um processo de reconhecimento por vez (mais devagar).$\r$\n$\r$\nInstalar mesmo assim?" /SD IDYES IDYES +2
      Abort
    ${EndIf}
  ${EndIf}
  ReadRegStr $VersaoAnterior HKCU "${CHAVE_DESINST}" "DisplayVersion"
  ${If} $VersaoAnterior != ""
    StrCpy $TextoBoasVindas "Este assistente ATUALIZA o ${NOME} da versão $VersaoAnterior para a versão ${VERSAO}.$\r$\n$\r$\nAs preferências são preservadas.$\r$\n$\r$\nFeche o programa antes de continuar (botão Encerrar, na janela do navegador).$\r$\n$\r$\nClique em Avançar para continuar."
  ${Else}
    StrCpy $TextoBoasVindas "Este assistente instala o ${NOME} ${VERSAO} neste computador, somente para o usuário atual (não exige administrador).$\r$\n$\r$\nO ${NOME} reconhece o texto de PDFs digitalizados sem internet e entrega uma cópia pronta para o Pseudonimizador de PDF.$\r$\n$\r$\nRequisitos: Windows 10 ou 11 de 64 bits e 8 GB de memória (funciona com 4 GB, mais devagar).$\r$\n$\r$\nClique em Avançar para continuar."
  ${EndIf}
FunctionEnd

Function PularPastaNaAtualizacao
  ${If} $VersaoAnterior != ""
  ${AndIf} ${FileExists} "$INSTDIR\python\pythonw.exe"
    Abort
  ${EndIf}
FunctionEnd

!macro EsperarProgramaFechado
  ${Do}
    System::Call "kernel32::OpenMutexW(i 0x00100000, i 0, w '${MUTEX}') p .r6"
    ${If} $6 P= 0
      ${Break}
    ${EndIf}
    System::Call "kernel32::CloseHandle(p r6)"
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "O ${NOME} está em execução.$\r$\n$\r$\nNa janela do navegador, clique em Encerrar o OCR Local (se houver reconhecimento em andamento, aguarde o fim) e clique em Repetir." /SD IDCANCEL IDRETRY +2
    Abort "Instalação cancelada: o programa estava em execução."
  ${Loop}
!macroend

Section "Programa" SecPrograma
  SectionIn RO
  !insertmacro EsperarProgramaFechado
  SetOutPath "$INSTDIR"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\src"
  RMDir /r "$INSTDIR\tessdata"
  File /r "${ORIGEM}\*.*"
  SetOutPath "$INSTDIR"
  CreateDirectory "$SMPROGRAMS\${NOME}"
  CreateShortCut "$SMPROGRAMS\${NOME}\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" "-m ocrlocal" "$INSTDIR\icone.ico" 0 SW_SHOWNORMAL "" "Reconhecimento de texto de PDFs digitalizados, sem internet"
  CreateShortCut "$SMPROGRAMS\${NOME}\Desinstalar ${NOME}.lnk" "$INSTDIR\Desinstalar.exe"
  CreateShortCut "$SMPROGRAMS\${NOME}\Leia-me.lnk" "$INSTDIR\LEIA-ME.txt"
  CreateShortCut "$DESKTOP\${NOME}.lnk" "$INSTDIR\python\pythonw.exe" "-m ocrlocal" "$INSTDIR\icone.ico" 0 SW_SHOWNORMAL "" "Reconhecimento de texto de PDFs digitalizados, sem internet"
  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  ; o Pseudonimizador encontra o OCR Local por esta chave
  WriteRegStr HKCU "Software\OCRLocal" "Pasta" "$INSTDIR"
  WriteRegStr HKCU "Software\OCRLocal" "Versao" "${VERSAO}"
  WriteRegStr HKCU "${CHAVE_DESINST}" "DisplayName" "${NOME}"
  WriteRegStr HKCU "${CHAVE_DESINST}" "DisplayVersion" "${VERSAO}"
  WriteRegStr HKCU "${CHAVE_DESINST}" "Publisher" "${AUTOR}"
  WriteRegStr HKCU "${CHAVE_DESINST}" "DisplayIcon" "$INSTDIR\icone.ico"
  WriteRegStr HKCU "${CHAVE_DESINST}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CHAVE_DESINST}" "UninstallString" "$\"$INSTDIR\Desinstalar.exe$\""
  WriteRegDWORD HKCU "${CHAVE_DESINST}" "NoModify" 1
  WriteRegDWORD HKCU "${CHAVE_DESINST}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "${CHAVE_DESINST}" "EstimatedSize" "$0"
SectionEnd

Section "Uninstall"
  System::Call "kernel32::OpenMutexW(i 0x00100000, i 0, w '${MUTEX}') p .r6"
  ${If} $6 P<> 0
    System::Call "kernel32::CloseHandle(p r6)"
    MessageBox MB_OK|MB_ICONSTOP "O ${NOME} está em execução. Encerre o programa (botão Encerrar, na janela do navegador) e execute a desinstalação de novo." /SD IDOK
    Abort
  ${EndIf}
  Delete "$DESKTOP\${NOME}.lnk"
  RMDir /r "$SMPROGRAMS\${NOME}"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\src"
  RMDir /r "$INSTDIR\tessdata"
  Delete "$INSTDIR\*.*"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${CHAVE_DESINST}"
  DeleteRegKey HKCU "Software\OCRLocal"
  ; preferências e registro técnico (não guardam conteúdo de documentos)
  RMDir /r "$LOCALAPPDATA\OCRLocal"
SectionEnd
