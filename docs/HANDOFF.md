# 引き継ぎメモ

このファイルは、次のセッション/エージェントが作業を続けるための一時的な引き継ぎメモです。
恒久的な仕様は README.md、将来の機能開発計画は ROADMAP.md を参照してください。

## 状況(2026-08-05時点)

- Phase 1〜5のうち実装可能なタスクをすべて実装・確認済み(T1-1〜T3-2、T4-2、T5-1、T5-2)。
  Phase 5はROADMAP完了後に「実用ラインか」を見直して見つかった実用性改善(新機能ではない)。
  - `loki_watchtower/sources.py`: ログの読み込み・正規化(T1-1)、`filter_events`(T2-1)、
    `group_by_time_window` / `is_cross_source_group`(T2-2)、`source_status`(T5-1)。
  - `loki_watchtower/api.py`: `GET /events`(T1-2)。`source`/`severity`/`since`/`q`の
    クエリパラメータ(T2-1)、各イベントへの`correlated`フラグ付与(T2-2)、
    `Authorization: Bearer`必須化(T3-1)。`web/`をStaticFilesで配信(T1-3、認証対象外)。
    `GET /ai-edr/pending` / `GET /ai-edr/quarantine`(T4-2、ai-edr未接続時は503/502)。
    `GET /sources`(T5-1、各ソースのok/missing/unreadableを返す)。
  - `loki_watchtower/auth.py`: Watchtower自身のトークン生成・永続化(T3-1)。
  - `loki_watchtower/ai_edr_client.py`: ai-edrのcontrol_apiへの読み取り専用クライアントと
    トークン読み込み(T4-2)。
  - `loki_watchtower/cli.py`: `serve`のみが有効なサブコマンドである前提で、到達不能だった
    未実装分岐(デッドコード)を削除(T5-2)。
  - `web/`: フィルタバー・検索欄・相関イベントの左ボーダー表示・トークンURL処理(T2-1/T2-2/T3-1)、
    「ai-edr の状態(参照のみ)」パネル(T4-2)、ログソースが読み取れない場合の警告バナー
    `#source-warning`(T5-1)を実装。
  - 自動テストは`tests/test_sources.py` / `tests/test_api.py` / `tests/test_auth.py` /
    `tests/test_ai_edr_client.py` / `tests/test_web_assets.py` / `tests/test_cli.py`で
    計66件通過(`python3 -m pytest tests/ -v`)。
- **T1-3の手動確認の証跡**: `loki-watchtower serve --port 8769`で起動し、Chrome拡張の
  ブラウザ自動化ツールで実際に`http://127.0.0.1:8769/`を開いて目視確認した(2026-08-05)。
  ステータスピルが緑色で「接続中(200件)」と表示され、実機のai-edr監査ログ
  (`sensor_unreachable`/`snapshot_taken`等)が新しい順(ts降順)に一覧表示されることを確認。
  JSON詳細部分の折り返しもレイアウト崩れ(横スクロール事故)なく表示された。
  Loki Protectionのログは下記の権限問題により実機では読めず、この確認ではai-edr側の
  イベントのみが表示された(意図した挙動)。
- **T3-1の手動確認の証跡**: `loki-watchtower serve --port 8770`を起動し、コンソールに
  表示された`?token=...`付きURLをブラウザ自動化ツールで開いて確認した(2026-08-05)。
  トークン無しでの`curl /events`は401、トークン付きは200であることを確認。
  ブラウザでURLを開いた直後にアドレスバーからトークンが消える(`history.replaceState`)ことを
  確認。ページを`?token=`無しで再読み込みしても`sessionStorage`から復元され「接続中」の
  ままであることを確認。検索欄に`snapshot_taken`と入力すると一覧がその場で絞り込まれる
  ことも確認済み。
- **T4-2の手動確認の証跡**: `loki-watchtower serve --port 8771`を起動(実機で稼働中の
  ai-edr `127.0.0.1:8766`のトークンが自動検出された状態)し、ブラウザ自動化ツールで
  `/ai-edr/pending`・`/ai-edr/quarantine`をcurlで200(空リスト)で取得できることを確認、
  さらにブラウザで「ai-edr の状態(参照のみ)」パネルが「承認待ち 0件 / 隔離中 0件」
  「承認待ちのアクションはありません。」「隔離中のファイルはありません。」と正しく
  空状態を表示することを確認した(2026-08-05)。加えて、`XDG_STATE_HOME`を空のダミー
  ディレクトリに向けてai-edrトークン未検出を模擬したサーバー(port 8772)でも確認し、
  CLIに`(ai-edr control APIのトークンが見つからないため、ai-edr連携パネルは無効です)`と
  表示されること、パネルに「ai-edrのcontrol APIに接続できません(未起動、または
  トークン未検出)。」と表示されることの両方を確認した。
