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

### T2-1. フィルタ(ソース/重要度/期間)とキーワード検索 ✅実装・テスト済み

- **目的**: ログが増えても目的のイベントを見つけやすくする。
- **実装内容**: `GET /events`にクエリパラメータ`source`(`ai-edr`/`loki-protection`、
  不正値は422)/`severity`/`since`(ISO8601、不正値は422)/`q`(event_type・raw両方に
  大小文字無視で部分一致)を追加(`sources.filter_events`)。フロントエンド
  (`web/index.html`の`.filter-bar`)にソース/重要度セレクトとキーワード検索欄を追加し、
  入力のたびに再取得する。
- **受け入れ条件**: `tests/test_api.py::GetEventsFilterTest`(各クエリパラメータの
  絞り込みを確認)。**実装済み・通過済み。**

### T2-2. 簡易な相関表示(同時刻帯のイベントをまとめる) ✅実装・テスト済み

- **目的**: 「ai-edrがXを検知した直前直後にLoki ProtectionでもYが起きていた」を
  見つけやすくする。
- **実装内容**: `sources.group_by_time_window`(既定10秒、隣接イベント間の間隔で
  推移的にグルーピング)と`sources.is_cross_source_group`。`GET /events`の各イベントに
  `correlated: bool`を付与し(異ソースが混在するグループに属する場合true)、
  フロントエンドで左ボーダーの色付きで示す(`web/style.css`の`.event-row.correlated`)。
  厳密な自動相関(同一原因の断定)はスコープ外とし、あくまで「近い時刻に並べて見せる」
  までに留めている(誤った因果関係の断定を避けるため)。
- **受け入れ条件**: `tests/test_sources.py::GroupByTimeWindowTest`(グルーピングロジックの
  単体テスト)。**実装済み・通過済み。**

---

## Phase 3 ― 運用性

### T3-1. 認証の追加 ✅実装・テスト済み

- **目的**: ループバックbindだけでは同一ホストの他ユーザー/他プロセスからの閲覧を
  防げない(ai-edrのcontrol_apiで既に踏まえられている問題と同じ)。
- **実装内容**: `loki_watchtower/auth.py`(ai-edrの`control_token.py`と同じ方式。
  `serve`起動のたびに新しいランダムトークンを生成し、`~/.local/state/loki-watchtower/
  control_token`に0600で書き出す)。`GET /events`は`Authorization: Bearer`で検証する
  (`api.py`の`require_auth`)。ai-edrのGUIはTauriでローカルファイルを直接読めるが、
  Watchtowerのフロントエンドは素のブラウザJSのため、`serve`起動時にコンソールへ
  `?token=...`付きURLを表示し、開いた際にJS側でURLからトークンを取り除いて
  `sessionStorage`に保持する方式にした(Jupyter Notebookの起動時トークンURLと同じ考え方)。
  `web/`配下の静的ファイル自体は非公開データを含まないため認証対象外。
- **受け入れ条件**: `tests/test_api.py::GetEventsAuthTest`(トークン無し/不一致が401になる
  ことを確認)。**実装済み・通過済み。** 実機でブラウザ自動化ツールを使い、トークン付き
  URLを開く→URLからトークンが消える→フィルタ操作まで動作することを目視確認済み
  (詳細はHANDOFF.md参照)。

### T3-2. 自動更新(ポーリング間隔の調整 or WebSocket) ✅実装・テスト済み(T1-3内で対応)

- **目的**: 画面を開きっぱなしにして今起きていることをリアルタイムに追えるようにする。
- **実装内容**: フロントエンドの定期ポーリング(`web/app.js`の`POLL_INTERVAL_MS = 3000`、
  ai-edrのGUIと同じ3秒間隔)で対応済み。WebSocketへの発展は必要になった時点で検討する。
