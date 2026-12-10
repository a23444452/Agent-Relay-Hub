# openab-sb 0.6 有哪些可以用

查證日：2026-12-10。本 repo 用的是 openab-sb **v0.5.0**；上游最新是 **v0.6.1**（2026-12-09）。Scout 讀 GitHub 上的 releases、PR 與原始碼整理，Lead 用 `gh` 抽查。沒有讀 `~/.config/openab-sb/`，沒有對本機 switchboard 送請求，沒有安裝或執行 `sbcli`。

## 結論

伺服器沒有新功能。`v0.5.0...v0.6.1` 的差異只在 `sbcli/`（5 個檔）、`.github/`（3）、`Cargo.toml`、`Cargo.lock` 與 `tests/`（1），`src/` 沒有改動。0.6 新增的是隨發行包附上的 Rust 客戶端 `sbcli`。

不建議現在改本 repo，也不建議為了 0.6.1 換掉正在跑的 switchboard：伺服器程式沒變，換二進位要重啟，記憶體裡的聊天室會清空。

我們已經在用、0.6 沒有改動的部分：`[[chat_room]]`、`[[computer]]`、`[[client]]`，只聽 `127.0.0.1:8790`，正式路由 `/room/{room}/messages`，長輪詢，`epoch` 與 `reset`，稽核，HUP 重載。

## 0.6 的新東西

| # | 項目 | 來源 | 我們能怎麼用 | 改動 | 推薦度 |
|---|---|---|---|---|---|
| 1 | `sbcli poll --once` / `fetch` | [v0.6.0](https://github.com/openabdev/openab-sb/releases/tag/v0.6.0)、[PR #40](https://github.com/openabdev/openab-sb/pull/40)、[PR #41](https://github.com/openabdev/openab-sb/pull/41) | 本機除錯時手動看聊天室內容 | S | 中（只限除錯） |
| 2 | `sbcli send` | 同上 | 不用：預設值不合本 repo 契約，指定了也不驗證 | S | 低 |
| 3 | 信任系統憑證庫、`--ca-cert` | [v0.6.1](https://github.com/openabdev/openab-sb/releases/tag/v0.6.1)、[PR #43](https://github.com/openabdev/openab-sb/pull/43) | 用不到：聊天室走 loopback HTTP；tailnet HTTPS 只轉發 `/mcp` | S | 低 |
| 4 | 發行流程可重跑 | [PR #31](https://github.com/openabdev/openab-sb/pull/31) | 上游 CI，與我們無關 | — | 低 |

v0.6.1 之後 `main` 只多了 [PR #45](https://github.com/openabdev/openab-sb/pull/45)，補 `--ca-cert` 的測試，不在任何發行版裡。

[PR #46](https://github.com/openabdev/openab-sb/pull/46)（已關閉、未合併）想在 `sbcli/README.md` 記下「`poll --once` 跑在背景，結束時喚醒 agent」的用法。這跟本 repo 的 `relay-notify` 解同一個問題，但做法不同，見下節。

## `sbcli` 跟本 repo 的差異

出處：[`sbcli/src/main.rs`](https://github.com/openabdev/openab-sb/blob/v0.6.1/sbcli/src/main.rs)、[`sbcli/README.md`](https://github.com/openabdev/openab-sb/blob/v0.6.1/sbcli/README.md)。

- **路徑**：`sbcli` 打 `/chat/{room}/send` 與 `/chat/{room}/fetch`。v0.5.0 README 把 `/chat/{room}/…` 標成 `/room/{room}/…` 的已棄用別名（同一個 handler），寫明「至少保留一個版本」。0.6 沒改伺服器，所以別名還在；0.6 之後的版本可能拿掉。
- **契約**：`--from` 與 `--session` 預設都是 `agy`，`--type` 預設 `message`。可以用 `--from`、`--type` 指定本 repo 的合法值，但 `sbcli` 不檢查角色名稱，也不檢查 `task|answer|report|ping`，打錯或用預設值就會送出本 repo 的 `relay` 判為不合契約的訊息。
- **水位與 inbox**：`poll` 把新訊息追加到 JSONL inbox，再用暫存檔加 `rename` 更新水位（格式 `<epoch>:<id>`），`reset` 會重設水位。預設檔放在 `~/.config/openab-sb/<room>.<session>.watermark` 與同目錄的 inbox。建檔用 `OpenOptions`，原始碼沒有設 0600。
- **正文**：`poll` 會把整則訊息存下來。`relay-notify` 刻意只送「幾則、誰寄的」固定提醒，不保存正文。
- **秘密**：可以用 `--secret` 直接給，或用 `--secret-file` 讀檔。預設檔名是 `~/.config/openab-sb/<room>.secret`，跟本 repo 的檔名不同。

## 如果要拿 `sbcli` 除錯

只在 Mac mini 上、手動、一次性：

- 只連 `http://127.0.0.1:8790`。tailnet 那邊沒有聊天室路由。
- 用 `--secret-file` 指到現有的 room secret 檔，不要用 `--secret`（會出現在 argv 與 shell 歷史）。
- 在 `umask 077` 的 shell 裡執行，先在 `~/.config/openab-sb/` 以外用 `mkdir -m 700` 建一個私人目錄，`--watermark` 與 `--inbox` 各指到這個目錄裡的一個檔案（例如 `<目錄>/debug.watermark`、`<目錄>/debug.inbox.jsonl`；這兩個參數要的是檔案路徑，不是目錄），用完把整個目錄刪掉。只把現有檔案 chmod 成 0600 不夠：`sbcli` 更新水位時會建暫存檔再 `rename` 蓋過去，新檔的權限由 umask 決定，不會沿用舊檔的 0600。
- `--session` 換成不會跟角色撞名的名字。
- 只用 `fetch` 或 `poll --once`，不用 `send`。

不接進 `relay`、`relay-notify` 或任何常駐流程。

## 什麼時候再看

上游改了伺服器（`src/`）、拿掉 `/chat` 別名，或 `sbcli` 改走 `/room` 或開始驗證角色與訊息類型時，再評估一次。
