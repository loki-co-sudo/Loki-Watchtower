# Loki Watchtower 実装ロードマップ

## 0. このドキュメントの目的と前提

将来のAIエージェントが、上から順に(または依存関係に従って)タスクを拾って実装できるよう、
各タスクに **目的・実装方針・受け入れ条件(テスト)** を明記する。

### 正直な前提

- Loki Watchtowerは**読み取り専用**。ai-edr/Loki Protectionのどちらの設定・状態も
  変更しない(ボタン一つ変える機能も持たせない)。これは意図的な設計判断であり、
  「見るためのツール」と「対応するためのツール(ai-edr/Loki Protection)」を
  混ぜないための境界線。この前提を崩す変更(例: ここからquarantineを復元する機能を
  追加する等)は行わないこと。
- ログの物理的な保存場所・権限はai-edr/Loki Protection側の都合に依存する
  (例: `/var/log/loki-protection.log`はroot書き込みのため、Watchtowerを一般ユーザーで
  動かす場合は読み取り権限の確保が必要になる可能性がある)。Phase 1 T1-1着手時に
  実機で権限を確認すること。

### 対象ログソース(現状把握済み。実装の起点として使ってよい)

| ソース | パス(既定) | 形式 |
|---|---|---|
| ai-edr | `agent_controller/ai_edr_audit.log.jsonl`(相対パス、config.yamlの`audit.log_path`) | JSON Lines。`{"ts": ISO8601(UTC), "event": "...", ...}` |
| Loki Protection | `/var/log/loki-protection.log` | JSON Lines。`{"timestamp": ISO8601(タイムゾーン付き), "event_type": "...", "severity": "info"/"warning"/"critical", "details": {...}}` |

両者はキー名が異なる(`ts`/`timestamp`、`event`/`event_type`)ため、
`loki_watchtower/sources.py`で共通の`Event`形式に正規化する
(**この正規化ロジックは実装・テスト済み**。Phase 1 T1-1は完了扱い)。

---

## Phase 1 ― MVP(最小限のビューア)

### T1-1. ログの読み込みと正規化 ✅実装・テスト済み

- **目的**: 形式の異なる2つのログソースを、共通の`Event`スキーマへ変換する。
- **実装内容**: `loki_watchtower/sources.py`の`parse_ai_edr_line` /
  `parse_loki_protection_line` / `read_events`。
  共通スキーマ: `{"ts": ISO8601文字列, "source": "ai-edr"|"loki-protection",
  "event_type": str, "severity": str|None, "raw": dict(元のレコード全体)}`。
- **受け入れ条件**: `tests/test_sources.py`(実データのサンプル行を使ったテスト)が
  通過すること。**実装済み・通過済み。**

### T1-2. 一覧表示API ✅実装・テスト済み

- **目的**: 正規化した`Event`を時系列でマージし、HTTPで返す。
- **実装内容**: `loki_watchtower/api.py`の`build_app()`。
  `GET /events?limit=200`(既定): 両ソースをマージし、`ts`降順(新しい順)で
  直近`limit`件を返す。`limit`は1以上でない場合422。認証無し・ループバックbindのみ
  (T3-1で認証を追加予定)。`loki_watchtower/cli.py`の`serve`サブコマンドで
  uvicornから起動する。
  ログファイルが存在しない、または読み取り権限が無い場合(実機で
  `/var/log/loki-protection.log`が一般ユーザーから読めないケースを確認)は、
  そのソースを空リストとして扱い500にしない(`sources.read_events()`側で対処)。
- **受け入れ条件**: `tests/test_api.py`(`TestClient`で2ソースのサンプルファイルを
  読み込ませ、`GET /events`が時系列降順で返ることを確認)。**実装済み・通過済み。**

### T1-3. 最低限のWeb UI ✅実装・確認済み

- **目的**: ブラウザで開いて時系列一覧を見られるようにする。
- **実装内容**: `web/index.html` + `web/app.js` + `web/style.css`(ビルド無し)。
  `loki_watchtower/api.py`が`fastapi.staticfiles.StaticFiles`で`web/`を`/`に配信するため、
  `loki-watchtower serve`を起動してブラウザで`http://127.0.0.1:8767/`を開くだけで見られる
  (別途ファイルを開く必要は無い)。`app.js`が`GET /events`を3秒間隔でポーリングし表示する。
  ソース(ai-edr/loki-protection)は色分けしたバッジで見分けられる。
