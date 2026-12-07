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

## Technical Constraints

- 技術棧尚未決定。

## Deferred Decisions

- 程式語言、框架、測試工具：等第一個需求確定後由 Lead 決定並記錄於此。

## Changed Decisions

（尚無）
