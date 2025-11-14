@echo off
chcp 65001 > nul
echo.
echo ============================================
echo       Telegram Bot Sender 启动程序
echo ============================================
echo.

:: 切换到脚本所在目录
cd /d "%~dp0"

:: 检查虚拟环境
if not exist "venv\Scripts\activate.bat" (
    echo ❌ 虚拟环境未找到
    echo 请先运行 scripts\install.bat 进行安装
    echo.
    pause
    exit /b 1
)

:: 激活虚拟环境
call venv\Scripts\activate.bat

:: 检查配置文件
if not exist "config\config.yaml" (
    echo ❌ 配置文件不存在: config\config.yaml
    echo 请从 config\config.yaml.template 复制并修改配置
    echo.
    pause
    exit /b 1
)

:: 显示启动信息
echo 🚀 正在启动 Telegram Bot Sender...
echo 📁 工作目录: %CD%
echo ⚙️  配置文件: config\config.yaml
echo 📝 日志文件: logs\bot.log
echo.
echo 💡 使用 Ctrl+C 停止程序
echo.

:: 启动主程序
python main.py %*

:: 检查退出代码
if %errorlevel% equ 0 (
    echo.
    echo ✅ 程序正常退出
) else (
    echo.
    echo ❌ 程序异常退出，错误代码: %errorlevel%
    echo 请检查日志文件 logs\bot.log 获取详细信息
)

echo.
pause