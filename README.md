<div align="center">

# virtualization-FP

### AI Coding Agent 執行沙箱：隔離、效能與相容性評估

**Resource-Aware Multi-Agent Sandbox with Selective Resource Sharing**

![Status](https://img.shields.io/badge/Research-In%20Progress-D97706?style=flat-square) ![Linux](https://img.shields.io/badge/Platform-Linux-334155?style=flat-square) ![Docker](https://img.shields.io/badge/Runtime-Docker%20%2F%20runc-2563EB?style=flat-square) ![cgroups](https://img.shields.io/badge/Resource%20Control-cgroups%20v2-0D9488?style=flat-square)

虛擬化期末專題｜Linux Sandbox · Resource Management · Isolation · Performance

[研究目標](#1-研究背景與目標) · [系統架構](#2-系統架構) · [論文融合](#3-研究方法與論文融合) · [實驗流程](#5-完整實驗設計) · [現有結果](#6-現有研究成果) · [剩餘工作](#8-剩餘工作與驗收)

</div>

> **目前狀態（2026-11-30）**：P4.3 四組各五輪結果已保存：[最終報告](experiments/p431-factorial-final-20261129/REPORT.md)。固定並行組發生真實 OOM；Admission 組在本工作負載完成所有任務但等待更久。P5 已進行實際四角色與安全抽測，**未通過完整驗收**：test-writer 的角色內測試失敗，實際 workspace 邊界、獨立 parent/child cgroup 與 OOM/timeout 自動清理仍有未測項；所執行 demo 腳本與基準 commit 的等價性無法確認。[P5 報告](experiments/p5-security-acceptance-20261130/P5_REPORT.md)與[獨立稽核](experiments/p5-security-acceptance-20261130/INDEPENDENT-AUDIT.md)列出證據與限制。這些測試不證明可完全防止 sandbox escape。

> **P5 後續（2026-11-30）**：Sandbox、Broker 與 Demo 原始碼已保存；test-writer 的 Broker 交接修正試跑仍因目標私有 workspace 權限失敗，完整四角色流程未通過。其餘安全邊界未測項及證據見 [後續驗收報告](experiments/p5-final-acceptance-20261130/P5_REPORT.md)。

## 1. 研究背景與目標

### 1.1 為什麼需要 Multi-Agent Sandbox？

AI Coding Agent 不只呼叫語言模型，也需要在作業系統中執行 Git、搜尋、編輯、套件安裝、編譯和測試。這些操作的 CPU、記憶體、磁碟需求並不相同。當多個 Agent 在有限硬體上同時工作時，問題不只是「如何隔離」，還有「如何讓隔離後的工作有效利用共同資源」。

| 問題 | 一般獨立容器的情境 | 本研究的處理方式 |
| --- | --- | --- |
| 資源競爭 | 工作同時提交；固定限制不一定適合每個工作 | 共同預算、資源感知准入與回饋式管理 |
| 重複建置 | 獨立工作區可能反覆執行相同編譯或依賴準備 | 可信唯讀依賴與跨 Sandbox 快取重用 |
| 私有資料隔離 | 直接共用 workspace 可能造成修改衝突或越權 | 獨立 UID、工作區及受控成果交換 |
| 效能干擾 | 一個 Agent 的高負載可能拖慢其他工作 | 監控 co-location slowdown、PSI、尾端延遲 |
| 正確性 | 加速若破壞測試或隔離便沒有意義 | 統一工作負載、建置測試、完整性及安全驗收 |

### 1.2 研究目標與範圍

在 **相同 Docker/runc、相同硬體資源預算及相同隔離要求** 下，研究資源管理及選擇性共享是否能改善多 Agent 的工作效率與可靠性。

我們不開發新的 Linux kernel、容器 runtime、LLM 或 Agent 推理框架。研究貢獻是將既有研究中的資源分析、准入、回饋控制及隔離協作概念整合到一個可評估的 Sandbox 系統，再透過實驗找出收益與代價。

**重要區別：** Native、Bubblewrap、Docker 的比較用於了解底層隔離開銷；完整系統的主要對照則是原始 Docker 資源管理，而不是 Native，也不是直接宣稱優於任何論文的原始系統。

## 2. 系統架構

### 2.1 原始 Docker vs. 本研究

![01 / Original Docker vs. our sandbox](docs/figures/01-baseline-comparison.svg)

兩側保留相同 Docker 原生映像層共享及隔離設定。左側可以有合理的私有快取及固定資源限制；不刻意削弱 Baseline。右側增加的管理與共享機制是我們要驗證的部分。

### 2.2 完整系統架構

![02 / System architecture](docs/figures/02-system-architecture.svg)

**圖例：** 藍色是管理機制；青綠色是受控共享與服務；白／灰色是執行隔離層；黃色虛線是受信任發布的共享編譯快取，其小型 C 與大型 C++ 工作負載命中已驗證，並行融合與完整成本仍待評估。Feedback 已有實作，但其控制效益仍需驗證。圖示為目標架構而非全部功能已完成的證明。

| 元件 | 職責 | 現有狀態 |
| --- | --- | --- |
| Sandbox Runtime | 啟動、執行、終止、清理容器及設定隔離政策 | 已有實作及成功案例 |
| Isolation Policy | UID、workspace、namespace、唯讀 root、capability、網路限制 | 基礎機制已有，最終安全驗收待完成 |
| Resource Monitor | 父層和子層 cgroup 採樣及事件紀錄 | 已有實作 |
| Scheduler | 固定配額、固定並行、Memory Admission、Feedback | 已有策略；高壓准入可靠性已驗證，Feedback 效益未證明 |
| Sharing Manager | 唯讀依賴、可信快取及權限 | wheelhouse 已有；共享 ccache 已驗證小型 C 與大型 C++ 命中 |
| Artifact Broker | 經授權的成果發布、驗證與匯入 | 成功案例已有；競態等邊界待測 |
| Model Broker | 受限模型請求，不向容器交付主機憑證 | 已有真實模型案例 |
| Experiment Runner | 固定 workload、重複量測、原始紀錄與比較 | 已累積大量實驗 |

## 3. 研究方法與論文融合

我們採用的是 **paper-inspired integration**，並非聲稱完整重現每篇論文的原始系統。每篇論文應有具體的採用方法、落地元件及驗證方式。

| 研究來源 | 原始研究關注 | 本專題採用的方法 | 驗證階段 |
| --- | --- | --- | --- |
| [AgentCgroup (2026)](https://arxiv.org/abs/2602.09345) | Agent 的 OS 資源特性與細粒度資源控制 | 工具工作負載 profiling、階層式 cgroup、資源感知准入 | P0、P2 |
| [Heracles (ISCA 2015)](https://research.google/pubs/heracles-improving-resource-efficiency-at-scale/) | 共置工作負載的回饋控制與延遲保障 | 採樣即時 memory / PSI、壓力門檻與准入調整 | P2 |
| [TideSand (2026)](https://arxiv.org/abs/2611.31118) | LLM Agent Sandbox 多工與效能量測準確性 | 共同資源預算下的准入與效能干擾量測 | P2 |
| [CAID (2026)](https://arxiv.org/abs/2603.21489) | 集中委派、非同步執行、隔離工作區 | 相同協作模式下的獨立 Sandbox 與受控交接 | P5；P4 固定 workload |
| [ccache](https://ccache.dev/) / wheelhouse | 編譯結果及依賴重用（工具，不是額外論文） | 可信發布、唯讀共享、跨 UID/workspace 重用 | P3、P4 |

![03 / Research method integration](docs/figures/03-paper-integration.svg)

**與原始論文的差異：**

- AgentCgroup 的完整 eBPF controller、細粒度優先權控制等不在目前已驗證範圍內。
- Heracles 原本針對 latency-critical / batch co-location；我們將回饋理念簡化為 Sandbox 工作准入，不宣稱重現其 SLO controller。
- TideSand 的完整 performance-accurate multiplexing 並未重現；我們採用效能干擾與單獨執行基準的評估觀點。相關 fidelity 結論仍待量測。
- CAID 是工作負載與協作設計來源，不是新的虛擬化機制。
- 若要聲稱優於某篇論文的原始系統，須另外執行其原始實作並匹配實驗；現階段的主要比較是 Docker 與我們的簡化整合方法。

## 4. 核心機制

### 4.1 Resource Management

Linux scheduler 仍負責真正的 CPU 排程。上層管理器決定 **何時讓新的 Sandbox 工作進入共同預算**，不是重寫 kernel scheduler。

![04 / Resource-aware admission](docs/figures/04-resource-admission.svg)

| 策略 | 執行規則 |
| --- | --- |
| Linux Default | 直接提交全部工作，由原生 Linux 在共同父層硬限制內管理 |
| Static Quota | 固定個別容器資源配額 |
| Tuned Fixed Concurrency | 固定合理的並行工作上限 |
| Memory Admission | 根據資源需求估計與保留量進行工作准入 |
| Feedback | 在 Admission 基礎上加入即時監控與高低壓門檻 |

Feedback 暫停的是新工作准入，而非聲稱能安全凍結任意正在執行的程序。使用即時 `memory.current` 等訊號；歷史 `memory.peak` 只用於峰值統計。需驗證同一次執行中的高壓 → 停止准入 → 壓力降低 → 恢復准入，而非把 OOM 或人工配置的 working set 當作成功回饋。

### 4.2 Selective Resource Sharing

不共用 Agent 的私有 workspace，而是重用經信任邊界批准的資源。Docker 原生 image layer sharing 在所有組別保留。

![05 / Selective resource sharing](docs/figures/05-selective-sharing.svg)

- Python：可信 wheelhouse 提供離線依賴；保留每個工作區的私有安裝狀態。
- C/C++：可信寫入者準備 ccache snapshot，跨 UID 與工作區讀取；需核對 compiler、flags、路徑與 cache key，驗證真正的 hit/miss，而非以 read count 代替命中。
- 成果交換：以核准的 artifact 路徑、manifest 與完整性驗證交接，不允許直接覆寫其他 workspace。
- 成本：必須記錄共享準備、冷建置、熱建置、CPU、I/O、空間及測試結果；與私有冷／熱快取公平比較。

## 5. 完整實驗設計

### 5.1 Research questions

| ID | 研究問題 |
| --- | --- |
| RQ1 | 不同 Sandbox 的基礎虛擬化成本與相容性有何差異？ |
| RQ2 | AI Coding Agent 的不同開發操作具有什麼資源需求？ |
| RQ3 | 資源感知准入與回饋能否改善受限硬體上的成功吞吐量、干擾或可靠性？ |
| RQ4 | 跨 Sandbox 共享能否減少重複運算，其成本與安全限制為何？ |
| RQ5 | 兩種方法的效益是互補、重疊，還是互相干擾？ |
| RQ6 | 整合後的 Sandbox 是否仍支援正常開發工作與真實多 Agent？ |

### 5.2 研究流程 P0–P5

![06 / Experimental roadmap](docs/figures/06-experiment-roadmap.svg)

P 編號是最新研究流程，保留本機歷史 E1–E6 及其他實驗目錄名稱，不重新命名或因此重跑。P1、P2、P3 已按有限範圍結案；剩餘優先順序為 P4 → P5。P2 未完成的公平端到端指標於 P4 核對與量測。

| 階段 | 已有證據 | 最小必要補充 | 預期／待驗證結論 |
| --- | --- | --- | --- |
| **P0** 工作負載特性 | 227 份 AgentCgroup 資源 Trace、TraceLab 工具呼叫；真實 Trace replay 壓力觀察 | 分析結案 | 資源需求不均與突發；未提供編譯快取命中率 |
| **P1** Sandbox Baseline | v11 三環境各 35 筆 exit 0；v12 Git Search/Add 各 15 筆通過 runner 檢查 | 已結案（有限範圍）；pytest、工具鏈及 I/O 限制保留，不再補測 | 描述 launcher 與短指令成本，非純隔離因果比較 |
| **P2** 資源管理 | 19 組歷史分析；600 MiB matched replay 三輪/組 Fixed 0/6、Admission 6/6 | 有限範圍結案 | 高壓可靠性改善、低壓可能降低並行效率；R4 不納入核心融合 |
| **P3** 資源共享 | 小型 C 跨 UID/workspace 命中與私有冷／熱五輪 | 有限範圍結案 | 可信唯讀共享可行 |
| **P4** 融合 | P4.1 大型 C++ 116/116 命中；P4.2 三組匹配資源比較各一輪 | P4.3 四組共同預算 Pilot → 正式比較 | 端到端效益及交互作用仍待驗證 |
| **P5** 最終驗收 | 真實四角色、10 passed、8 hash 一致 | 最終版本變動及新信任邊界的回歸驗收 | 維持隔離及開發相容性，無重大回歸 |

### 5.3 P1：底層虛擬化 Baseline

| 組別 | 執行方式 |
| --- | --- |
| B0 | Native（無 Sandbox 的效能參考） |
| B1 | Bubblewrap（輕量 namespace Sandbox） |
| B2 | Docker / runc（主要後續執行環境） |

原定七種操作：Git search、Git add、Git status、search、pytest、build、run。v12 已修正 Git Search/Add，各環境五輪正式量測；v11 其餘可用操作保留描述性結果。pytest 版本未匹配，排除公平效能比較；完整工具鏈、快取狀態、I/O 與隔離等差異如實保留。本階段已按有限範圍結案，不再補測。

### 5.4 P2：資源管理及效能干擾

| 組別 | 策略 | 對照意義 |
| --- | --- | --- |
| R0 | 原始 Docker + Linux Default | 主要基準 |
| R1 | Static Quota | 固定配額 |
| R2 | Tuned Fixed Concurrency | 強基準 |
| R3 | Memory Admission | 資源感知准入 |
| R4 | R3 + Feedback | 即時回饋的額外收益 |

先使用既有 4/8 worker 工作負載，核對低壓、高壓、突發混合負載的已有效組別，再補最小匹配矩陣。不重跑全部 1/2/4/8/16 worker scaling。各策略使用相同共同父層預算、相同 swap 設定、相同工作序列，策略本身引入的個別限制要明示。

效能干擾以同條件獨立執行時間為參考：

**Slowdown = T(co-located) / T(isolated)**

同時量測單任務執行時間、排隊延遲、端到端延遲、Makespan、成功吞吐、OOM、CPU/Memory/PSI 與公平性。不得只比較成功任務的時間而忽略失敗。Feedback 若沒有額外效益，選擇較簡單的 Admission，保留負面結果。

### 5.5 P3：跨 Sandbox 資源共享

| 組別 | 快取政策 |
| --- | --- |
| S0 | Uncached，提供成本參考 |
| S1 | 每個 Sandbox 各自使用私有快取（含合理冷／熱情境） |
| S2 | 可信跨 Sandbox 唯讀共享快取 |

先用最小可重現工作驗證：可信 builder 建立 cache → 不同 UID / workspace 的容器實際命中 → 同源建置與測試正確 → 不允許修改共享資料。機制通過後才正式重複量測。固定來源、編譯選項、編譯器、準備條件；區分初次準備與後續重用。

共享快取的研究價值不是 ccache 本身，而是**原本互相隔離的 Sandbox 能受控重用相同建置結果**。私有熱快取是強對照；不能只對無快取宣稱加速。P3 已按小型 C 工作負載結案：S1 冷／熱及 S2 預填共享各五輪；S0 只有歷史不同工作負載觀察，不混入此對照。較大工作負載與準備成本納入 P4 評估，不再重跑已有效 P3 組別。

### 5.6 P4：最終核心對照與 2 × 2 消融

![07 / Integrated ablation study](docs/figures/07-integrated-ablation.svg)

| Group | Resource management | Additional sharing |
| --- | --- | --- |
| G0 | Linux Default | OFF：合理私有資源 |
| G1 | R3 Admission（待 P4 匹配驗證） | OFF：同 G0 |
| G2 | Linux Default | ON：P3 驗證的共享 |
| G3 | 同 G1 | 同 G2 |

G1 vs G0：管理效益；G2 vs G0：共享效益；G3 vs G1 / G2：各方法的額外效益；**G3 vs G0：完整系統相較原始 Docker 的結果**。

P4.3 沿用現有 C++ 專案與四獨立 workspace 的固定 patch/操作序列，先各一輪 Pilot，再每組累計五輪匹配正式實驗。部分命中約 50% 僅作敏感度參考，不預設命中率；AgentCgroup 沒有 compiler-cache hit rate。共同預算依隔離 workload profile 校準，不必填滿 Host。保留合理私有快取歷史與原生 image sharing。詳見 [P4.3 最終規格](docs/P4_FINAL_PROTOCOL.md)。

對於每個「越低越好」指標 Y，可用差中差描述交互作用：**(Y11 − Y10) − (Y01 − Y00)**。同時報告絕對值、相對改善、各輪分布與不確定性，不預設融合必然勝出。

### 5.7 P5：最終相容性與隔離

![08 / Real-agent compatibility](docs/figures/08-agent-validation.svg)

既有四角色 run 已經成功，不重新開發 Agent workflow。僅在最終版本需要驗收變動的管理、共享及隔離機制時，執行最小必要案例。主要效能實驗使用固定 replay，真實模型因推理延遲與輸出隨機性不同，用於相容性證明而非主要 speedup benchmark。

## 6. 現有研究成果

以下為目前分析快照，來源是 2026-11-27 盤點、既有執行報告與 offline analysis CSV。**已驗證的有限範圍結果、描述性結果和待補測結論分開保留。** GitHub 尚未同步全部原始資料；以下不能視為可獨立重現的公開完整數據集。

| 201 | 7,378 | 1,103 | 143 |
| :---: | :---: | :---: | :---: |
| 既有實驗目錄 | 已解析 JSONL 行 | 標準化紀錄 | 統計群組 |

標準化資料來自 35 個實驗來源；JSONL 行可能包含排程事件等，並不等於獨立試驗次數。

### 6.1 公開資料與單 Agent Profile（P0）

[AgentCgroup 227 份修正分析](experiments/agentcgroup-local-analysis-corrected-r1-20261128/REPORT.md) 已同步。論文與代表性公開 resources.json 無可用的 ccache 命中率；官方 replay 重播 memory 而非真實 CPU 編譯工作。

TraceLab：743,819 個工具呼叫；741,773 個有效事件間隔。AgentCgroup：227 份資源紀錄，峰值／取樣平均比的中位數約 1.375。這些是特定資料集的觀察，事件間隔不是 CPU 時間，也不能直接推論真實跨 Agent 資源競爭。

TraceLab 固定公開 checkout、每操作五輪（20/20 exit 0）：

| 操作 | Median elapsed | Median peak RSS |
| --- | ---: | ---: |
| Git status | 4.284 ms | 4.94 MiB |
| Python search | 3.478 ms | 2.59 MiB |
| Trace parse | 12.921 ms | 10.57 MiB |
| pytest（指定子集） | 436.032 ms | 31.37 MiB |

該 profile 已可保留；不代表所有真實 Agent 工作負載。

### 6.2 Sandbox Baseline（P1：有限範圍結案）

歷史 r2/r4 的容器相容性失敗已由 v11 成功執行紀錄取代。v11 三個環境各 35 筆 exit 0（共 105 筆），但 Git Search 實為 init、Git Add 為 no-op，且 Python 版本不一致。v12 修正前兩項。

| 操作 | Native | Bubblewrap | Docker |
| --- | ---: | ---: | ---: |
| Git Search（v12） | 5/5 | 5/5 | 5/5 |
| Git Add（v12） | 5/5 | 5/5 | 5/5 |
| pytest（v12） | 未執行 | 未執行 | 未執行 |

**v12 正式指令執行時間中位數（ms）**

| 操作 | Native | Bubblewrap | Docker |
| --- | ---: | ---: | ---: |
| git_search | 2.155 | 6.235 | 2.231 |
| git_add | 1.850 | 5.821 | 1.913 |

**v12 Launcher 啟動時間中位數（ms）**

| 操作 | Native | Bubblewrap | Docker |
| --- | ---: | ---: | ---: |
| git_search | 22.537 | 21.361 | 107.002 |
| git_add | 19.809 | 20.500 | 106.978 |

每組五輪，排除 Pilot。全部 30 筆正式紀錄通過 runner correctness、cgroup limit readback 與 cleanup checks。Git Add index 驗證完整輸出未逐筆保存；不可將 runner flag 視為獨立重驗。Docker 在目前 launcher 實作中觀察到較高啟動成本，指令本身接近 Native；此非純粹容器初始化成本。v11 的 build、run、git_status 與 file-walk search 僅保留原始描述性數據，pytest 不納入公平比較。I/O 缺失不填零；完整硬 timeout、工具鏈及快取匹配仍有待驗證。

**P1 結案範圍：描述性微基準，而非完整匹配七操作的驗收。** 不再阻塞後續主要研究。

[Baseline 完整報告](FORMAL_SANDBOX_BASELINE_20261127.md) · [v12 修正報告](experiments/formal-v12-comparison-20261128-0142/REPORT.md) · [正式統計 CSV](experiments/formal-v12-comparison-20261128-0142/summary.csv)

### 6.3 資源管理與擴展性（P2：既有分析結案）

從 2026-11-27 normalized archive 重新提取 19 組、270 筆任務（每組五輪），全部 recorded exit / cleanup / inspect 為 0。包括 80 筆先前未整理的低壓策略任務及原 190 筆任務。原始 Desktop JSONL 尚未完整公開，以下是有來源 hash 的分析摘錄，不等同完整公平驗收。

低壓（兩 task／run）：

| 策略 | Task median (s) | 成功 |
| --- | ---: | ---: |
| R0 Linux Default（個別 cap/swap 缺失） | 0.930 | 10/10 |
| R1 Static Quota r2 | 1.633 | 10/10 |
| R2 Fixed | 1.656 | 10/10 |
| R3 Admission | 1.649 | 10/10 |
| R4 Feedback | 1.861 | 10/10 |

R0 不可作公平加速分母；其他 recorded cap/swap 為 128 MB，budget 為 256 MB。四 worker pressure / high pressure 六組各 20/20 exit 0，父層紀錄一致（2 CPU、512 MiB、144 PID）。

| Policy | Pressure median (s) | High pressure median (s) | Pressure P95 (s) | High pressure P95 (s) |
| --- | ---: | ---: | ---: | ---: |
| Fixed | 2.888 | 2.920 | 3.044 | 3.253 |
| Admission | 2.895 | 2.983 | 3.126 | 3.315 |
| Feedback | 3.000 | 2.995 | 3.317 | 3.317 |

![10 / P2 pressure comparison](docs/figures/10-p2-pressure-results.svg)

相對 Fixed，Admission 的任務中位數 +0.25%／+2.14%，Feedback +3.87%／+2.58%。五輪 task 統計，不是 batch makespan 或獨立 20 次 run；未觀察到降低延遲的證據。Core mixed 的 60 筆任務中，Serial / Fixed / Admission / Feedback 中位數為 1.614 / 1.622 / 1.627 / 1.860 s；不將 task time 當 makespan。

Feedback 選定紀錄共有 61 個唯一決策，19 次因 metrics unavailable 暫停，沒有已記錄的高壓觸發暫停；三個有父層記錄的 cohort 中 available child samples 65/65 路徑位於其 parent。採樣 child memory 不是 parent current；這些資料不證明高壓後恢復。

| Mixed workers | Successful tasks | Median task time |
| --- | ---: | ---: |
| 2 | 10/10 | 1.636 s |
| 4 | 20/20 | 1.712 s |
| 8 | 40/40 | 1.874 s |
| 16 | 80/80 | 2.280 s |

另有 15 個 feedback scaling 條件、465 筆成功任務摘要；working-set input 不等於 parent watermark，不同規模預算不可直接推論 slowdown。

**P2 結論：** R3 Admission 作為 P4 的 paper-inspired 候選，R2 Fixed 保留強對照；R4 暫不選入主要融合，因未證明額外收益。P2 歷史分析結案不代表完整 matched R0–R4 驗收；原始設定匹配、isolated control、真正 makespan/throughput、OOM、完整 CPU/PSI 與共享成本留給 P4 同條件驗證。不為增加樣本重跑既有 P2。

[P2 結案](docs/P2_CLOSEOUT.md) · [分析報告](experiments/p2-existing-analysis-20261127/REPORT.md) · [270 筆任務](experiments/p2-existing-analysis-20261127/policy_tasks.csv) · [19 組統計](experiments/p2-existing-analysis-20261127/policy_summary.csv) · [Feedback 決策](experiments/p2-existing-analysis-20261127/feedback_decisions.csv)

### 6.3.1 最新 P2 高壓補充（2026-11-29）

| 父層預算 | Fixed Concurrency | Memory Admission | 重複 |
| --- | --- | --- | --- |
| 768 MiB | 2/2 成功；2.476 s makespan | 2/2 成功；4.835 s makespan | 各一輪 |
| 600 MiB | 0/6 成功；6 OOM kills | 6/6 成功；0 OOM kills；median 4.798 s | 各三輪 |

相同官方 Dask/GitHub3 replay、512 MiB child cap、零 swap。Admission full-cap reservation 在兩個預算下均序列化；高壓能避免此固定並行 2 baseline 的 OOM，未證明優於合理固定並行 1。不是 CPU replay、不是新 kernel。 [高壓原始報告](experiments/p2-high-pressure-600-20261129/SUMMARY.md) · [v13 配對報告](experiments/v13-P2-REPAIRED-ANALYSIS-20261128.md)

### 6.4 共享與編譯快取（P3：有限範圍結案）

目前成功的共享快取由相同 compiler / ccache 環境建立，兩個不同 UID 的 Docker consumer 產生一致的 object hash；後續五輪 Shared Hit 使用不同 host workspace、交替 UID，完成 compile、link、run。唯讀寫入探測被拒；後續報告記錄快取內容完整性檢查。原本 Private Cold/Warm 皆設為 read-only 的測試已被修正批次取代。

| Mode | 有效輪數 | Cache result | Wall median (ms) | Container CPU median (ms) |
| --- | ---: | --- | ---: | ---: |
| Private Cold | 5/5 | Miss + 2 storage writes | 177.113 | 33.271 |
| Private Warm | 5/5 | Direct hit | 156.221 | 15.966 |
| Shared Hit | 5/5 | Direct hit | 150.503 | N/A |

同一小型 C 工作負載；15 筆均記錄 exit 0、p3-ok，且 object/executable hash 一致。Private Cold/Warm 為五輪配對，刪除輸出後重新編譯；Shared Hit 為先前保留批次，未重跑。上述 wall time 包含 Docker 啟動；Private Warm CPU 中位數比 Cold 少約 52.0%。Shared wall time 接近 Private Warm，與 Cold 的差異約 15.0%，但這是跨批次描述性差異，未計入 seed 準備成本，且 Shared CPU 不可用，不能宣稱完整匹配因果加速或共享 CPU 降低 52%。

![09 / P3 measured cache results](docs/figures/09-p3-cache-results.svg)

私有快取每輪 cold 後約 5,900,959 bytes；共享快取保留批次記錄同樣大小且前後一致。此為該測試的目錄大小，不是已量測的多 Agent 整體磁碟節省。舊大型 ccache checkout 的共享讀取未命中、R5 Ninja no-op 與早期錯誤的 read/write 統計均不納入有效熱建置結果。小型 C 不代表大型專案效能；Shared CPU、準備成本及空白 preflight log 為已知限制。

**結論：跨 Sandbox 編譯結果受控重用可行，完整運算與儲存節省仍由 P4 的共同預算與匹配工作負載驗證。**

[P3 機制與初步測試](experiments/p3-shared-cache-20261128-r1/REPORT.md) · [Shared Hit 五輪原始紀錄](experiments/p3-formal-followup-20261128/p3-formal-20261128-193300/results.csv) · [最終 Private Cold/Warm 報告](experiments/p3-private-final-closeout-20261127T195754Z/REPORT.md) · [原始 CSV](experiments/p3-private-final-closeout-20261127T195754Z/results.csv) · [P3 結案總表](docs/P3_CLOSEOUT.md)

### 6.4.1 P4.1–P4.2 大型 C++ 專案

相同 pinned image/source、121 條相同 compile database 命令、/work/build、4 CPU / 4 GiB child memory / zero swap；各一輪完整 build/test。

| 指標 | Private Cold | Private Warm | Shared Readonly |
| --- | ---: | ---: | ---: |
| 本輪 ccache hits/calls | 0/116 | 116/116 | 116/116 |
| Build wall (s) | 39.762 | 5.027 | 5.044 |
| Build CPU (s) | 150.933 | 13.862 | 13.812 |
| Build sampled memory.current max (MiB) | 1185.7 | 56.3 | 103.3 |
| CTest wall (s) | 37.136 | 36.861 | 36.875 |
| 完整輪 wall (s) | 77.363 | 42.453 | 42.733 |

32 項通過、21 項跳過、0 失敗；共享快取寫入拒絕、hash 一致。Shared 對 Cold 的 build wall/CPU/取樣 RAM 最大值降低約 87.3%/90.8%/91.3%；Warm 也達相近效能，收益來自實際命中而非共享本身。私有 seed copy 3,303,889 B、0.0288 s；原始 seed 準備成本不在本輪。單輪最佳命中情境、不代表真實 Agent 命中率、安全 reservation 或並行收益；採樣峰值不是獨立重設的 kernel phase memory.peak。 [P4.2 報告與原始資料](experiments/p4-three-new-rounds-20261129/REPORT.md)

### 6.5 真實 Agent 與功能性隔離（P5）

- 共同父層 cgroup：一次 run 內 860 個有效 child 樣本確認實際 ancestry。
- CPU、memory、PID、swap 限制及 OOM 機制已有實測。
- Docker、Bubblewrap 基本開發 fixture 已有成功案例。
- ccache repository 完成 configure/build/CTest，53/53 登記測試成功；其中 21 個 suite 自行輸出 skip/unsupported，不可聲稱每個內部檢查均實際執行。
- 兩次不同 run-38 audit 分別記錄最終 6 passed 與 10 passed；不能合併成同一案例。
- formal/parallel-demo 的四角色案例最終獨立測試 10 passed、8 個產物 hash 一致；兩個實質組合工具命令區間重疊約 0.568 秒，不代表特定 pytest 子程序精確重疊。

### 6.6 現階段結論

目前已有基本執行、隔離控制、真實 Agent 相容性及小型 C 跨 Sandbox 快取命中的可行性證據。**已取得大型專案最佳命中情境的匹配資源比較，以及高壓 admission 避免 OOM 的有限證據；尚未證明完整系統比原始 Docker 更快、共享快取在部分命中與並行負載下的穩定淨收益，或 Feedback 能改善高壓效能。** 這正是剩餘實驗的重點，而非重新實作基本 Sandbox。

## 7. 評估規範及預期成果

| 指標 | 定義與注意事項 |
| --- | --- |
| Startup overhead | 建立隔離環境與指令啟動的成本，計時邊界固定 |
| Makespan | 從同一批工作提交到全部結束的 wall time |
| Successful throughput | 成功完成工作數 / 批次 wall time；失敗不算成功工作 |
| End-to-end latency | Queue time + execution time |
| P95 / P99 | 尾端延遲；樣本不足要標示，不由少數值過度推論 |
| Slowdown | 共置執行時間 / 匹配獨立執行時間 |
| CPU / memory | CPU time、throttling、current/peak、anon/file memory、OOM、PSI |
| Cache | 確認 hit/miss、reused entries、準備與重用成本、磁碟空間、I/O |
| Correctness | Exit status、建置與測試結果、artifact 完整性、隔離測試 |

控制變因：固定工作負載、來源 commit、image digest、依賴、compiler、CPU/RAM/swap/PID、隔離政策、工作到達順序及快取狀態。每個正式組別至少五輪；以獨立 run 為統計單位，保存失敗、timeout 及 OOM，不把 schedule event 當作額外樣本。

### 預期研究結果（Hypotheses, not measurements）

| 方法 | 預期效益 | 可能代價或反例 |
| --- | --- | --- |
| Admission | 高壓減少 OOM，改善成功吞吐 | 排隊增加；低壓可能沒有收益 |
| Feedback | 突發壓力下改善干擾或尾端延遲 | 控制開銷、訊號延遲或錯誤准入 |
| Shared cache | 減少重複編譯、CPU time 與儲存成本 | 一次準備成本、I/O 競爭、命中不足 |
| Integrated | 同時改善可靠性與重複運算 | 共享可能降低競爭，使 scheduler 額外效益變小 |

最終報告預計產出六類主要圖表：工作負載資源分布、三種 Sandbox 成本、管理策略比較、效能干擾、私有／共享快取成本、完整 2×2 消融。只有量測完成且條件符合，才報告數值改善。

## 8. 剩餘工作與驗收

不再進行全面重跑、Dashboard 或新 Agent framework。已有效的 scoped evidence 原則上不重跑；只有條件不匹配、結果失敗或缺乏關鍵指標時才補測。

| 優先 | 工作 | 完成條件 | 不重做 |
| ---: | --- | --- | --- |
| 已結案 | P1 Baseline | 保留有限範圍描述性基準及已知限制；不宣稱完整公平比較驗收 | 所有 Baseline 補測 |
| 已結案 | P3 Shared ccache | 小型 C 跨 UID/workspace 命中及 cold/warm 對照；完整成本限制留存 | 已有效的 P3 組別 |
| 已結案 | P2 管理策略 | 既有 19 組分析及 600 MiB 高壓三輪/組結果；未證明優於所有固定並行策略 | 已有效 P2 |
| 1 | P4.3 2×2 融合 | P4.1/P4.2 不重跑；四組匹配 pilot，正式重複及實際部分命中、資源競爭、成本 | 不新增 scheduler / runtime |
| 2 | P5 最終驗收 | 新增信任邊界及最終版本相容、清理、重現、最終統計 | 已驗收且未受變動影響的功能 |

[P2 結案與 P4 策略選擇](docs/P2_CLOSEOUT.md)。既有 P2 補測方案保留作歷史規格：[P2 剩餘工作](docs/P2_REMAINING.md)。

### 安全驗收範圍

| 檢查項目 | 預期結果 |
| --- | --- |
| 跨 UID / workspace 私有檔案及程序 | 未授權存取被拒 |
| 可信依賴／cache | 可讀；未授權修改被拒 |
| Artifact import/export | 授權交接成功；路徑 traversal、symlink、特殊檔案、大小及競態等邊界需驗證 |
| 網路／模型憑證 | 預設受限；透過 broker 的允許請求可運作 |
| 資源耗盡 | 資源上限生效，保留拒絕、throttling、OOM 紀錄 |
| Lifecycle | 正常結束、timeout、異常中斷後正確清理本專案資源 |
| Final build/test | 正確完成相同工作負載 |

容器與主機共享 kernel；功能性隔離測試不等於全面防逃逸保證。所有測試只使用專案建立的測試資源，不觸碰主機敏感資料或其他服務。

## 9. 實驗證據與重現性

目前 GitHub 已同步 P1、P3 的選定原始紀錄、P2 的 270 筆 normalized 任務及 19 組統計、報告與部分 runner；P0、P2、P5 的完整本機原始碼與 raw JSONL 仍未全部同步。已上傳證據入口：[實驗索引](experiments/README.md)。以下為舊本機分析證據檔名，**不是已上傳的連結**：

| 證據來源 | 內容 |
| --- | --- |
| EXPERIMENT_INVENTORY.md | 201 個目錄清查、原始檔範圍 |
| EXPERIMENT_GAPS.md | 條件式最小補測 |
| ANALYZED_RESULTS.md | 離線分析成果 |
| REMAINING_EXPERIMENTS.md | 無法由既有資料證明的缺口 |
| analysis/sandbox_baseline.csv | 正式基準及失敗 |
| analysis/e2_profile.csv | 單 Agent profile |
| analysis/scale_profiles.csv | 並行擴展與配置 |
| analysis/pressure_actions.csv | 決策、資源、結果 |
| analysis/sharing_ablation.csv | 共享處理及公平性 |
| analysis/ccache_envfix.csv | 快取分階段紀錄 |

後續建議目錄（非當前 repo 的實際清單）：

```text
virtualization-FP/
├── README.md
├── src/           # Runtime, resource control, isolation, sharing
├── benchmarks/    # Workloads and reproducible runners
├── experiments/   # Configurations and selected raw evidence
├── analysis/      # Analysis scripts, CSV, figures
├── tests/         # Correctness and isolation
└── docs/          # Design, reproduction, research decisions
```

發布時須附 OS/kernel/runtime 版本、硬體、image digest、依賴版本、預算、快取狀態、原始紀錄及重現指令。公開前移除憑證、私人資料及未獲授權的資料集內容；第三方程式碼與資料須遵循各自授權。

## 10. References

### Research papers

1. [AgentCgroup: Understanding and Controlling OS Resources of AI Agents](https://arxiv.org/abs/2602.09345) (2026) · [Code](https://github.com/eunomia-bpf/agentcgroup)
2. [Heracles: Improving Resource Efficiency at Scale](https://research.google/pubs/heracles-improving-resource-efficiency-at-scale/) (ISCA 2015)
3. [TideSand: Performance-Accurate Sandbox Multiplexing for LLM Agents](https://arxiv.org/abs/2611.31118) (2026)
4. [Effective Strategies for Asynchronous Software Engineering Agents](https://arxiv.org/abs/2603.21489) (2026) · [CAID code](https://github.com/JiayiGeng/CAID)

### Workload datasets and implementation tools

- [TraceLab](https://github.com/uw-syfi/TraceLab)
- [Linux cgroup v2 documentation](https://docs.kernel.org/admin-guide/cgroup-v2.html)
- [Docker resource constraints](https://docs.docker.com/engine/containers/resource_constraints/)
- [Bubblewrap](https://github.com/containers/bubblewrap)
- [ccache](https://ccache.dev/)

---

<div align="center">

**The research question is not whether containers can run agents, but whether isolated agents can use shared hardware more efficiently without sacrificing correctness and isolation.**

</div>

- P4 is incomplete; pilot evidence and acceptance limits: see [P4 report](P4_INTEGRATED_EVALUATION_20261128.md) and [independent audit](P4_INDEPENDENT_AUDIT.md). Shared mode is a wheelhouse mount rather than ccache, and management cells have asymmetric dispatch and CPU quotas.

- P4 formal repair stopped incomplete: [pilot failures and limits](P4_FORMAL_REPAIR_STATUS.md); no formal 2×2 result.

- Historical trace-driven bottleneck pilot was incomplete; subsequent matched P2 high-pressure replay completed (see §6.3.1). Do not confuse memory replay with CPU or compiler-cache simulation.
