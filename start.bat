@echo off
cd /d "%~dp0"
start "" http://127.0.0.1:8123
python -m uvicorn app.server:app --host 127.0.0.1 --port 8123