- **受け入れ条件**: 実機で`loki-watchtower serve`を起動し、ブラウザで時系列一覧が
  表示されることを目視確認する。**確認済み(2026-08-05、詳細はHANDOFF.md参照)。**

---

## Phase 2 ― 相関・検索

### T2-1. フィルタ(ソース/重要度/期間)とキーワード検索

- **目的**: ログが増えても目的のイベントを見つけやすくする。
- **実装方針**: `GET /events`にクエリパラメータ(`source`, `severity`, `since`, `q`)を追加。
  フロントエンドにフィルタUIを追加。
- **受け入れ条件**: 各クエリパラメータの絞り込みを確認するAPIテスト。

### T2-2. 簡易な相関表示(同時刻帯のイベントをまとめる)

- **目的**: 「ai-edrがXを検知した直前直後にLoki ProtectionでもYが起きていた」を
  見つけやすくする。
- **実装方針**: 一定時間窓(既定10秒)内の異ソースイベントを視覚的にグルーピングする。
  厳密な自動相関(同一原因の断定)はスコープ外とし、あくまで「近い時刻に並べて見せる」
  までに留める(誤った因果関係の断定を避けるため)。
- **受け入れ条件**: グルーピングロジックの単体テスト。

---

## Phase 3 ― 運用性

### T3-1. 認証の追加

- **目的**: ループバックbindだけでは同一ホストの他ユーザー/他プロセスからの閲覧を
  防げない(ai-edrのcontrol_apiで既に踏まえられている問題と同じ)。
- **実装方針**: ai-edrの`control_token.py`と同じ方式(ランダムトークンをファイルに書き出し、
  `Authorization: Bearer`で検証)を踏襲する。
- **受け入れ条件**: トークン無し/不一致リクエストが401になるテスト。

### T3-2. 自動更新(ポーリング間隔の調整 or WebSocket)

- **目的**: 画面を開きっぱなしにして今起きていることをリアルタイムに追えるようにする。
- **実装方針**: まずはフロントエンドの定期ポーリング(ai-edrのGUIと同じ3秒間隔)で十分。
  必要であれば後日WebSocketへ発展させる。
- **受け入れ条件**: ポーリング間隔の設定値がテストで固定化されていること。

### T3-3. systemdユーザーサービス化(必要になった場合のみ)

- **目的**: 常時起動しておきたい場合に対応する。
- **実装方針**: ai-edrのLayer2(ユーザーサービス、root不要)と同じパターン。
  常時起動の必要性が薄い場合は見送ってよい(README「技術スタック」参照)。

---

## Phase 4 ― 拡張

### T4-1. Loki Protectionの`event_export`出力の取り込み

- **目的**: Loki Protection側のROADMAP(`T4-2. イベント連携`)で計画されている
  `event_export`出力(JSON Lines、Critical以上等でフィルタ済み)を、通常ログと別ソースとして
  取り込めるようにする。
- **実装方針**: `sources.py`にもう1つのソースタイプとして追加。フォーマットはLoki Protection
  側の実装に合わせて後日確定する。

### T4-2. ai-edrの承認待ち/隔離状態の表示(読み取りのみ)

- **目的**: ログの流れだけでなく、「今何が承認待ちか」「今何が隔離中か」も一望できるようにする。
- **実装方針**: ai-edrの`control_api`の`GET /pending` / `GET /sensor/quarantine`を
  (Bearerトークンを設定して)読み取り専用で叩き、表示する。**操作(承認/却下/復元)は
  一切行わない**(Phase 0の前提を参照。操作したい場合はai-edr本体のGUIを使う)。

---

## 実装の進め方(AIエージェント向け運用ルール)

1. **1タスク=1コミット単位**で、上から着手(T1-2から)。
2. 各タスクは必ず**受け入れ条件のテストを先に用意**し、`python3 -m pytest tests/ -v`が
   通過した出力を証拠として添える(`CLAUDE.md`のループ開発ルールに従う)。
3. **アサーションを弱めてテストを通さない。** 直すのはコードであり評価基準ではない。
4. 挙動を変えたら**README.mdを同じ変更で必ず更新**(`CLAUDE.md`)。
5. **読み取り専用という前提(Phase 0)を破る変更は行わない。** 対応(承認・復元・遮断等)の
   機能が欲しくなった場合は、それはai-edr/Loki Protection本体側の機能として実装すべきで、
   Watchtowerに持たせるべきではない。
