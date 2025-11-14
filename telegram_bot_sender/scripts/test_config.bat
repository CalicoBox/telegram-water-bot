@echo off
chcp 65001 > nul
echo.
echo ============================================
echo      Telegram Bot Sender 配置测试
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

echo 🔍 正在测试配置文件...
echo.

:: 测试配置文件
python main.py --test-config

if %errorlevel% equ 0 (
    echo.
    echo ============================================
    echo            ✅ 配置测试通过！
    echo ============================================
    echo.
    echo 🎉 您的配置文件格式正确，可以启动程序了
    echo.
    echo 📋 后续操作：
    echo   • 运行 scripts\start.bat 启动程序
    echo   • 查看 logs\ 目录下的运行日志
    echo   • 使用 Ctrl+C 停止程序
) else (
    echo.
    echo ============================================
    echo            ❌ 配置测试失败！
    echo ============================================
    echo.
    echo 🔧 请检查并修正以下问题：
    echo   • Bot Token 是否正确设置
    echo   • 群组ID 是否有效
    echo   • 消息文件路径是否存在
    echo   • YAML 语法是否正确
    echo.
    echo 💡 提示：
    echo   • Bot Token 从 @BotFather 获取
    echo   • 群组ID 可以用 @userinfobot 获取
    echo   • 检查 config\config.yaml.template 参考格式
)

echo.
pause