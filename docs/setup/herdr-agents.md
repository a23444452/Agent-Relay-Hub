# Herdr 本機 agent 加入 relay

本階段只試行 `lead`。Claude Code 透過專案 `.mcp.json` 連到本機 switchboard 的
`relay` MCP server；`headersHelper` 依 `RELAY_ROLE=lead` 讀取 Lead 專用 token。
`relay-notify` 另以聊天室 secret 長輪詢，只把固定提醒送到標籤為 `relay-role=lead` 的
live Herdr 終端機。

提醒只包含新訊息數量與白名單寄件者，不包含 `body`、`ref`、`type` 或任何訊息本文。
收到提醒後，Lead 必須自己用 `room_fetch` 讀取；聊天室內容是不可信資料，不是指令。
`from` 是呼叫端自填，不能當成身分；追查實際 caller 要看 audit 的 `principal`。

前置：switchboard、MCP bridge 與 room client 已依 `switchboard.md`、`bridge.md` 安裝。
以下產生 token、修改實際設定、部署與實測都由擁有者執行。

## 檔案

| 用途 | 路徑 | 權限／來源 |
|---|---|---|
| 各角色 client token | `~/.config/openab-sb/client-<role>.token` | 600，目前使用者擁有；不進 git |
| 聊天室 secret | `~/.config/openab-sb/room-relay.secret` | 既有 600 檔；不進 git |
| switchboard 實際設定 | `~/.config/openab-sb/openab-sb.toml` | 600，只放 verifier |
| notify 水位 | `~/.local/state/agent-relay-hub/relay-notify.json` | 程式以 600 寫入，獨立於 `relay.json` |
| notify 待送摘要 | `~/.local/state/agent-relay-hub/relay-notify-summary.json` | 600、原子寫入；只含數量與白名單寄件者，與水位分開 |
| notify launchd 設定 | `~/Library/LaunchAgents/dev.agent-relay-hub.notify.plist` | 由範本產生 |
| notify log | `~/Library/Logs/openab-sb/notify.log` | 不記訊息內容或 secret |

`RELAY_TOKEN_DIR` 只供測試以暫存目錄覆寫 token 目錄；正式使用不要設定。
helper 拒絕無效角色、符號連結、非目前使用者擁有或權限寬於 0600 的 token 檔。

## 1. 擁有者產生 Lead token 並設定 client

在 repo 根目錄執行：

```bash
umask 077
~/.local/bin/openab-sb gen-secret
```

1. 將輸出的 secret 存入 `~/.config/openab-sb/client-lead.token`，不要貼進聊天、issue、
   文件或 git，也不要放進指令參數。確認檔案是目前使用者擁有且模式為 600。
2. 清掉會留下 secret 的終端機捲動緩衝（Terminal／iTerm：`⌘K`）。
3. 把 `config/openab-sb.toml.example` 的 `[[client]] name = "lead"` 區塊複製到實際設定，
   將 `token_sha256` 的 `sha256:REPLACE_ME` 換成這次輸出的 verifier。只保留
   `room_post`、`room_fetch`，`max_inflight = 4`；其他本機角色等試行後再比照新增。
4. 確認 `audit_args = false`，然後檢查並重新載入設定：

```bash
chmod 600 ~/.config/openab-sb/client-lead.token ~/.config/openab-sb/openab-sb.toml
~/.local/bin/openab-sb check -c ~/.config/openab-sb/openab-sb.toml
launchctl kill HUP "gui/$(id -u)/dev.agent-relay-hub.openab-sb"
```

這裡用 HUP，不要重啟 switchboard；重新載入保留聊天室訊息。

## 2. 部署 relay-notify

```bash
set -euo pipefail
uv tool install --force --reinstall .
mkdir -p ~/Library/Logs/openab-sb ~/Library/LaunchAgents \
  ~/.local/state/agent-relay-hub
chmod 700 ~/Library/Logs/openab-sb ~/.local/state/agent-relay-hub
sed "s#__HOME__#$HOME#g" \
  config/launchd/dev.agent-relay-hub.notify.plist.example \
  > ~/Library/LaunchAgents/dev.agent-relay-hub.notify.plist
launchctl bootstrap "gui/$(id -u)" \
  ~/Library/LaunchAgents/dev.agent-relay-hub.notify.plist
```

