# discord-randomd

Discord のスラッシュコマンドでダイスロール・シャッフル・ランダム選択を行う Bot です。

## 対応コマンド

| コマンド例 | 動作 |
| --- | --- |
| `/dice 1d100` | ダイスを振る（`2d6+3`, `d20`, `1d6+1d4-1` などの加減算にも対応） |
| `/shuffle a b c` | スペース区切りの項目をシャッフルする（例: `b a c`） |
| `/pick a b c` | スペース区切りの項目からランダムに 1 つ選ぶ（`count` 省略時は `1`） |
| `/pick a b c count:2` | 重複なしでランダムに 2 つ選ぶ（`count` に任意の個数を指定可能） |
| `/shuffle @ロール` | 指定ロールに所属するメンバーを展開してシャッフルする |
| `/pick @ロール` | 指定ロールに所属するメンバーを展開して重複なしで選ぶ（`count` 指定可） |
| `/ask 質問内容` | さくらの AI Engine に質問する（任意で `model` 指定可） |

- ロール展開時はデフォルトで Bot アカウントを除外します（`include_bots: True` で含められます）。
- 複数ロールの組み合わせや通常項目との混在（例: `/shuffle @TeamA @TeamB ゲスト`）、クォート付き項目（例: `/pick "チーム A" "チーム B"`）にも対応しています。
- 応答メッセージは `AllowedMentions.none()` で送信されるため、ロール展開結果にユーザーメンションが含まれても通知は飛びません。

## セットアップ

### 1. Discord Developer Portal での設定

1. [Discord Developer Portal](https://discord.com/developers/applications) でアプリケーションと Bot を作成し、トークンを取得します。
2. **Bot → Privileged Gateway Intents** で **Server Members Intent** を有効にしてください（ロールのメンバー展開に必要です）。
3. **OAuth2 → URL Generator** で `bot` と `applications.commands` スコープにチェックを入れてサーバーへ招待します。

### 2. 依存関係のインストールと起動

```bash
uv sync
export DISCORD_TOKEN="your-bot-token"
# 開発時に特定サーバーへ即座にスラッシュコマンドを同期したい場合は指定（省略時はグローバル同期）
# export DISCORD_GUILD_ID="123456789012345678"
# /ask コマンドを使う場合はさくらの AI Engine のアカウントトークンを設定
# export SAKURA_AI_TOKEN="your-sakura-ai-account-token"
# export SAKURA_AI_MODEL="gpt-oss-120b"
# export SAKURA_AI_SYSTEM_PROMPT="あなたは簡潔で親切なアシスタントです。"

uv run discord-randomd
```

### 3. Docker / Docker Compose でバックグラウンド実行する

```bash
cp .env.example .env
# .env を編集して DISCORD_TOKEN を設定

docker compose up -d --build
# ログ確認
docker compose logs -f
```

## テスト

```bash
uv run pytest
```
