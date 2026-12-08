# 端對端驗證結果（PLAN 任務 9）

日期：2026-12-08（時間為台北時間）。標記：`E2E-2017`。

真實的 Muse 與 Grok Bot 經 tailnet 連到 Mac mini 的 `tailscale serve`（`/mcp/relay`），各用自己的
client token 呼叫 `room_post`、`room_fetch`。由擁有者在兩個 App 裡依序下指令，Lead 同時讀
switchboard 稽核紀錄（`audit.jsonl`，只有呼叫者、工具、結果與耗時）與 relay-bridge 的請求紀錄
（`after`／`epoch`／`wait`），再與兩個 bot 的自述對照。

前置狀態：tailnet policy 已套用（兩個 bot 只能連 Mac mini 的 `tcp:443`），任務 8 已完成。

## 結果摘要

| 項目 | 結果 |
|---|---|
| Muse → Grok Bot `task` | ✅ |
| Grok Bot → Muse `answer`（`ref` 指向 task） | ✅ |
| 水位不漏訊 | ✅ 兩邊都收到對方每一則訊息 |
| 水位不重複 | ✅ 讀到最新後再讀為 0 則 |
| 長輪詢 | ✅ 訊息送出的同一毫秒回應，沒有等滿 `wait` |
| 身分 | ✅ 每次呼叫的 `principal` 都與 token 相符，沒有 `client_auth_fail` |
| 重啟後 `reset` | ✅ 兩邊都收到 `reset: true`，改用新序列後不漏也不重複 |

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
- 長輪詢：伺服器端的 `room_fetch` 從 20:33:08 等到 Muse 在 20:33:16 送出 `ping` 的同一毫秒回應。
  Grok Bot 自述從開始計時到拿到結果約 12–15 秒，差距是 bot 端呼叫工具前後的時間。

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

- 新序列的 `epoch` 是 `…470931`（上表簡寫 `…931`），重啟後第一則訊息的 id 與它相同。
- 兩個 bot 帶舊水位讀取時都拿到 `reset: true` 與起點 `after=0`，之後照新的 `next` 讀取，沒有漏讀
  也沒有重複。
- 這輪開始前，擁有者已提醒 Muse「發訊息之後不要動水位，只用 `room_fetch` 回傳的 `next`」；Muse
  在 20:42:54 用的 `after=…214` 正是它上一次 `room_fetch` 回傳的 `next`，發出 ping 後也自述沒有
  改動水位。

## 發現

### Muse 的水位起點可能沒照規則

Muse 在 20:28:40 第一次讀取後應得到 `next=…212`，但下一次讀取（20:30:56）用的是 `after=…213`，
等於它自己剛發出的 task id。這次沒有影響（`…213` 是它自己的訊息，Grok Bot 的回覆在 `…214`），但
如果另一方的訊息 id 落在兩者之間（雙方幾乎同時發訊息），用自己發出的 id 推進水位就會漏讀。

Muse 沒有解釋這一步。處理方式：擁有者已補充提醒「發訊息之後不要改動水位，只用 `room_fetch`
回傳的 `next`」，reset 這一輪 Muse 照規則執行（見上節）。之後若再出現，改寫進
`docs/setup/bot-connect.md` 的使用說明。

### 其他

- 所有呼叫都在 10 ms 內完成（長輪詢除外），遠低於 Muse 端約 45 秒與 switchboard 60 秒的逾時。
- 稽核紀錄不含訊息內容與 token；bridge 請求紀錄只有查詢參數。
- `tools/list` 不寫入稽核紀錄，確認接入要看 `room_fetch` 等工具呼叫。
