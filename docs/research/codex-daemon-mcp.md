# Codex 共用 daemon 與 MCP Bearer

查證日：2026-12-09。只讀已安裝的 Codex、官方設定參考，以及本機 `~/.codex/logs_2.sqlite` 裡的錯誤文字。沒有改設定、沒有重啟 daemon、沒有對執行中的 switchboard 發請求，也沒有讀取 token 檔或印出任何行程的環境變數值。

派工描述 t13 的環境有 `RELAY_AGENT_TOKEN`、共用 daemon 的環境沒有。這份報告沒有重新讀行程環境，所以這兩句維持派工觀察，不是這次核對出來的值。

## 版本

| 元件 | 版本 | 出處 |
| --- | --- | --- |
| 本機 CLI（`/opt/homebrew/bin/codex`） | 0.174.0 | `codex --version`；`codex app-server daemon version` 的 `cliVersion` |
| 正在跑的 app-server daemon | 0.175.0 | 同一支 `version` 的 `appServerVersion` 與 `managedCodexVersion`；狀態 `running` |
| daemon 套件目錄 | `~/.codex/packages/app-server-daemon`，內有 `0.174.0` 與 `0.175.0` 兩個 release | 目錄名。`current` 指向正在用的那份 |

TUI 與 daemon 不是同一份二進位。下面標出字串來自哪一份。

## 已證實：MCP 在 daemon 裡初始化

`~/.codex/logs_2.sqlite` 的 `logs.feedback_log_body` 在 2026-12-09 01:42–02:09 UTC 有多筆 `target=codex_mcp_startup`、`level=WARN`：

`MCP server unavailable server_name="relay" reason="initialization failed"`

同一段 span 寫明 `app_server.client_name="codex-tui"`、`app_server.client_version="0.174.0"`、`rpc.transport="unix_socket"`，方法包含 `thread/start` 與 `thread/resume`。也就是 TUI 經本機 socket 把工作交給已在跑的 app-server，MCP 初始化發生在那個 server 裡，不是在 TUI 行程裡。

專案 `.codex/config.toml` 的 `[mcp_servers.relay]` 只有三個鍵：`url`、`bearer_token_env_var`（值是一個識別字，長度 17）、`enabled_tools`（兩個工具名）。檔案裡沒有 token。使用者層 `~/.codex/config.toml` 沒有 `relay`，但已有其他 stdio server（例如 `node_repl`、`pencil`）。這個 repo 在使用者設定裡有 `trust_level`。

0.175.0 daemon 二進位含錯誤訊息 `bearer token env var <變數名稱> is not set`（二進位裡是 `bearer token env var ` 與 ` is not set` 兩段字串，執行時把設定的變數名稱插在中間）與 `MCP bearer token must not be empty`。0.174.0 CLI 二進位沒有前一句。這份 sqlite 裡也沒有這兩句，只有上面的 `initialization failed`。因此「失敗是因為 daemon 讀不到該環境變數」與架構相符，但 log 沒有把原因寫到這一句。

