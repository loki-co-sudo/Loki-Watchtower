// Loki Watchtower フロントエンド。ビルド無しの素のJS(ai-edrのgui/dist/app.jsと同じ方針)。
// GET /events をポーリングして一覧表示するだけの読み取り専用ビューア。

const POLL_INTERVAL_MS = 3000;

function formatDateTime(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("ja-JP");
  } catch {
    return iso;
  }
}

function eventDetailText(event) {
  const { ts, source, event_type, severity, ...rest } = event;
  return JSON.stringify(rest.raw ?? {});
}

async function fetchEvents() {
  const res = await fetch("/events?limit=200");
  if (!res.ok) {
    throw new Error(`GET /events failed: ${res.status}`);
  }
  return res.json();
}

function renderEventRow(event) {
  const li = document.createElement("li");
  li.className = `event-row source-${event.source}`;

  const time = document.createElement("time");
  time.className = "event-time";
  time.textContent = formatDateTime(event.ts);
  li.appendChild(time);

  const source = document.createElement("span");
  source.className = "event-source-badge";
  source.textContent = event.source;
  li.appendChild(source);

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

async function refreshEvents() {
  const list = document.getElementById("event-list");
  const statusPill = document.getElementById("status-pill");
  try {
    const events = await fetchEvents();
    statusPill.textContent = `接続中(${events.length}件)`;
    statusPill.className = "status-pill status-pill--ok";

    list.innerHTML = "";
    if (events.length === 0) {
      const li = document.createElement("li");
      li.className = "empty-state";
      li.textContent = "イベントがまだありません。";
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

refreshEvents();
setInterval(refreshEvents, POLL_INTERVAL_MS);
