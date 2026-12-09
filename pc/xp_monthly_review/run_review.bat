@echo off
REM XP Monthly Account Review, local run. Examples:
REM   run_review.bat --batch 1                                   scheduled batch (Task Scheduler runs this)
REM   run_review.bat --only "Advanced Bionutritionals"            one account, published + Slack
REM   run_review.bat --only "Badass Moto*" --no-publish --dry-slack   every Badass Moto market, build only
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist logs mkdir logs
python monthly_review.py %* > "logs\last_run.log" 2>&1
