@echo off
rem T-283: compila o "LBP Launcher.exe" (stub nativo, sem console) com o MSVC local. Nao baixa nada.
rem O icone e o do jogo do proprio usuario (user\lbp.ico, que o launcher gera do ICON0): sem ele, sai sem icone.
rem O exe fica na pasta do port e fora do git (*.exe no .gitignore): ele leva o icone do jogo.
setlocal
cd /d "%~dp0"
set "ROOT=%~dp0..\.."
set "OUT=%ROOT%\LBP Launcher.exe"
rem "public <pasta>": o exe do pacote do GitHub ("LBP Launcher.exe"; quem abriu o nome antigo e migrado
rem ao abrir), SEM icone (o do jogo e arte da
rem Sony e nao vai no pacote). Usado pelo kit\montar_pacote.py.
set "MODE=%~1"
if /i "%MODE%"=="public" set "OUT=%~2\LBP Launcher.exe"
set "VC=C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
if not exist "%VC%" (
  for /f "usebackq delims=" %%I in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -property installationPath`) do set "VC=%%I\VC\Auxiliary\Build\vcvars64.bat"
)
call "%VC%" >nul || exit /b 1
set "OBJ=%TEMP%\lbp_stub"
if /i "%MODE%"=="public" set "OBJ=%~2\_stub_obj"
if not exist "%OBJ%" mkdir "%OBJ%"
if /i "%MODE%"=="public" set "TMP=%OBJ%"& set "TEMP=%OBJ%"
set "RES="
if /i not "%MODE%"=="public" if exist "%ROOT%\user\lbp.ico" (
  > "%OBJ%\stub.rc" echo 1 ICON "%ROOT:\=\\%\\user\\lbp.ico"
  rc /nologo /fo "%OBJ%\stub.res" "%OBJ%\stub.rc" || exit /b 1
  set "RES=%OBJ%\stub.res"
)
cl /nologo /utf-8 /O2 /W3 /DUNICODE /D_UNICODE /Fo"%OBJ%\\" abrir_launcher.c %RES% /Fe"%OUT%" /link /SUBSYSTEM:WINDOWS user32.lib shlwapi.lib shell32.lib advapi32.lib || exit /b 1
echo OK: %OUT%
