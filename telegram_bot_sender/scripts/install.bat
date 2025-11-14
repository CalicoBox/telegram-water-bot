@echo off
chcp 65001 > nul
echo.
echo ============================================
echo   Telegram Bot Sender 安装程序
echo ============================================
echo.

:: 检查Python是否安装
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ Python未安装或未添加到环境变量
    echo 请先安装Python 3.8或更高版本
    echo 下载地址: https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

:: 检查Python版本
echo 🐍 检查Python版本...
python -c "import sys; print(f'Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"
python -c "import sys; exit(0 if sys.version_info >= (3, 8) else 1)"
if %errorlevel% neq 0 (
    echo ❌ Python版本过低，需要3.8或更高版本
    pause
    exit /b 1
)

echo ✅ Python版本检查通过
echo.

:: 创建虚拟环境
echo 📦 创建Python虚拟环境...
if not exist "venv" (
    python -m venv venv
    if %errorlevel% neq 0 (
        echo ❌ 虚拟环境创建失败
        pause
        exit /b 1
    )
    echo ✅ 虚拟环境创建成功
) else (
    echo ✅ 虚拟环境已存在
)
echo.

:: 激活虚拟环境
echo 🔧 激活虚拟环境...
call venv\Scripts\activate.bat

:: 升级pip
echo 📈 升级pip...
python -m pip install --upgrade pip

:: 安装依赖
echo 📚 安装依赖包...
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo ❌ 依赖包安装失败
    echo 请检查网络连接和requirements.txt文件
    pause
    exit /b 1
)
echo ✅ 依赖包安装完成
echo.

:: 创建必要的目录
echo 📁 创建必要目录...
if not exist "config" mkdir config
if not exist "config\messages" mkdir config\messages
if not exist "config\logs" mkdir config\logs
if not exist "logs" mkdir logs
echo ✅ 目录创建完成
echo.

:: 复制配置模板
echo ⚙️ 设置配置文件...
if not exist "config\config.yaml" (
    copy "config\config.yaml.template" "config\config.yaml"
    echo ✅ 配置文件模板已复制
    echo.
    echo ⚠️  重要提示：
    echo    请编辑 config\config.yaml 文件
    echo    至少需要设置以下内容：
    echo    1. telegram.bot_token (从 @BotFather 获取)
    echo    2. telegram.chat_ids (目标群组ID列表)
    echo.
) else (
    echo ℹ️  配置文件已存在，跳过复制
)

:: 创建启动脚本
echo 🚀 创建启动脚本...
(
echo @echo off
echo chcp 65001 ^> nul
echo cd /d "%%~dp0"
echo call venv\Scripts\activate.bat
echo python main.py %%*
echo pause
) > start.bat

(
echo @echo off
echo chcp 65001 ^> nul
echo cd /d "%%~dp0"
echo call venv\Scripts\activate.bat
echo python main.py --test-config
echo pause
) > test_config.bat

echo ✅ 启动脚本创建完成
echo.

:: 测试安装
echo 🧪 测试安装...
python -c "import sys; sys.path.insert(0, 'src'); from src import __version__; print(f'✅ Telegram Bot Sender v{__version__} 安装成功')"
if %errorlevel% neq 0 (
    echo ❌ 安装测试失败
    pause
    exit /b 1
)
echo.

echo ============================================
echo           🎉 安装完成！
echo ============================================
echo.
echo 📋 下一步操作：
echo   1. 编辑 config\config.yaml 配置文件
echo   2. 设置Bot Token和目标群组ID
echo   3. 运行 test_config.bat 测试配置
echo   4. 运行 start.bat 启动程序
echo.
echo 📚 更多帮助：
echo   - 查看 README.md 文档
echo   - 运行 python main.py --help 查看命令行选项
echo   - 检查 logs\ 目录下的日志文件
echo.
echo 🌟 感谢使用 Telegram Bot Sender！
echo.
pause