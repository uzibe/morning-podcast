@echo off
rem Daily run for "מחשבות בוקר". Log goes to work\daily.log
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PATH=%PATH%;C:\Users\uzibe\.local\bin
cd /d F:\projects\hebrew-tts-compare\repos\BlueTTS
echo ===== %date% %time% ===== >> F:\projects\morning-podcast\work\daily.log
uv run --with lameenc python F:\projects\morning-podcast\make_episode.py >> F:\projects\morning-podcast\work\daily.log 2>&1
