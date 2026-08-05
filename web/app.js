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

const SOURCE_LABELS = { "ai-edr": "ai-edr", "loki-protection": "Loki Protection" };

// ログソースが物理的に存在しない(missing)のはツール未インストールの正常な状態だが、
// 存在するのに読み取り権限が無い(unreadable)場合は「イベントが起きていない」のか
// 「見えていないだけ」なのか区別が付かず、インシデント調査を誤らせかねない。
// GET /eventsは黙って空リストにするため、GET /sourcesで実際の状態を確認し、
// unreadableなソースがあれば警告バナーで正直に伝える(missingでは出さない)。
async function refreshSourceWarning(token) {
  const banner = document.getElementById("source-warning");
  if (!token) return;

  try {
    const res = await fetch("/sources", { headers: { Authorization: `Bearer ${token}` } });
    if (!res.ok) return;
    const sources = await res.json();

    const unreadable = Object.entries(sources).filter(([, info]) => info.status === "unreadable");
    if (unreadable.length === 0) {
      banner.hidden = true;
      banner.textContent = "";
      return;
    }

    const parts = unreadable.map(
      ([name, info]) => `${SOURCE_LABELS[name] ?? name}(${info.path})`
    );
    banner.innerHTML =
      "<strong>権限エラー: </strong>" +
      `${parts.join("、")} を読み取れないため、このソースのイベントは表示されません。` +
      " ファイルの読み取り権限を確認してください。";
    banner.hidden = false;
  } catch (e) {
    // 取得に失敗しても致命的ではないので、バナーの状態は変えずに次回のポーリングに委ねる。
  }
}

// T4-2: ai-edrのcontrol_api(GET /pending, GET /sensor/quarantine)を読み取り専用で中継した
// パネル。ai-edrが未起動/トークン未検出の場合はバックエンドが503を返すので、その場合は
// 「接続できません」と表示するだけに留め、Watchtower自体は問題なく動き続ける。

function renderPendingItem(entry) {
  const li = document.createElement("li");
  li.className = "ai-edr-item";

  const time = document.createElement("time");
  time.className = "ai-edr-item-time";
  time.textContent = formatDateTime(entry.created_at);
  li.appendChild(time);

  const action = document.createElement("span");
  action.className = "ai-edr-item-title";
  action.textContent = entry.action?.action ?? "?";
  li.appendChild(action);

  if (entry.reason) {
    const reason = document.createElement("span");
    reason.className = "ai-edr-item-detail";
    reason.textContent = entry.reason;
    li.appendChild(reason);
  }

  return li;
}

function renderQuarantineItem(entry) {
  const li = document.createElement("li");
  li.className = "ai-edr-item";

  const path = document.createElement("span");
  path.className = "ai-edr-item-title";
  path.textContent = entry.original_path ?? entry.id ?? "?";
  li.appendChild(path);

  return li;
}

function renderAiEdrList(listEl, entries, renderItem, emptyText) {
  listEl.innerHTML = "";
  if (entries.length === 0) {
    const li = document.createElement("li");
    li.className = "empty-state";
    li.textContent = emptyText;
    listEl.appendChild(li);
    return;
  }
  for (const entry of entries) {
    listEl.appendChild(renderItem(entry));
  }
}

async function fetchAiEdr(path, token) {
  return fetch(path, { headers: { Authorization: `Bearer ${token}` } });
}

async function refreshAiEdrPanel(token) {
  const statusEl = document.getElementById("ai-edr-status");
  const pendingList = document.getElementById("ai-edr-pending-list");
  const quarantineList = document.getElementById("ai-edr-quarantine-list");

  if (!token) {
    statusEl.textContent = "認証トークンがありません。";
    return;
  }

  try {
    const [pendingRes, quarantineRes] = await Promise.all([
      fetchAiEdr("/ai-edr/pending", token),
      fetchAiEdr("/ai-edr/quarantine", token),
    ]);

    if (pendingRes.status === 503 || quarantineRes.status === 503) {
      statusEl.textContent = "ai-edrのcontrol APIに接続できません(未起動、またはトークン未検出)。";
      pendingList.innerHTML = "";
      quarantineList.innerHTML = "";
      return;
    }
    if (!pendingRes.ok || !quarantineRes.ok) {
      throw new Error("ai-edr連携の取得に失敗しました");
    }

    const pending = await pendingRes.json();
    const quarantine = await quarantineRes.json();

    statusEl.textContent = `承認待ち ${pending.length}件 / 隔離中 ${quarantine.length}件`;
    renderAiEdrList(pendingList, pending, renderPendingItem, "承認待ちのアクションはありません。");
    renderAiEdrList(quarantineList, quarantine, renderQuarantineItem, "隔離中のファイルはありません。");
  } catch (e) {
    statusEl.textContent = "ai-edr連携の取得でエラーが発生しました。";
  }
}

function main() {
  const token = resolveToken();

  const filterBar = document.getElementById("filter-bar");
  filterBar.addEventListener("submit", (e) => e.preventDefault());
  filterBar.addEventListener("input", () => refreshEvents(token));
  filterBar.addEventListener("change", () => refreshEvents(token));

  const tick = () => {
    refreshEvents(token);
    refreshSourceWarning(token);
    refreshAiEdrPanel(token);
  };
  tick();
  setInterval(tick, POLL_INTERVAL_MS);
}

main();
