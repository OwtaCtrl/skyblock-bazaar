@echo off
rem Double-click (or make a desktop shortcut to this file) to fetch prices,
rem rebuild outputs\Skyblock.xlsx and open it. The window stays open if
rem anything failed, so you can read why.
cd /d "%~dp0"
".venv\Scripts\skyblock.exe" update
if errorlevel 1 pause