- **T5-1の手動確認の証跡**: `loki-watchtower serve --port 8773`を起動し、実機で実際に
  `/var/log/loki-protection.log`が読めない状態のままブラウザ自動化ツールで開いたところ、
  画面上部に「権限エラー: Loki Protection(/var/log/loki-protection.log) を読み取れないため、
  このソースのイベントは表示されません。ファイルの読み取り権限を確認してください。」という
  警告バナーが表示されることを確認した(2026-08-05)。
- 次にやること: `docs/ROADMAP.md` に実装可能なタスクは残っていない
  (T3-3は見送り、T4-1はブロック中)。T4-1はLoki Protection側で`event_export`の
  フォーマットが確定した時点でフォローアップする。
- **Loki Protection側の権限緩和(2026-08-05、ユーザー承認の上で実施)**:
  `~/projects/Loki-Protection-for-Kali-Linux`(別リポジトリ)に
  `log_group_readable_group`(既定`null`、opt-in)を追加するコミットを行い、push済み
  (`3299f78`)。グループ名を`config.json`に指定するとログファイルが`0640`+そのグループ
  所有になり、ローテーション後も維持される。Loki Protection側194件のテスト全通過を確認
  (追加した`GroupReadableLogHandlerTest`6件含む)。非root環境で実際に`0640`+指定グループへの
  変更が反映されることも確認済み。**ただしグループ作成・ユーザーのグループ追加・
  config.json編集・デーモン再起動は利用者自身がroot権限で行う必要がある**(手順はWatchtower
  README「既知の制約」とLoki Protection README「4. 安全に使うための注意事項」に記載)。
  この設定を実際に有効化した後は、Watchtowerの`GET /sources`で`loki-protection`が
  `"unreadable"`から`"ok"`に変わることを確認すること。
- ai-edrの監査ログの実際のパスは `~/projects/Loki-Hearing/ai-edr/agent_controller/config.yaml`
  の `audit.log_path`(既定 `./ai_edr_audit.log.jsonl`、agent_controllerディレクトリからの相対パス)
  を見て解決すること。Loki Protectionのログは固定パス `/var/log/loki-protection.log`。
- ai-edrのcontrol_apiは実機で`127.0.0.1:8766`で稼働中(`loki_watchtower.config.Config.
  ai_edr_control_api_url`の既定値もこれに合わせてある)。トークンは
  `~/.local/state/ai-edr/control_token`(同じユーザーなら読み取り可能)。

## 解決済み事項

- **Loki Protectionのログをroot以外が読めない件**: 実機で確認したところ
  `/var/log/loki-protection.log`は`-rw------- root root`で、一般ユーザー(`loki`)からは
  `PermissionError`になることを確認した。`sources.read_events()`はファイル欠如の場合と
  同様にこれを捕捉し空リストを返す(`GET /events`は500にならずai-edr側のイベントのみ返す)。
  Watchtower側では権限が無い場合は黙ってそのソースを欠落させつつ、`GET /sources`+
  警告バナー(T5-1)で利用者に気づけるようにする方針で割り切った。恒久的な解消策として
  Loki Protection側に`log_group_readable_group`設定を追加済み(上記「次にやること」参照)。
  Watchtower側の`config.py`のデフォルトパス自体は変更不要(グループ共有読み取りが
  有効化されればパスはそのまま読めるようになる)。
- **T2-2の相関表示の時間窓**: `api.CORRELATION_WINDOW_SECONDS = 10.0`として実装済み
  (`sources.group_by_time_window`)。実機のai-edrログは通常イベント間隔が数十秒以上あるため
  10秒では過剰にグルーピングされない見込みだが、実データの傾向が変わった場合は
  チューニング値として調整してよい(仕様として固定されたものではない)。

## 未決定事項(実装前に判断が必要)

- 現時点でなし。新たな未決定事項が出た場合はここに追記すること。