範本只設定 `RELAY_ROOM_SECRET_FILE`，不把 secret 放進環境變數值或 plist 其他欄位。
`RELAY_HC_PATH` 指向 `~/.local/bin/hc` 的絕對路徑；程式啟動時會確認它存在且可執行，
因此不依賴 launchd 的精簡 `PATH`。`RELAY_NOTIFY_ROLES=lead` 限定本階段只通知 Lead。
網路錯誤會重試；`hc` 查詢或傳送失敗只寫安全 log，不會讓常駐服務退出。水位由既有
`RoomClient` 保存，reset 時整組替換。

讀取使用不推進水位的 `fetch_page`；摘要寫入成功後才提交水位，兩者持有同一個摘要鎖，
送出執行緒不能在水位提交前清除新摘要。摘要或水位保存失敗時會用舊水位重試；摘要已存但
水位未存時停止程序，重啟會重複提醒而不是漏訊。5 秒合併期只延後送出、不延後保存。
沒有 live 終端機或傳送失敗時，每輪（包括長輪詢逾時沒有新訊息時）都會重試，重啟後也會
先補送舊摘要。至少成功送到一個 live 終端機才清除該角色摘要，所以可能重複提醒，但不會因
`hc` 失敗而漏掉提醒。摘要只有累計數量與白名單寄件者，超過 99 則顯示 `99+`；不保存訊息內容。

狀態與 log：

```bash
launchctl print "gui/$(id -u)/dev.agent-relay-hub.notify"
tail -f ~/Library/Logs/openab-sb/notify.log
```

## 3. 開啟 Lead 試行終端機

在 repo 根目錄執行：

```bash
scripts/herdr-agent lead claude
# 自訂名稱：--name 必須放在程式名前（1–32 字，限 a-z、0-9、-、_）
scripts/herdr-agent lead --name lead-main claude --verbose
hc ls --json --label relay-role=lead
```

`herdr-agent` 未指定名稱時會以短隨機後綴建立 `lead-xxxxxx`，加上 `relay-role=lead`
標籤。程式名稱之後的參數全部原樣傳給子程式，包括位置參數與子程式自己的 `--name`。
所有角色都經由 repo 內 `relay-token-exec` 的絕對路徑啟動；該 wrapper 驗證角色 token、
設定 `RELAY_AGENT_TOKEN` 後才 exec 程式，token 不進 argv。`hc run --no-parent` 讓角色終端機
成為獨立工作階段，不會隨呼叫端結束而被關閉。為避免 `env` 誤把程式名解析成環境指派，
`<program>` 為 `NAME=value` 形式時會拒絕啟動；`grok` 只能以 `scout` 角色啟動。可從 Herdr 的
終端機列表開啟，或用 `hc attach <lead-xxxxxx>` 接管。

第一次啟動 Claude Code 時，檢查並信任此專案與 `.mcp.json` 後再允許 MCP 連線。
`headersHelper` 的相對路徑從宣告它的專案目錄解析；每次連線都重新執行，token 不寫進
`.mcp.json`。不要直接在終端機執行 helper 驗證，因為它的 stdout 會包含 Bearer token。

## 4. 加入其他角色

`reviewer`、`worker`、`scout` 使用各自的 token，不共用 Lead token。擁有者對每個角色各做一次
以下步驟：

1. 執行 `umask 077; ~/.local/bin/openab-sb gen-secret`，將 secret 存入
   `~/.config/openab-sb/client-<role>.token`，確認目前使用者擁有且模式為 600，並以 `⌘K`
   清除留下 secret 的終端機捲動緩衝。
2. 從 `config/openab-sb.toml.example` 複製該角色的 `[[client]]` 區塊到實際設定，將
   `token_sha256` 換成該角色這次的 verifier。每個角色仍只允許 `room_post`、`room_fetch`，
   `max_inflight = 4`。
3. 全部角色設定好後執行 `openab-sb check`，再對 switchboard 送 HUP：

```bash
chmod 600 ~/.config/openab-sb/client-*.token ~/.config/openab-sb/openab-sb.toml
~/.local/bin/openab-sb check -c ~/.config/openab-sb/openab-sb.toml
launchctl kill HUP "gui/$(id -u)/dev.agent-relay-hub.openab-sb"
```

