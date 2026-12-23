@echo off
python -B -X utf8 "%~dp0scripts\pilot.py" %*
exit /b %errorlevel%
