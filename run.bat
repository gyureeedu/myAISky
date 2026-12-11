@echo off
REM myAISky 백엔드 실행 스크립트 (프로젝트 루트에서 실행됨)
cd /d "%~dp0"

echo [myAISky] 백엔드 서버를 시작합니다...
echo [myAISky] 대시보드: http://localhost:8000
echo [myAISky] 종료하려면 Ctrl+C 를 누르세요.
echo.

python -m uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

pause
