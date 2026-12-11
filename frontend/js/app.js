const state = { trend: [], last: null };
const SOURCE_KMA = "Korea Meteorological Administration (KMA)";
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
  $("s-src").textContent = d.source === "kma" ? `출처: ${SOURCE_KMA}` : "출처: 데모 데이터";
  $("analysis").textContent = analyze(d);
}

function analyze(d) {
  const t = d.temperature_c;
  const feel = t >= 28 ? "더운 편" : t >= 18 ? "쾌적한 편" : t >= 5 ? "선선한 편" : "추운 편";
  const rain = d.precipitation_mm > 0 ? `최근 1시간 강수량 ${d.precipitation_mm}mm.` : "강수는 관측되지 않았습니다.";
  return `현재 기온 ${t.toFixed(1)}°C로 ${feel}입니다. ${rain} 상태는 "${d.status}"입니다.`;
}

// DB(weather_logs)에 적재된 이력을 온도 트렌드로 그린다.
async function loadHistory() {
  try {
    const res = await fetch("/api/weather/logs?limit=24");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const { items } = await res.json();
    state.trend = items.slice().reverse().map((row) => row.temperature); // 오래된 → 최신
    drawTrend();
    log(`적재 이력 ${items.length}건 로드 (weather_logs)`);
  } catch (e) {
    log(`이력 로드 실패: ${e.message}`, "WARN");
  }
}

function drawTrend() {
  const svg = $("trend");
  const data = state.trend;
  if (data.length < 2) {
    svg.innerHTML = '<text x="300" y="95" text-anchor="middle" fill="#8A8273" font-size="14">데이터가 2건 이상 쌓이면 추세가 표시됩니다</text>';
    return;
  }
  const W = 600, H = 180, P = 22;
  const min = Math.min(...data) - 1, max = Math.max(...data) + 1;
  const pts = data.map((v, i) => {
    const x = P + i * (W - 2 * P) / (data.length - 1);
    const y = H - P - (v - min) / (max - min) * (H - 2 * P);
    return { x, y };
  });
  const line = pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const dots = pts.map((p) => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.5" fill="#C8843F"/>`).join("");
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
    log(`동기화 완료 · ${d.temperature_c.toFixed(1)}°C · ${d.status}`, "OK");
    log(`데이터 출처: ${d.source === "kma" ? SOURCE_KMA : "데모 데이터 (실측 아님)"}`);
    if (d.log_id !== null) log(`weather_logs 적재 완료 (id=${d.log_id})`, "OK");
    if (d.note) log(d.note, "WARN");
    await loadHistory();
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
    `위치      : ${d.location} (격자 ${d.nx}, ${d.ny})`,
    `기온      : ${d.temperature_c.toFixed(1)}°C`,
    `습도      : ${d.humidity_pct.toFixed(0)}%`,
    `풍속      : ${d.wind_ms.toFixed(1)} m/s`,
    `강수      : ${d.precipitation_type} (${d.precipitation_mm}mm)`,
    `상태      : ${d.status}`,
    `데이터    : ${d.source === "kma" ? SOURCE_KMA : "데모 데이터"}`,
    "",
    analyze(d),
  ];
  $("report").textContent = lines.join("\n");
  log("리포트 생성 완료", "OK");
}

window.addEventListener("load", async () => {
  log("myAISky 대시보드 초기화");
  await loadHistory();
  await syncWeather();
});
