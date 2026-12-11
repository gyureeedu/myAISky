"""myAISky - AI Weather & Agent Monitoring Dashboard (1교시 백엔드).

실행:
    uvicorn app:app --reload --host 0.0.0.0 --port 8000

환경변수:
    KMA_SERVICE_KEY  공공데이터포털(data.go.kr)에서 발급받은 기상청 API 인증키 (Decoding 키 권장)
                     미설정 시 데모 데이터로 동작합니다.
"""
from __future__ import annotations

import logging
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("myAISky")

BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BASE_DIR / "images"
KST = timezone(timedelta(hours=9))  # 한국은 DST가 없으므로 고정 오프셋 사용

# 기상청 단기예보 OpenAPI - 초단기실황조회 (getUltraSrtNcst)
KMA_URL = "http://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getUltraSrtNcst"
KMA_SERVICE_KEY = os.getenv("KMA_SERVICE_KEY", "")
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

app = FastAPI(title="myAISky", version="0.1.0")
IMAGE_DIR.mkdir(exist_ok=True)
app.mount("/images", StaticFiles(directory=IMAGE_DIR), name="images")


# ---------------------------------------------------------------------------
# 기상청 격자(nx, ny) 변환 - 기상청 제공 Lambert 정각원추 투영 공식
# ---------------------------------------------------------------------------
def latlon_to_grid(lat: float, lon: float) -> tuple[int, int]:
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


