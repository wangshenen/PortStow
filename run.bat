@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/2] Checking dependencies (fastapi, uvicorn, pydantic)...
python -m pip install -q fastapi uvicorn pydantic
echo [2/2] Starting PortStow Platform on http://127.0.0.1:8001 ...
echo       Live Auto Demo (3 Systems): http://127.0.0.1:8001/demo
echo       Studio Direct Demo        : http://127.0.0.1:8001/demo/studio
echo       TOS Admin Direct Demo     : http://127.0.0.1:8001/demo/tos
echo       Legacy 3D Direct Demo     : http://127.0.0.1:8001/demo/legacy
echo       Normal Workbench          : http://127.0.0.1:8001/
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8001/demo"
python main.py
pause
