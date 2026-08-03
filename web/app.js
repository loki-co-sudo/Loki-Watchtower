// Loki Watchtower フロントエンド。ビルド無しの素のJS(ai-edrのgui/dist/app.jsと同じ方針)。
// 現時点ではバックエンドAPI(GET /events)が未実装のため、実際の取得・表示ロジックは無い。
// 実装時はai-edrのgui/dist/app.jsのrefreshAudit()相当を参考にできる。

const POLL_INTERVAL_MS = 3000;

async function fetchEvents() {
  // TODO(T1-2/T1-3): GET /events を叩いて表示する。
  // ai-edrのgui/dist/app.jsのrefreshAudit()が参考になる(Bearerトークン認証は
  // T3-1で追加されるまで不要)。
  throw new Error("not implemented yet - see docs/ROADMAP.md T1-2/T1-3");
}

async function refreshEvents() {
  const list = document.getElementById("event-list");
  try {
    await fetchEvents();
  } catch (e) {
    // バックエンド未実装の間は静かに諦める(index.htmlのヒント文で状況を案内済み)。
  }
}

refreshEvents();
setInterval(refreshEvents, POLL_INTERVAL_MS);
