# Loki Watchtower

> **現在の状態: 一部実装済みのスケルトン。** ログの読み込み・正規化(`sources.py`、
> T1-1)と一覧表示API(`api.py`の`GET /events`、T1-2)は実装・テスト済み。
> ブラウザで見るためのWeb UI配信(T1-3、`web/`をFastAPIから配信する部分)は
> まだ実装していません。`docs/ROADMAP.md` の Phase 1 T1-3 から着手してください。

## これは何のためのツールか(パソコン操作に詳しくない方向けの説明)

**一言でいうと、複数の監視ツールのログを1つの画面にまとめて時系列で見せてくれる「まとめ台帳」です。**

このマシンには、[Loki Hearing (ai-edr)](../Loki-Hearing/ai-edr/)(AIによるプロセス監視)と
[Loki Protection](../Loki-Protection-for-Kali-Linux/)(ネットワーク境界防御)という
2つの自作セキュリティツールが動いています。それぞれ別々にログを記録しているため、
「あるインシデントの一部始終」を追おうとすると、2つの別々のログファイルを
手作業で見比べる必要があります。

Loki Watchtowerは、この2つのログを読み込んで**時系列順に1つの画面にまとめて表示**します。
何かを検知・遮断・実行する機能は一切持たず、**見るだけの読み取り専用ツール**です。

- **何をしてくれるの?**
  - ai-edrの監査ログ(`ai_edr_audit.log.jsonl`)とLoki Protectionのログ
    (`loki-protection.log`)を読み込み、共通の形式に変換します。
  - 2つを時系列でマージして一覧表示します(ブラウザで開く簡単な画面。ただし
    ブラウザ表示画面そのものは現時点で未実装、`GET /events`でのAPI取得は可能)。
  - 「何が最初のきっかけだったか」をさかのぼって追いやすくなります。
  - どちらかのログファイルが存在しない、または読み取り権限が無い場合(例:
    Loki Protectionのログはroot書き込みのため一般ユーザーで読めないことがある)は、
    そのソースを空として扱い、アプリ全体は落ちません。

- **なぜ必要なの?**
  - 実際に、ai-edrの誤検知やLoki Protectionの誤検知を調査する際、両方のログ・
    `systemctl`・`ps`を手作業で突き合わせる場面が何度もありました。この手間を減らすためです。

## 位置づけ: 他の2ツールとの関係

**Loki Watchtowerはどちらのツールの設定・状態も変更しません**(読み取り専用)。
Loki Protectionには元々この用途のために`event_export`という連携用の出力口が
用意されており(`docs/ROADMAP.md`のPhase 4で対応予定)、ai-edrの監査ログも
そのままJSON Linesとして読める形式になっています。

| ツール | 役割 |
|---|---|
| Loki Hearing (ai-edr) | ホスト内の検知・対応(のログを出す側) |
| Loki Protection | ネットワーク境界の検知・対応(のログを出す側) |
| **Loki Watchtower** | **両方のログを読み、横断して見せる(見るだけ)** |

## 技術スタック(方針)

- **バックエンド**: Python + FastAPI(ai-edrの`agent_controller/control_api.py`と同じ構成。
  ループバックのみbind + Bearerトークン認証をPhase 1 T1-3で追加予定)
- **フロントエンド**: ビルド無しの素のHTML/JS/CSS(ai-edrの`gui/dist`と同じ方針。
  ブラウザで直接開けるようにする。Tauriのようなデスクトップアプリ化は現時点では不要
  という判断 — 常時使うツールではなく、必要なときにブラウザで開く想定のため)
- **常駐方式**: 現時点ではオンデマンド起動を想定(`loki-watchtower serve`で都度起動)。
  常時稼働が必要になった場合はPhase 3でsystemdユーザーサービス化を検討する。

## セットアップ(現状でできること)

```bash
cd Loki-Watchtower
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[test]"        # APIテスト(TestClient)に必要なhttpx/pytestも入れる場合
python3 -m pytest tests/ -v     # sources.py / api.py の動作を確認できる

loki-watchtower serve           # http://127.0.0.1:8767 でAPIを起動
curl http://127.0.0.1:8767/events?limit=50   # 直近50件をts降順(新しい順)で取得
```

`GET /events`は認証無し・ループバックbindのみ(T3-1で認証を追加予定)。
ブラウザで開いて見るためのWeb UI配信(`web/`をFastAPIから返す部分)はT1-3で未実装のため、
現時点では上記のように`curl`や`loki_watchtower.sources`/`loki_watchtower.api`を
直接呼び出す使い方になります。

## 開発を始める人へ

1. `docs/ROADMAP.md` を読み、Phase 1 T1-3(Web UIの配信)から着手する。
2. 開発ルールは `CLAUDE.md` に従う(ループ開発・README更新必須・完了後は自動commit/push)。
3. 実装中の判断や引き継ぎ事項は `docs/HANDOFF.md` に随時追記する。
4. ai-edr(`~/projects/Loki-Hearing/ai-edr/agent_controller/control_api.py`と
   `gui/dist/`)のFastAPI+素のJSの実装パターンをそのまま参考にできる
   (ループバックbind、Bearerトークン認証、`overflow-x`のCSS事故に注意、等)。
