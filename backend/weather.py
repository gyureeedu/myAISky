"""기상 데이터 수집: 기상청 초단기실황(KMA) 조회 + 데모 폴백."""
from __future__ import annotations

import logging
import math
import os
from datetime import datetime, timedelta, timezone

import requests

logger = logging.getLogger("myAISky.weather")

KST = timezone(timedelta(hours=9))  # 한국은 DST가 없으므로 고정 오프셋 사용

# 기상청 단기예보 OpenAPI - 초단기실황조회 (getUltraSrtNcst)
KMA_URL = "http://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"
REQUEST_TIMEOUT = 8  # seconds

DEFAULT_LOCATION = {"name": "서울 중구", "lat": 37.5665, "lon": 126.9780}

PTY_LABELS = {
    0: "강수 없음",
    1: "비",
    2: "비/눈",
    3: "눈",
    5: "빗방울",
    6: "빗방울/눈날림",
    7: "눈날림",
}


def _kma_service_key() -> str:
    # 환경변수에서 매 호출마다 읽어 키 설정 변경을 재시작 없이 반영한다.
    return os.getenv("KMA_SERVICE_KEY", "")


def latlon_to_grid(lat: float, lon: float) -> tuple[int, int]:
    """위경도를 기상청 격자(nx, ny)로 변환 (Lambert 정각원추 투영 공식)."""
    re, grid = 6371.00877 / 5.0, 5.0
    slat1, slat2 = 30.0 * math.pi / 180.0, 60.0 * math.pi / 180.0
    olon, olat = 126.0 * math.pi / 180.0, 38.0 * math.pi / 180.0
    xo, yo = 43, 136

    sn = math.tan(math.pi * 0.25 + slat2 * 0.5) / math.tan(math.pi * 0.25 + slat1 * 0.5)
    sn = math.log(math.cos(slat1) / math.cos(slat2)) / math.log(sn)
    sf = math.tan(math.pi * 0.25 + slat1 * 0.5)
    sf = math.pow(sf, sn) * math.cos(slat1) / sn
    ro = math.tan(math.pi * 0.25 + olat * 0.5)
    ro = re * sf / math.pow(ro, sn)
    ra = math.tan(math.pi * 0.25 + lat * math.pi / 180.0 * 0.5)
    ra = re * sf / math.pow(ra, sn)
    theta = lon * math.pi / 180.0 - olon
    if theta > math.pi:
        theta -= 2.0 * math.pi
    if theta < -math.pi:
        theta += 2.0 * math.pi
    theta *= sn

    x = int(ra * math.sin(theta) + xo + 0.5)
    y = int(ro - ra * math.cos(theta) + yo + 0.5)
    return x, y


def _kma_base_datetime(now: datetime) -> tuple[str, str]:
    """초단기실황은 매시 40분 이후에 해당 정시 자료가 공개되므로 그 전에는 직전 정시를 사용."""
    target = now if now.minute >= 40 else now - timedelta(hours=1)
    return target.strftime("%Y%m%d"), target.strftime("%H00")


def fetch_kma_current(lat: float, lon: float, service_key: str) -> dict:
    """기상청 초단기실황(기온·습도·풍속·강수형태)을 조회한다."""
    nx, ny = latlon_to_grid(lat, lon)
    base_date, base_time = _kma_base_datetime(datetime.now(KST))
    params = {
        "serviceKey": service_key,
        "pageNo": 1,
        "numOfRows": 100,
        "dataType": "JSON",
        "base_date": base_date,
        "base_time": base_time,
        "nx": nx,
        "ny": ny,
    }
    resp = requests.get(KMA_URL, params=params, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    body = resp.json()["response"]
    if body["header"]["resultCode"] != "00":
        raise RuntimeError(f"KMA resultCode={body['header']['resultCode']}")

    items = body["body"]["items"]["item"]
    values = {item["category"]: item["obsrValue"] for item in items}
    pty = int(float(values.get("PTY", 0)))
    label = PTY_LABELS.get(pty, "알 수 없음")

    return {
        "temperature_c": float(values["T1H"]),
        "humidity_pct": float(values.get("REH", 0)),
        "wind_ms": float(values.get("WSD", 0)),
        "precipitation_mm": float(values.get("RN1", 0)),
        "precipitation_type": label,
        "status": label,
        "observed_at": datetime.now(KST).isoformat(timespec="minutes"),
        "source": "kma",
    }


def demo_current() -> dict:
    """API 키가 없거나 호출이 실패했을 때 쓰는 데모 데이터 (실제 관측값 아님)."""
    now = datetime.now(KST)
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


def get_current_weather(lat: float, lon: float) -> dict:
    key = _kma_service_key()
    if not key:
        return {**demo_current(), "note": "KMA_SERVICE_KEY 미설정 - 데모 데이터입니다."}
    try:
        return fetch_kma_current(lat, lon, key)
    except Exception as exc:  # 키 값이 로그/응답에 새지 않도록 예외 타입만 기록
        logger.warning("KMA 호출 실패 (%s)", type(exc).__name__)
        return {**demo_current(), "note": f"기상청 API 호출 실패({type(exc).__name__}) - 데모 데이터입니다."}
