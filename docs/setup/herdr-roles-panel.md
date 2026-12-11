# Herdr 角色面板（選用）

在 herdr desktop 裡列出各角色的終端機，點一下就跳過去。終端機分兩組，都依標籤找，不寫死 `t<n>` 位址：

| 組 | 標籤 | 由誰加上 |
|---|---|---|
| 開發團隊 | `dev-role=<角色>` | 用 `scripts/herdr-dev` 啟動時自動加上（見下方） |
| Relay 角色 | `relay-role=<角色>` | `scripts/herdr-agent` 啟動時自動加上 |

角色是 `lead`、`reviewer`、`worker`、`scout`；開發團隊另有 `analyst`（不在 relay 聊天室，沒有 relay 角色）。開發團隊刻意不用 `relay-role`：`relay-notify` 依
`relay-role` 送聊天室提醒，開發用的終端機不該收到。

檔案在 [`herdr/`](../../herdr/)：

| 檔案 | 內容 |
|---|---|
| `herdr/mods/relay-roles/main.js`、`mod.json` | 面板（Herdr mod） |
| `herdr/keys.json` | 開關面板的快捷鍵 `⌘⇧R` |

## 會做什麼、碰到什麼

- 只讀 Herdr 自己的終端機與 pane 清單（`terminals()`、`panes()`），不連網、不執行程式、不讀檔案。
- 執行的 Herdr 指令：`pane.focus`、`terminal.keep {place: "tab"}`、`terminal.park`，以及側欄版本調整
  自己高度的 `layout.resize`。
- 收合狀態存在 Herdr 的 shared 值 `relay-roles.folds`。
- 不碰 token、secret，也不讀 `~/.config/openab-sb/`。

## 安裝

Herdr 的設定目錄是 `~/.config/herdr-app`（下稱 app home）。

1. 在 repo 目錄複製 mod。同名路徑（含符號連結）已存在時**不覆蓋、不安裝**：

   ```bash
   dest=~/.config/herdr-app/mods/relay-roles
   if [ -e "$dest" ] || [ -L "$dest" ]; then
     echo "已有 $dest，沒有安裝" >&2
   else
     cp -R herdr/mods/relay-roles "$dest" && herdr-app check "$dest"
   fi
   ```

   印出「沒有安裝」就停在這裡，不要做後面的步驟：那是別的 mod，或之前裝過的版本。要裝這個版本，先把
   原本的資料夾改名或移走，再重跑一次。

2. 把 `herdr/keys.json` 的 `cmd-shift-r` 合併進 app home 的 `keys.json` 的 `global`。先備份；`⌘⇧R`
   已有用途時先決定要不要換。改壞時 Herdr 會寫出 `keys.error`。

3. （選用）放進側欄：在自己的版面（`layouts/<名稱>.json`，不能是 Herdr 內建版面）裡想放的 column 加一個
   block，`id` 必須是 `relay-roles`，面板會依內容用 `layout.resize` 調整它的高度：

   ```json
   { "id": "relay-roles", "type": "block", "content": { "mod": "relay-roles", "props": { "compact": true } } }
   ```

