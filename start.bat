
@echo off
cd /d "%~dp0"

if exist .env (
  for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do if not "%%b"=="" set "%%a=%%b"
)

if not exist .venv (
  python -m venv .venv
  if errorlevel 1 goto :err
  .venv\Scripts\python.exe -m pip install -r requirements.txt
  if errorlevel 1 goto :err
)

if not exist frontend\dist\index.html (
  pushd frontend
  call npm install
  call npm run build
  popd
)

if defined VIRTUAL_ENV (
  "%VIRTUAL_ENV%\Scripts\python.exe" run.py %*
) else (
  .venv\Scripts\python.exe run.py %*
)

goto :eof

:err
echo Setup failed. Check Python dependencies and Node installation.
pause
