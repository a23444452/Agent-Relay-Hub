# Grok Bot 與 Muse 能力查證

查證日：2026-12-07。分支：`scout/bot-capabilities`。
本次只讀公開文件，沒有在 Grok Bot 或 Muse 的 App 裡操作，也沒有連上任何 tailnet。

證據等級只用這四種：

| 等級 | 意思 |
|---|---|
| 官方文件 | docs.x.ai（頁面轉到 docs.grok.com）、tailscale.com、Meta Help、Muse Connector Platform |
| 社群文件 | 非上述網域的整理。本次結論不依賴社群文件 |
| 實測 | 有人實際打過。本次 Scout 沒有新的實測。openab-sb 參考架構裡 2026-10-26 的紀錄另標「參考架構所載實測」 |
| 未知 | 公開頁面沒寫，或寫了但互相對不上，不能當成已證實 |

`docs.x.ai` 的 Grok Bot 頁面會轉到 `docs.grok.com` 的同一路徑。下面連結用 `docs.x.ai`，與本次抓到的頁面一致。

## 結論

建議走任務 7（MCP 橋接），不要把任務 6（兩邊直接打聊天室 HTTP）當成已證實。

- Grok Bot 要帶 `Authorization: Bearer` 時，官方文件明文寫到的是遠端 MCP 的靜態 Bearer 與自訂 header。tailnet 上的 MCP 在成員的 Grok Bot 裝置連上之後就經該裝置出去，文件沒有把這一步綁在「Bot computers can reach」開關上。
- 任務 6 要的一般 HTTP，官方文件有寫：該開關打開後，Bot 電腦的命令與瀏覽器能對完整 MagicDNS 名稱建立 HTTP。同一頁沒有寫這個請求可以帶 `Authorization: Bearer`。
- Muse 這邊，現行公開說明只確認 Custom Connector 與 Secure Credentials Store。`muse.exec`、`api_hosts`、tailnet HTTP CONNECT 代理與 port 3130 只出現在 openab-sb v0.5.0 參考架構所載的 2026-10-26 實測，本次公開搜尋查無這些字。該實測打的是遠端 MCP，不是聊天室的 REST。

擁有者若照下方清單證實兩邊都能對聊天室 URL 發出帶 Bearer 的一般 HTTP，Lead 可以改走任務 6。在那之前，文件能支撐的接入方式是任務 7。

## 1. Grok Bot 能否發自訂 HTTP，並帶 `Authorization: Bearer`

**能發 HTTP：官方文件，有條件。能帶 Bearer：未知。**

官方文件寫到的條件：

