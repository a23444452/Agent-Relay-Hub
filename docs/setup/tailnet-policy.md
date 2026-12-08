# Tailnet 最小權限 policy（PLAN 任務 4a）

Grok Bot（Tailscale plugin，OAuth app）與 Muse（Tailscale connector）加入 tailnet 時都帶
**擁有者的使用者身分**，沒有 tag。不處理的話，兩個 bot 會繼承擁有者的全部權限，能連到
tailnet 裡每一台機器。

做法（需要 Premium 或 Enterprise）是 **預設拒絕**：

| 裝置 | 自訂 posture 屬性 | 誰設定 | 能連到 |
|---|---|---|---|
| 你自己的裝置 | `custom:human = true` | 你，用 API | 和以前一樣 |
| Grok Bot | `custom:grokbot = true` | Tailscale 自動 | Mac mini 的 `tcp:443` |
| Muse | `custom:muse = true` | 你，用 API | Mac mini 的 `tcp:443` |
| 沒分類的裝置（新加入、重新授權） | 無 | — | 什麼都連不到 |

- `defaultSrcPosture` 是 `posture:human`，所以沒寫 posture 的既有規則只適用你標記過的裝置。
- 兩個 bot 各有一條明確規則，只能連到 Mac mini 的 `tcp:443`，也就是 `tailscale serve`
  轉給 switchboard 的入口（任務 4）。
- bot 重新授權或重新登入會變成新裝置。新裝置沒有 `custom:human`，所以拿不到人用的權限；
  Grok Bot 會自動再帶 `custom:grokbot`，Muse 要你重設 `custom:muse` 後才連得到 switchboard。
  中間不會出現 bot 有全權的空窗。

草稿：`config/tailnet-policy.example.hujson`。

## 為什麼用 host 別名，不替 Mac mini 加 tag

替裝置加 tag 會移除它的使用者身分（key 不再到期、Taildrop 等使用者功能改變，既有以使用者
為準的規則也不再適用）。Mac mini 是擁有者的日常機器，所以用 `hosts` 別名
`relay-switchboard` 指向它的 tailnet IP，效果相同，不動身分。

## 限制

- **只約束一般網路連線與 Tailscale SSH。** 官方說明 Taildrop 在同一使用者的裝置之間不受
  policy 限制，而兩個 bot 都是你的裝置。目前沒有資料顯示 Grok Bot 或 Muse 能發 Taildrop，
  但不能當成已隔離：若在 Mac 或手機上收到不明的 Taildrop 檔案，不要開啟。
- **分享進來的節點不受 posture 約束。** 草稿的規則都以 `autogroup:member` 為來源，不放行
  分享節點；合併時若既有規則以 `*`、IP 或網段為來源，要另外檢查。
- **`tests` 只證明列出的案例。** 改 policy 時（尤其是擴大 bot 規則的 `dst`、拿掉 SSH 的
  posture）要一併補案例。

## 套用步驟（擁有者操作）

### 總覽

| 步驟 | 在哪裡做 | 會改變權限嗎 |
|---|---|---|
| 0. 事前準備與備份 | Admin console | 不會 |
| 1. 開專用終端機、載入 token | Mac mini 的新終端機 | 不會 |
| 2. 盤點裝置 | 同上 | 不會 |
| 3. 標記你自己的裝置 `custom:human` | 同上 | 不會（現有 policy 沒用到這些屬性） |
| 4. 標記 Muse `custom:muse` | 同上 | 不會 |
| 5. 確認 Grok Bot `custom:grokbot` | 同上 | 不會 |
| 6. 套用前總檢查 | 同上 | 不會 |
| 7. 填好 policy 草稿 | repo 以外的暫存檔 | 不會 |
| 8. 合併進 Access controls 並儲存 | Admin console | **會，從這一步開始生效** |
| 9. 套用後檢查 | 你的筆電或手機 | — |
| 10. 收尾 | 終端機、Admin console | — |

