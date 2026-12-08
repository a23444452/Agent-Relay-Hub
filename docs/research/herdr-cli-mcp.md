# Herdr 第二階段：Codex、Kimi、Grok 的 HTTP MCP

查證日：2026-12-09。分支：`scout/herdr-cli-mcp`。base：main `593d1f4`。

沒有對 switchboard、bridge 或 tailnet 送請求，沒有讀 `~/.config/openab-sb/` 的 secret、token 或 toml，也沒有改任何 CLI 的設定檔。結論分「已證實」與「未查到／推測」。

本機版本：

| CLI | 版本 | 怎麼查的 |
|---|---|---|
| Codex CLI | `codex-cli 0.174.0` | `codex --version` |
| Kimi Code | `2.9.0` | `kimi --version`；`kimi --help` 沒有 `mcp` 子命令 |
| Grok CLI | `grok 2.0.13`（`c886b8920efa`，public `1.0.104`） | `grok --version` |

現有 repo 根 `.mcp.json` 是 Claude Code 的形狀：`type` 為 `http`，`url` 為 `http://127.0.0.1:8790/mcp/relay`，`headersHelper` 為 `scripts/relay-mcp-headers`。檔案裡沒有 token。helper 在 `RELAY_ROLE` 不是 `lead`、`reviewer`、`worker`、`scout` 時以狀態 1 結束，stdout 是空的。

橋接註冊的工具只有 `room_post` 與 `room_fetch`（`src/agent_relay_hub/bridge_tools.py` 的 `TOOLS`）。下面的允許清單是客戶端再限一次，不是因為現在有第三個工具。

## 結論

三支 CLI 都能連遠端 Streamable HTTP MCP，也都能把 Bearer 留在環境變數或檔案裡，不寫進設定檔、不放進指令參數。它們對現有 `.mcp.json` 的行為不一樣：

- Codex 0.174.0 的正式設定是 `config.toml`。未找到自動載入 repo 根 `.mcp.json` 的證據，因此接入方案不依賴它。二進位裡沒有 `headersHelper` 這個鍵。
- Kimi Code 2.9.0 的 loader 會讀 git 根的 `.mcp.json`。HTTP schema 沒有 `headersHelper`。它綁定 `zod@4.3.6`：`object()` 沒有 `catchall`，parse 只複製已知鍵，也不報 `unrecognized_keys`，所以未知鍵被移除、解析仍成功。這是讀二進位的靜態分析，沒有對這份檔案執行 parser。沒有 `bearerTokenEnvVar`、也沒有靜態 header 時，若該 server 名稱與 URL 已有 OAuth token，`_commonHeaders()` 仍會加上 `Authorization`。只有沒有其他生效設定、沒有靜態 header、也沒有可用 OAuth 憑證時，連線才不帶 token。官方網頁寫設定只在新 session 生效。
- Grok 2.0.13 會讀 repo 根 `.mcp.json`，而且認得 `headersHelper`。helper 逾時、非 0 結束或輸出不是字串 JSON 時，改用靜態 header 連線。同一份說明寫明：連線沒有從 helper 得到 `Authorization` 時，改用該 server 已儲存的 OAuth（若有）。只有沒有其他生效設定、靜態 header 也沒有 `Authorization`、而且沒有可用 OAuth 憑證時，才是不帶 token 連線。`client_auth_fail` 是這個條件下的預期，不是對 23:39 那一筆的來源歸因。

第二階段不要讓 Codex 或 Kimi 直接依賴這份 `headersHelper`。各自用下面的最小設定，並用工具允許清單把可見工具收成 `room_post`、`room_fetch`。Grok 若要失敗時不要連線，用同名的 `[mcp_servers.relay]` 蓋過 `.mcp.json`，並改走 `bearer_token_file`。

## Codex CLI 0.174.0

