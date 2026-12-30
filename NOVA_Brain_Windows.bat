@echo off
setlocal EnableExtensions
cd /d "%~dp0"

title NOVA Brain - Laboratorio de Redes Neuronales
echo ===========================================================
echo   NOVA Brain - Laboratorio de Redes Neuronales
echo ===========================================================
echo.

set "PYTHON_CMD="

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 --version >nul 2>&1
    if %errorlevel%==0 set "PYTHON_CMD=py -3"
)

if not defined PYTHON_CMD (
    where python >nul 2>&1
    if %errorlevel%==0 (
        python -c "import sys; raise SystemExit(0 if sys.version_info[0] >= 3 else 1)" >nul 2>&1
        if %errorlevel%==0 set "PYTHON_CMD=python"
    )
)

if not defined PYTHON_CMD (
    where python3 >nul 2>&1
    if %errorlevel%==0 (
        python3 --version >nul 2>&1
        if %errorlevel%==0 set "PYTHON_CMD=python3"
    )
)

if defined PYTHON_CMD (
    echo [NOVA Brain] Iniciando lanzador de escritorio con %PYTHON_CMD%...
    %PYTHON_CMD% "%~dp0launch_nova_brain.py" %*
    if %errorlevel%==0 goto :eof
    echo.
    echo [NOVA Brain] El lanzador Python termino con codigo %errorlevel%.
    echo [NOVA Brain] Abriendo version autonoma en el navegador predeterminado...
) else (
    echo [NOVA Brain] Python 3 no detectado.
    echo [NOVA Brain] Abriendo dist\nova_brain.html directamente en tu navegador...
)

if exist "%~dp0dist\nova_brain.html" (
    start "" "%~dp0dist\nova_brain.html"
) else (
    echo [ERROR] No se encontro dist\nova_brain.html en "%~dp0".
    pause
    exit /b 1
)
endlocal
