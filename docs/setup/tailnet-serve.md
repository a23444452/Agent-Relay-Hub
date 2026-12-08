# 用 tailscale serve 開放 MCP 入口（PLAN 任務 4）

switchboard 只監聽 `127.0.0.1:8790`。`tailscale serve` 在 Mac mini 的 tailnet 位址提供 HTTPS
（443），**只轉發 `/mcp` 路徑**，Muse 與 Grok Bot 從 tailnet 連
`https://<Mac mini 的 MagicDNS 名稱>/mcp/relay`。不開 Funnel，公開網路連不到。

```
Muse / Grok Bot ──tailnet HTTPS :443──▶ tailscale serve（只有 /mcp）──▶ 127.0.0.1:8790/mcp ── openab-sb
```

| 路徑 | 從 tailnet | 說明 |
|---|---|---|
| `/mcp/<computer>` | 開放 | MCP 入口，需要各 bot 自己的 client token |
| `/vm/attach` | 404 | 只給本機的 relay-bridge |
| `/room/...` | 404 | 聊天室 API 只在本機使用 |
| `/readyz`、`/healthz`、其他 | 404 | |

前置：

- switchboard 與 relay-bridge 已依 `docs/setup/switchboard.md`、`docs/setup/bridge.md` 在執行中。
- Admin console → **DNS** → **HTTPS Certificates** 已啟用。啟用後 Mac mini 的 MagicDNS 名稱
  會出現在公開的 Certificate Transparency 紀錄（只有名稱，服務本身仍只限 tailnet）。
- Bot 的權限依 `docs/setup/tailnet-policy.md` 收緊（任務 4a）。沒套用前，兩個 bot 能連到
  tailnet 裡的所有東西。

## 開啟

```bash
tailscale serve --bg --https=443 --set-path=/mcp http://127.0.0.1:8790/mcp
```

第一次執行若顯示 `Serve is not enabled on your tailnet` 與一個網址，由擁有者打開網址啟用
Serve（**不要**同時啟用 Funnel），指令會自動接著完成。`--bg` 的設定由 tailscaled 保存，
重開機後仍有效。

## 驗證

```bash
set +x        # 確保沒有開 tracing，否則 token() 展開的 Bearer 會印到螢幕
HOST=https://$(tailscale status --json | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')
tailscale serve status        # 預期只有 /mcp，並標示 (tailnet only)
tailscale funnel status       # 同上，不能出現 Funnel on

code() { curl -s -o /dev/null -w '%{http_code}\n' "$@"; }
code -X POST "$HOST/mcp/relay"                      # 401：沒有 token
for p in /vm/attach /room/relay/messages /readyz /; do printf '%s ' "$p"; code "$HOST$p"; done   # 都是 404

token() { printf 'Authorization: Bearer %s\n' "$(cat ~/.config/openab-sb/client-$1.token)"; }
token muse | curl -s -H @- -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' "$HOST/mcp/relay"
# 預期工具：room_post、room_fetch、vm_status
unset -f token code
```

憑證由 Let's Encrypt 簽發，`curl` 不需要 `-k`。不要把含 token 的輸出或 tracing 紀錄存檔或分享。

## 關閉與還原

| 動作 | 指令 |
|---|---|
| 只關這個入口 | `tailscale serve --bg --https=443 --set-path=/mcp off`，再用 `tailscale serve status` 確認 `/mcp` 已移除 |
| 清掉所有 serve 設定 | `tailscale serve reset` |

關閉後 bot 連不到 switchboard，聊天室與 bridge 照常在本機運作。
