@echo off
chcp 65001 >nul
echo ========================================
echo   百业战协同助手 - 打包工具
echo ========================================
echo.

echo [1/2] 打包客户端...
pyinstaller client.spec --clean --noconfirm
if errorlevel 1 (
    echo 客户端打包失败！
    pause
    exit /b 1
)
echo 客户端打包完成: dist\百业战助手.exe
echo.

echo [2/2] 打包服务端...
pyinstaller server.spec --clean --noconfirm
if errorlevel 1 (
    echo 服务端打包失败！
    pause
    exit /b 1
)
echo 服务端打包完成: dist\百业战服务端.exe
echo.

echo ========================================
echo   打包完成！
echo   客户端: dist\百业战助手.exe
echo   服务端: dist\百业战服务端.exe
echo ========================================
pause
