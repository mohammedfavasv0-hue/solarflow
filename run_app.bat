@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -m streamlit run app.py --server.address localhost --server.showEmailPrompt false --browser.gatherUsageStats false
pause
