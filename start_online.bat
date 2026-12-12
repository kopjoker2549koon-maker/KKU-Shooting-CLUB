@echo off
chcp 65001 >nul
title KKU Shooting Club - Online Gateway (KoldP)
color 0B
cd /d "%~dp0"
py online_launcher.py
pause
