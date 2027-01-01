@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "GIT=%ProgramFiles%\Git\cmd\git.exe"
if not exist "%GIT%" winget install -e --id Git.Git --accept-source-agreements --accept-package-agreements
if not exist "%GIT%" goto err
set "SAVED=%APPDATA%\stream-studio-login.txt"
if exist "%SAVED%" set /p LOGIN=<"%SAVED%"
if "%LOGIN%"=="" set /p LOGIN=Твой логин на GitHub: 
if "%LOGIN%"=="" goto err
if not exist .git "%GIT%" init -q
"%GIT%" remote remove origin >nul 2>&1
"%GIT%" remote add origin https://github.com/%LOGIN%/stream-studio.git || goto err
"%GIT%" fetch -q origin || goto err
"%GIT%" rev-parse -q --verify origin/stream-studio-next >nul && "%GIT%" reset -q --soft origin/stream-studio-next
"%GIT%" rev-parse -q --verify origin/stream-studio-next >nul || "%GIT%" reset -q --soft origin/main
"%GIT%" add -A || goto err
"%GIT%" -c user.name=%LOGIN% -c user.email=%LOGIN%@users.noreply.github.com commit -q -m "update" || echo Изменений нет
"%GIT%" push origin HEAD:stream-studio-next || goto err
>"%SAVED%" echo %LOGIN%
echo.
echo ОТПРАВЛЕНО в ветку stream-studio-next. Релиз не создаётся, пользователи ничего не получат.
start https://github.com/%LOGIN%/stream-studio/actions
pause
exit /b
:err
echo.
echo НЕ ПОЛУЧИЛОСЬ. Сделай скриншот этого окна и пришли его.
pause
