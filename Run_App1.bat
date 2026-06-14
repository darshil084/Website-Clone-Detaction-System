@echo off
start "App1 Server" /min cmd /k "cd /d d:\practice && call myenv\Scripts\activate && python app.py"
timeout /t 3 /nobreak >nul
start chrome http://127.0.0.1:5000
