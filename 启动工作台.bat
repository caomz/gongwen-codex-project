@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" easy.py serve
) else (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 easy.py serve
  ) else (
    python easy.py serve
  )
)
if errorlevel 1 echo 启动失败。请维护人员先准备 Python 3.11 以上；程序不会自动联网安装。
pause
