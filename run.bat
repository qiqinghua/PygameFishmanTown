@echo off
rem ============================================================
rem  渔夫小镇 - 启动游戏
rem  双击本文件即可运行；如果报错，窗口会停住让你看清原因
rem ============================================================
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found.
    echo Please double-click setup.bat first.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" main.py
pause