約需 20–30 分鐘。第 0–7 步隨時可以中斷，不影響現況。

**不會把自己鎖在外面。** Admin console 與 Tailscale API 都走一般網路，不經過 tailnet。就算
policy 設錯，讓你的裝置彼此連不到，你仍然可以回 Access controls 還原上一版，或用 API 補屬性。

### 0. 事前準備與備份

- 你是這個 tailnet 的 Owner（或有 Admin 角色）。修改 policy 與設定 posture 屬性都需要。
- 方案是 Premium 或 Enterprise（Admin console → **Settings → Billing**）。
- **備份現有 policy**：Admin console → **Access controls**，在編輯器裡全選、複製，存成 repo
  以外的檔案，例如 `~/Documents/tailnet-policy-backup.hujson`。Access controls 本身有修改紀錄
  可以回復，備份是多一層保險。不要存進這個 repo：repo 是公開的，policy 裡有你的帳號與裝置資訊。
- 到 **Machines** 頁面找到 Grok Bot 與 Muse 對應的裝置，記下名稱，第 2 步會用到。

### 1. 開專用終端機、載入 token 與輔助函式

1. Admin console → **Settings → Keys** → **Generate access token**。說明填
   `agent-relay-hub posture`，期限選 **1 天**，產生後複製 token（只會顯示這一次）。
2. 在 Mac mini 開一個 **新的** 終端機視窗。之後所有指令都在這個視窗執行，做完就關掉。
3. 貼上下面整段，定義輔助函式（這時還不需要 token）：

```bash
set +x    # 確保沒有開 tracing，否則 token 會印到螢幕
API=https://api.tailscale.com/api/v2
auth() { printf 'Authorization: Bearer %s\n' "$TS_API_KEY"; }

# 列出 tailnet 所有裝置：ID、短名稱（MagicDNS）、主機名稱、OS、tags
list_devices() {
  auth | curl -fsS -H @- "$API/tailnet/-/devices" | python3 -I -c '
import json, sys
for d in json.load(sys.stdin)["devices"]:
    short = d.get("name", "").split(".")[0]
    tags = ",".join(d.get("tags") or []) or "-"
    print(d["id"], short, d.get("hostname", ""), d.get("os", ""), tags, sep="\t")
'
}

# dev_id <短名稱或主機名稱>：剛好一台符合才印出 ID，否則報錯
dev_id() {
  auth | curl -fsS -H @- "$API/tailnet/-/devices" | python3 -I -c '
import json, sys
name = sys.argv[1]
hits = [d["id"] for d in json.load(sys.stdin)["devices"]
        if name in (d.get("hostname"), d.get("name", "").split(".")[0])]
if len(hits) != 1:
    sys.exit(f"{name}: 符合 {len(hits)} 台，請改用 list_devices 第一欄的 ID")
print(hits[0])
' "$1"
}

# set_attr <ID> <屬性>：把屬性設成 true；成功時印出 {}
set_attr() {
  auth | curl -fsS -H @- -H 'Content-Type: application/json' \
    -d '{"value": true, "comment": "Agent Relay Hub tailnet policy"}' \
    "$API/device/$1/attributes/$2"
  local rc=$?; echo; return $rc
}

# del_attr <ID> <屬性>：移除屬性
del_attr() {
  auth | curl -fsS -H @- -X DELETE "$API/device/$1/attributes/$2"
  local rc=$?; echo; return $rc
}

# show_attrs <ID>：顯示一台裝置的所有屬性
show_attrs() {
  auth | curl -fsS -H @- "$API/device/$1/attributes"
  local rc=$?; echo; return $rc
}

# audit：每台裝置的 custom: 屬性；任何一台讀取失敗就回傳失敗
audit() {
  local out id short rest attrs rc=0
  out=$(list_devices) || { echo "列出裝置失敗，先不要套用 policy" >&2; return 1; }
  while IFS=$'\t' read -r id short rest; do
    attrs=$(auth | curl -fsS -H @- "$API/device/$id/attributes" | python3 -I -c '
import json, sys
a = json.load(sys.stdin).get("attributes", {})
print(" ".join(f"{k}={v}" for k, v in sorted(a.items()) if k.startswith("custom:")) or "（無）")
') || { echo "$short: 讀取屬性失敗" >&2; rc=1; continue; }
    printf '%-24s %s\n' "$short" "$attrs"
  done <<< "$out"
  [ "$rc" -eq 0 ] || echo "有裝置讀取失敗，先不要套用 policy" >&2
  return "$rc"
}
```

