// Loki Watchtower フロントエンド。ビルド無しの素のJS(ai-edrのgui/dist/app.jsと同じ方針)。
// GET /events をポーリングして一覧表示するだけの読み取り専用ビューア。

const POLL_INTERVAL_MS = 3000;
const TOKEN_STORAGE_KEY = "watchtower_token";

// T3-1: サーバーはTauriと違いローカルファイルを直接読めない素のブラウザJSのため、
// `loki-watchtower serve`起動時に表示される`?token=...`付きURLからトークンを受け取る
// (Jupyter Notebookの起動時トークンURLと同じ考え方)。受け取ったら即座にURLから取り除き、
// タブの再読み込みに備えてsessionStorageへ保存する。
function resolveToken() {
  const params = new URLSearchParams(window.location.search);
  const fromUrl = params.get("token");
  if (fromUrl) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, fromUrl);
    const cleanUrl = window.location.pathname + window.location.hash;
    window.history.replaceState(null, "", cleanUrl);
    return fromUrl;
  }
  return sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

function formatDateTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("ja-JP");
  } catch {
    return iso;
  }
}

function eventDetailText(event) {
  return JSON.stringify(event.raw ?? {});
}

function currentFilters() {
  const source = document.getElementById("filter-source").value;
  const severity = document.getElementById("filter-severity").value;
  const q = document.getElementById("filter-q").value.trim();

  const params = new URLSearchParams({ limit: "200" });
  if (source) params.set("source", source);
  if (severity) params.set("severity", severity);
  if (q) params.set("q", q);
  return params;
}

async function fetchEvents(token) {
  const params = currentFilters();
  const res = await fetch(`/events?${params.toString()}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) {
    throw new Error(`GET /events failed: ${res.status}`);
  }
  return res.json();
}

function renderEventRow(event) {
  const li = document.createElement("li");
  li.className = `event-row source-${event.source}${event.correlated ? " correlated" : ""}`;

  const time = document.createElement("time");
  time.className = "event-time";
  time.textContent = formatDateTime(event.ts);
  li.appendChild(time);

  const sourceBadge = document.createElement("span");
  sourceBadge.className = "event-source-badge";
  sourceBadge.textContent = event.source;
  li.appendChild(sourceBadge);

  if (event.severity) {
    const severity = document.createElement("span");
    severity.className = `event-severity severity-${event.severity}`;
    severity.textContent = event.severity;
    li.appendChild(severity);
  }

  const type = document.createElement("span");
  type.className = "event-type";
  type.textContent = event.event_type;
  li.appendChild(type);

  const detail = document.createElement("span");
  detail.className = "event-detail";
  detail.textContent = eventDetailText(event);
  li.appendChild(detail);

  return li;
}

async function refreshEvents(token) {
  const list = document.getElementById("event-list");
  const statusPill = document.getElementById("status-pill");

  if (!token) {
    statusPill.textContent = "トークンが必要です";
    statusPill.className = "status-pill status-pill--error";
    list.innerHTML = "";
    const li = document.createElement("li");
    li.className = "empty-state";
    li.textContent =
      "認証トークンがありません。`loki-watchtower serve` の起動時にコンソールへ表示される " +
      "URL(?token=... 付き)をブラウザで開いてください。";
    list.appendChild(li);
    return;
  }

  try {
    const events = await fetchEvents(token);
    statusPill.textContent = `接続中(${events.length}件)`;
    statusPill.className = "status-pill status-pill--ok";

    list.innerHTML = "";
    if (events.length === 0) {
      const li = document.createElement("li");
      li.className = "empty-state";
      li.textContent = "条件に一致するイベントがありません。";
      list.appendChild(li);
      return;
    }
    for (const event of events) {
      list.appendChild(renderEventRow(event));
    }
  } catch (e) {
    statusPill.textContent = "APIに接続できません";
    statusPill.className = "status-pill status-pill--error";
  }
}

function main() {
  const token = resolveToken();

  const filterBar = document.getElementById("filter-bar");
  filterBar.addEventListener("submit", (e) => e.preventDefault());
  filterBar.addEventListener("input", () => refreshEvents(token));
  filterBar.addEventListener("change", () => refreshEvents(token));

  refreshEvents(token);
  setInterval(() => refreshEvents(token), POLL_INTERVAL_MS);
}

main();