官方設定參考（2026-12-09 抓取的 [Configuration Reference](https://learn.chatgpt.com/docs/config-file/config-reference)）對 HTTP MCP 的憑證鍵是 `mcp_servers.<id>.bearer_token_env_var`：「Environment variable sourcing the bearer token for an MCP HTTP server.」讀的是**執行 MCP 客戶端的那個行程**的環境。共用 daemon 在 TUI 之前就已啟動，不會改用後來這個 TUI 的環境。

## 1. 單一 TUI 可以不走共用 daemon

可以，用這次啟動的旗標，不是一條只影響一個 TUI 的 config 鍵。

`codex --help`（0.174.0）有：

`--no-daemon`：Run without the shared background server, even if it is already running.

0.174.0 與 0.175.0 兩份二進位都有 `Running without the shared background server`、`requires embedded mode`，以及相鄰的 `explicit_no_daemon` 與 `codex.tui.embedded_start`。0.175.0 把前一句放在 `tui/src/daemon_recovery.rs`。也就是這個旗標讓**這一次** TUI 改走自己的 embedded app-server，而不是去連已經在跑的共用 daemon。embedded server 屬於這次啟動，因此 `bearer_token_env_var` 讀到的是這次行程的環境，不是共用 daemon 啟動時的環境。

同一份二進位還寫了兩條限制：`--no-daemon` cannot be used with `--remote`；`--no-daemon` cannot be used with `codex queue`。`NO_DAEMON` 另有一句 Run an embedded app-server in the foreground until Ctrl-C，那是 app-server 自己的前台模式，不是 TUI 的這個旗標。

沒有查到 config 鍵可以只讓一個 TUI 脫離 daemon。`daemon_auto_start` 在 `codex features list` 是 stable、有效狀態 true，寫進 `features` 後會影響之後的啟動，不是單一已開的 TUI。使用者層設定目前沒有這個鍵。

對 t6：`--no-daemon` 只影響加上它的那一次啟動。t6 與其他沒加旗標的 Codex 仍用共用 daemon，它們的 MCP 環境不變。

## 2. 沒有從檔案讀 MCP bearer token 的設定

沒有。0.174.0 CLI 與 0.175.0 daemon 兩份二進位的 `bearer_token_file` 出現次數都是 0。設定參考裡 MCP server 的憑證鍵是 `bearer_token_env_var`、`http_headers`、`env_http_headers`、`http_headers_helper`，沒有檔案路徑鍵。`model_providers.<id>.experimental_bearer_token` 與 `model_providers.<id>.auth.command` 是模型供應商的設定，不是 MCP server。

最接近的現成機制是 `http_headers_helper`。設定參考：

> Local command that prints a JSON object of HTTP header names and values. Supported only for locally connected HTTP MCP servers. Explicit bearer tokens and OAuth credentials take precedence over helper-provided Authorization headers.

這支 command 由連線的那一端執行。走共用 daemon 時就是 daemon 在本地執行它。腳本若自己讀 token 檔再印出 header JSON，就不需要 daemon 的環境裡有 `RELAY_AGENT_TOKEN`。0.175.0 二進位另有 `headers helper failed to start`、`headers helper exited with status`、`headers helper stdout was unavailable`、`headers helper timed out after 10 seconds`、`headers helper output exceeds 64 KiB`。沒有做失敗時是否仍送出無 Bearer 請求的實驗；現有 log 只證明這次 HTTP server 初始化失敗。

`env_http_headers` 仍是從環境變數填 header，共用 daemon 一樣讀不到 TUI 的變數。

## 3. stdio 代理在 daemon 下可行，但會跟著專案設定走

可行。設定參考的 stdio 鍵是 `command`、`args`、`env`、`env_vars`、`cwd`。`env` 是「Environment variables forwarded to the MCP stdio server」；`env_vars` 是額外白名單，字串項目預設 `source = "local"`。0.174.0 與 0.175.0 都有 `Launch options for stdio servers in this app-server process`。stdio 子行程是 app-server 拉起來的。走共用 daemon 時，父行程是 daemon，繼承的是 daemon 的環境，不是 t13 的環境。

因此代理要自己讀檔，不能指望 `$RELAY_AGENT_TOKEN`。`command` 指向 repo 腳本、腳本讀 `client-reviewer.token` 再以 MCP stdio 轉發 HTTP，不需要把 token 放進環境或 argv。`enabled_tools` 是所有 MCP server 的允許清單（設定參考：Allow list of tool names exposed by the MCP server），stdio 項目可以沿用現在的 `room_post` 與 `room_fetch`。這次沒有安裝或執行這支腳本。

對 t6 與其他 Codex session：

- 把這個 server 寫進**專案** `.codex/config.toml` 的 `[mcp_servers.relay]`，會取代現在的 HTTP 項目。每一個信任此 repo、因而載入這份專案設定的 Codex session 都會用它。t6 若 cwd 是這個 repo，就會改走同一支讀 reviewer token 的腳本，身分是 reviewer，不是它自己的環境變數。
- 寫進使用者層 `~/.codex/config.toml` 則每個專案的 Codex 都會載入。使用者層現在已經有其他 stdio server，共用 daemon 本來就會替所有 session 啟動那些 server。
- `--no-daemon` 的那個 TUI 不在這條共用連線上；它若仍載入同一份專案設定，也會啟動自己的那份 stdio 子行程，一樣讀 reviewer 檔。
- `mcp_connection_sharing` 在 `codex features list` 是 stable、有效狀態 true。兩份二進位都有這個旗標名，以及相鄰的 `mcp_shared_repl_cwd`、`mcp_lazy_stdio_startup`。沒有查到文件說明共享範圍是「整個 daemon 一條連線」還是「單一 client 的多個 thread」。就算每個 session 各起一條連線，同一份設定仍會讓它們都用 reviewer token 檔。

## 未查到

- 沒有印環境變數，所以沒有在這次查證裡直接比對 t13 與 daemon 的環境。
- sqlite 沒有 `bearer token env var <變數名稱> is not set` 這句，不能把 `initialization failed` 單獨當成這句錯誤的原文。
- 沒有查到 `bearer_token_file` 的別名或未出現在二進位裡的隱藏鍵。
- 沒有實驗 `http_headers_helper` 失敗時會不會改送無認證請求。
- 沒有查到 `mcp_connection_sharing` 的共享邊界說明，也沒有為了觀察它去啟動或停止 daemon。
