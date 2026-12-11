"""기상 데이터 수집: 기상청 Open API(초단기실황 + 초단기예보) 조회 + 데모 폴백.

인증키는 환경변수 KMA_SERVICE_KEY에서만 읽습니다 (코드/저장소에 키를 두지 않음).
"""
from __future__ import annotations

import logging
import math
import os
from datetime import datetime, timedelta, timezone

import requests

logger = logging.getLogger("myAISky.weather")

KST = timezone(timedelta(hours=9))  # 한국은 DST가 없으므로 고정 오프셋 사용

KMA_BASE = "http://apis.data.go.kr/1360000/VilageFcstInfoService_2.0"
KMA_OBS_URL = f"{KMA_BASE}/getUltraSrtNcst"  # 초단기실황조회
KMA_FCST_URL = f"{KMA_BASE}/getUltraSrtFcst"  # 초단기예보조회 (하늘상태 SKY)
REQUEST_TIMEOUT = 8  # seconds

# 서울 격자 좌표 (기상청 단기예보 격자 nx, ny)
DEFAULT_LOCATION = {"name": "서울", "nx": 55, "ny": 127}

PTY_LABELS = {
    0: "강수 없음",
    1: "비",
    2: "비/눈",
    3: "눈",
    5: "빗방울",
    6: "빗방울/눈날림",
    7: "눈날림",
}

SKY_LABELS = {1: "맑음", 3: "구름많음", 4: "흐림"}


def _kma_service_key() -> str:
    # 환경변수에서 매 호출마다 읽어 키 설정 변경을 재시작 없이 반영한다.
    return os.getenv("KMA_SERVICE_KEY", "")


def _kst_now() -> datetime:
    return datetime.now(KST)


def _obs_base(now: datetime) -> tuple[str, str]:
    """초단기실황은 매시 40분 이후에 해당 정시 자료가 공개되므로 그 전에는 직전 정시를 사용."""
    target = now if now.minute >= 40 else now - timedelta(hours=1)
    return target.strftime("%Y%m%d"), target.strftime("%H00")


def _fcst_base(now: datetime) -> tuple[str, str]:
    """초단기예보는 매시 45분 이후에 발표되므로 그 전에는 직전 시각(:30) 발표분을 사용."""
    target = now if now.minute >= 45 else now - timedelta(hours=1)
    return target.strftime("%Y%m%d"), target.strftime("%H30")


def _kma_get(url: str, service_key: str, base: tuple[str, str], nx: int, ny: int) -> list[dict]:
    """기상청 응답에서 item 목록을 꺼낸다. 결과 코드가 정상이 아니면 예외."""
    params = {
        "serviceKey": service_key,
        "pageNo": 1,
        "numOfRows": 300,
        "dataType": "JSON",
        "base_date": base[0],
        "base_time": base[1],
        "nx": nx,
        "ny": ny,
    }
    resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    body = resp.json()["response"]
    if body["header"]["resultCode"] != "00":
        raise RuntimeError(f"KMA resultCode={body['header']['resultCode']}")
    return body["body"]["items"]["item"]


def _sky_condition(items: list[dict], hour_key: str) -> str | None:
    """초단기예보 SKY 항목 중 현재 시각(HHMM) 값을 골라 하늘상태 라벨로 변환."""
    sky = [i for i in items if i["category"] == "SKY"]
    if not sky:
        return None
    chosen = next((i for i in sky if i["fcstTime"] == hour_key), sky[0])
    return SKY_LABELS.get(int(float(chosen["fcstValue"])))


def fetch_kma_current(nx: int, ny: int, service_key: str) -> dict:
    """오늘 서울(nx, ny)의 실시간 기온과 날씨 상태를 기상청 API에서 조회한다."""
    now = _kst_now()

    obs_items = _kma_get(KMA_OBS_URL, service_key, _obs_base(now), nx, ny)
    obs = {i["category"]: i["obsrValue"] for i in obs_items}
    pty = int(float(obs.get("PTY", 0)))

    # 강수가 없으면 초단기예보의 하늘상태(맑음/구름많음/흐림)를 상태로 사용
    condition = PTY_LABELS.get(pty, "알 수 없음")
    if pty == 0:
        try:
            fcst_items = _kma_get(KMA_FCST_URL, service_key, _fcst_base(now), nx, ny)
            condition = _sky_condition(fcst_items, now.strftime("%H00")) or PTY_LABELS[0]
        except Exception as exc:  # 예보 실패는 실황 데이터로 대체
            logger.warning("KMA 초단기예보 조회 실패 (%s)", type(exc).__name__)

    return {
        "temperature_c": float(obs["T1H"]),
        "humidity_pct": float(obs.get("REH", 0)),
        "wind_ms": float(obs.get("WSD", 0)),
        "precipitation_mm": float(obs.get("RN1", 0)),
        "precipitation_type": PTY_LABELS.get(pty, "알 수 없음"),
        "status": condition,
        "observed_at": now.isoformat(timespec="minutes"),
        "source": "kma",
    }


def demo_current() -> dict:
    """API 키가 없거나 호출이 실패했을 때 쓰는 데모 데이터 (실제 관측값 아님)."""
    now = _kst_now()
    temp = round(12 + 6 * math.sin((now.hour - 9) / 24 * 2 * math.pi), 1)
    return {
        "temperature_c": temp,
        "humidity_pct": 60.0,
        "wind_ms": 2.0,
        "precipitation_mm": 0.0,
        "precipitation_type": PTY_LABELS[0],
        "status": PTY_LABELS[0],
        "observed_at": now.isoformat(timespec="minutes"),
        "source": "demo",
    }


def get_current_weather(nx: int = DEFAULT_LOCATION["nx"], ny: int = DEFAULT_LOCATION["ny"]) -> dict:
    key = _kma_service_key()
    if not key:
        return {**demo_current(), "note": "KMA_SERVICE_KEY 미설정 - 데모 데이터입니다."}
    try:
        return fetch_kma_current(nx, ny, key)
    except Exception as exc:  # 키 값이 로그/응답에 새지 않도록 예외 타입과 HTTP 상태코드만 기록
        status = getattr(getattr(exc, "response", None), "status_code", None)
        logger.warning("KMA 호출 실패 (%s, HTTP %s)", type(exc).__name__, status or "-")
        return {**demo_current(), "note": f"기상청 API 호출 실패({type(exc).__name__}) - 데모 데이터입니다."}
