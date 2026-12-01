@echo off
rem Junta as 4 partes do instalador do Pseudonimizador de PDF e confere se o arquivo montado esta perfeito.
cd /d "%~dp0"
echo Juntando as partes do instalador...
copy /b Instalar-Pseudonimizador-1.4.0.exe.001+Instalar-Pseudonimizador-1.4.0.exe.002+Instalar-Pseudonimizador-1.4.0.exe.003+Instalar-Pseudonimizador-1.4.0.exe.004 Instalar-Pseudonimizador-1.4.0.exe >nul
if errorlevel 1 goto erro
echo Conferindo se o arquivo montado esta perfeito (SHA-256)...
powershell -NoProfile -Command "if ((Get-FileHash -Algorithm SHA256 'Instalar-Pseudonimizador-1.4.0.exe').Hash -eq 'A2AA7BA5E0290C209794B82D5F847F1FCB14CD4A572C7E320DB33659AAFCED80') { exit 0 } else { exit 1 }"
if errorlevel 1 goto hash
echo Tudo certo. Abrindo o instalador...
start "" "Instalar-Pseudonimizador-1.4.0.exe"
goto fim
:hash
echo ERRO: o arquivo montado esta incompleto ou danificado. Baixe de novo as 4 partes (.001 a .004) para a mesma pasta deste arquivo e tente outra vez.
del Instalar-Pseudonimizador-1.4.0.exe
pause
goto fim
:erro
echo ERRO: nao foi possivel juntar as partes. Confira se as 4 partes (.001 a .004) estao na mesma pasta deste arquivo.
pause
:fim