- **受け入れ条件**: 「ポーリング間隔の設定値がテストで固定化されていること」。
  本プロジェクトにはJSテストランナー(npm test相当)が無い(CLAUDE.md/README.md参照)ため、
  JSを実行する代わりに`tests/test_web_assets.py`が`web/app.js`のソースコードを読み、
  `const POLL_INTERVAL_MS = 3000;`という記述が存在することを`pytest`で検証している。
  **実装済み・通過済み。**

### T3-3. systemdユーザーサービス化(必要になった場合のみ) ⏭️見送り

- **目的**: 常時起動しておきたい場合に対応する。
- **実装方針**: ai-edrのLayer2(ユーザーサービス、root不要)と同じパターン。
  常時起動の必要性が薄い場合は見送ってよい(README「技術スタック」参照)。
- **状況(2026-08-05)**: README「セットアップ」記載の通りオンデマンド起動
  (`loki-watchtower serve`を都度起動)で運用上困っていないため、本タスク自体の
  「必要になった場合のみ」という条件を満たさず見送った。常時起動のニーズが出た
  時点で着手すること。

---

## Phase 4 ― 拡張

### T4-1. Loki Protectionの`event_export`出力の取り込み 🚧ブロック中

- **目的**: Loki Protection側のROADMAP(`T4-2. イベント連携`)で計画されている
  `event_export`出力(JSON Lines、Critical以上等でフィルタ済み)を、通常ログと別ソースとして
  取り込めるようにする。
- **実装方針**: `sources.py`にもう1つのソースタイプとして追加。フォーマットはLoki Protection
  側の実装に合わせて後日確定する。
- **状況(2026-08-05)**: Loki Protection側で`event_export`のフォーマットがまだ確定していない
  (Loki Protection本体のROADMAP参照)ため着手不可。Loki Protection側の実装が進み次第、
  出力フォーマットを確認してから着手すること。

### T4-2. ai-edrの承認待ち/隔離状態の表示(読み取りのみ) ✅実装・テスト済み

- **目的**: ログの流れだけでなく、「今何が承認待ちか」「今何が隔離中か」も一望できるようにする。
- **実装内容**: `loki_watchtower/ai_edr_client.py`の`AiEdrClient`(ai-edrの`control_api`の
  `GET /pending` / `GET /sensor/quarantine`を読み取り専用で中継)と`load_ai_edr_token`
  (`~/.local/state/ai-edr/control_token`から自動で読み込む。ai-edrの`control_token.py`と
  同じパス規則)。`api.py`に`GET /ai-edr/pending` / `GET /ai-edr/quarantine`を追加
  (Watchtower自身のBearerトークンで保護)。ai-edrのトークンが見つからない場合は503、
  ai-edr側との通信に失敗した場合は502を返し、Watchtower自体は落とさない。
  **操作(承認/却下/復元)は一切実装していない**(Phase 0の前提を参照。操作したい場合は
  ai-edr本体のGUIを使う)。フロントエンドに「ai-edr の状態(参照のみ)」パネルを追加し、
  承認待ち/隔離中を一覧表示する(3秒間隔でイベント一覧と同時に更新)。
- **受け入れ条件**: `tests/test_ai_edr_client.py`(トークン読み込み、`httpx.MockTransport`を
  使ったAPI呼び出しの単体テスト)と`tests/test_api.py::AiEdrProxyTest`(フェイククライアントを
  注入した中継・503・502・認証のテスト)。**実装済み・通過済み。** 実機で稼働中のai-edr
  (`127.0.0.1:8766`)に対してブラウザ自動化ツールで目視確認済み(詳細はHANDOFF.md参照)。

---

## Phase 5 ― 運用上の気づき(ROADMAP完了後の実用性レビュー)

Phase 1〜4の実装可能なタスクが完了した時点で、「実際に使えるか」の観点で見直した際に
見つかった項目。新しいユーザー向け機能ではなく、既存実装の誠実さ・堅牢さの改善。

