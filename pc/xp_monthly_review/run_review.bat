@echo off
REM XP Monthly Account Review, local run. Examples:
REM   run_review.bat --batch 1                                   scheduled build (Task Scheduler), hand-off for Claude
REM   run_review.bat --batch 1 --notify                          Slack posts once Claude has published the batch
REM   run_review.bat --only "Advanced Bionutritionals"            one account, hand-off "manual" for Claude
REM   run_review.bat --only "Badass Moto*" --no-publish --dry-slack   every Badass Moto market, build only
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist logs mkdir logs
set LOG=logs\last_run.log
echo %* | find "--notify" >nul && set LOG=logs\last_notify.log
set PY=python
where py >nul 2>&1 && set PY=py -3
%PY% monthly_review.py %* > "%LOG%" 2>&1