4. 執行 `read -rs TS_API_KEY`，貼上 token 後按 Enter。畫面不會顯示，也不會進 history。
   token 只存在這個 shell 的變數裡（沒有 export，子程序拿不到）。
5. 執行 `list_devices` 測試，應該列出所有裝置。

| 看到 | 原因 |
|---|---|
| `curl: (22) ... 401` | token 貼錯或已過期，重新執行第 4 步 |
| `curl: (22) ... 403` | 帳號角色不夠（要 Owner 或 Admin） |
| `command not found` | 第 3 步那段沒有貼完整 |

任何指令出現 `curl: (22)` 都代表 API 拒絕，函式會回傳失敗，`&&` 串起來的後續指令不會執行。
看到錯誤就先停下來，不要繼續往下做。

### 2. 盤點裝置

看 `list_devices` 的輸出，把每一台歸到下面其中一類。分類結果記在 repo 以外的地方，不要貼進
聊天或 repo。

| 類型 | 怎麼認 | 要做的事 |
|---|---|---|
| 你自己的裝置 | Mac mini、筆電、手機、平板 | 第 3 步設 `custom:human` |
| Muse | Muse 的 Tailscale connector 加入的裝置 | 第 4 步設 `custom:muse` |
| Grok Bot | Grok 桌面版 Tailscale plugin 加入的裝置 | 第 5 步確認 |
| 帶 tag 的裝置（最後一欄不是 `-`） | 伺服器、NAS 等 | 見下方說明 |
| 不認得的裝置 | — | 先在 **Machines** 查清楚；不確定就 **不要** 標記，套用後它什麼都連不到 |

- **同一個 bot 出現兩台**（以前重新授權留下的）：只處理 **Machines** 頁面 Last seen 最新的那台，
  舊的不標記，套用後它什麼都連不到，之後可以刪除。
- **帶 tag 的裝置**：仍然可以被你的裝置連到（草稿的 `dst` 是 `*`）。但它們不屬於
  `autogroup:member`，草稿不讓它們主動連線；若既有 policy 有以它們為來源的規則（例如
  `tag:server` 連 NAS），那條規則也會受 `defaultSrcPosture` 約束。需要繼續主動連線的 tag 裝置
  要一起設 `custom:human`。

### 3. 替你自己的每一台裝置設 `custom:human`

包含 Mac mini 本身、筆電、手機等所有你會用來連 tailnet 的裝置，**不包含** Grok Bot 與 Muse。
名稱用 `list_devices` 第二欄的短名稱：

```bash
for name in <MAC_MINI 短名稱> <筆電短名稱> <手機短名稱>; do
  id=$(dev_id "$name") || break
  printf '%s ' "$name"; set_attr "$id" custom:human || break
done
```

每台都應該印出 `{}`。`dev_id` 報「符合 0 台」是名稱打錯，「符合 2 台」是名稱重複，這時直接
用 ID：`set_attr <ID> custom:human`。

### 4. 替 Muse 設 `custom:muse`

```bash
MUSE=$(dev_id <Muse 的短名稱>) && set_attr "$MUSE" custom:muse && show_attrs "$MUSE"
```

預期看到 `"custom:muse": true`，而且 **沒有** `custom:human`。

### 5. 確認 Grok Bot 帶 `custom:grokbot`

