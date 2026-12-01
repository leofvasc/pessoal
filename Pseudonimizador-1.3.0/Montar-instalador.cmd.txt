@echo off
rem Junta as partes do instalador do Pseudonimizador de PDF e confere a integridade.
cd /d "%~dp0"
echo Juntando as partes do instalador...
copy /b Instalar-Pseudonimizador-1.3.0.exe.001+Instalar-Pseudonimizador-1.3.0.exe.002+Instalar-Pseudonimizador-1.3.0.exe.003+Instalar-Pseudonimizador-1.3.0.exe.004 Instalar-Pseudonimizador-1.3.0.exe >nul
if errorlevel 1 goto erro
echo Conferindo a integridade (SHA-256)...
powershell -NoProfile -Command "if ((Get-FileHash -Algorithm SHA256 'Instalar-Pseudonimizador-1.3.0.exe').Hash -eq '1E749FDF704C37C0A32048A9CF6B20DFE0388324A0C099880655F4E07FCC0139') { exit 0 } else { exit 1 }"
if errorlevel 1 goto hash
echo Instalador conferido. Abrindo...
start "" "Instalar-Pseudonimizador-1.3.0.exe"
goto fim
:hash
echo ERRO: o arquivo montado nao confere. Baixe novamente todas as partes para a mesma pasta.
del Instalar-Pseudonimizador-1.3.0.exe
pause
goto fim
:erro
echo ERRO: nao foi possivel juntar as partes. Confira se todas estao nesta pasta.
pause
:fim