- 每個帳號有一台持久的雲端電腦，含瀏覽器、命令列與檔案系統。同一帳號的所有 Bot 共用這台電腦，命令列上的憑證也共用。來源：[Use the computer and apps](https://docs.x.ai/grok-bot/computer-and-apps)（頁面標 Last updated: December 1, 2026）。
- 電腦經共用靜態 egress IP 上網。私人網路另走 Tailscale、桌面轉送或 Team Setup Scripts。來源：[Connect to private networks](https://docs.x.ai/grok-bot/private-networks)（Last updated: November 30, 2026）。
- 團隊的 Connect Tailscale 流程裡，成員連上之後，該成員的 Bot 使用 tailnet 上的 MCP server 會經該成員的裝置。要讓 Bot 電腦上的命令與瀏覽器到達 tailnet，還得另開 **Bot computers can reach**，文件寫這個開關預設關着，直到管理員打開。打開之後，HTTP、SSH、資料庫與其他 TCP 都可以，對象必須是完整 MagicDNS 名稱（文件舉的形式是 `nas.tail1234.ts.net`）或該 tailnet split-DNS 網域下的名稱。短名與 Tailscale IP 不行。來源：同一頁。
- 若團隊網路政策是 allowlist-only，這份 allowlist 也限制電腦能到哪些 tailnet 主機，而且在 allowlist 下電腦只通 web，不通 SSH、資料庫或其他 TCP。來源：同一頁的 “Work with the network policy”。

沒有寫到、因此標未知的部分：

- 一般 HTTP 或 `curl` 能否加上 `Authorization: Bearer`。文件沒有這個 header 的例子，也沒有說執行層會不會剝掉它。
- Vault 或 secure secret card 會不會把密鑰注入一般命令的 `Authorization` header。文件只說 API 金鑰要經 secure secret card 輸入，Bot 看不到值。來源：[Use the computer and apps](https://docs.x.ai/grok-bot/computer-and-apps)。
- 個人 tailnet（不是團隊 dashboard 那條）連上之後，命令列是否自動具有「Bot computers can reach」，文件沒有分開寫。個人 tailnet 本身見第 3 節。

這不是實測。擁有者要在 App 裡確認的步驟見最後一節。

## 2. Grok Bot 能否新增帶自訂 header 的遠端 MCP server

**可以。官方文件。本次沒有實測。**

[MCP support](https://docs.x.ai/grok-bot/mcp)（Last updated: November 27, 2026）的 Authentication 表：

- Streamable HTTP 支援，是遠端與雲端 MCP 的預設。對外請求從公開的靜態 egress IP 出去。
- **Static Bearer tokens & custom HTTP headers：Supported。** 設定方式是 custom connector headers，或 plugin 的 `${VAR}` 變數。
- OAuth 2.1 + PKCE 的 token 留在 connector 後端，不會進到 Bot 的電腦。

[Use the computer and apps](https://docs.x.ai/grok-bot/computer-and-apps) 寫桌面版自己加的步驟：Connect apps 底部的 **Add a custom connector**，類型 **Remote HTTPS**，填 Server URL，可選 **HTTP headers**，也可填 OAuth Client ID。用命令啟動的 server 跑在 Bot 電腦上，同一帳號的其他 Bot 也能用。私人網路上的 server，或使用私人憑證機構的 server，會先要求使用者同意。團隊 MCP 政策擋下的 server 存不進去。

Bot 也可以依 URL 或依一條在電腦上跑的命令，自己加入目錄裡沒有的 MCP server。

文件沒有寫自訂 header 的名稱上限、會不會拒絕 `Authorization` 這個名字，也沒有寫 header 值能否從 Vault 引用而不出現在對話裡。這三項是未知。`${VAR}` 的文件位置是 MCP 頁的那一列表格，不是一份獨立的變數手冊。

openab-sb v0.5.0 的參考架構圖註記寫過：該頁沒有檢查 Grok Bot 能否加一個帶自訂 `Authorization` header 的遠端 MCP。以 2026-11-27 的 MCP 頁為準，這項現在有官方明文。該註記仍正確描述 2026-10-26 寫作當時的範圍，不再代表 2026-12-07 的文件狀態。

## 3. 能否經 Tailscale plugin（OAuth app）進 tailnet，以及 tag / posture 能否限制它

**能進 tailnet：官方文件。預設帶使用者身分，因此會落在該使用者已有的規則裡：官方文件。要用 posture 收緊：官方文件，僅 Premium／Enterprise 的 custom attribute。其他方案改加 tag：官方部落格有寫，但加 tag 會拿掉使用者身分：官方文件。本次沒有在 tailnet 上實測。**

### 怎麼連

兩份官方來源描述同一類接法，細節不完全重疊。

[Tailscale 官方部落格，2026-11-09](https://tailscale.com/blog/oauth-apps-ga)：

- 在 Grok Bot 桌面版用 Tailscale plugin 連上 tailnet。
- 底層是 [OAuth apps](https://tailscale.com/docs/features/oauth-apps)（Last validated: Oct 16, 2026）：授權碼流程，裝置帶完成同意的那個使用者的身分。存取規則、稽核與裝置配額都算在該使用者上。
- 這與 OAuth clients 不同。OAuth clients 用 client credentials，建立的是 tag 擁有的、共用服務身分的裝置。
- 部落格寫的用途是連 tailnet 上的私人 MCP server，不把服務暴露到公開網路。

[Connect to private networks](https://docs.x.ai/grok-bot/private-networks)（November 30, 2026）把團隊流程寫得更細：

- 團隊管理員在 dashboard 的 Integrations 打開 Tailscale，登入並勾選成員的 Grok Bot 裝置可以加入。也可以從 Grok Bot 裡的 Tailscale app 打開公司 tailnet，成員再從 **Connect apps** 加入並在瀏覽器完成登入。
- 公司登入要兩件事同時成立：tailnet 方案支援 custom node attributes，而且 tailnet 允許 Grok Bot 的 Tailscale app。文件寫少了任一件，公司登入會失敗。
- 每名成員在每個 tailnet 一個 Grok Bot 裝置。團隊流程的裝置名稱以 `grokbot-team-` 開頭，掛在該成員名下，並帶 custom node attribute `custom:grokbot`。
- 裝置核准或每使用者裝置上限開着時，要為每名成員留一個 Grok Bot 裝置。
- 成員若是該 tailnet 的 owner 或 admin，也可以從 Tailscale app 連個人 tailnet。
- 關掉整合會把所有成員的 Grok Bot 裝置登出。

文件沒有寫個人 tailnet 的裝置名稱是否也是 `grokbot-team-`。標未知。

Team Setup Scripts 是另一條路：Enterprise 才有，在每台 Bot 電腦上裝網路客戶端。它不是本題的 plugin／OAuth app。公開 HTTPS 不是唯一出路；tailnet 是文件推薦的私人網路接法。桌面轉送（Route traffic through this computer）本身不會自動開放私人網路；解析成私人或 VPN 位址的網站預設受阻，但文件保留組織允許的例外。Tailscale 仍是文件推薦的 tailnet 接法。

### posture

[Device posture management](https://tailscale.com/docs/features/device-posture)（Last validated: Oct 6, 2026）的方案表：custom attribute 只有 Premium 與 Enterprise。Default attribute 所有方案都有。

[部落格](https://tailscale.com/blog/oauth-apps-ga) 寫：加進 Premium 或 Enterprise tailnet 時，Grok Bot 會帶一個 custom posture attribute，政策可以用它與其他裝置分開。範例是 `posture:grokbot` 對應 `custom:grokbot == true`，`posture:human` 對應 `custom:grokbot NOT SET`，再用 `defaultSrcPosture: [posture:human]`，讓既有規則不套到 Grok Bot，然後用帶 `srcPosture: [posture:grokbot]` 的 grant 只放行指定目的地。

x.ai 的私人網路頁也寫每台裝置帶 `custom:grokbot`，政策可以拿它限制 Grok Bot 裝置能到哪裡。該頁把「方案支援 custom node attributes」寫成公司登入的前提，沒有再列方案名稱。與 Tailscale 的方案表合在一起：沒有 custom attribute 的方案做不到文件裡的公司登入。Personal、Free 或其他不含 custom attribute 的方案是否仍能走個人 tailnet 的 plugin，x.ai 頁只寫 owner／admin 可以連個人 tailnet，沒有再寫方案門檻。標為：公司路徑有方案門檻（官方文件）；個人路徑的方案門檻未知。

### tag

[部落格](https://tailscale.com/blog/oauth-apps-ga) 寫：其他方案可以在認證之後給 Grok Bot 的裝置加 tag，改用 tag 規則，而不是把使用者身分和 device posture 合在一起用。

[Group devices with tags](https://tailscale.com/docs/features/tags)（Last validated: Dec 4, 2025）寫：

- tag 所有方案都有。
- 一台裝置不能同時有使用者和 tag。加上 tag 會移除關聯的使用者，也會移除 user-based authentication。
- tag 是給非使用者裝置的身分。文件建議不要用 tag 去標記使用者的裝置。
- 第一次加上 tag 並完成認證時，該裝置的 key expiry 預設關閉。

因此部落格說的「其他方案改加 tag」與 tag 文件一致的結果是：加完之後來源不再是那個使用者，規則的 `src` 必須是這個 tag。不能沿用 Premium 範例裡「`src` 仍是使用者，再用 `srcPosture`」的寫法。

還沒有文件寫到、標未知的部分：

- 對已經用 OAuth app 帶使用者身分加入的 Grok Bot 裝置補加 tag，OAuth 工作階段會不會被拆掉。tag 文件講的是一般裝置，不是 Grok Bot 專頁。
- 加 tag 之後 `custom:grokbot` 還在不在。
- 個人方案若連 custom attribute 都設不進去，plugin 登入會不會直接失敗。公司路徑會失敗；個人路徑沒有同樣的句子。

[tailscale.tw 的整理](https://tailscale.tw/ai/grok-bot/)（社群文件，PLAN 已知資訊標 2026-11）與上述官方部落格同方向。判定不用這頁。

對任務 4a 的文件含義，不是代寫政策：Premium／Enterprise 用 `custom:grokbot` 與 `defaultSrcPosture`，裝置維持使用者擁有，才不會繼承該使用者的其他 grant。其他方案若依部落格改加 tag，`src` 改為該 tag，而且要預期使用者身分消失。兩種寫法不能疊在同一台裝置上。

## 4. Muse 的 connector 是否與參考架構一致

對照的檔案是 openab-sb **v0.5.0** 的 `docs/reference-architecture-muse-home-browser.md`（本次抓取 `https://raw.githubusercontent.com/openabdev/openab-sb/v0.5.0/docs/reference-architecture-muse-home-browser.md`，HTTP 200）。該頁的 Muse 行為標成 2026-10-26，由 Muse 依其 connector 文件與一次實測回報。那是參考架構所載實測，不是本次 Scout 的實測。

本次另讀：

- [How Muse works with Connectors](https://www.meta.com/help/superintelligence/1687253048996149/)（Meta Help；頁面寫 Updated: a week ago，擷取日 2026-12-07，沒有絕對日期）
- [Muse Connector Guidelines](https://platform.muse.ai/docs)（給要上架 connector 的開發者，不是使用者操作手冊）

公開網頁搜尋 `"muse.exec"` 與 `"api_hosts"` 沒有結果。

| 參考架構的主張 | 本次看到的公開文件 | 等級 |
|---|---|---|
| 不是貼上 URL 就變成原生工具；用 `muse.exec` 跑 Muse 端 CLI connector | Help 寫：清單沒有的服務，可以請 Muse 建立 Custom Connector。沒有出現 `muse.exec` | Custom Connector：官方文件。`muse.exec`：參考架構所載實測；現行公開文件未知 |
| 擁有者註冊 `api_hosts` 與 bearer；模型只看到 surrogate，執行時才換上真 token | Help 寫自訂 connector 的 API 資料放在 Secure Credentials Store。沒有出現 `api_hosts`、surrogate 或「只對已註冊主機替換」 | 有憑證庫：官方文件。主機鎖定與 surrogate：參考架構所載實測；現行公開文件未知 |
| 股票模板走 Streamable HTTP 的 `initialize`／`tools/list`／`tools/call`；只接受 port 443；靜默 45 秒失敗 | Connector Guidelines 要求文件說明 endpoint 與認證，沒有 port 或逾時 | 參考架構所載實測；現行公開文件未知 |
| VM 是 client-only tailnet 節點；沒有 TUN；經 runtime HTTP CONNECT 代理，port 3130；只有 TCP | 兩份現行頁都沒寫 tailnet 或 3130 | 參考架構所載實測；現行公開文件未知 |
| `*.ts.net` 憑證可過；Cloudflare 憑證沒測 | 現行頁沒寫 | 參考架構所載實測 |
| 在 Muse 裡斷開 connector 會清掉 Muse 端 token，不會撤銷 switchboard 上的 token | Help 寫斷開後停止交換資料，舊資料可能留在記憶與對話。沒有寫遠端服務上的 token | 參考架構所載實測。官方文件沒有涵蓋 switchboard token |
| 只有擁有者能新增已註冊連線；換主機要新連線 | Help 沒寫這條限制 | 參考架構所載實測；現行公開文件未知 |

一致的部分只有：Muse 仍提供自訂 connector，憑證進 Secure Credentials Store，而不是從官方清單選一個現成的 openab connector。參考架構依賴的 `muse.exec`、`api_hosts`、僅 443、45 秒、tailnet 代理 port 3130，本次不能標成現行官方事實。

該參考架構測到的客戶端是 MCP 客戶端。它沒有記載 Muse 用同一套 credential 去 `POST /room/.../messages` 這種非 MCP 的 REST。任務 6 若要 Muse 打聊天室 HTTP，這一步仍是未知，要擁有者向 Muse 確認。

## 擁有者實測清單

以下只能在各 App 裡做。不要把 token、secret、tailnet 名稱或主機名稱貼進 git、聊天或這份文件。用用完即丟的測試值，測完就撤掉。

Grok Bot：

1. 桌面版 Connect apps 加入 Tailscale，完成瀏覽器授權。在 Tailscale admin 的 Machines 看新裝置是使用者擁有還是 tag 擁有，以及有沒有 `custom:grokbot`。不要把裝置全名抄進檔案。
2. 若是團隊 tailnet：確認 dashboard 上 **Bot computers can reach** 是否存在、預設是否為關。個人 tailnet 沒有這個開關就記下來，不要自己找替代網路路徑。
3. 在 Bot 電腦的命令列，對一台你擁有的 tailnet 主機的完整 MagicDNS 名稱發 HTTPS，加上 `Authorization: Bearer` 與一個用完即丟的值。在那台主機上看 header 有沒有到。短名與 Tailscale IP 依文件應該失敗，可各試一次。
4. 用 Add a custom connector、Remote HTTPS，在 HTTP headers 放同一個用完即丟的 Bearer，指到只回顯 header 的測試端點。確認對端看到 header 後刪掉這個 connector。這一筆只記錄 header 有沒有送到。
5. 再用同一個做法連一台真正的 MCP 測試服務，完成 `initialize`、`tools/list`，以及一次沒有副作用的 `tools/call`。這三項的結果與第 4 步的 header 檢查分開記錄。測完刪掉這個 connector。
6. 若方案沒有 custom attribute：先不要加 tag。確認不加 tag 時，這台裝置是否已經能到達擁有者能到達的主機。若要試 tag，先接受文件寫的結果是使用者身分會被移除，並在加完後看裝置 owner 變成 tag。不要把測試用的 policy 貼進 git。

Muse：

1. 請 Muse 說明它現在如何建立自訂 HTTPS connector：還有沒有 `muse.exec`、`api_hosts`、bearer surrogate，以及誰能新增主機。把答案記在你自己的筆記，不要把憑證貼回來。
2. 問它同一套 credential 能否用於非 MCP 的 `POST`（聊天室的 `/room/.../messages`），還是只會做 `initialize`／`tools/list`／`tools/call`。
3. 若它仍宣稱在 tailnet 裡：問清是不是 client-only、流量是否仍走 HTTP CONNECT 代理，以及連接埠是否仍是 3130。不要請它印出 tailnet 名稱。
4. 斷開測試 connector 之後，到 switchboard 確認該 token 是否仍有效。參考架構說不會撤銷；現行 Help 沒寫。用測試 token，不要用日後的 room secret。

## 來源

官方：

- https://docs.x.ai/grok-bot/mcp
- https://docs.x.ai/grok-bot/private-networks
- https://docs.x.ai/grok-bot/computer-and-apps
- https://tailscale.com/blog/oauth-apps-ga
- https://tailscale.com/docs/features/oauth-apps
- https://tailscale.com/docs/features/device-posture
- https://tailscale.com/docs/features/tags
- https://www.meta.com/help/superintelligence/1687253048996149/
- https://platform.muse.ai/docs

對照用的參考架構（openab-sb v0.5.0，內含 2026-10-26 實測紀錄）：

- https://github.com/openabdev/openab-sb/blob/v0.5.0/docs/reference-architecture-muse-home-browser.md

社群（不作為判定依據）：

- https://tailscale.tw/ai/grok-bot/
