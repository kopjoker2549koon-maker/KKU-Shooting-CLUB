@echo off
chcp 65001 >nul
title KKU Shooting Club - Stop Online Gateway
color 0C
cd /d "%~dp0"
echo กำลังปิดระบบ Online Gateway และสลับสถานะเป็น OFFLINE...
taskkill /F /IM cloudflared.exe >nul 2>&1
if exist online_gateway.pid (
    set /p GPID=<online_gateway.pid
    taskkill /F /PID %GPID% >nul 2>&1
    del /q online_gateway.pid >nul 2>&1
)
py online_launcher.py --set-offline
echo เรียบร้อยครับ Sir — หน้าเว็บหลักกลับสู่สถานะ OFFLINE แล้ว
timeout /t 3 >nul
