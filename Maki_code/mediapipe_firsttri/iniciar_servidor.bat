@echo off
REM MaKi - inicia el servidor con el entorno que tiene todo instalado (MediaPipe y el clasificador de gestos).
REM Se abre con doble clic; no hace falta activar el venv.
cd /d "%~dp0"
set "PY=%USERPROFILE%\Desktop\PDBI_G6\Maki_code\venv\Scripts\python.exe"
if not exist "%PY%" (
  echo No se encontro el entorno en %PY%
  pause
  exit /b 1
)
"%PY%" -m uvicorn server:app --host 127.0.0.1 --port 8000
echo.
echo El servidor se cerro (codigo %ERRORLEVEL%). Si fue un cierre inesperado, revisa caidas_servidor.log
pause
