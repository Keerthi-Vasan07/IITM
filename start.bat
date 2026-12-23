@echo off
setlocal
cd /d "%~dp0"
cd IITM-Infrastructure-Intelligence\frontend
call npm install
call npm run build
cd ..\..\3d-twin\backend
python -m pip install -r requirements.txt
start "IITM API" cmd /k "uvicorn app:app --host 127.0.0.1 --port 8000"
cd ..\frontend
call npm install
call npm run dev -- --host 127.0.0.1
endlocal
