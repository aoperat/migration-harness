@echo off
rem 마이그레이션 진행 현황 창 (트레이 상주). 이미 떠 있으면 창만 앞으로.
start "" pyw -3.14 "%~dp0migrate-tray.pyw" --show
