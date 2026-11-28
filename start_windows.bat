@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo First run: creating Python environment and installing requirements...
  py -3 -m venv .venv || goto :error
  .venv\Scripts\python.exe -m pip install --upgrade pip || goto :error
  .venv\Scripts\python.exe -m pip install -r requirements.txt || goto :error
)
if not exist .env copy .env.example .env >nul
for /f "usebackq tokens=1,* delims==" %%A in (".env") do if not "%%A"=="" set "%%A=%%B"
.venv\Scripts\python.exe app.py
pause
exit /b 0
:error
echo Setup failed. Install Python 3.12 and retry.
pause
exit /b 1
