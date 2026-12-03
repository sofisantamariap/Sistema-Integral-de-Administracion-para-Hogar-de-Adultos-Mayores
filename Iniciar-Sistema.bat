@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==================================================
echo   Fundacion Maria - preparar e iniciar el sistema
echo ==================================================
echo.

echo [1/4] Comprobando si la carpeta admite actualizaciones...
if exist ".git" (
  where git >nul 2>nul
  if not errorlevel 1 (
    echo Actualizando el codigo desde GitHub...
    git pull --ff-only
    if errorlevel 1 (
      echo No se pudo actualizar con git pull. Revise el mensaje de arriba.
      pause
      exit /b 1
    )
  )
) else (
  echo Carpeta extraida del ZIP. Se usara el codigo local.
)
echo.

if not exist ".venv\Scripts\python.exe" (
  echo [2/4] Creando el entorno de Python .venv - solo la primera vez...
  py -3.12 -m venv .venv 2>nul
  if not exist ".venv\Scripts\python.exe" python -m venv .venv
  if not exist ".venv\Scripts\python.exe" (
    echo.
    echo No se encontro Python. Instale Python 3.12 desde python.org
    echo y marque la casilla "Add python.exe to PATH". Luego vuelva a abrir este archivo.
    pause
    exit /b 1
  )
) else (
  echo [2/4] El entorno de Python .venv ya existe.
)
echo.

echo [3/4] Instalando o verificando dependencias...
".venv\Scripts\python.exe" -m pip install -q -r Backend\requirements.txt
if errorlevel 1 (
  echo.
  echo No se pudieron instalar las dependencias. Revise el mensaje de arriba.
  pause
  exit /b 1
)
echo.

echo [4/4] Iniciando el sistema...
echo Cuando aparezca "Running on http://127.0.0.1:5000" abra esa direccion en el navegador.
echo Para detener el sistema presione Ctrl + C o cierre esta ventana.
echo.
".venv\Scripts\python.exe" Backend\iniciar_roles.py %*
set "FM_EXIT_CODE=%ERRORLEVEL%"
echo.
pause
exit /b %FM_EXIT_CODE%
