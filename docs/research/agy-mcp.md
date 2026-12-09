# Antigravity CLI 能否安全接上 relay MCP

查證日：2026-12-10。對象是本機 `agy` 1.5.27（`agy --version`）。只讀官方文件、`--help`、二進位裡的說明字串，以及在臨時 `HOME` 裡用假 token、`http://127.0.0.1:9/not-relay` 做的設定實驗。沒有讀 `~/.gemini/oauth_creds.json`、`google_accounts.json` 或 `~/.config/openab-sb/`，沒有用真 token 執行 `agy mcp add`，沒有連 8790、switchboard 或 tailnet。實驗目錄已刪除。

## 1. 設定放在哪裡

已證實（官方文件與實測一致的部分）：

- 全域 MCP 檔是 `~/.gemini/config/mcp_config.json`，JSON，根物件是 `mcpServers`。官方 [MCP 文件](https://antigravity.google/docs/mcp) 寫明 `agy mcp add` 寫入這個檔，而且它套用到所有專案。
- 實測：臨時 `HOME` 下執行 `agy mcp add --type http` 只產生這一個檔。`agy mcp list` 列出的也是這裡的 server。二進位 changelog（1.1.16）把 `agy mcp` 稱作管理 user-level `mcp_config.json`。
- 格式見同一份文件的設定表：stdio 用 `command`、`args`、`env`、`cwd`；HTTP 用 `serverUrl`（也接受 `url`）和 `headers`。可選 `disabled`、`enabledTools`、`disabledTools`、`tools`、`timeoutSeconds`、`authProviderType`、`oauth`。
- 權限不在 MCP 檔，而在 `~/.gemini/antigravity-cli/settings.json` 的 `permissions`。出處是 [Settings](https://antigravity.google/docs/settings) 與 [Permissions](https://antigravity.google/docs/permissions)。

官方文件另外寫了兩層，這次沒有在 1.5.27 裡跑到載入證據：

- Workspace：`<workspace>/.agents/mcp_config.json`，文件說只套用該 workspace。實測在臨時 git 目錄放入這個檔後，`agy mcp list` 仍只顯示全域檔，沒有 workspace 那筆。未登入的 `agy --print` 在靜默登入失敗時就停（`authentication required`），log 裡沒有出現該 server 名稱，所以不能依這次實驗說工作階段完全不讀它。二進位裡沒有連續字串 `.agents/mcp_config.json`（0 次）；內嵌的 MCP 說明只寫到全域檔與 `plugins/<name>/mcp_config.json`。
- Plugin：`<plugin-root>/mcp_config.json`。changelog 寫同名時會自動改成 `<plugin>_<server>`，避免蓋掉使用者設定的同名 server。

優先順序：文件沒有寫全域與 workspace 同名時誰贏。`agy mcp` 子命令只改全域檔。這次 list 沒有展示 workspace 覆寫。

這個 repo 沒有 `.agents/mcp_config.json`，也沒有會被 agy 當成自己的 MCP 檔的專案設定。repo 根目錄的 `.mcp.json` 是 Claude 的設定。二進位把 `<workspace>/.mcp.json` 放在「從 Claude 匯入」的說明裡，並警告匯進全域 plugin 後會套到每個 workspace；沒有看到 agy 會直接把 `.mcp.json` 當活的 MCP 設定載入。

## 2. HTTP header 不會引用環境變數或讀檔

不行。文件裡的 HTTP 憑證就是 `headers` 物件，或 `agy mcp add -H "Authorization: Bearer YOUR_API_TOKEN"`。沒有 `bearer_token_env_var`、`bearer_token_file` 或 headers helper。二進位裡 `headersHelper` 與 `http_headers_helper` 都是 0 次。

實測：臨時 `HOME` 中

`agy mcp add --header 'Authorization: Bearer ${FAKE_RELAY_TOKEN}' --header 'X-Env-Form: ${env:FAKE_RELAY_TOKEN}' relay-http http://127.0.0.1:9/not-relay`

寫入的兩個 header 值都保持字面 `${...}`，沒有變成當時環境裡的假 token。二進位有對應說明：`MCP configs don't expand environment variables`，旁邊的樣式涵蓋 `${env:...}`、`${VAR:-...}` 這類寫法，以及 `$VAR`。同一段也寫 plugin 的 `variables` 不會展開。

因此不能把 token 留在環境或檔案裡再讓 HTTP 設定去引用。寫進 `headers` 或 `--header` 就是把 token 放進 `mcp_config.json`。`authProviderType: google_credentials` 只對文件所說的受信任 Google 網域、localhost 或 `unix://` 附上 Google ADC，不是 relay 的 Bearer 檔。

## 3. stdio 轉接在機制上可行，repo 沒有現成的轉接程式

文件寫 stdio 的 `env` 是「注入到本機 stdio 行程的環境變數」。`agy mcp add -e KEY=value` 把字面值寫進該 map。這同樣不展開 `${VAR}`。

未實測子行程是否還繼承 agy 自己的環境。`agy mcp list` 不會啟動 stdio 程式：臨時實驗裡的 probe 沒有被執行。`--print` 在登入失敗前也沒有走到 MCP。所以不能宣稱 `RELAY_AGENT_TOKEN` 會自動出現在 stdio 子行程裡。若 agy 只用設定檔的 `env` 組子行程環境，父行程的變數就不會傳下去。

不依賴那項繼承的接法：

- 現成的 `scripts/relay-token-exec` 依 `RELAY_ROLE` 讀角色 token 檔，放進 `RELAY_AGENT_TOKEN` 後 `exec` 下一個程式，token 不進 argv。
- stdio 的 `command` 指向它，`args` 指向一支轉接程式，`env` 只放 `RELAY_ROLE` 這種角色名。轉接程式再拿環境裡的 token，對 `http://127.0.0.1:8790/mcp/relay` 送 Bearer。
- `command` 用絕對路徑，避免子行程環境被換成只有 `env` map 時找不到執行檔。

repo 沒有這支 stdio 對 Streamable HTTP 的轉接程式。`scripts/relay-mcp-headers` 是印 header JSON 給 Claude 的 helper，agy 沒有對應欄位，不能拿來當 HTTP 設定。不要用會把 token 放進 argv 的 `mcp-remote --header`。

這個轉接若寫進全域 `mcp_config.json`，每個 agy 專案都會載入。寫進 workspace 檔在文件上只影響該 workspace，但 1.5.27 的 `agy mcp list` 沒有顯示它，載入行為這次沒有證實。

## 4. 工具核准

三層，不要混在一起：

- 連不連：`disabled: true`，或 `agy mcp disable <name>`。這停整台 server，不刪設定。
- 模型看不看得到：`enabledTools` 是允許清單，有設時其餘工具隱藏；`disabledTools` 是拒絕清單。文件寫 eager/lazy 在這兩份清單之後才算，被隱藏的工具不會因為 `tools.<name>.eager` 露出來。
- 呼叫前問不問：未設定的 MCP 工具預設 **Ask**。[Permissions](https://antigravity.google/docs/permissions) 的規則是 `mcp(server/tool)`、`mcp(server/*)`、`mcp(*)`，放在 `permissions.allow`、`ask`、`deny`。Deny 高於 Ask，Ask 高於 Allow。文件的例子是 `mcp(linter/*)` 與 `mcp(sql/execute_mutation)`。

`--mode=auto` 自動核准的是工作區編輯、工作區外讀取，以及沙箱內命令和沙箱外被判定為安全的命令。同一頁沒有把 MCP 列進 auto 的自動核准項；未設定的 MCP 仍寫預設 Ask，但會再受 `toolPermission` 影響。`--mode=accept-edits` 自動核准的是工作區檔案編輯。`--help` 的 `--mode` 還有 `plan`；這次讀到的權限頁沒有單獨寫 plan 會不會自動核准 MCP。

## 5. 不安全的啟動方式

- `--dangerously-skip-permissions`：`--help` 寫 Auto-approve all tool permission requests without prompting。二進位有 `--dangerously-skip-permissions: auto-approving all tool permissions`，print mode 也有同一句。權限頁把 `toolPermission` 的 `always-proceed` 等同這個旗標，並寫它會讓終端機命令、web 與 MCP 工具不再詢問，且凌駕 `auto`。`ask` 與 `deny` 規則仍然有效。不要用它來跑 relay。
- `settings.json` 的 `"toolPermission": "always-proceed"`，或 `--settings` 在單次行程塞進同樣的值。`--settings` 本身不落盤，但內容可以等於上面的旗標。`"permissions.allow"` 裡的 `mcp(*)` 也會讓全部 MCP 工具不再詢問。
- `--remote-agent`：這次對話改由 remote agent 跑。relay 的 token 與 `127.0.0.1:8790` 都在這台機器上。未查到 remote agent 會不會帶著本機 `mcp_config.json` 離開本機，所以不能把這個旗標當成只是換一個模型。
- `agy mcp add -H "Authorization: Bearer ..."` 會把 secret 寫進全域設定檔。這不是啟動旗標，但是文件示例的接法，對 relay 不安全。

`--sandbox` 限制的是終端機命令，不是 MCP 核准開關。`--mode=auto` 也不是 `--dangerously-skip-permissions`。

## 結論

agy 1.5.27 不能用 HTTP MCP 安全接上 relay：header 不讀環境變數、不讀檔，假 token 實驗裡 `${FAKE_RELAY_TOKEN}` 與 `${env:FAKE_RELAY_TOKEN}` 原樣進了全域設定檔。可行的方向是 stdio，由現成的 `relay-token-exec` 讀 token 檔再交給一支尚未存在的本機轉接程式；轉接程式不能把 token 放進 argv。MCP 工具預設每次詢問，並可用 `enabledTools` / `disabledTools` 與 `mcp(server/tool)` 規則縮小範圍。`--dangerously-skip-permissions` 會跳過這些詢問。
