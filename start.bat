@echo off
rem ShotSage - 源码一键启动（首次运行自动建虚拟环境并装依赖）
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ShotSage] 首次运行：创建虚拟环境并安装依赖，可能需要几分钟...
    where py >nul 2>nul && (py -3.12 -m venv .venv || py -3 -m venv .venv) || python -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo [ShotSage] 未找到 Python 3，请先安装 Python 3.12: https://www.python.org/downloads/
        pause & exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ShotSage] 依赖安装失败，请检查网络后重试。
        pause & exit /b 1
    )
)

echo [ShotSage] 启动中... 首次使用请按窗口里的模型准备向导操作。
".venv\Scripts\python.exe" desktop\main.py
if errorlevel 1 (
    echo [ShotSage] 启动异常，请查看 logs\launcher.log 与 logs\stderr.log
    pause
)
endlocal