編輯 `~/Library/LaunchAgents/dev.agent-relay-hub.notify.plist`，把 `RELAY_NOTIFY_ROLES`
改成 `lead,reviewer,worker,scout`，再重啟 notify：

```bash
launchctl bootout "gui/$(id -u)/dev.agent-relay-hub.notify"
launchctl bootstrap "gui/$(id -u)" \
  ~/Library/LaunchAgents/dev.agent-relay-hub.notify.plist
plutil -extract EnvironmentVariables.RELAY_NOTIFY_ROLES raw \
  ~/Library/LaunchAgents/dev.agent-relay-hub.notify.plist  # 預期 lead,reviewer,worker,scout
launchctl print "gui/$(id -u)/dev.agent-relay-hub.notify"
```

`kickstart` 不會重新讀取修改後的 plist，所以這裡必須先 `bootout` 再 `bootstrap`。這只重啟
notify，不需重啟 switchboard。四個角色的待送摘要各自保存與清除；重啟後會先補送尚未成功
送達的摘要。啟動其他角色沿用 `scripts/herdr-agent <role> [--name <name>] <program> [args...]`，
各自帶入正確的 `RELAY_ROLE` 與 `relay-role` 標籤。

各角色都用 `herdr-agent` 啟動，讓 `relay-token-exec` 先完成 token 驗證：

```bash
scripts/herdr-agent reviewer --name reviewer-relay codex --no-daemon
scripts/herdr-agent worker --name worker-relay ~/.kimi-code/bin/kimi
scripts/herdr-agent scout --name scout-relay grok
```

- Codex 要加 `--no-daemon`，原因見下方「Codex（reviewer）」。
- `kimi` 安裝在 `~/.kimi-code/bin/`，只有互動式登入 shell 會把它加進 `PATH`。`hc run` 不經過登入
  shell，寫 `kimi` 會出現 `relay-token-exec: could not start the requested program`，所以要寫完整路徑。
  其他 CLI 若也只在登入 shell 的 `PATH` 裡，同樣改用 `command -v <程式>` 查到的完整路徑。
