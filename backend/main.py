"""myAISky - AI Weather & Agent Monitoring Dashboard 백엔드.

실행 (프로젝트 루트에서):
    uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
    또는 run.bat 더블클릭
"""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.database import fetch_weather_logs, init_db, insert_weather_log
from backend.weather import DEFAULT_LOCATION, KST, get_current_weather

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

# 프론트엔드 자산 위치: <root>/frontend
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()  # 서버 시작 시 backend/weather_logs.db 및 테이블 자동 생성
    yield


app = FastAPI(title="myAISky", version="0.2.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/weather")
def api_weather(
    nx: int = Query(DEFAULT_LOCATION["nx"], ge=1, le=149, description="기상청 격자 X"),
    ny: int = Query(DEFAULT_LOCATION["ny"], ge=1, le=253, description="기상청 격자 Y"),
    save: bool = Query(True, description="조회 결과를 weather_logs에 적재할지 여부"),
) -> dict:
    data = get_current_weather(nx, ny)
    log_id = None
    # 데모 데이터(실측 아님)는 weather_logs에 적재하지 않는다.
    if save and data["source"] == "kma":
        log_id = insert_weather_log(
            temperature=data["temperature_c"],
            condition=data["status"],
            timestamp=data["observed_at"],
        )
    is_default = (nx, ny) == (DEFAULT_LOCATION["nx"], DEFAULT_LOCATION["ny"])
    return {
        "location": DEFAULT_LOCATION["name"] if is_default else f"격자 ({nx}, {ny})",
        "nx": nx,
        "ny": ny,
        "log_id": log_id,
        **data,
    }


@app.get("/api/weather/logs")
def api_weather_logs(limit: int = Query(50, ge=1, le=500)) -> dict:
    items = fetch_weather_logs(limit=limit)
    return {"count": len(items), "items": items}


@app.get("/api/health")
def api_health() -> dict:
    return {
        "status": "ok",
        "kma_key_configured": bool(os.getenv("KMA_SERVICE_KEY")),
        "time": datetime.now(KST).isoformat(timespec="seconds"),
    }