# ---------------------------------------------------------------------------
# 기상 데이터 수집
# ---------------------------------------------------------------------------
def fetch_kma_current(lat: float, lon: float) -> dict:
    """기상청 초단기실황(기온·습도·풍속·강수형태)을 조회한다."""
    nx, ny = latlon_to_grid(lat, lon)
    base_date, base_time = _kma_base_datetime(datetime.now(KST))
    params = {
        "serviceKey": KMA_SERVICE_KEY,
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

    return {
        "temperature_c": float(values["T1H"]),
        "humidity_pct": float(values.get("REH", 0)),
        "wind_ms": float(values.get("WSD", 0)),
        "precipitation_mm": float(values.get("RN1", 0)),
        "precipitation_type": PTY_LABELS.get(pty, "알 수 없음"),
        "status": PTY_LABELS.get(pty, "알 수 없음"),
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
    if not KMA_SERVICE_KEY:
        return {**demo_current(), "note": "KMA_SERVICE_KEY 미설정 - 데모 데이터입니다."}
    try:
        return fetch_kma_current(lat, lon)
    except Exception as exc:  # 키 값이 로그/응답에 새지 않도록 예외 타입만 기록
        logger.warning("KMA 호출 실패 (%s)", type(exc).__name__)
        return {**demo_current(), "note": f"기상청 API 호출 실패({type(exc).__name__}) - 데모 데이터입니다."}


# ---------------------------------------------------------------------------
# 라우트
# ---------------------------------------------------------------------------
@app.get("/api/weather")
def api_weather(
    lat: float = Query(DEFAULT_LOCATION["lat"], ge=-90, le=90),
    lon: float = Query(DEFAULT_LOCATION["lon"], ge=-180, le=180),
) -> dict:
    data = get_current_weather(lat, lon)
    return {"location": DEFAULT_LOCATION["name"] if (lat, lon) == (DEFAULT_LOCATION["lat"], DEFAULT_LOCATION["lon"]) else "사용자 지정 좌표", "lat": lat, "lon": lon, **data}


@app.get("/api/health")
def api_health() -> dict:
    return {"status": "ok", "kma_key_configured": bool(KMA_SERVICE_KEY), "time": datetime.now(KST).isoformat(timespec="seconds")}


@app.get("/", response_class=HTMLResponse)
def dashboard() -> str:
    return HTML_PAGE


HTML_PAGE = """<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>myAISky · AI Weather & Agent Monitoring Dashboard</title>
<style>
  :root {
    --cream: #F8F5EE;
    --ink: #2E2A24;
    --muted: #8A8273;
    --accent: #C8843F;
    --charcoal: #26282B;
    --charcoal-2: #32353A;
    --ok: #7FB77E;
    --warn: #E0B25C;
    --err: #E07A6A;
  }
  * { box-sizing: border-box; }
  html, body { min-height: 100%; }
  body {
    margin: 0;
    font-family: "Pretendard", "Noto Sans KR", "Malgun Gothic", system-ui, sans-serif;
    color: var(--ink);
    background-image: url("/images/sky.jpg");
    background-size: cover;
    background-position: center;
    background-attachment: fixed;
    background-repeat: no-repeat;
    background-color: #9CB8CF;
    padding: 32px 16px;
  }
  .container {
    max-width: 1200px;
    margin: 0 auto;
    background: rgba(248, 245, 238, 0.94);
    border-radius: 24px;
    box-shadow: 0 18px 50px rgba(20, 30, 45, 0.28);
    padding: 32px;
    backdrop-filter: blur(6px);
  }

  /* 헤더 */
  header {
    display: flex; align-items: center; justify-content: space-between;
    flex-wrap: wrap; gap: 16px;
    padding-bottom: 20px; margin-bottom: 24px;
    border-bottom: 1px solid rgba(46, 42, 36, 0.12);
  }
  header h1 { margin: 0; font-size: 2rem; letter-spacing: -0.5px; font-weight: 800; }
  header h1 span { color: var(--accent); }
  header p { margin: 4px 0 0; color: var(--muted); font-size: 0.95rem; }
  .badge {
    display: inline-flex; align-items: center; gap: 8px;
    padding: 8px 14px; border-radius: 999px;
    background: #fff; box-shadow: 0 2px 8px rgba(0,0,0,0.08);
    font-size: 0.85rem; font-weight: 600; color: #3D6B3C;
  }
  .dot {
    width: 9px; height: 9px; border-radius: 50%; background: var(--ok);
    box-shadow: 0 0 0 0 rgba(127,183,126,0.7); animation: pulse 2s infinite;
  }
  @keyframes pulse {
    0% { box-shadow: 0 0 0 0 rgba(127,183,126,0.7); }
    70% { box-shadow: 0 0 0 9px rgba(127,183,126,0); }
    100% { box-shadow: 0 0 0 0 rgba(127,183,126,0); }
  }

  /* 상단 통계 카드 */
  .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 24px; }
  .stat {
    background: #fff; border-radius: 16px; padding: 18px 20px;
    box-shadow: 0 6px 18px rgba(46,42,36,0.08);
  }
  .stat .label { color: var(--muted); font-size: 0.8rem; text-transform: uppercase; letter-spacing: 1px; }
  .stat .value { font-size: 1.8rem; font-weight: 800; margin-top: 6px; }
  .stat .sub { color: var(--muted); font-size: 0.8rem; margin-top: 2px; }

  /* 2분할 레이아웃 */
  .grid-2 { display: grid; grid-template-columns: 1.35fr 1fr; gap: 20px; margin-bottom: 24px; }
  .card {
    background: #fff; border-radius: 18px; padding: 22px;
    box-shadow: 0 6px 18px rgba(46,42,36,0.08);
  }
  .card h2 { margin: 0 0 14px; font-size: 1.05rem; }
  .card h2 small { color: var(--muted); font-weight: 400; margin-left: 6px; }
  #trend { width: 100%; height: 200px; display: block; background: #FCFAF6; border-radius: 12px; }
  .analysis { margin-top: 14px; font-size: 0.92rem; line-height: 1.6; color: #4A443B; }

  .agent {
    background: var(--charcoal); color: #E8E4DC; border-radius: 18px; padding: 22px;
    box-shadow: 0 6px 18px rgba(20,20,20,0.3);
    display: flex; flex-direction: column;
  }
  .agent h2 { margin: 0 0 14px; font-size: 1.05rem; color: #fff; }
  .agent h2 small { color: #9A9A9A; font-weight: 400; margin-left: 6px; }
  #logs {
    flex: 1; min-height: 260px; max-height: 320px; overflow-y: auto;
    background: var(--charcoal-2); border-radius: 12px; padding: 14px;
    font-family: Consolas, "D2Coding", monospace; font-size: 0.8rem; line-height: 1.7;
  }
  .log-line.ok { color: var(--ok); }
  .log-line.warn { color: var(--warn); }
  .log-line.error { color: var(--err); }
  .log-line.info { color: #D6D2C8; }

  /* 수동 제어 패널 */
  .control h2 { margin-bottom: 4px; }
  .control .desc { color: var(--muted); font-size: 0.9rem; margin: 0 0 16px; }
  .buttons { display: flex; flex-wrap: wrap; gap: 12px; }
  button {
    font: inherit; font-weight: 600; cursor: pointer;
    padding: 12px 20px; border-radius: 12px; border: none;
    transition: transform 0.1s, opacity 0.2s;
  }
  button:hover { transform: translateY(-1px); }
  button:disabled { opacity: 0.5; cursor: not-allowed; transform: none; }
  .btn-primary { background: var(--accent); color: #fff; }
  .btn-ghost { background: #EFEAE0; color: var(--ink); }
  #report {
    margin: 16px 0 0; background: #FCFAF6; border-radius: 12px; padding: 16px;
    white-space: pre-wrap; font-size: 0.88rem; line-height: 1.6; min-height: 60px;
    border: 1px dashed rgba(46,42,36,0.2);
  }

  footer { margin-top: 24px; text-align: center; color: var(--muted); font-size: 0.8rem; }

  @media (max-width: 900px) {
    .stats { grid-template-columns: repeat(2, 1fr); }
    .grid-2 { grid-template-columns: 1fr; }
  }
  @media (max-width: 520px) {
    .container { padding: 20px; }
    .stats { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<div class="container">

  <header>
    <div>
      <h1>my<span>AI</span>Sky</h1>
      <p>AI Weather &amp; Agent Monitoring Dashboard</p>
    </div>
    <div class="badge"><span class="dot"></span>24/7 Sandbox Active</div>
  </header>

  <!-- 상단 통계 카드 -->
  <section class="stats">
    <div class="stat"><div class="label">현재 기온</div><div class="value" id="s-temp">--°C</div><div class="sub" id="s-loc">위치 확인 중</div></div>
    <div class="stat"><div class="label">습도</div><div class="value" id="s-hum">--%</div><div class="sub">relative humidity</div></div>
    <div class="stat"><div class="label">풍속</div><div class="value" id="s-wind">-- m/s</div><div class="sub">wind speed</div></div>
    <div class="stat"><div class="label">현재 상태</div><div class="value" id="s-status">--</div><div class="sub" id="s-src">데이터 소스 대기</div></div>
  </section>

  <!-- 2분할: 기상 분석 / AI 에이전트 로그 -->
  <section class="grid-2">
    <div class="card">
      <h2>실시간 기상 데이터 분석 <small>온도 트렌드 (세션 내 동기화 기준)</small></h2>
      <svg id="trend" viewBox="0 0 600 180" preserveAspectRatio="none" aria-label="온도 트렌드"></svg>
      <div class="analysis" id="analysis">동기화를 실행하면 기온 추세와 분석 요약이 표시됩니다.</div>
    </div>

    <div class="agent">
      <h2>AI 에이전트 실시간 로그 <small>agent stream</small></h2>
      <div id="logs"></div>
    </div>
  </section>

  <!-- 하단: 수동 제어 패널 -->
  <section class="card control">
    <h2>Manual Control Panel</h2>
    <p class="desc">데이터 동기화와 리포트 생성을 수동으로 실행합니다.</p>
    <div class="buttons">
      <button class="btn-primary" id="btn-sync" onclick="syncWeather()">데이터 동기화</button>
      <button class="btn-ghost" id="btn-report" onclick="generateReport()">리포트 생성</button>
    </div>
    <pre id="report">아직 생성된 리포트가 없습니다.</pre>
  </section>

  <footer>myAISky · FastAPI backend · 기상 데이터: 기상청 초단기실황 (KMA_SERVICE_KEY 미설정 시 데모 데이터)</footer>
</div>

<script>
  const state = { trend: [], last: null };
  const $ = (id) => document.getElementById(id);
  const stamp = () => new Date().toLocaleTimeString("ko-KR", { hour12: false });

  function log(msg, level = "INFO") {
    const el = document.createElement("div");
    el.className = "log-line " + level.toLowerCase();
    el.textContent = `[${stamp()}] ${level.padEnd(5)} ${msg}`;
    const box = $("logs");
    box.appendChild(el);
    box.scrollTop = box.scrollHeight;
  }

  function setBusy(busy) {
    $("btn-sync").disabled = busy;
    $("btn-sync").textContent = busy ? "동기화 중..." : "데이터 동기화";
  }

  function render(d) {
    state.last = d;
    $("s-temp").textContent = `${d.temperature_c.toFixed(1)}°C`;
    $("s-hum").textContent = `${d.humidity_pct.toFixed(0)}%`;
    $("s-wind").textContent = `${d.wind_ms.toFixed(1)} m/s`;
    $("s-status").textContent = d.status;
    $("s-loc").textContent = `${d.location} · ${d.observed_at.replace("T", " ")}`;
    $("s-src").textContent = d.source === "kma" ? "출처: 기상청 초단기실황" : "출처: 데모 데이터";
    state.trend.push(d.temperature_c);
    if (state.trend.length > 24) state.trend.shift();
    drawTrend();
    $("analysis").textContent = analyze(d);
  }

  function analyze(d) {
    const t = d.temperature_c;
    const feel = t >= 28 ? "더운 편" : t >= 18 ? "쾌적한 편" : t >= 5 ? "선선한 편" : "추운 편";
    const rain = d.precipitation_mm > 0 ? `최근 1시간 강수량 ${d.precipitation_mm}mm.` : "강수는 관측되지 않았습니다.";
    return `현재 기온 ${t.toFixed(1)}°C로 ${feel}입니다. ${rain} 상태는 "${d.status}"입니다.`;
  }

  function drawTrend() {
    const svg = $("trend");
    const data = state.trend;
    if (data.length < 2) {
      svg.innerHTML = '<text x="300" y="95" text-anchor="middle" fill="#8A8273" font-size="14">동기화를 2회 이상 실행하면 추세가 표시됩니다</text>';
      return;
    }
    const W = 600, H = 180, P = 22;
    const min = Math.min(...data) - 1, max = Math.max(...data) + 1;
    const pts = data.map((v, i) => {
      const x = P + i * (W - 2 * P) / (data.length - 1);
      const y = H - P - (v - min) / (max - min) * (H - 2 * P);
      return { x, y, v };
    });
    const line = pts.map(p => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
    const dots = pts.map(p => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.5" fill="#C8843F"/>`).join("");
    svg.innerHTML = `<polyline fill="none" stroke="#C8843F" stroke-width="2.5" points="${line}"/>${dots}`;
  }

  async function syncWeather() {
    setBusy(true);
    log("기상 데이터 동기화 요청 → GET /api/weather");
    try {
      const res = await fetch("/api/weather");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const d = await res.json();
      render(d);
      log(`동기화 완료 · ${d.temperature_c.toFixed(1)}°C · source=${d.source}`, "OK");
      if (d.note) log(d.note, "WARN");
    } catch (e) {
      log(`동기화 실패: ${e.message}`, "ERROR");
    } finally {
      setBusy(false);
    }
  }

  function generateReport() {
    const d = state.last;
    if (!d) {
      log("리포트 생성 전에 데이터 동기화가 필요합니다.", "WARN");
      return;
    }
    const lines = [
      "[myAISky 기상 리포트]",
      `관측 시각 : ${d.observed_at.replace("T", " ")}`,
      `위치      : ${d.location} (${d.lat}, ${d.lon})`,
      `기온      : ${d.temperature_c.toFixed(1)}°C`,
      `습도      : ${d.humidity_pct.toFixed(0)}%`,
      `풍속      : ${d.wind_ms.toFixed(1)} m/s`,
      `강수      : ${d.precipitation_type} (${d.precipitation_mm}mm)`,
      `데이터    : ${d.source === "kma" ? "기상청 초단기실황" : "데모 데이터"}`,
      "",
      analyze(d),
    ];
    $("report").textContent = lines.join("\n");
    log("리포트 생성 완료", "OK");
  }

  window.addEventListener("load", () => {
    log("myAISky 대시보드 초기화");
    syncWeather();
  });
</script>
</body>
</html>
"""