### T5-1. ログソースの状態(missing/unreadable)を利用者に正直に伝える ✅実装・テスト済み

- **目的**: `GET /events`はログファイルが欠如していても権限エラーでも黙って空リストを
  返す(Watchtowerを落とさないため)。しかしこれでは「Loki Protectionでは何も
  起きていない」のか「Loki Protectionのログが読めていないだけ」なのか利用者が
  区別できず、インシデント調査で誤った結論(「Loki Protection側は無関係だった」)を
  導きかねない。実機で`/var/log/loki-protection.log`が読めない状態が既に発生している
  (docs/HANDOFF.md参照)ため、これは仮説ではなく実際に起きている問題。
- **実装内容**: `sources.source_status(path)`が`"ok"` / `"missing"` / `"unreadable"`を
  返す。`missing`(ツール未インストール)は正常な状態として扱い警告しないが、
  `unreadable`(ファイルは存在するが読み取り権限が無い)は`GET /sources`
  (Watchtower自身のBearerトークンで保護)で公開し、フロントエンドが対象パスを含む
  警告バナー(`web/index.html`の`#source-warning`)を表示する。3秒間隔でイベント一覧と
  同時に更新される。
- **受け入れ条件**: `tests/test_sources.py::SourceStatusTest`と
  `tests/test_api.py::GetSourcesTest`(missing/ok/unreadableそれぞれの状態、認証必須)。
  **実装済み・通過済み。** 実機(`/var/log/loki-protection.log`が実際に読めない状態)で
  ブラウザ自動化ツールを使い、バナーに実際のパスと権限エラーの説明が表示されることを
  目視確認済み(詳細はHANDOFF.md参照)。
- **意図的に行っていないこと**: `/var/log/loki-protection.log`自体の権限を緩める
  (`chgrp`/`setfacl`や、Loki Protection本体の`logging_utils.py`・systemdユニットの
  変更)は、**別プロジェクト(Loki Protection)のセキュリティ設定を変更する話であり、
  かつroot権限が必要な操作**のため、本タスクのスコープ外とし実行していない。
  必要であればユーザー自身の判断で対応すること(選択肢はHANDOFF.mdに記載)。

### T5-2. `loki_watchtower/cli.py`の自動テスト ✅実装・テスト済み

- **目的**: `cli.py`はユーザーが実際に叩くエントリポイントだが、これまで自動テストが
  一切無く、手動でのスモークテストのみに依存していた。
- **実装内容**: `tests/test_cli.py`で`build_parser()`の既定値(`--host`/`--port`が
  `Config`の既定値と一致すること)、`--version`が正常終了すること、`serve`が
  必須サブコマンドであること(未指定・不正な値はargparseが終了コード2で拒否する)を
  検証。`uvicorn.run()`を実際に起動するテストは行わない(実機でのスモークテストで
  十分カバーされているため)。あわせて、`serve`以外のサブコマンドが存在しない時点で
  到達不能だった`main()`内の未実装分岐(デッドコード)を削除した。
- **受け入れ条件**: `tests/test_cli.py`。**実装済み・通過済み。**

---

## Phase 6 ― デスクトップアプリ化(ユーザー要望により追加)

### T6-1. Tauriによるデスクトップアプリ化(インストーラ配布) ✅実装・確認済み

- **目的**: ブラウザでURLを開く方式ではなく、アイコンをダブルクリックするだけで使える
  デスクトップアプリにしてほしいというユーザー要望。工数がかかってもインストーラが
  欲しい、将来的には関連ツール(ai-edr、Loki Protection)も含めてパッケージングしたい、
  という要望を受けて着手した(README「技術スタック」で以前「Tauriのようなデスクトップ
  アプリ化は現時点では不要」としていた判断を、ユーザーの明示的な要望により転換)。
