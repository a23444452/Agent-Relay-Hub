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

順序：**先替所有裝置設好屬性，再套用 policy。** 屬性設定本身不改變任何權限，所以設定期間
不會斷線，也不會多出權限；套用 policy 之後，沒有 `custom:human` 的人用裝置會失去存取，
所以要先把你自己的每一台裝置都標好。

### 1. 準備 API access token

Admin console → **Settings → Keys → Generate access token**，期限設 1 天。

下面所有指令在 **同一個新開的終端機** 裡執行，做完就關掉那個視窗。token 只放在這個 shell
的變數裡（不 export，子程序拿不到），不要寫進檔案、不要把含 token 的輸出貼到任何地方。
`curl -f` 遇到錯誤會印出 HTTP 狀態，看到錯誤就停下來。

```bash
set +x                                    # 確保沒有開 tracing，否則 token 會印到螢幕
read -rs TS_API_KEY                       # 貼上 token，不會顯示，也不會進 history
auth() { printf 'Authorization: Bearer %s\n' "$TS_API_KEY"; }
API=https://api.tailscale.com/api/v2
node_id() {   # 依 tailnet 主機名稱找裝置的 node ID
  tailscale status --json | python3 -I -c '
import json, sys
name = sys.argv[1]
status = json.load(sys.stdin)
for node in [status["Self"], *status.get("Peer", {}).values()]:
    if node["HostName"] == name:
        print(node["ID"])
' "$1"
}
set_attr() {  # set_attr <node ID> <屬性>
  auth | curl -fsS -H @- -H 'Content-Type: application/json' \
    -d '{"value": true, "comment": "Agent Relay Hub tailnet policy"}' \
    "$API/device/$1/attributes/$2"
}
show_attrs() { auth | curl -fsS -H @- "$API/device/$1/attributes"; echo; }
```

主機名稱看 `tailscale status` 或 admin console 的 **Machines**，只在這個終端機裡填，不要寫
進 repo。

### 2. 替你自己的每一台裝置設 `custom:human`

包含 Mac mini 本身、筆電、手機等所有你會用來連 tailnet 的裝置，**不包含** Grok Bot 與 Muse。

```bash
for host in <MAC_MINI_HOSTNAME> <LAPTOP_HOSTNAME> <PHONE_HOSTNAME>; do
  id=$(node_id "$host"); [ -n "$id" ] || { echo "找不到 $host"; break; }
  set_attr "$id" custom:human && echo "$host ok"
done
```

### 3. 替 Muse 設 `custom:muse`

```bash
MUSE=$(node_id <MUSE_HOSTNAME>)
set_attr "$MUSE" custom:muse
show_attrs "$MUSE"          # 預期有 "custom:muse": true，沒有 custom:human
```

### 4. 確認 Grok Bot 帶 `custom:grokbot`

```bash
GROK=$(node_id <GROK_BOT_HOSTNAME>)
show_attrs "$GROK"          # 預期有 "custom:grokbot": true，沒有 custom:human
```

沒有的話，**不要**手動加上去，也 **先不要** 重新授權：照常做完第 5 步。policy 套用後，
沒有 `custom:grokbot` 的 Grok Bot 什麼都連不到，這是安全的狀態；等「套用之後重新授權 bot」
那一段再處理。（在 policy 套用前重新授權，新裝置仍受舊 policy 控制，舊 policy 若全開它就有全權。）

### 5. 填草稿並合併進現有 policy

1. 換掉 `hosts` 的兩個佔位 IP：`relay-switchboard` 是 Mac mini（在 Mac mini 上
   `tailscale ip -4`），`owner-device` 是你任一台其他裝置。
2. 把 `tests` 與 `sshTests` 裡的 `you@example.com` 換成你的 Tailscale 登入帳號。
3. Admin console → **Access controls**，把草稿的 `hosts`、`postures`、`defaultSrcPosture`、
   `grants`、`ssh`、`tests`、`sshTests` 合併進現有內容，並逐條檢查既有規則：
   - 刪掉 `{"src": ["*"], "dst": ["*"], "ip": ["*"]}`（或 `acls` 裡的 `"*:*"`）這類全開規則；
     草稿用 `autogroup:member` 取代它。
   - **自帶 `srcPosture` 的既有規則不受 `defaultSrcPosture` 約束**，bot 只要符合那條規則的
     posture 就能用它。對每一條這種規則，把 `"custom:human == true"` 加進它所用 posture 的
     條件清單（清單內是 AND）。不要只在 `srcPosture` 陣列多加 `posture:human`，陣列是 OR，
     那樣 bot 仍可經由原本的 posture 通過。
   - 現有每一條 `ssh` 規則都要有只含人用裝置的 `srcPosture`（同上，不能和其他 posture 並列）。
   - 以 `*`、IP 或網段為來源的規則會放行分享節點與子網路由後面的裝置，確認那是你要的。
   - 若有 `nodeAttrs` 的 `"funnel"`，刪掉；switchboard 不對公開網路開放。
4. 儲存。Tailscale 會跑 `tests` 與 `sshTests`，任一失敗就不會套用。

### 6. 收尾

關掉這個終端機視窗（變數與函式一起消失），再到 **Settings → Keys** 撤銷剛才的 access token。

## 套用之後重新授權 bot

只在第 5 步的 policy 已儲存成功之後做：

1. Grok Bot：在桌面版中斷 Tailscale plugin 再重新授權（方案升級前加入的裝置可能沒有屬性）。
   Muse：重新登入 Tailscale connector。
2. 照第 1 步重開專用終端機，用 `show_attrs` 確認新裝置：Grok Bot 有 `custom:grokbot`；
   Muse 照第 3 步重設 `custom:muse`。兩者都不能有 `custom:human`。
3. 到 **Machines** 移除舊的 bot 裝置。

新裝置在屬性設好之前沒有任何權限，所以這個流程沒有空窗。

## 之後新增裝置

新裝置加入後什麼都連不到，這是預期行為。是你自己的裝置就照步驟 1、2 替它設
`custom:human`。bot 重新授權或重新登入照上一段處理。

## 驗證

- Policy 儲存成功，代表 `tests` 與 `sshTests` 的案例全數通過。
- 實際連線在任務 4（`tailscale serve`）完成後、任務 9 端對端驗證時一併確認：
  Grok Bot 與 Muse 連得到 `https://<Mac mini>/mcp/relay`，連不到 Mac mini 的其他 port
  與其他裝置。

## 還原

Access controls 頁面有修改紀錄，可以直接回到上一版。屬性可用
`auth | curl -fsS -H @- -X DELETE "$API/device/<node ID>/attributes/<屬性>"` 移除。
