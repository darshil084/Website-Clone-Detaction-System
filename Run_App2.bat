@echo off
start "App2 Server" /min cmd /k "cd /d d:\practice && call myenv\Scripts\activate && python app2.py"
timeout /t 3 /nobreak >nul
start chrome http://127.0.0.1:5001