```bash
GROK=$(dev_id <Grok Bot 的短名稱>) && show_attrs "$GROK"
```

| 結果 | 處理 |
|---|---|
| 有 `"custom:grokbot": true`，沒有 `custom:human` | 正常，繼續 |
| 沒有 `custom:grokbot` | **不要** 手動加上去，也 **先不要** 重新授權。照常往下做，等「套用之後重新授權 bot」再處理 |
| 有 `custom:human` | 標錯了：`del_attr "$GROK" custom:human` |

沒有 `custom:grokbot` 時先不重新授權，是因為新裝置在 policy 套用前仍受舊 policy 控制，舊 policy
若全開，它就有全權。policy 套用後，沒有 `custom:grokbot` 的 Grok Bot 什麼都連不到，這是安全的
狀態。

### 6. 套用前總檢查

```bash
audit
```

對照第 2 步的分類，逐行確認：

| 裝置 | 應該看到 |
|---|---|
| 你自己的每一台裝置 | `custom:human=True` |
| Muse | `custom:muse=True`，沒有 `custom:human` |
| Grok Bot | `custom:grokbot=True`（或第 5 步的第二種情況：什麼都沒有），沒有 `custom:human` |
| 舊的 bot 裝置、不認得的裝置 | 沒有 `custom:human` |

**任何一台你自己的裝置顯示（無）**，回第 3 步補上；否則套用後那台會連不到其他裝置。

### 7. 填好 policy 草稿

複製草稿到 repo 以外的地方再編輯，避免把真實資料寫進公開的 repo：

```bash
cp config/tailnet-policy.example.hujson ~/Documents/tailnet-policy-new.hujson
```

用編輯器打開 `~/Documents/tailnet-policy-new.hujson`，換掉四個佔位值：

| 佔位值 | 換成 | 怎麼查 |
|---|---|---|
| `100.64.0.1` | Mac mini 的 IPv4 | 在 Mac mini 執行 `tailscale ip -4` |
| `fd7a:115c:a1e0::1` | Mac mini 的 IPv6 | 在 Mac mini 執行 `tailscale ip -6` |
| `100.64.0.2` | 任一台你自己其他裝置的 IPv4 | `tailscale status` 第一欄，或 **Machines** 頁面 |
| `you@example.com`（共 12 處） | 你的 Tailscale 登入帳號 | Admin console → **Users** |

`you@example.com` 用編輯器的「全部取代」一次換掉，避免漏掉。

### 8. 合併進 Access controls 並儲存

到 Admin console → **Access controls**，先判斷現有 policy 屬於哪一種。

**情況 A：現有 policy 只有預設內容。** 除了被註解掉的範例，只有下面這些（或其中幾項）：

```jsonc
"grants":    [{"src": ["*"], "dst": ["*"], "ip": ["*"]}],   // 或 acls 裡 "*" → "*:*" 的 accept
"ssh":       [{"action": "check", "src": ["autogroup:member"], "dst": ["autogroup:self"],
               "users": ["autogroup:nonroot", "root"]}],
"nodeAttrs": [{"target": ["autogroup:member"], "attr": ["funnel"]}],
```

做法：把編輯器內容 **整份** 換成第 7 步填好的檔案。

**情況 B：現有 policy 有其他自訂內容**（`groups`、`tagOwners`、其他規則等）。逐區段合併：

| 區段 | 做法 |
|---|---|
| `hosts` | 加入草稿的三個別名。名稱已被占用就改名，並同步改 `grants` 與 `tests` |
| `postures` | 加入草稿的三個 posture |
| `defaultSrcPosture` | 現有 policy 沒有這個區段：直接加入。**已經有**：先停下來，告訴 Lead 一起處理（清單是 OR，直接合併會讓 bot 通過） |
| `grants` 或 `acls` | 刪掉 `*` → `*` 的全開規則，加入草稿的三條 `grants`（`grants` 與 `acls` 可以並存）。其他規則見下方 |
| `ssh` | 預設那條換成草稿版本。其他規則：沒有 `srcPosture` 的加上 `"srcPosture": ["posture:human"]`；已有 `srcPosture` 的 **保留原條件**，照下方做法把 `custom:human == true` 加進它用到的 posture |
| `nodeAttrs` | 刪掉 `"funnel"`；其他項目保留 |
| `tests`、`sshTests` | 加入草稿的案例，原有的保留 |
| `groups`、`tagOwners`、`autoApprovers` 等 | 保留不動 |

