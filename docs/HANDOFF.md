# 引き継ぎメモ

このファイルは、次のセッション/エージェントが作業を続けるための一時的な引き継ぎメモです。
恒久的な仕様は README.md、将来の機能開発計画は ROADMAP.md を参照してください。

## 状況(2026-08-05時点)

- Phase 1(MVP)は T1-1〜T1-3 まで実装・確認済み。
  - `loki_watchtower/sources.py`(ログの読み込み・正規化、T1-1)。
  - `loki_watchtower/api.py`(`GET /events`、T1-2)。
  - `web/`(素のHTML/JS/CSS)をFastAPIの`StaticFiles`で`/`に配信し、
    `app.js`が`GET /events`を3秒間隔でポーリングして一覧表示する(T1-3)。
  - 自動テストは`tests/test_sources.py` / `tests/test_api.py`で計17件通過
    (`python3 -m pytest tests/ -v`)。
- **T1-3の手動確認の証跡**: `loki-watchtower serve --port 8769`で起動し、Chrome拡張の
  ブラウザ自動化ツールで実際に`http://127.0.0.1:8769/`を開いて目視確認した(2026-08-05)。
  ステータスピルが緑色で「接続中(200件)」と表示され、実機のai-edr監査ログ
  (`sensor_unreachable`/`snapshot_taken`等)が新しい順(ts降順)に一覧表示されることを確認。
  JSON詳細部分の折り返しもレイアウト崩れ(横スクロール事故)なく表示された。
  Loki Protectionのログは下記の権限問題により実機では読めず、この確認ではai-edr側の
  イベントのみが表示された(意図した挙動)。
- 次にやること: `docs/ROADMAP.md` の **Phase 2 T2-1(フィルタ・検索)** から着手する。
- ai-edrの監査ログの実際のパスは `~/projects/Loki-Hearing/ai-edr/agent_controller/config.yaml`
  の `audit.log_path`(既定 `./ai_edr_audit.log.jsonl`、agent_controllerディレクトリからの相対パス)
  を見て解決すること。Loki Protectionのログは固定パス `/var/log/loki-protection.log`。

## 解決済み事項

- **Loki Protectionのログをroot以外が読めない件**: 実機で確認したところ
  `/var/log/loki-protection.log`は`-rw------- root root`で、一般ユーザー(`loki`)からは
  `PermissionError`になることを確認した。`sources.read_events()`はファイル欠如の場合と
  同様にこれを捕捉し空リストを返す(`GET /events`は500にならずai-edr側のイベントのみ返す)。
  `loki-protection`グループへの参加案内等は行っていない(読み取り専用ツールとして、
  権限が無い場合は黙ってそのソースを欠落させる方針で割り切った)。今後Loki Protection側で
  グループ共有読み取りに対応した場合は、`config.py`のデフォルトパスやREADMEの記述を
  見直すこと。

## 未決定事項(実装前に判断が必要)

- T2-2の「相関表示」の時間窓(既定案10秒)は仮値。実装時に実データで調整してよい。
