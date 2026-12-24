@echo off
chcp 65001 >nul
cd /d "%~dp0.."
title Backtest Perp Bot
python uji\backtest.py cek && python uji\backtest.py jalan
pause
