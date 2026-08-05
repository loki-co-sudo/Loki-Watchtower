# 引き継ぎメモ

このファイルは、次のセッション/エージェントが作業を続けるための一時的な引き継ぎメモです。
恒久的な仕様は README.md、将来の機能開発計画は ROADMAP.md を参照してください。

## 状況(2026-08-05時点)

- `loki_watchtower/sources.py`(ログの読み込み・正規化、T1-1)と
  `loki_watchtower/api.py`(`GET /events`、T1-2)を実装・テスト済み
  (`tests/test_sources.py` / `tests/test_api.py`、計15件通過)。
  `loki-watchtower serve`で起動し、`curl http://127.0.0.1:8767/events`で確認可能。
- Web UI(`web/`の配信、T1-3)は未実装。`web/index.html`等のファイル自体は
  スケルトンとして存在するが、FastAPIアプリからは配信していない。
- 次にやること: `docs/ROADMAP.md` の **Phase 1 T1-3(Web UIの配信)** から着手する。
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