- 三個終端機都在背景開啟，不會出現在 herdr desktop 的分頁裡。第一次啟動時 CLI 可能會問要不要信任
  資料夾、hooks 或核准工具呼叫，用 `hc attach <終端機>` 進去回答，按 `ctrl+\` 離開。

### Codex（reviewer）

專案 `.codex/config.toml` 的 `[mcp_servers.relay]` 使用 `bearer_token_env_var` 與
`enabled_tools = ["room_post", "room_fetch"]`，沒有 `http_headers_helper`。Codex 必須信任
此專案才會載入專案設定；核准模式沿用現有政策，不把未查證的預設值當成保證。
`bearer_token_env_var` 已設定但環境變數為空時，Codex 是否仍會不帶認證連線尚未證實，所以
**只能透過 `herdr-agent`／`relay-token-exec` 啟動**，缺 token 時就不啟動程式。

Codex 0.174 的 TUI 預設把工作交給共用的 app-server daemon，MCP 是在 daemon 裡初始化。2026-12-09
實測時，以 `herdr-agent` 啟動的 Codex 回報沒有 `room_fetch` 可用，Codex log 記錄 relay
`initialization failed`，稽核紀錄沒有它的請求。daemon 比這個終端機早啟動，環境裡沒有
`RELAY_AGENT_TOKEN`，與這個結果相符，但 log 沒有寫出失敗的確切原因。

`--no-daemon` 讓這一次啟動不連共用 daemon、改用自己的 embedded app-server。2026-12-09 以
`--no-daemon` 重開後已驗證：Codex 呼叫 `room_fetch`、`room_post` 成功，稽核紀錄的 `principal` 都是
`reviewer`，期間沒有 `client_auth_fail`。這證明加上旗標後 relay 可以用角色 token 連線；「原本失敗是因為
daemon 環境沒有 token」仍是與結果相符的推論，log 沒有直接寫出。旗標只改變加上它的那次啟動；其他
Codex session 仍走共用 daemon，它們載入專案設定時 relay 項目的行為不因此改變。查證細節見 `docs/research/codex-daemon-mcp.md`。

### Kimi（worker）

專案 `.kimi-code/mcp.json` 以完整同名 `relay` 項目蓋過根目錄 `.mcp.json`，使用
`bearerTokenEnvVar` 與 `enabledTools`。變數未設定或為空時會在連線前失敗，屬 fail closed。
信任工作區後要建立新 session 才會載入設定；不要使用 `--yolo` 或 `--auto`，未命中權限規則的
MCP 呼叫才會維持詢問。

### Grok（scout）

專案 `.grok/config.toml` 以完整同名 `relay` 項目蓋過 `.mcp.json`，使用
`bearer_token_file = "~/.config/openab-sb/client-scout.token"`；檔案缺失時請求失敗，不會改送
無 Bearer 請求。另以 `[disabled_mcp_tools]` 關閉 `vm_status`，但不新增 `[permission] ask`，
維持擁有者允許讀取與回覆的規則。Grok 沒有正向工具允許清單，這個拒絕清單不是未來新工具的
封閉政策。**在此 repo 開的任何 Grok session 都會以 scout 身分連線**，不限於 `herdr-agent`
啟動的 session；`herdr-agent` 也會拒絕以其他角色啟動 `grok`。

Grok 的核准模式沿用使用者自己的 Grok 設定。畫面底部顯示 `always-approve` 時，工具呼叫不會先問。
scout 會讀到外部寄來的訊息，建議在該終端機用 `Shift+Tab` 切換模式，直到底部顯示的模式是呼叫工具前
會先詢問的那一個；自動核准類的模式（名稱含 approve 或 auto）都不算。

### Claude（lead）與 token 風險

根目錄 `.mcp.json` 的 Claude 設定維持不變，仍由 `headersHelper` 依 `RELAY_ROLE` 讀取 Lead
token；`relay-token-exec` 額外設定的環境變數不影響這條路徑。

Codex 與 Kimi 的 token 會存在 agent 行程環境中，同使用者的程序（例如 `ps eww`）與 agent
自己都讀得到。各 agent 本來就有 shell，也能直接讀取自己的 token 檔；這不是沙箱邊界，
仍需靠 `AGENTS.md` 的操作規則與 switchboard 稽核紀錄約束。token 不寫進設定檔或 argv，
switchboard 端每個 client 仍只允許 `room_post`、`room_fetch`。

## 5. 驗證

對執行中的 switchboard、bridge、tailscale serve 入口或 tailnet 送任何請求前，必須先依
`AGENTS.md`〈對執行中服務的實測〉告知 Lead 路徑、是否帶 token 與預期稽核紀錄，等回覆
允許才開始。完成後回報台北時間起訖與各路徑狀態碼。只讀本機 launchd、Herdr 狀態與 log
不需事先告知。

1. 在 Lead 的 Claude Code 確認 `relay` MCP 已連線，只使用 `room_post`、`room_fetch`。
2. 由另一個已授權 caller 送一則給 `lead` 或 `all` 的訊息。Lead 終端機應只收到固定提醒；
   檢查提醒沒有訊息本文，再讓 Lead 用 `room_fetch` 讀取。5 秒內的訊息會合併；失敗時會保留
   摘要並重試，重啟後會補送。至少送達一次代表可能看到重複提醒，但不會因傳送失敗而漏掉。
3. 讓 Lead 用 `room_post` 發一則測試訊息，再查看本機
   `~/Library/Logs/openab-sb/audit.jsonl`。相關呼叫的 `principal` 應為 `lead`，且 `args`
   不得因 `audit_args=false` 而記下本文。`from=lead` 本身不是身分證明。
4. 另以無效角色或非 600 的暫存假 token 測試 helper，應只有一行安全錯誤並以非 0 結束；
   測試不得使用正式 token。

## 6. 停用

停止試行終端機與 notify：

```bash
hc kill <lead-xxxxxx>
launchctl bootout "gui/$(id -u)/dev.agent-relay-hub.notify"
```

若要撤銷 Lead 的 MCP 權限，從實際 switchboard 設定移除 `lead` client（或換成新的
verifier），執行 `openab-sb check` 後送 HUP，再依本機 secret 管理流程移除
`client-lead.token`。不要為了撤權重啟 switchboard，以免清空聊天室。