- **実装内容**:
  - `gui/`にTauri(v2)プロジェクトを新設。参考実装はai-edrの`gui/`
    (`~/projects/Loki-Hearing/ai-edr/gui/src-tauri/src/main.rs`)。ただしai-edrと違い、
    バックエンドはsystemdサービス化せず、**Tauriアプリ自身が子プロセス(サイドカー)
    として起動・終了まで管理する**(Watchtowerは常時稼働のデーモンではなく開いている
    間だけ動けばよいビューアという性質に合わせた設計判断)。
  - `scripts/build-sidecar.sh`でPythonバックエンド(`loki_watchtower.cli:main`の
    `serve`相当)をPyInstallerで単体バイナリ化し、Tauriのサイドカー命名規則
    (`<name>-<target-triple>`)で`gui/src-tauri/binaries/`に配置する。
    `loki_watchtower/api.py`の`WEB_DIR`解決を`sys._MEIPASS`(PyInstaller凍結時の
    展開先)にも対応させた。
  - `gui/src-tauri/src/main.rs`: `#[tauri::command]`として`get_events`/`get_sources`/
    `get_ai_edr_pending`/`get_ai_edr_quarantine`を実装(Watchtower自身のトークンファイル
    `~/.local/state/loki-watchtower/control_token`を読んで認証)。HTTPステータスコードを
    そのままフロントエンドへ返す`ApiResponse{status, body}`型にして、`fetch()`の
    `Response`と同じ感覚でTauri/ブラウザ両方から扱えるようにした。
  - `web/app.js`に`window.__TAURI__`の有無で`invoke()`/`fetch()`を切り替える
    `apiGet()`抽象を追加。ブラウザ版(T3-1のトークンURL方式)の挙動は変更していない。
  - ウィンドウを閉じたらサイドカーを終了する(`on_window_event`の`CloseRequested`)。
    **実機で判明した罠**: PyInstallerのonefileバイナリはLinuxでは実体(Python/uvicorn)
    を子プロセスとしてforkし、ブートローダー自身は後片付け用に残る仕様のため、
    直接の子(ブートローダー)だけをkillしても実体が孤児化して残ってしまう。
    `pkill -9 -P <pid>`で子孫プロセスも含めて終了させることで解決した。
  - アイコンはデザイン専用資産が無いため、ブランドカラー(`--accent: #1e3a8a`)を使った
    簡易SVG(`gui/src-tauri/icons/icon-source.svg`)から生成した暫定案。差し替え可能。
- **受け入れ条件**: 自動テストは無し(Rust側はai-edrと同じ薄いAPIプロキシ層のため
  ユニットテストの対象が薄く、ai-edr自身も同じ方針でテストを持たない)。代わりに実機で
  `npm run tauri dev`を起動し、ブラウザ自動化ツールが使えないネイティブウィンドウのため
  ImageMagick(`import -window root`)でデスクトップをスクリーンショットして目視確認した。
  イベント一覧・警告バナー・ai-edrパネル・検索フィルタ(`invoke()`経由のクエリパラメータ
  渡し含む)が実データで正しく動作すること、ウィンドウを閉じるとサイドカーの全プロセスが
  終了しポート8767が解放されることを確認した。`npm run tauri build`で.deb/.rpm/.AppImageの
  3種類のインストーラが生成され、.debには`loki-watchtower-server`(サイドカー)・
  `loki-watchtower-gui`・アイコン一式・`.desktop`ファイルが正しく同梱されていることも
  確認済み(`dpkg-deb -c`で中身を検証)。**実装・実機確認済み。**
- **意図的にスコープ外としたこと**: ai-edr・Loki Protectionを含めた「関連ツール全部の
  パッケージング」はユーザーの将来的な希望として言及されたが、本タスクではWatchtower
  単体のデスクトップアプリ化のみを実施した。複数ツールの統合パッケージングは、
  各ツールの起動・認証方式の違いを踏まえた別途の設計判断が必要なため、着手する場合は
  改めて計画すること。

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