其他既有規則要逐條檢查：

- **沒有 `srcPosture` 的規則**：不用改，`defaultSrcPosture` 會自動限制成只有人用的裝置。
- **自帶 `srcPosture` 的規則**（`grants`、`acls`、`ssh` 都一樣）：不受 `defaultSrcPosture` 約束，bot 只要符合那條規則的 posture
  就能使用它。把 `"custom:human == true"` 加進它用到的 **posture 條件清單**（清單內是 AND）：

  ```jsonc
  // 原本
  "posture:latestMac": ["node:os == 'macos'", "node:tsVersion >= '1.60'"],
  // 改成
  "posture:latestMac": ["node:os == 'macos'", "node:tsVersion >= '1.60'", "custom:human == true"],
  ```

  不要只在規則的 `srcPosture` 陣列多加 `posture:human`：陣列是 OR，bot 仍可經由原本的 posture
  通過。
- **以 `*`、IP 或網段為來源的規則**：會放行分享進來的節點與子網路由後面的裝置，posture 管不到
  它們。確認那是你要的。

**替保留下來的規則補測試。** 範例的 `tests` 只證明範例裡的規則。每保留一條既有規則（尤其是自帶
`srcPosture`、或來源是 `*`、IP、網段的規則），就替它補一組成對的案例：

1. **對照組（accept）**：`src` 用符合那條規則來源的身分；`srcPostureAttrs` 填滿那條規則 posture
   要求的所有屬性（例如 `node:os`、`node:tsVersion`），再加上 `"custom:human": true`；`proto` 與
   目的地、連接埠都用那條規則實際放行的值。預期 `accept`。grants 是聯集，`accept` 只證明整體 policy 放行，不能單憑結果證明命中這一條；
   填寫時要逐項對照這條規則的條件，確認屬性真的符合它。
2. **bot 組（deny）**：同一個 `src`、同一組 posture 屬性、同樣的協定與目的地，只把
   `"custom:human": true` 換成 `"custom:grokbot": true`（或 `"custom:muse": true`）。預期 `deny`。

只帶 bot 屬性、不填其他 posture 屬性的案例，可能因為根本不符合那條規則而通過，證明不了任何事。
目的地不要選 switchboard 的 `tcp:443`：bot 本來就該連得到它，對它寫 `deny` 會失敗。來源是分享節點
的規則，`src` 要改用符合那個來源的值另寫一組；posture 對分享節點不生效，這種規則能不能擋住 bot，
只能靠來源本身不包含 bot 的裝置。

這樣日後有人拿掉那條規則的 `custom:human` 條件，bot 組就會變成 `accept`，儲存時失敗。

改完按 **Save**。Tailscale 會先檢查語法並執行所有 `tests` 與 `sshTests`，任一失敗就不會套用，
現有 policy 維持原狀。常見的失敗：

| 錯誤內容大意 | 原因 | 處理 |
|---|---|---|
| 解析錯誤，指出某一行 | 括號或引號不成對 | 依行號修正（HuJSON 允許結尾多一個逗號） |
| 找不到使用者，或提到 `you@example.com` | 第 7 步的帳號沒換或拼錯 | 換成 **Users** 頁面上的帳號 |
| bot 的案例「預期拒絕卻被允許」 | 還有規則放行 bot：全開規則沒刪，或自帶 `srcPosture` 的規則沒加 `custom:human` | 回到情況 B 的檢查 |
| 人用裝置的案例「預期允許卻被拒絕」 | `hosts` 的 IP 填錯，或 `posture:human` 被改壞 | 對照第 7 步重查 IP |

