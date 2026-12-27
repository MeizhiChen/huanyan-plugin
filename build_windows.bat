@echo off
chcp 65001 >nul
setlocal

echo ========================================
echo   焕眼小插件 - Windows 单文件 EXE 打包脚本
echo ========================================
echo.

cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.10+ 并勾选 "Add Python to PATH"。
    pause
    exit /b 1
)

python -c "import tkinter" >nul 2>nul
if errorlevel 1 (
    echo [错误] 当前 Python 环境缺少 tkinter 组件，请在安装 Python 时勾选 "tcl/tk and IDLE"。
    pause
    exit /b 1
)

echo [提示] 正在安装系统托盘依赖与 PyInstaller...
python -m pip install --upgrade -r requirements.txt pyinstaller
if errorlevel 1 (
    echo [错误] 依赖安装失败，请检查网络连接后重试。
    pause
    exit /b 1
)

echo [提示] 开始打包单文件无控制台 EXE...
python -m PyInstaller --clean --noconfirm huanyan_plugin.spec
if errorlevel 1 (
    echo [错误] 打包失败，请查看上方日志。
    pause
    exit /b 1
)

echo.
echo [完成] 可执行文件已生成：
echo   %CD%\dist\焕眼小插件.exe
echo.
pause
