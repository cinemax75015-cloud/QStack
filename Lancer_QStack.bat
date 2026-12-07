@echo off
chcp 65001 >nul
title QStack v1.2.2 - Régie Spectacle Hybride
cd /d "%~dp0"
"%~dp0.venv\Scripts\python.exe" "%~dp0main.py" %*
