@echo off
rem Instala ou atualiza o kinsight no WSL. Dois cliques, ou: instalar-kinsight.cmd [distribuicao]
setlocal
set "DISTRO="
if not "%~1"=="" set "DISTRO=-d %~1"

wsl.exe %DISTRO% -e true >nul 2>&1
if not errorlevel 1 goto instalar
echo O Ubuntu do WSL nao respondeu.
choice /c SN /m "Instalar o Ubuntu 24.04 agora"
if errorlevel 2 goto fim
wsl.exe --install -d Ubuntu-24.04
echo.
echo Reinicie o computador se o Windows pedir. Abra o Ubuntu, crie o usuario e a senha,
echo e de dois cliques neste arquivo de novo.
goto fim

:instalar
wsl.exe %DISTRO% --cd "%~dp0." -e bash ./instalar.sh

:fim
echo.
pause
