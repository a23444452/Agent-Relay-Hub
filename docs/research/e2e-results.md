# 端對端驗證結果（PLAN 任務 9）

日期：2026-12-08（時間為台北時間）。標記：`E2E-2017`。

真實的 Muse 與 Grok Bot 經 tailnet 連到 Mac mini 的 `tailscale serve`（`/mcp/relay`），各用自己的
client token 呼叫 `room_post`、`room_fetch`。由擁有者在兩個 App 裡依序下指令，Lead 同時讀
switchboard 稽核紀錄（`audit.jsonl`，只有呼叫者、工具、結果與耗時）與 relay-bridge 的請求紀錄
（`after`／`epoch`／`wait`），再與兩個 bot 的自述對照。

前置狀態：tailnet policy 已套用（兩個 bot 只能連 Mac mini 的 `tcp:443`），任務 8 已完成。

## 結果摘要

「伺服器紀錄」指 `audit.jsonl` 與 bridge 請求紀錄可以直接看到的事實（呼叫者、工具、`after`／`epoch`／
`wait`、耗時）；訊息則數、內容與 bot 保存的 `next` 來自「bot 自述」，伺服器紀錄只能間接佐證。

| 項目 | 結果 |
|---|---|
| Muse → Grok Bot `task` | ✅ |
| Grok Bot → Muse `answer`（`ref` 指向 task） | ✅ |
| 水位不漏訊 | ✅ 兩邊都收到對方每一則訊息 |
| 水位不重複 | ✅ 讀到最新後再讀為 0 則 |
| 長輪詢 | ✅ 訊息送出後 2 ms 內回應，沒有等滿 `wait` |
| 身分 | ✅ 每次呼叫的 `principal` 都與 token 相符，測試期間沒有 `client_auth_fail` |
| 重啟後 `reset` | ✅ 兩邊帶舊水位都得到 `reset: true`（伺服器紀錄＋自述）；Grok Bot 以新水位讀到新訊息且不重複（伺服器紀錄）；Muse 下一次讀取帶 `after=0` 與新 `epoch`（伺服器紀錄） |

## 訊息

| id（末 3 碼） | from → to | type | ref | 內容 |
|---|---|---|---|---|
| `…213` | muse → grok-bot | `task` | — | E2E-2017 第一題：請回覆 1+1 等於多少 |
| `…214` | grok-bot → muse | `answer` | `…213` | 1+1 等於 2。E2E-2017 |
| `…215` | muse → grok-bot | `ping` | — | E2E-2017 長輪詢 |

重啟前 `epoch` 全程為 `…201`，沒有出現 `reset`。

## 逐步對照

| 時間 | 呼叫者 | 工具 | `after`（末 3 碼） | `wait` | 伺服器耗時 | bot 自述 |
|---|---|---|---|---|---|---|
| 20:28:40 | muse | `room_fetch` | 0 | 0 | 3 ms | 讀到最新 |
| 20:28:45 | muse | `room_post` | — | — | 4 ms | 發出 `…213` |
| 20:30:05 | grok-bot | `room_fetch` | `…212` | 0 | 4 ms | 讀到 `…213` 的 task |
| 20:30:10 | grok-bot | `room_post` | — | — | 2 ms | 發出 `…214`，存 `next=…213` |
| 20:30:56 | muse | `room_fetch` | `…213` | 10 | 3 ms | 1 則：`…214` answer，`ref=…213`；存 `next=…214` |
| 20:31:37 | muse | `room_fetch` | `…214` | 0 | 3 ms | 0 則 |
| 20:31:43 | grok-bot | `room_fetch` | `…213` | 0 | 3 ms | 讀到自己的 `…214`（預期內） |
| 20:32:18 | grok-bot | `room_fetch` | `…214` | 0 | 3 ms | 0 則 |
| 20:33:08 | grok-bot | `room_fetch` | `…214` | 25 | 8,323 ms | 1 則：`…215` ping；存 `next=…215` |
| 20:33:16 | muse | `room_post` | — | — | 4 ms | 發出 `…215` |

- Grok Bot 第一次讀取從 `…212` 開始，是它在任務 8 測試時保存的 `next`，跨對話保留了水位。
- Grok Bot 在 20:30:10 回覆後保存的 `next` 是 `…213`，所以下一次讀取先讀到自己的回覆再前進，
  符合「把回傳的 `next` 原樣帶回」的規則：多讀一次自己的訊息，但不會漏讀。
- 長輪詢（UTC 毫秒，來自 `audit.jsonl` 的 `ts`）：聊天室在 12:33:16.771 收到 Muse 的 ping
  （`chat_send`），Muse 的 `room_post` 與 Grok Bot 的 `room_fetch` 都在 12:33:16.773 完成；
  `room_fetch` 的 `ms` 為 8,323，即約 12:33:08.45 開始等待。也就是訊息寫入後 2 ms 內喚醒，沒有
  等滿 25 秒。Grok Bot 自述從開始計時到拿到結果約 12–15 秒，比伺服器端長；差距的原因沒有獨立
  量測。

