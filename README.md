# Room occupancy Discord bot (Raspberry Pi + PaSoRi RC-S380)

Raspberry Pi 3 B+ に接続した PaSoRi RC-S380 に学生証(FeliCa)がタッチされたら、読み取ったID(まずはIDm)と紐づくユーザ名を Discord Bot が投稿します。
また、Bot のステータス(プレゼンス)で「空室 / 在室: 名前…」を表示します。

## 仕様(最小)

- 読み取り: FeliCa の **IDm** を 16進(大文字)で取得
- 投稿: `学生証タッチ: {name} (IDm={idm})`
- 未登録カード: `未登録の学生証がタッチされました: IDm={idm}`
- 在室判定: 最後にタッチされてから `presence_timeout_seconds` 秒以内にタッチがあった人を「在室」とみなす

> 「学生証の番号」がIDm以外(カード内の学籍番号領域)の場合は、学校側のカード仕様(サービスコード/ブロック)が必要です。
> その場合でも、まずはIDmで運用するのが一番確実です。

## Discord Bot単体の導入/検証（NFC無し）

「部屋にだれかいる時にオンラインになって、吹き出しに任意の文字を出す」を先に確認するために、NFC無しのテスト用スクリプトを用意しています。

### 1) Bot作成〜招待

1. Discord Developer Portal で Application を作成
2. Bot を作成し Token を取得
3. OAuth2 → URL Generator で
  - Scopes: `bot`
  - Bot Permissions: （投稿しないなら最低限でOK。プレゼンス表示だけなら権限はほぼ不要）
4. 生成URLでサーバへ招待

※ 本検証はプレゼンス更新のみなので、特別な Intents は不要です。

### 2) 設定ファイル

`config.test.example.json` を `config.test.json` にコピーして編集:

```bash
cp config.test.example.json config.test.json
```

### 3) 起動

```bash
. .venv/bin/activate
python bot_presence_test.py
```

### 4) 在室/空室の切り替え（検証）

同じディレクトリで `occupied.flag` を作る/消すだけで挙動確認できます。

- 在室にする（オンライン化 + 任意メッセージ投稿）
- 在室にする（オンライン化 + ステータス表示のみ）

```bash
echo 1 > occupied.flag
```

- 空室にする（オフラインっぽく見せるため invisible にする）

```bash
rm -f occupied.flag
```

### 「APIで実装できない場合」の代替案

- **メッセージ投稿だけ**なら、Botではなく **Webhook** でも実装できます（トークン管理が楽）。
- ただし **Webhookではプレゼンス(オンライン表示/ステータス文字)** は変更できません。
  プレゼンスが必須なら Bot(Discord Gateway/WebSocket) が必要です。

## ステータスに在室メンバ名を表示できる？

可能です。Botのプレゼンスの「アクティビティ表示（例: Playing ... / ～をプレイ中）」に `在室: 山田・佐藤` のような文字列を入れられます。

ただし制約があります:

- 表示はクライアント(UI)依存で、`カスタムステータス` のように見えるとは限らず、一般には「〇〇をプレイ中」枠になります
- 文字数に上限があり、在室人数が多いと途中で切れることがあります

このプロジェクトでは、見切れ対策として以下の表示方式にしています:

- **苗字の先頭1文字だけ**を表示（例: `在室: 山・佐・鈴`）
- **入室が早い順**に追加し、**見切れそうになったらそれ以上追加しない**
- 退室(タイムアウト)で枠が空いたら、表示できていなかった人が自動的に繰り上がって表示される


## セットアップ(Raspberry Pi OS)

### 1) OSパッケージ

RC-S380 を nfcpy で使うために libusb が必要です。

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip libusb-1.0-0
```

または、以下のスクリプトでまとめて実行できます:

```bash
./scripts/install_on_pi.sh
```

必要に応じて以下も入れてください(環境によっては不要):

```bash
sudo apt install -y libusb-1.0-0-dev
```

### 2) Python依存関係

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
```

### 3) Discord Bot準備

- Discord Developer Portal でBot作成
- Token を取得
- Bot をサーバに招待し、投稿先チャンネルで発言できる権限を付与

このBotは **メッセージ送信** と **プレゼンス更新** のみを行うため、強い Intents は不要です。

### 4) 設定ファイル

`config.example.json` を `config.json` にコピーして編集:

```bash
cp config.example.json config.json
```

- `discord_token`: Bot token
- `channel_id`: 投稿先チャンネルID
- `users`: `IDm(16進)` → `表示名`

IDmは、未登録カードをタッチしたときにDiscordに投稿される `IDm=...` をそのまま `users` に登録してください。

### 5) 起動

```bash
. .venv/bin/activate
python bot.py
```

## 電源ONで自動起動(最短)

1. 依存関係を入れる

```bash
./scripts/install_on_pi.sh
```

2. 設定ファイル `config.json` を作る（例: このリポジトリ直下）

```bash
cp config.example.json config.json
```

3. systemd登録（電源ONで自動起動）

```bash
sudo ./scripts/setup_systemd.sh "$(pwd)/config.json"
```

ログ確認:

```bash
sudo journalctl -u roombot.service -f
```

## systemdで常駐(推奨)

例: `/etc/systemd/system/roombot.service`

```ini
[Unit]
Description=Room occupancy Discord bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/pi/RoomoccupancyMS-with-Discord
Environment=ROOMBOT_CONFIG=/home/pi/RoomoccupancyMS-with-Discord/config.json
ExecStart=/home/pi/RoomoccupancyMS-with-Discord/.venv/bin/python /home/pi/RoomoccupancyMS-with-Discord/bot.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

反映:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now roombot.service
sudo systemctl status roombot.service
```

## トラブルシュート

- **RC-S380が開けない/反応しない**:
  - `lsusb` で認識されているか確認
  - 権限問題の場合、root起動になるのでまずは `sudo python bot.py` で切り分け
  - udevルール追加が必要な場合があります

- **Discordに投稿できない**:
  - `channel_id` が正しいか
  - Bot がチャンネルに書き込み権限を持っているか

