@echo off
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -3.11 -m venv .venv
    if errorlevel 1 goto failed
)
.venv\Scripts\python.exe -c "import fastapi, uvicorn, python_multipart, pymupdf, docx, bs4, reportlab, httpx, charset_normalizer, yaml" >nul 2>&1
if errorlevel 1 (
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    if errorlevel 1 goto failed
)
.venv\Scripts\python.exe -m reviewdesk --open %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo ReviewDesk could not start. Check the error above. Python 3.11 is required for first-time setup.
pause
exit /b 1
