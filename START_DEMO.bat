@echo off
rem BidirFlow live demo: Ethereum mainnet plus 3 planted wash pairs and 2 planted rings.
rem Double-click this file. Keep this window open during the demo; close it to stop.
cd /d "%~dp0"
title BidirFlow live demo
echo Starting BidirFlow on live Ethereum (warm-up takes about 30 seconds)...
echo The planted demo addresses are printed below - copy one to ask about it.
echo.
start "" cmd /c "timeout /t 20 /nobreak >nul & start http://localhost:8768"
python dashboard\server.py --warm-blocks 150 --inject --port 8768
pause
