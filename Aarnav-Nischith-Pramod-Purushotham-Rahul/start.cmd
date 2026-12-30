@echo off
rem Sets up CiteScout on the first run, then opens the demo page.
cd /d "%~dp0"
where python >nul 2>nul || (echo Install Python 3.10 or newer first: https://www.python.org & pause & exit /b 1)
where ollama >nul 2>nul || (echo Install Ollama first: https://ollama.com & pause & exit /b 1)
if not exist .venv\Scripts\python.exe python -m venv .venv || goto failed
if not exist .env copy .env.example .env >nul
.venv\Scripts\python -m pip install -q -r requirements.txt || goto failed
ollama pull qwen2.5:7b || goto failed
if not exist data\index\meta.json (.venv\Scripts\python -m cite_scout ingest || goto failed)
.venv\Scripts\python -m streamlit run app.py
goto :eof
:failed
echo Setup stopped. The message above says why. Run start.cmd again to continue.
pause
