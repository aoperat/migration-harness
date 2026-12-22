@echo off
rem TOBE latest pull (receive only) + worker diff. SourceTree custom action: Script=this file
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
python "%~dp0tobe-sync.py" %*