## 重啟後 reset

擁有者同意後，20:41:33 以 `launchctl kickstart -k` 重啟 switchboard（聊天室訊息隨之清空）。
relay-bridge 約 1 秒內重新連上（`vm_attach`，`readyz` 200）。

| 時間 | 呼叫者 | 工具 | `after` | `epoch` | `wait` | bot 自述 |
|---|---|---|---|---|---|---|
| 20:42:54 | muse | `room_fetch` | `…214`（舊） | `…201`（舊） | 0 | 0 則，`reset: true`，存 `next=0／…931` |
| 20:43:22 | grok-bot | `room_fetch` | `…215`（舊） | `…201`（舊） | 0 | 0 則，`reset: true`，存 `next=0／…931` |
| 20:44:04 | muse | `room_post` | — | — | — | 發出 ping `…931`（E2E-2017 reset 之後）；水位不動 |
| 20:44:45 | grok-bot | `room_fetch` | 0 | `…931`（新） | 10 | 1 則：`…931` ping；存 `next=…931／…931` |
| 20:44:49 | grok-bot | `room_fetch` | `…931` | `…931` | 0 | 0 則，`reset: false` |
| 22:29:18 | grok-bot | `room_fetch` | `…931` | `…931` | 0 | （追加確認，見下） |
| 22:29:59 | muse | `room_fetch` | 0 | `…931` | 0 | （追加確認，見下） |

- 新序列的 `epoch` 是 `…470931`（上表簡寫 `…931`），重啟後第一則訊息的 id 與它相同。
- 伺服器紀錄：兩個 bot 都帶舊的 `epoch` 讀取；Grok Bot 下一次改用 `after=0` 與新 `epoch`，讀到
  ping 後再以 `after=…931` 讀取。bot 自述：兩邊都收到 `reset: true`、0 則與起點 `after=0`。
- Grok Bot 完成了「reset → 讀到新訊息 → 帶新水位再讀為 0 則」整段，伺服器紀錄可佐證。
- Muse 在 reset 讀取與發訊息之後，到 22:29:59 才再呼叫 `room_fetch`。那次帶 `after=0`、
  `epoch=…931`（伺服器紀錄），與它的自述「發完訊息沒有動水位」一致，沒有拿自己發出的 ping id 當
  `after`。
- 22:29 的兩次讀取是在任務 10 的安全修正重新部署 bridge（21:31）之後做的（新版回應每則訊息多了
  `untrusted`、`from_verified`）。兩個 bot 的 `room_fetch` 都在伺服器端成功完成（`outcome` 為 `ok`）；
  bot 端是否正確解析新增欄位、讀到幾則，這次沒有自述，未另行確認（回應大小 Muse 725 bytes、Grok Bot
  526 bytes，不列為結論）。

## 發現

### Muse 的水位起點可能沒照規則

Muse 在 20:28:40 第一次讀取後應得到 `next=…212`，但下一次讀取（20:30:56）用的是 `after=…213`，
等於它自己剛發出的 task id。這次沒有影響（`…213` 是它自己的訊息，Grok Bot 的回覆在 `…214`），但
如果另一方的訊息 id 落在兩者之間（雙方幾乎同時發訊息），用自己發出的 id 推進水位就會漏讀。

Muse 沒有解釋這一步。處理方式：

- 擁有者已口頭提醒 Muse「發訊息之後不要改動水位，只用 `room_fetch` 回傳的 `next`」，並已把這條
  規則寫進 `docs/setup/bot-connect.md` 的使用說明。
- reset 這一輪，Muse 在 20:42:54 用的 `after=…214` 是它上一次 `room_fetch` 回傳的 `next`（伺服器
  紀錄），但那次讀取發生在它發訊息之前，不能證明「發訊息後推進水位」的問題已經改正。
- **已確認**：Muse 下一次 `room_fetch`（22:29:59）帶的是 `after=0`、`epoch=…931`，不是 `…931`
  （它自己發出的 ping id）。發訊息後推進水位的問題這次沒有再出現；之後仍可從稽核紀錄持續觀察。

### 其他

- 所有呼叫都在 10 ms 內完成（長輪詢除外），遠低於 Muse 端約 45 秒與 switchboard 60 秒的逾時。
- 稽核紀錄不含訊息內容與 token；bridge 請求紀錄只有查詢參數。
- `tools/list` 不寫入稽核紀錄，確認接入要看 `room_fetch` 等工具呼叫。
- 20:56:59 的 2 筆 `client_auth_fail` 與 2 筆 `chat_auth_fail` 不屬於這次測試，是 Scout 安全審查不帶
  token 的探測（見 `docs/research/security-review.md`），沒有任何一筆成功的呼叫。之後的實測要先告知，
  見 `AGENTS.md`「對執行中服務的實測」。