來源：`codex mcp add --help`；官方頁 [Model Context Protocol](https://learn.chatgpt.com/docs/extend/mcp)（`https://developers.openai.com/codex/mcp` 在 2026-12-09 轉到這一頁，`?surface=cli`）。二進位 `/opt/homebrew/bin/codex` 只用來核對鍵名是否存在，沒有執行連線。

### 已證實

1. 支援 Streamable HTTP。`codex mcp add <name> --url <url>` 的說明寫 “URL for a streamable HTTP MCP server”。設定在 `~/.codex/config.toml`，受信任專案還可以放 `.codex/config.toml`。桌面版、CLI、IDE 共用這份設定。
2. Bearer 有四種，都寫在同一個 `[mcp_servers.<name>]`：
   - `bearer_token_env_var`：環境變數的名字。`codex mcp add --bearer-token-env-var` 也是寫這個名字，不收 token 本體。
   - `env_http_headers`：header 名對到環境變數名。
   - `http_headers`：靜態字串，會把 token 寫進設定檔。
   - `http_headers_helper`：本機指令，stdout 印出 header 的 JSON 物件。只適用本機環境的 HTTP 連線，不適用 stdio，也不適用遠端執行環境。明確的 bearer 與 OAuth 優先於 helper 提供的 `Authorization`。
   符合「不進設定檔、不進指令參數」的是 `bearer_token_env_var`、`env_http_headers`、`http_headers_helper`。helper 指令本身可以是 `scripts/relay-mcp-headers`，token 仍由那個腳本讀檔，不出現在 Codex 的參數。
3. 工具允許清單是 `enabled_tools`，拒絕清單是 `disabled_tools`，拒絕清單在允許清單之後套用。
4. 核准可以只針對這個 MCP server：`default_tools_approval_mode` 的值是 `auto`、`prompt`、`writes`、`approve`。`writes` 對未標成唯讀的工具要求核准。單一工具再用 `tools.<tool>.approval_mode`。這組鍵只掛在該 server，不會改寫其他工具的核准政策。
5. 官方同一節寫明：沒有任何 credential source 解析成功時，Codex 仍可以不帶認證連上。OAuth 要另外跑 `codex mcp login`。

二進位裡 `headersHelper` 出現 0 次，`http_headers_helper`、`bearer_token_env_var`、`enabled_tools`、`default_tools_approval_mode` 都在。`.mcp.json` 的字串出現在 plugin 載入（`.codex-plugin`、`.claude-plugin`、`.cursor-plugin` 的 `plugin.json`）以及外部 agent 設定遷移的欄位旁，其中含 Claude 的 `enabledMcpjsonServers`。沒有「讀取專案根 `.mcp.json` 並連線」的錯誤訊息。

### 未查到／推測

- 官方 MCP 頁沒有寫未設定時 `default_tools_approval_mode` 的預設值。不能把「預設就會問」寫成已證實。
- `bearer_token_env_var` 有寫、但環境變數是空的時，算不算「沒有 credential source」因而仍不帶認證連線，頁面上沒有分開寫。上列第 5 點只涵蓋完全沒有來源。接進聊天室前應把這一點當成尚未驗證，不要假設它會拒絕連線。
- helper 非 0 結束時是放棄連線，還是改走無認證，頁面上沒有寫。Grok 的失敗後仍連線不能外推到 Codex。
- 沒有證據顯示 Codex 0.174.0 會自動載入 repo 根 `.mcp.json` 並忽略 `headersHelper`。plugin manifest 裡的 `.mcp.json` 是另一條路；那份 manifest 若含 `headersHelper`，本機二進位沒有這個鍵，結果未在文件說明。

### 最小設定

放在受信任專案的 `.codex/config.toml`，或使用者的 `~/.codex/config.toml`。token 只放在啟動 Codex 的環境裡，變數名自訂，不要把值寫進檔案。

```toml
[mcp_servers.relay]
url = "http://127.0.0.1:8790/mcp/relay"
bearer_token_env_var = "RELAY_REVIEWER_TOKEN"
enabled_tools = ["room_post", "room_fetch"]
default_tools_approval_mode = "prompt"
```

等價的新增指令只寫變數名：`codex mcp add relay --url http://127.0.0.1:8790/mcp/relay --bearer-token-env-var RELAY_REVIEWER_TOKEN`。允許清單與核准模式仍要寫進 toml，這條指令沒有對應旗標。

## Kimi Code 2.9.0

來源：2026-12-09 抓取的 [Model Context Protocol](https://moonshotai.github.io/kimi-code/en/customization/mcp)。本機 `kimi` 是單一 Mach-O，裡面帶著 `packages/agent-core-v2` 的 loader 與 Zod schema。舊站 `kimi-cli` 的 `kimi mcp add` 不適用這個版本：2.9.0 的 `--help` 沒有 `mcp` 子命令。

### 已證實

1. 支援 HTTP 與舊的 SSE。HTTP 項目有 `url`、可選的靜態 `headers`、`bearerTokenEnvVar`。使用者檔是 `~/.kimi-code/mcp.json`（或 `$KIMI_CODE_HOME/mcp.json`）。專案檔有兩層，後面的蓋過同名項目：
   - 官方網頁寫的專案層是 repo 的 `.kimi-code/mcp.json`。
   - 本機 2.9.0 的 `resolveMcpJsonPaths` 還會讀 git worktree 根的 `.mcp.json`，來源名稱是 `project-root`。合併順序是使用者、專案根 `.mcp.json`、cwd 的 `.kimi-code/mcp.json`。官方網頁沒有寫這第二層；以本機 loader 為準。
2. 沒有 `transport` 但有 `url` 時，preprocess 補上 `transport: "http"`。因此 Claude 的 `type: "http"` 加 `url` 會被收成 HTTP server。
3. HTTP schema 的欄位是 `transport`、`url`、`headers`、`auth`、`bearerTokenEnvVar`，加上 `enabled`、`deferred`、逾時、`enabledTools`、`disabledTools`。沒有 `headersHelper`。schema 來自二進位裡的 `zod@4.3.6`（`zod/v4/classic/schemas.js`）。`object()` 只設 `type` 與 `shape`，沒有 `catchall`；`strictObject()` 才把 `catchall` 設成 `never()`。`$ZodObject` 的 parse 先把輸出設成空物件，只跑已知鍵；`catchall` 不存在時直接回傳，不呼叫 `handleCatchall`，因此不會為未知鍵產生 `unrecognized_keys`。`headersHelper` 與 `type` 會被移除，`preprocess` 補上的 `transport` 留著，解析仍成功。這是靜態分析，沒有對這份 `.mcp.json` 執行 parser。
4. `buildMcpRemoteHeaders` 只在 `bearerTokenEnvVar` 有值時讀環境變數。變數未設定或是空字串會丟 `CONFIG_INVALID`，訊息是該變數 not set or empty，不會發出帶空 Bearer 的請求。變數不在解析後的設定時，這一步留下的 header 只有靜態 `headers`。現有 `.mcp.json` 沒有靜態 header，也沒有 `bearerTokenEnvVar`。這不足以推出請求沒有 `Authorization`。`resolveOAuthProvider` 在沒有 `bearerTokenEnvVar`、而且 `oauthService.hasTokens(name, url)` 為真時，把既有 OAuth provider 傳進 transport。`StreamableHTTPClientTransport._commonHeaders()` 在 `tokens()` 有值時寫入 `Authorization: Bearer` 加上該 access token。靜態 header 在其後展開，同名時蓋過 OAuth。
5. 靜態分析合在一起：已受信任的新 session 會讀現有 `.mcp.json`，`headersHelper` 被移除，server 項目仍成立。不帶 token 連線只在沒有其他生效設定（例如較高層的同名項目）、沒有靜態 header、也沒有這組 server 名稱與 URL 的可用 OAuth 憑證時成立。那個條件下 `client_auth_fail` 是預期，不是這次觀察到的結果，也不把 23:39 那一筆歸給 Kimi。未受信任的工作區不會啟用專案 server；互動 session 會先問 `Trust and continue`，`kimi -p` 這類無頭執行則保持停用，除非 `KIMI_CODE_TRUST_WORKSPACE=1`。本次沒有讀本機的 trust 狀態，也沒有查 OAuth token 儲存。
6. 官方頁寫：改 `mcp.json` 或新裝 plugin 只對之後建立的 session 生效。已開著的 session 不會因為檔案剛出現就連線。
7. `enabledTools` 是允許清單，`disabledTools` 是拒絕清單。工具名是 `mcp__<server>__<tool>`。沒有命中任何權限規則的呼叫會要求核准。`[[permission.rules]]` 可以用 `decision = "allow"` 或 `"deny"` 配 `pattern`。`--yolo`（Ask When Needed）會自動核准 MCP 工具呼叫；文件註明只有在信任這些 server 時才用這個模式。`--auto` 是 Never Ask。
8. 同名的完整項目會整份換掉較低層。所以 `.kimi-code/mcp.json` 裡再宣告一次 `relay` 並帶上 `bearerTokenEnvVar`，會蓋掉根目錄那份沒有 token 的項目。只寫 `{ "enabled": false }` 則是部分覆寫，可以關掉同名 server，且這個形狀不允許夾帶 `headers` 或 `env`。

### 未查到／推測

- 未知鍵移除與 OAuth header 都是讀本機 2.9.0 二進位的靜態分析，依據是 `zod@4.3.6` 的 `$ZodObject.parse` 與 `resolveOAuthProvider`、`_commonHeaders`。沒有對這份 `.mcp.json` 執行 parser，也沒有連線，所以沒有端對端結果，不能把「不帶 token」或 `client_auth_fail` 寫成已觀察到的請求。
- 官方網頁與本機 loader 對「專案根 `.mcp.json`」不一致。網頁沒寫會讀它；二進位的 `loadMcpConfigLayers` 會讀。採用二進位。
- 本機 workspace 是否已經信任，以及是否已有名稱與 URL 都對得上的 OAuth token，都沒有查。兩者都會改變第 5 點的條件是否成立。

### 最小設定

`.kimi-code/mcp.json` 用同名項目蓋掉根目錄的 `.mcp.json`。token 只放在啟動 Kimi 的環境，不寫進 `headers`。

```json
{
  "mcpServers": {
    "relay": {
      "url": "http://127.0.0.1:8790/mcp/relay",
      "bearerTokenEnvVar": "RELAY_WORKER_TOKEN",
      "enabledTools": ["room_post", "room_fetch"]
    }
  }
}
```

環境變數沒有值時，loader 在連線前失敗。不要用 `--yolo` 或 `--auto`，MCP 呼叫才會沿用「沒有規則就詢問」。若要永久放行這兩個工具，在 `config.toml` 加 `pattern = "mcp__relay__room_post"` 與 `mcp__relay__room_fetch` 的 allow 規則，不要寫 `mcp__*`。

## Grok CLI 2.0.13

來源：與這個二進位一起安裝的使用說明，`~/.grok/docs/user-guide/07-mcp-servers.md`、`22-permissions-and-safety.md`、`26-config-reference.md`。`grok mcp add --help` 核對過 HTTP transport 與 `--header`。沒有跑 `grok mcp doctor` 或 `grok inspect`，避免對已設定的 server 連線。

### 已證實

1. 支援遠端 HTTP 與 SSE。原生設定是 `~/.grok/config.toml` 的 `[mcp_servers.<name>]`，專案層是從 cwd 走到 git 根的 `.grok/config.toml`，越靠近 cwd 越優先。`grok mcp add --transport http` 預設寫進使用者檔，`--scope project` 寫進 `./.grok/config.toml`。
2. Bearer 有幾種，都能不把 token 放進指令參數：
   - `headers` 裡寫 `Bearer ${VAR}`。`${VAR}` 在載入時展開。靜態 token 會進設定檔，不符合要求。
   - `bearer_token_env_var`。
   - `bearer_token_file`：絕對路徑或 `~/`，每次請求重讀，去掉前後空白。檔案不存在、是空的、超過 16 KiB、不是 UTF-8，或含有 header 不允許的字元，這次請求失敗並在錯誤裡帶路徑。它會取代 `Authorization` header 與 `bearer_token_env_var`，並跳過 OAuth。
   - `headers_helper`：每次連線跑一次指令，stdout 是字串值的 JSON。`.mcp.json` 的 `headersHelper` 是同一個欄位。指令失敗、逾時（上限 10 秒）或輸出不合格時，記一筆警告，然後只用靜態 `headers` 連線。輸出不會被寫進 log。同一節寫明：這次連線的輸出若含 `Authorization`，就以它為憑證並關閉 OAuth recovery；否則使用該 server 已儲存的 OAuth 登入（若有）。缺靜態 header 因此不等於沒有認證。
   `grok mcp add --header` 會把 header 值原樣寫進設定檔，不要用它傳 token。
3. 相容載入會走 cwd 到 git 根的 `.mcp.json`，優先順序是 `config.toml`、Claude、Cursor、`.mcp.json`。關閉條件寫的是：已經接受或略過 Claude 匯入提示，匯入標記已設定。本次沒有查這個標記在不在。
4. 因此現有 `.mcp.json` 會被這支 Grok 認得，也會執行 `headersHelper`。`RELAY_ROLE` 不在允許名單時 helper 以狀態 1 結束、沒有 stdout，Grok 改走靜態 header。這份檔案沒有靜態 header。不帶 token 連線還要再加上：沒有較高優先的同名設定提供憑證，而且該 server 沒有已儲存、可用的 OAuth。`client_auth_fail` 是這個條件下的預期，不是已觀察到的請求，也不作 23:39 的來源歸因。專案層的 helper 要等資料夾被信任才跑。本次沒有查 OAuth 憑證檔。
5. 沒有與 Codex、Kimi 對等的正向允許清單。`disabled_mcp_tools` 是依 server 名的拒絕清單（工具名的陣列）。權限規則的 `allow` 不是封閉清單：沒配到規則的呼叫會落到模式，不會因為「沒被 allow」就被拒絕。`MCPTool(relay__room_post)` 這種形式比對的是 `server__tool`。Claude 寫法 `mcp__relay__room_post` 也會被收成同一套比對。
6. 互動 TUI 的預設模式是 Auto-review（`auto`），不是每叫一次都問。MCP 工具不在內建的唯讀自動放行名單，所以在 `default`（ask）模式會問；在 `auto` 模式交給檢查器。`ask` 規則比模式先判斷，可以逼 MCP 工具詢問。always-approve 在拒絕規則之後就短路，非 shell 工具的 `ask` 規則不會再問。所以做不到「其他工具 always-approve，只有 MCP 要核准」。做得到的是：維持 TUI 的 auto，另加一條 `MCPTool(relay__*)` 的 `ask`，讓這個 server 的工具都問、其餘仍走 auto。

同名 server 在較高優先的 `config.toml` 會整份取代 `.mcp.json`，連 header 與 helper 一起換掉。要在 helper 失敗、又沒有可用 OAuth 時也不要送出無認證請求，用 `.grok/config.toml` 的同名 `relay` 配 `bearer_token_file`。檔案缺失時請求失敗；這個欄位也會跳過 OAuth。

### 未查到／推測

- 已經開著的 session 會不會在 `.mcp.json` 出現後約一秒內自己連線，使用說明沒有寫。寫到的重新載入是 `/mcps` 裡按 `r`，以及輸出大小那類設定的熱載入。不能把 2026-12-08 23:39:51 那筆 `client_auth_fail` 證成就是當時閒置的 Grok。
- `disabled_mcp_tools` 的項目是否接受 glob，參考表只寫工具名陣列，沒有寫。
- 本機是否已設定 Claude 匯入標記，沒有查。標記已設定時，這份說明說 `.mcp.json` 不會再被載入。

### 最小設定

`.grok/config.toml`。路徑指向該角色的 token 檔，內容不要寫進 repo。

```toml
[mcp_servers.relay]
url = "http://127.0.0.1:8790/mcp/relay"
bearer_token_file = "~/.config/openab-sb/client-scout.token"

[permission]
ask = ["MCPTool(relay__*)"]
```

這條 `ask` 在 TUI 預設的 auto 下會問。session 若開了 always-approve，這條不會生效。拒絕清單只能逐個點名，不能表示「只准這兩個、以後新增的也不准」；目前橋接也只註冊這兩個。

## 和 2026-12-08 23:39:51 那筆 client_auth_fail

那一筆是本機 `127.0.0.1` 的 `client_auth_fail`，發生在這份 `.mcp.json` 進入 main 的下一秒。這次查的是客戶端能力，沒有把某個 process 對上那個來源埠。

條件式預期（靜態分析，沒有端對端觀察，也不把那一筆歸給某個 CLI）：

- 沒有其他生效設定、沒有靜態 `Authorization`、也沒有可用 OAuth 憑證時，Grok 在 `headersHelper` 失敗後仍會連線，此時才不帶 token，`client_auth_fail` 是這個條件下的預期。helper 沒有給出 `Authorization` 時，說明寫明改走已儲存的 OAuth（若有）。
- 同樣的條件下，Kimi 2.9.0 的新 session 在工作區已信任時會讀這份檔案並移除 `headersHelper`。已有相符的 OAuth token 時，`_commonHeaders()` 會加上 `Authorization`。官方頁寫設定變更發生在新 session，不是已開著的 session 看到檔案的那一秒。

未找到 Codex 0.174.0 自動載入 repo 根 `.mcp.json` 的證據，因此接入方案不依賴它。它的文件只保證「自己的設定裡沒有 credential 時可以不帶認證連線」，沒有把這份 Claude 檔案算進去。
