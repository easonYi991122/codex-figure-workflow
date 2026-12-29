@echo off
rem Starts the review-page helper outside the app sandbox. Keep this window open.
chcp 65001 >nul
cd /d "%~dp0"
set "PY="
for %%P in ("python" "py -3") do if not defined PY %%~P -c "import numpy,scipy,PIL,fontTools" >nul 2>nul && set "PY=%%~P"
if not defined PY (
  echo Python 3.10+ with numpy, scipy, Pillow, fonttools was not found.
  echo Run:  python -m pip install -r requirements.txt
  pause
  exit /b 1
)
%PY% tools\fig.py serve %*
pause
