@echo off
rem BidirFlow backup demo: replays 12 recorded hours of Ethereum with planted cases. Needs no internet.
rem Double-click this file. Keep this window open during the demo; close it to stop.
cd /d "%~dp0"
title BidirFlow offline replay demo
echo Starting BidirFlow replay of recorded Ethereum data (no internet needed)...
echo.
start "" cmd /c "timeout /t 10 /nobreak >nul & start http://localhost:8767"
python dashboard\server.py --replay data\eth_transfers.csv.gz --inject --speed 60 --port 8767
pause
