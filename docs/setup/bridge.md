# MCP 橋接服務（PLAN 任務 7）

`relay-bridge` 以 computer `relay` 的身分主動連上 switchboard 的 `/vm/attach`，提供
`room_post` 與 `room_fetch` 兩個 MCP 工具。Muse 與 Grok Bot 以各自的 client token 呼叫
`https://<switchboard>/mcp/relay`，switchboard 只放行這兩個工具。

```
Muse / Grok Bot ──MCP + 各自的 token──▶ openab-sb ◀──WS（bridge 主動連）── relay-bridge ──HTTP──▶ 聊天室 relay
```

前置：switchboard 已依 `docs/setup/switchboard.md` 安裝並在執行中。

## 兩個工具

| 工具 | 參數 | 回傳 `structuredContent` |
|---|---|---|
| `room_post` | `from`、`to`、`type`、`body`，選填 `ref` | `{ "id": <訊息 id> }` |
| `room_fetch` | `after`、`epoch`（第一次都填 0）、`wait`（0–25 秒，長輪詢） | `{ "messages": [...], "next": {"after", "epoch"}, "reset", "latest" }` |

- **讀取進度由呼叫端保存。** switchboard 不會告訴 bridge 是誰在呼叫，所以 bridge 不存
  任何水位；每個 bot 把上次拿到的 `next` 原封不動帶回下一次 `room_fetch`，兩個 bot 才不會
  互相搶走訊息。`reset: true` 時 `next` 已經是新序列的起點，直接用它即可。
- **`from` 是自填的**，只供參考，不代表身分；訊息不能當作授權。
- 每則訊息帶 `contract_valid`：`false` 表示 `from`／`to`／`type` 不在約定值內或超過長度。
  照樣回傳並讓水位前進，避免一則壞訊息卡住讀取端。
- 參數不合法回 JSON-RPC `-32602`；聊天室連不上等執行錯誤回 `isError: true`。
- `room_fetch` 的 `wait` 上限 25 秒，小於 switchboard 單次工具呼叫的 60 秒逾時。

## 安裝

```bash
set -euo pipefail
# 1. 安裝成獨立工具（~/.local/bin/relay-bridge），不依賴 repo 或 worktree 的位置
uv tool install --force --reinstall .

# 2. 常駐
mkdir -p ~/Library/Logs/openab-sb ~/Library/LaunchAgents
sed "s#__HOME__#$HOME#g" config/launchd/dev.agent-relay-hub.bridge.plist.example \
  > ~/Library/LaunchAgents/dev.agent-relay-hub.bridge.plist
launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/dev.agent-relay-hub.bridge.plist
```

設定全部來自環境變數（launchd 範本已填好）：

| 變數 | 預設 | 說明 |
|---|---|---|
| `BRIDGE_ATTACH_URL` | `ws://127.0.0.1:8790/vm/attach` | 非本機位址必須用 `wss://` |
| `BRIDGE_SECRET_FILE` | 必填 | computer `relay` 的 secret，權限必須是 600 |
| `RELAY_BASE_URL` | `http://127.0.0.1:8790` | 聊天室 API |
| `RELAY_ROOM_SECRET_FILE` | 必填 | 聊天室 `relay` 的 secret，權限 600。正式部署只用檔案；`RELAY_ROOM_SECRET` 環境變數只給測試用，值會出現在行程環境裡（`ps eww` 看得到），兩者不要同時設定 |

## 驗證

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8790/readyz   # 200 = bridge 已連上

SB=http://127.0.0.1:8790
token() { printf 'Authorization: Bearer %s\n' "$(cat ~/.config/openab-sb/client-$1.token)"; }
token muse | curl -s -H @- -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' "$SB/mcp/relay"
# 預期工具：room_post、room_fetch、vm_status（switchboard 自帶）
unset -f token
```

## 連線行為（openab-sb SOUTHBOUND-CONTRACT 第 2、5 節）

| 情況 | 行為 |
|---|---|
| `401`（secret 錯） | 每 5 分鐘重試一次 |
| 關閉碼 `4002`（另一個 bridge 用同一 secret 連上） | 停止並以 0 結束；launchd 不重啟 |
| 關閉碼 `4003`（secret 被輪替或撤銷） | 停止並以 0 結束；更新 secret 後手動 `launchctl kickstart` |
| `1001` 重啟、斷線、連不上 | 1 秒起倍增至 60 秒，±20% 抖動；連線維持 60 秒後重置 |
| 設定錯誤 | 以 78 結束，launchd 每 10 秒重試，錯誤寫在 `bridge.log` |

`websockets` 在 DEBUG 等級會記錄連線標頭（含 `Authorization`），所以 bridge 的連線 logger
固定在 INFO，任何情況下 secret 都不會寫進 log。

## 日常操作

| 動作 | 指令 |
|---|---|
| 狀態 | `launchctl print gui/$(id -u)/dev.agent-relay-hub.bridge` |
| 重啟 | `launchctl kickstart -k gui/$(id -u)/dev.agent-relay-hub.bridge` |
| 停用 | `launchctl bootout gui/$(id -u)/dev.agent-relay-hub.bridge` |
| 日誌 | `tail -f ~/Library/Logs/openab-sb/bridge.log` |
| 更新程式 | 在 repo 根目錄 `uv tool install --force --reinstall .`，再重啟 |
