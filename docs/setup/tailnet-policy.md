# Tailnet 最小權限 policy（PLAN 任務 4a）

Grok Bot（Tailscale plugin，OAuth app）與 Muse（Tailscale connector）加入 tailnet 時都帶
**擁有者的使用者身分**，沒有 tag。不處理的話，兩個 bot 會繼承擁有者的全部權限，能連到
tailnet 裡每一台機器。

做法（需要 Premium 或 Enterprise）：

- 每個 bot 裝置帶一個自訂 posture 屬性：Grok Bot 由 Tailscale 自動設定 `custom:grokbot`；
  Muse 不會自動設定，要自己用 API 加上 `custom:muse`。
- `defaultSrcPosture` 設為 `posture:human`（兩個屬性都沒設），所以既有規則只適用人用的裝置。
- 兩個 bot 各有一條明確規則，只能連到 Mac mini 的 `tcp:443`，也就是 `tailscale serve`
  轉給 switchboard 的入口（任務 4）。

草稿：`config/tailnet-policy.example.hujson`。

## 為什麼用 host 別名，不替 Mac mini 加 tag

替裝置加 tag 會移除它的使用者身分（key 不再到期、Taildrop 等使用者功能改變，既有以使用者
為準的規則也不再適用）。Mac mini 是擁有者的日常機器，所以用 `hosts` 別名
`relay-switchboard` 指向它的 tailnet IP，效果相同，不動身分。

## 套用步驟（擁有者操作）

順序很重要：**先讓兩個 bot 都帶上屬性，再套用 policy。** 屬性沒設好就套用，該 bot 會被當成
人用的裝置，保有全部權限。

### 1. 建立暫時的 API access token

Admin console → **Settings → Keys → Generate access token**，期限設 1 天。token 只放在下面
這個 shell 的變數裡，不要寫進檔案或貼到任何地方。以下指令的 `curl -f` 遇到錯誤會
印出 HTTP 狀態並停下，看到錯誤就不要往下做。

```bash
read -rs TS_API_KEY && export TS_API_KEY     # 貼上 token，不會顯示
auth() { printf 'Authorization: Bearer %s\n' "$TS_API_KEY"; }
API=https://api.tailscale.com/api/v2
node_id() {   # 依 tailnet 主機名稱找裝置的 node ID
  tailscale status --json | python3 -I -c '
import json, sys
name = sys.argv[1]
for peer in json.load(sys.stdin)["Peer"].values():
    if peer["HostName"] == name:
        print(peer["ID"])
' "$1"
}
GROK=$(node_id grokbot-user-104749229)   # 換成 Machines 頁面上 Grok Bot 的名稱
MUSE=$(node_id muse)
```

### 2. 確認 Grok Bot 已帶 `custom:grokbot`

```bash
auth | curl -fsS -H @- "$API/device/$GROK/attributes"
# 預期 attributes 內有 "custom:grokbot": true
```

沒有的話：在 Grok Bot 桌面版中斷 Tailscale plugin 再重新授權（方案升級前加入的裝置可能沒有
屬性），再查一次。**仍然沒有就停在這一步**，不要套用 policy。

### 3. 替 Muse 加上 `custom:muse`

```bash
auth | curl -fsS -H @- -H 'Content-Type: application/json' \
  -d '{"value": true, "comment": "Agent Relay Hub: limit Muse to the switchboard"}' \
  "$API/device/$MUSE/attributes/custom:muse"
auth | curl -fsS -H @- "$API/device/$MUSE/attributes"   # 預期有 "custom:muse": true
```

Muse 重新登入 Tailscale connector 後會變成新裝置，屬性要重設；套用後若 Muse 突然能連到
其他機器，先查這一步。

### 4. 填草稿並合併進現有 policy

1. `tailscale ip -4` 取得 Mac mini 的 IP，換掉 `hosts.relay-switchboard`。
2. `tests` 裡的 `you@example.com` 換成你的 Tailscale 登入帳號。
3. Admin console → **Access controls**，把草稿的 `hosts`、`postures`、`defaultSrcPosture`、
   `grants`、`ssh`、`tests` 合併進現有內容：
   - 刪掉 `{"src": ["*"], "dst": ["*"], "ip": ["*"]}`（或 `acls` 裡的 `"*:*"`）這類全開規則；
     草稿用 `autogroup:member` 取代它。
   - 現有每一條 `ssh` 規則都加上 `"srcPosture": ["posture:human"]`。
   - 若有 `nodeAttrs` 的 `"funnel"`，刪掉；switchboard 不對公開網路開放。
4. 儲存。Tailscale 會跑 `tests`，任一失敗就不會套用。

### 5. 收尾

```bash
unset TS_API_KEY; unset -f auth node_id
```

到 **Settings → Keys** 撤銷剛才的 access token。

## 驗證

- Policy 儲存成功，代表 `tests` 全數通過：人用的裝置照舊能連；帶 bot 屬性的裝置只能連
  `relay-switchboard:443`。
- 實際連線在任務 4（`tailscale serve`）完成後、任務 9 端對端驗證時一併確認：
  Grok Bot 與 Muse 連得到 `https://<Mac mini>/mcp/relay`，連不到 Mac mini 的其他 port
  與其他裝置。

## 還原

Access controls 頁面有修改紀錄，可以直接回到上一版。屬性可用
`auth | curl -fsS -H @- -X DELETE "$API/device/$MUSE/attributes/custom:muse"` 移除。
