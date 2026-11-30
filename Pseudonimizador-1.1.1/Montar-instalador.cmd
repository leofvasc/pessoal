@echo off
rem Junta as partes do instalador do Pseudonimizador de PDF e confere a integridade.
cd /d "%~dp0"
echo Juntando as partes do instalador...
copy /b Instalar-Pseudonimizador-1.1.1.exe.001+Instalar-Pseudonimizador-1.1.1.exe.002+Instalar-Pseudonimizador-1.1.1.exe.003+Instalar-Pseudonimizador-1.1.1.exe.004 Instalar-Pseudonimizador-1.1.1.exe >nul
if errorlevel 1 goto erro
echo Conferindo a integridade (SHA-256)...
powershell -NoProfile -Command "if ((Get-FileHash -Algorithm SHA256 'Instalar-Pseudonimizador-1.1.1.exe').Hash -eq '7AFB5C223B5F119C0DC59DF38DBCC159FF85AC6D8613DADB3AA6640B8BB5B36C') { exit 0 } else { exit 1 }"
if errorlevel 1 goto hash
echo Instalador conferido. Abrindo...
start "" "Instalar-Pseudonimizador-1.1.1.exe"
goto fim
:hash
echo ERRO: o arquivo montado nao confere. Baixe novamente todas as partes para a mesma pasta.
del Instalar-Pseudonimizador-1.1.1.exe
pause
goto fim
:erro
echo ERRO: nao foi possivel juntar as partes. Confira se todas estao nesta pasta.
pause
:fim