4. 開發團隊的 agent 改用 `scripts/herdr-dev` 啟動（在該分頁的 repo 目錄執行）：

   ```bash
   scripts/herdr-dev lead claude
   scripts/herdr-dev reviewer codex --no-daemon
   scripts/herdr-dev worker ~/.kimi-code/bin/kimi
   scripts/herdr-dev scout grok
   scripts/herdr-dev analyst agy
   ```

   它用 Herdr 給每個終端機的 `HC_TERMINAL_ID` 找到自己所在的終端機，執行
   `hc label <自己> dev-role=<角色>`，再把終端機交給後面的 CLI（`exec`），並在 CLI 的環境變數加上
   `HERDR_DEV_ROLE=<角色>`，讓 agent 自己的規範檔（例如 `~/.codex/AGENTS.md`）知道它是團隊的哪個角色。Codex 要加
   `--no-daemon`，否則它的指令由共用的背景 server 執行，看不到這個變數和 `HC_TERMINAL_ID`。標籤跟著終端機走，所以每次重開
   agent 都照這樣啟動，就會自動回到「開發團隊」。

   - 不讀、不傳任何 token；不開新終端機，就在目前的分頁執行。
   - 不在 Herdr 終端機裡（沒有 `HC_TERMINAL_ID`）、角色不對、`grok` 不是 `scout` 時拒絕啟動。
   - 終端機是 relay 角色時拒絕啟動：環境裡有 `RELAY_ROLE`（空值也算），或 `hc get` 讀到終端機已有
     `relay-role` 標籤。這樣同一個終端機不會同時列在兩組，開發用的 agent 也不會收到聊天室提醒。
   - 找不到 `hc`、讀不到終端機標籤或貼標籤失敗時，不貼標籤、只印一行警告，CLI 照常啟動。

   在別的 space（工作目錄不是這個 repo）也要能用時，把它連進 `PATH` 上的目錄，例如 `~/.local/bin`
   （同名檔案已存在就不要覆蓋）：

   ```bash
   mkdir -p ~/.local/bin
   link=~/.local/bin/herdr-dev
   if [ -e "$link" ] || [ -L "$link" ]; then
     echo "已有 $link，沒有建立連結" >&2
   else
     ln -s "$PWD/scripts/herdr-dev" "$link"
   fi
   command -v herdr-dev || echo "~/.local/bin 不在 PATH 裡，請加進 shell 設定" >&2
   ```

   之後在任何 space 都可以直接打 `herdr-dev lead claude`。連結指向這個 repo，repo 搬家或刪除時要重連。

   已經在跑、不想重開的終端機，可以直接補：`hc label <終端機> dev-role=<角色>`（位址以 `hc ls` 為準）。
   Relay 角色由 `scripts/herdr-agent` 加標籤，不用手動處理。

## 使用

- `⌘⇧R` 或命令面板的「Relay 角色」開關浮動面板。按 `1`–`4` 跳到 Relay 角色的 lead、reviewer、worker、
  scout，Esc 關閉。每列有終端機位址、所在的 space，以及「前往」「收回背景」「開成分頁」。
- 側欄版本每個角色一行（狀態點、角色、所在的 space、狀態），點一下就跳過去；點組標題（▾／▸）收合或展開，收合時顯示
  幾個在等你回應或工作中。
- 兩個版本都可以在列上按右鍵，選「前往／開成分頁」或「收回背景」；選單標題寫著角色、space 與終端機位址。
- space 名稱取自終端機的 `herdr.space` 標籤；在背景開的終端機（例如 relay 角色）沒有這個標籤，改用
  `where` 標籤的第一段。
- 「開發團隊」依 space 分組：每個 space 一行小標題（名稱與人數），底下列出該 space 的角色，順序與側欄的
  Spaces 相同（找不到的 space 排最後）；同名角色在不同 space 各列一行。分組後每列不再重複顯示 space。
  「Relay 角色」不分組，每列照舊顯示 space。
- 終端機已有 pane 就切過去；在背景就先開成分頁。

**要收起角色終端機，用「收回背景」，不要關分頁或 pane**（`⌘W`、×）。Herdr 關分頁會連同裡面的終端機
一起結束（退出碼 129），角色就得重新啟動。

## 移除與還原

1. 從版面拿掉 `relay-roles` block，從 `keys.json` 拿掉 `cmd-shift-r`（或還原安裝前的備份）。
2. 在 repo 目錄刪除 mod。只有內容和本 repo 的 `main.js`、`mod.json` 相同時才刪，避免誤刪同名的其他
   mod 或改過的版本（`herdr-app check` 自己產生的 `gpui-kit.d.ts`、`jsconfig.json` 不比對）：

   ```bash
   dest=~/.config/herdr-app/mods/relay-roles
   if cmp -s herdr/mods/relay-roles/main.js "$dest/main.js" \
     && cmp -s herdr/mods/relay-roles/mod.json "$dest/mod.json"; then
     rm -r "$dest"
   else
     echo "$dest 不是本 repo 這個版本的面板，沒有刪除" >&2
   fi
   ```

   之後 repo 更新過時，比對會不符；請切回安裝時的版本再刪，或自己確認那是這個面板後手動刪除。

3. （選用）拿掉開發團隊的標籤：`hc label <終端機> dev-role=`。

## 寫 mod 時踩過的坑

- 浮動面板打開時鍵盤焦點仍在終端機上，`mod:relay-roles` 區段的按鍵不會生效。面板改成自己拿焦點、
  用 `on_key_down` 處理 `1`–`4`；`keys.json` 不要再加 `mod:relay-roles` 區段，會重複觸發。
- 不能在 `render` 裡呼叫 `focus()`（面板會顯示「This view could not be rendered」）。要在 `init` 用
  `cx.spawn` 等第一個畫面畫完再呼叫。
