# STATE.md — 架構決策紀錄

與本檔矛盾前，必須先更新本檔。

## Core Decisions

- **Decision:** 由四個模型分工協作：Lead（Claude Code Opus 5.5）、Reviewer（GPT-6.1-Sol）、Worker（Kimi K3.1 Pro）、Scout（Grok 4.7）
- **Date:** 2026-12-07
- **Rationale:** 依各模型強項分配規劃實作、審查、大量工作與查證，並讓寫的人不審自己的 code
- **Alternatives Considered:** 單一模型開發；不分角色的平行 agent
- **Trade-offs:** 需要額外的協調成本（`PLAN.md`、分支、審查流程）

- **Decision:** 在 herdr desktop 中執行四個 agent，啟動方式定義在 `~/.config/herdr-app/programs.json`（`relay-lead`、`relay-reviewer`、`relay-worker`、`relay-scout`）
- **Date:** 2026-12-07
- **Rationale:** 統一從 + 選單或 `herdr-app do tab.new` 啟動，並固定每個角色的模型
- **Alternatives Considered:** 各自在終端機手動啟動
- **Trade-offs:** 模型版本更新時需同步修改 `programs.json`

- **Decision:** 每個 agent 使用獨立 git worktree 與分支 `<agent>/<task>`，只由 Lead 合併進 `main`
- **Date:** 2026-12-07
- **Rationale:** 平行工作互不干擾，`main` 永遠可用
- **Alternatives Considered:** 共用單一工作目錄
- **Trade-offs:** 需要管理多個 worktree

- **Decision:** Muse 與 Grok Bot 透過 openab-sb v0.5.0 的 chat room（`relay`）交換訊息，switchboard 架在 Mac mini 上
- **Date:** 2026-12-07
- **Rationale:** 兩個雲端 bot 都只能主動往外連線；chat room 是現成的 store-and-forward 訊息交換，Mac mini 不需開放連入 port；Muse 已有官方實測
- **Alternatives Considered:** 自建訊息佇列服務；用 GitHub issue 留言當訊息通道
- **Trade-offs:** 訊息只存在記憶體（最多 1000 則，重啟清空）；只有共用密碼、沒有個別身分；Grok Bot 能否接入尚未驗證（PLAN 任務 1）

- **Decision:** 聊天室 client（任務 5）與 MCP 橋接服務（任務 7）用 Python 3.13，以 `uv` 管理；HTTP 用 `httpx`，WebSocket 用 `websockets`，外部輸入驗證用 `pydantic` v2；測試用 `pytest`、`pytest-asyncio`、`pytest-cov`（覆蓋率門檻 80%）；lint 與格式化用 `ruff`；套件放 `src/agent_relay_hub/`，測試放 `tests/`
- **Date:** 2026-12-08
- **Rationale:** openab-sb 官方的 southbound 參考 daemon（`examples/muse-daemon/sb_daemon.py`）就是 Python + `websockets`，可直接對照其重連、401 退避與關閉碼處理；`httpx` 同時支援長輪詢的 async 呼叫；`uv` 與 Python 3.13 已在 Mac mini 上
- **Alternatives Considered:** TypeScript（Node + `ws` + `zod`）；Rust（與 openab-sb 同語言，但開發成本較高）
- **Trade-offs:** 需在 Mac mini 上維護 Python 執行環境；橋接服務的 `room_fetch` 長輪詢必須小於 switchboard 的單次工具呼叫逾時（預設 60 s），約定 `wait` ≤ 25 s

- **Decision:** Tailnet 權限採預設拒絕的 posture：擁有者的裝置用 API 標 `custom:human`，`defaultSrcPosture` 為 `posture:human`；Grok Bot（`custom:grokbot`，Tailscale 自動設定）與 Muse（`custom:muse`，擁有者用 API 設定）只能連 Mac mini 的 `tcp:443`；未分類的新裝置沒有權限；Mac mini 以 `hosts` 別名 `relay-switchboard` 指定，不加 tag
- **Date:** 2026-12-08
- **Rationale:** `tailscale status` 顯示兩個 bot 都以擁有者的使用者身分加入、沒有 tag，預設會繼承全部權限；Muse 不帶 `custom:grokbot`，若只照官方 Grok Bot 範例寫，Muse 會被當成人用的裝置；以「沒有 bot 屬性」判定人用裝置，新加入或重新授權的 bot 在屬性設好前會有全權（Reviewer HIGH），所以改用正向標記。擁有者已升級 Premium，可用自訂 posture 屬性
- **Alternatives Considered:** 替兩個 bot 與 Mac mini 加 tag（會移除使用者身分，Mac mini 是日常機器，影響 Taildrop、key 到期與既有規則；bot 重新授權後 tag 是否保留也未知）
- **Trade-offs:** 擁有者每加一台新裝置都要設 `custom:human` 才有權限；Muse 重新登入 connector 會變成新裝置，要重設 `custom:muse` 才連得到 switchboard（期間沒有權限，不是全權）；同一使用者間的 Taildrop 不受 policy 限制；`hosts` 別名綁 IP，Mac mini 換 IP 時要更新 policy

## Technical Constraints

- Python ≥ 3.13；相依版本鎖在 `uv.lock`。
- 橋接服務遵守 openab-sb `docs/SOUTHBOUND-CONTRACT.md`：401 時至多每 5 分鐘重試一次，關閉碼 4002／4003 不重連。

## Deferred Decisions

（尚無）

## Changed Decisions

（尚無）
