@echo off
powershell -NoProfile -Command "Get-ChildItem -Path '%~dp0' -Recurse | Unblock-File" >nul 2>&1
start "" "%~dp0Auto Fishing Pro.exe"
