@echo off
chcp 65001 > nul
echo.
echo ============================================
echo      Telegram Bot Sender 停止程序
echo ============================================
echo.

:: 查找正在运行的Python进程
echo 🔍 查找正在运行的Bot进程...

:: 使用tasklist查找包含main.py的Python进程
for /f "tokens=2" %%i in ('tasklist /fi "imagename eq python.exe" /fo csv ^| find "python.exe"') do (
    set "pid=%%i"
    set "pid=!pid:"=!"
    
    :: 检查进程是否包含main.py
    wmic process where "processid=!pid!" get commandline /format:list 2>nul | find "main.py" >nul
    if !errorlevel! equ 0 (
        echo 📋 找到Bot进程: PID !pid!
        echo 🛑 正在停止进程...
        taskkill /pid !pid! /f >nul 2>&1
        if !errorlevel! equ 0 (
            echo ✅ 进程已成功停止
        ) else (
            echo ❌ 停止进程失败
        )
        set "found=1"
    )
)

if not defined found (
    echo ℹ️  未找到正在运行的Bot进程
)

:: 额外检查：查找任何包含telegram_bot_sender的进程
echo.
echo 🔍 检查其他相关进程...
tasklist | find "python.exe" >nul
if %errorlevel% equ 0 (
    echo 📋 当前运行的Python进程：
    tasklist /fi "imagename eq python.exe"
) else (
    echo ℹ️  没有运行中的Python进程
)

echo.
echo ============================================
echo              停止操作完成
echo ============================================
echo.
pause