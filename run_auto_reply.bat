@echo off

:: 设置控制台编码为UTF-8
chcp 65001 > nul

echo ===========================================
echo 邮箱AI自动回复工具
echo 功能：自动读取新邮件，使用AI生成回复并发送
echo 支持163邮箱和其他主流邮箱
echo ===========================================
echo.

:: 检查Python是否已安装
python --version > nul 2> nul
if errorlevel 1 (
    echo 错误：未找到Python解释器，请先安装Python 3.6+
    echo 可从 https://www.python.org/ 下载安装
    pause
    exit /b 1
)

:: 检查是否安装了必要的依赖包
echo 检查必要的Python依赖包...
pip show requests > nul 2> nul
if errorlevel 1 (
    echo 正在安装必要的依赖包...
    pip install requests
    if errorlevel 1 (
        echo 错误：安装依赖包失败
        pause
        exit /b 1
    )
)

:: 检查配置文件是否存在
if not exist config.json (
    echo 警告：配置文件 config.json 不存在，将使用默认配置
    echo 请记得在运行后编辑 config.json 文件设置您的邮箱信息
)

:: 启动程序
echo 正在启动邮箱AI自动回复工具...
echo 按 Ctrl+C 可随时退出程序
python qq_email_ai_reply.py

:: 程序结束
echo 程序已退出
pause