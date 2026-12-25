@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo  KMZForge - Compilacion de Windows (.exe)
echo ============================================

where py >nul 2>nul
if errorlevel 1 (
    set "PYTHON_CMD=python"
) else (
    set "PYTHON_CMD=py -3.11"
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/5] Creando entorno virtual...
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 goto :error
)

set "VENV_PY=.venv\Scripts\python.exe"

echo [2/5] Instalando dependencias...
"%VENV_PY%" -m pip install --upgrade pip >nul
"%VENV_PY%" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :error

echo [3/5] Generando iconos ^(icon.ico / icon_512.png^)...
"%VENV_PY%" scripts\prepare_icons.py
if errorlevel 1 goto :error

echo [4/5] Compilando con PyInstaller...
"%VENV_PY%" -m PyInstaller --noconfirm --clean KMZForge.spec
if errorlevel 1 goto :error

echo [5/5] Listo.
echo.
echo Ejecutable generado en: %CD%\dist\KMZForge.exe
exit /b 0

:error
echo.
echo ERROR: la compilacion fallo. Revisa el mensaje anterior.
exit /b 1