### 9. 套用後檢查

儲存成功後馬上生效。用你的筆電（不是 Mac mini）確認：

1. 平常用的連線都還正常：SSH、檔案分享、遠端桌面等。
2. 連得到 switchboard 的入口：

   ```bash
   curl -s -o /dev/null -w '%{http_code}\n' -X POST https://<Mac mini 的 MagicDNS 名稱>/mcp/relay
   ```

   預期 `401`（連得到，只是沒帶 token）。如果卡住或逾時，代表這台筆電沒有 `custom:human`。

| 狀況 | 處理 |
|---|---|
| 某一台你自己的裝置連不到 | 在專用終端機 `set_attr <ID> custom:human`，幾秒內恢復 |
| 很多裝置都出問題 | 先照下方「還原」處理，**不要** 直接回到上一版 |

bot 的實際連線由 Lead 在任務 9 驗證。套用完成後告訴 Lead。

### 10. 收尾

1. 關掉專用終端機視窗，變數與函式會一起消失。
2. Admin console → **Settings → Keys**，撤銷剛才的 access token。
3. `~/Documents/tailnet-policy-new.hujson` 已經沒用，可以刪掉。備份檔要保留的話，放在只有你能讀的
   地方。

## 套用之後重新授權 bot

只在第 8 步的 policy 已儲存成功之後做，而且只在第 5 步發現 Grok Bot 沒有 `custom:grokbot`，或
bot 本來就需要重新登入時才需要：

1. Grok Bot：在桌面版中斷 Tailscale plugin 再重新授權（方案升級前加入的裝置可能沒有屬性）。
   Muse：重新登入 Tailscale connector。
2. 照第 1 步重開專用終端機，`list_devices` 找到新裝置（同名時用 ID），用 `show_attrs` 確認：
   Grok Bot 有 `custom:grokbot`；Muse 照第 4 步重設 `custom:muse`。兩者都不能有 `custom:human`。
3. 到 **Machines** 刪除舊的 bot 裝置。
4. 照第 10 步收尾。

新裝置在屬性設好之前沒有任何權限，所以這個流程沒有空窗。

## 之後新增裝置

新裝置加入後什麼都連不到，這是預期行為。是你自己的裝置，就照第 1 步開專用終端機、照第 3 步替它
設 `custom:human`，再照第 10 步收尾。bot 重新授權或重新登入照上一段處理。

## 驗證

- Policy 儲存成功，代表 `tests` 與 `sshTests` 的案例全數通過。
- 第 9 步確認你自己的裝置照常運作。
- Grok Bot 與 Muse 連得到 `https://<Mac mini>/mcp/relay`、連不到 Mac mini 的其他 port 與其他
  裝置，由任務 9 端對端驗證時一併確認。

## 還原

**不要直接回到舊 policy。** 舊 policy 若是全開，一還原，已連線的 bot 就立刻恢復全權；posture
屬性限制不了沒用到它們的舊 policy。依情況處理：

1. **只有幾台你自己的裝置連不到**：不用還原。在專用終端機替它們 `set_attr <ID> custom:human`，
   幾秒內恢復。
2. **一定要回到舊 policy**（例如新 policy 擋到你一時查不出原因的連線）：
   1. 先到 **Machines**，把 Grok Bot 與 Muse 的裝置都 **Remove**（包含舊的 bot 裝置）。
   2. 再到 Access controls 的修改紀錄回到上一版，或貼回第 0 步的備份。
   3. 問題查清楚後，從第 1 步重新套用，套用成功後照「套用之後重新授權 bot」讓 bot 重新加入。
      在新 policy 生效前，不要讓 bot 重新加入。
3. **移除屬性**：在專用終端機用 `del_attr <ID> <屬性>`。
