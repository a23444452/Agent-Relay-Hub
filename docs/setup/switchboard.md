# Switchboard 安裝（PLAN 任務 3）

在 Mac mini（macOS，Apple Silicon）上以 launchd 常駐 openab-sb v0.5.0。
只監聽 `127.0.0.1:8790`；對 tailnet 開放由任務 4 的 `tailscale serve` 負責。

## 檔案位置

| 用途 | 路徑 | 權限 | 進 git |
|---|---|---|---|
| 執行檔 | `~/.local/bin/openab-sb` | 755 | 否 |
| 設定檔（只有 verifier） | `~/.config/openab-sb/openab-sb.toml` | 600 | 否，範本在 `config/openab-sb.toml.example` |
| 聊天室 `relay` 密碼 | `~/.config/openab-sb/room-relay.secret` | 600 | **絕不** |
| 橋接服務（computer `relay`）密碼 | `~/.config/openab-sb/computer-relay.secret` | 600 | **絕不** |
| 各 bot 的 client token | `~/.config/openab-sb/client-<grok-bot\|muse>.token` | 600 | **絕不** |
| launchd 設定 | `~/Library/LaunchAgents/dev.agent-relay-hub.openab-sb.plist` | 644 | 否，範本在 `config/launchd/` |
| 日誌與 audit | `~/Library/Logs/openab-sb/` | — | 否 |

`~/.config/openab-sb/` 本身權限為 700。

## 安裝步驟

```sh
# 1. 下載並核對
V=0.5.0; A=darwin-arm64
gh release download v$V -R openabdev/openab-sb -p "openab-sb-$V-$A.tar.gz" -p SHA256SUMS
grep "$A" SHA256SUMS | shasum -a 256 -c -
tar xzf openab-sb-$V-$A.tar.gz
install -m 0755 openab-sb-$V-$A/openab-sb ~/.local/bin/openab-sb

# 2. 產生密碼：每個 chat_room、computer、client 各一組
#    secret 寫進各自的 600 檔案；verifier 貼進設定檔的 sha256:REPLACE_ME
umask 077; mkdir -p ~/.config/openab-sb
openab-sb gen-secret          # 不要把輸出貼進聊天、issue 或 git

# 3. 設定並檢查
cp config/openab-sb.toml.example ~/.config/openab-sb/openab-sb.toml
chmod 600 ~/.config/openab-sb/openab-sb.toml
openab-sb check -c ~/.config/openab-sb/openab-sb.toml

# 4. 常駐
mkdir -p ~/Library/Logs/openab-sb
sed "s#__HOME__#$HOME#g" config/launchd/dev.agent-relay-hub.openab-sb.plist.example \
  > ~/Library/LaunchAgents/dev.agent-relay-hub.openab-sb.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.agent-relay-hub.openab-sb.plist
```

openab-sb 要求設定檔至少有一個 `[[computer]]` 與一個 `[[client]]`，所以範本先放好
任務 7 會用到的 computer `relay` 與兩個 bot 的 client（只允許 `room_post`、`room_fetch`）。

## 驗證

```sh
curl -s http://127.0.0.1:8790/healthz                     # 200
H="Authorization: Bearer $(cat ~/.config/openab-sb/room-relay.secret)"
curl -s -H "$H" http://127.0.0.1:8790/room/relay          # {"name":"relay",...}
curl -s -H "$H" -H 'Content-Type: application/json' \
  -d '{"from":"lead","to":"all","type":"ping","body":"test"}' \
  http://127.0.0.1:8790/room/relay/messages               # {"id":...}
curl -s -H "$H" "http://127.0.0.1:8790/room/relay/messages?after=0"
```

`/readyz` 在橋接服務連上前回 `503 vm offline`，這是預期的。

## 日常操作

| 動作 | 指令 |
|---|---|
| 狀態 | `launchctl print gui/$(id -u)/dev.agent-relay-hub.openab-sb` |
| 重新載入設定（保留聊天室訊息） | `launchctl kill HUP gui/$(id -u)/dev.agent-relay-hub.openab-sb` |
| 重啟（清空聊天室訊息） | `launchctl kickstart -k gui/$(id -u)/dev.agent-relay-hub.openab-sb` |
| 停用 | `launchctl bootout gui/$(id -u)/dev.agent-relay-hub.openab-sb` |
| 日誌 | `tail -f ~/Library/Logs/openab-sb/stderr.log` |

## 輪替密碼

1. `openab-sb gen-secret` 產生新的一組。
2. 新 secret 覆寫對應的 600 檔案，新 verifier 取代設定檔裡的舊值。
3. `openab-sb check`，再送 `HUP`。舊 secret 立刻失效；聊天室的舊連線以 `4003` 關閉，訊息保留。
4. 更新使用該 secret 的一方（橋接服務，或 bot App 裡的 token）。
