@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
if not exist "%ProgramFiles%\nodejs\npm.cmd" winget install -e --id OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements
set "PATH=%ProgramFiles%\nodejs;%PATH%"
if not exist .venv "%PY%" -m venv .venv || goto err
.venv\Scripts\python -m pip install -r clips\program\requirements.txt -r clips\build\requirements-build.txt || goto err
curl -L -f -o clips\build\yt-dlp https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp || goto err
.venv\Scripts\python -m PyInstaller --noconfirm --clean --distpath clips\dist --workpath clips\buildtmp clips\build\narezki.spec || goto err
call npm install || goto err
call npm test || goto err
call npm run dist -- -c.productName=StreamStudioTest -c.extraMetadata.productName=StreamStudioTest -c.extraMetadata.version=9.1.0 -c.appId=local.twitchbot.test -c.nsis.shortcutName=StreamStudioTest -c.publish.owner=slanometaoff-maker -c.publish.repo=stream-studio || goto err
if not exist "%APPDATA%\TwitchBotTest" if exist "%APPDATA%\TwitchBot" robocopy "%APPDATA%\TwitchBot" "%APPDATA%\TwitchBotTest" data.json config.json >nul
echo ГОТОВО: тестовый установщик в папке dist. Никуда не отправлено.
explorer dist
pause
exit /b
:err
echo СБОРКА НЕ УДАЛАСЬ. Пришли скриншот этого окна.
pause
