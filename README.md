# virtualization-FP

## AI Coding Agent 執行沙箱：隔離、效能與相容性評估

**Multi-Agent Sandbox: Isolation, Performance, Compatibility, and Resource Management**

![Status](https://img.shields.io/badge/status-in%20development-orange) ![Platform](https://img.shields.io/badge/platform-Linux-blue) ![Runtime](https://img.shields.io/badge/runtime-Docker%20%2F%20runc-2496ED) ![Resource%20control](https://img.shields.io/badge/resource%20control-cgroups%20v2-555555)

> 虛擬化技術應用導論｜期末專題  
> 本專題以 **Sandbox 執行基礎設施**為研究主體，AI Coding Agent 是實際使用情境與工作負載，而非研究新的 Agent 推理或協作演算法。

## 1. Project Overview

AI Coding Agent 需要執行搜尋、編輯、套件安裝、編譯與測試等開發指令。當多個 Agent 同時在一台主機執行時，單純建立獨立容器雖能提供隔離，卻不一定能避免資源競爭、重複運算及不必要的依賴複製。

本專題以既有 Linux 虛擬化技術為基礎，建立面向多 Agent 的 Sandbox 管理層，並透過可重現的對照實驗研究：

- **Isolation & Compatibility**：維持程序、檔案、網路與資源隔離，同時支援正常開發操作。
- **Resource Management**：在共同 CPU、記憶體與 PID 預算下，評估固定並行、記憶體感知准入及回饋式控制。
- **Selective Resource Sharing**：保留各 Agent 的私有工作區，透過可信唯讀依賴、編譯快取與受控成果交換減少重複工作。
- **Integrated Evaluation**：量測資源管理與資源共享的個別及聯合效益，並分析其適用條件與限制。

本研究不重新開發容器 runtime 或 Linux kernel，也不預設所有最佳化都能帶來正面結果。主要貢獻是既有研究方法的重現、調整、整合與實證比較。

## 2. System Architecture

下圖是整體目標架構。核心容器、監控、准入與成果交換已有初步實作證據；共享編譯快取及完整動態控制仍在驗證中。

```mermaid
flowchart TB
    U["External workloads<br/>Coding Agents / CLI commands / Trace replay"]
    U --> API["Sandbox execution interface"]
    subgraph CP["Sandbox Manager · Trusted Control Plane"]
        direction TB
        API --> Q["Task queue"]
        Q --> S["Resource scheduler<br/>Default / Static / Admission / Feedback"]
        S --> R["Sandbox runtime & policy manager"]
        M["Resource monitor<br/>CPU / Memory / I/O / PSI / events"] --> S
        P["Sharing & artifact policy"] --> R
        B["Restricted model broker"]
    end
    subgraph DP["Execution Plane · Common resource budget"]
        direction TB
        C["Parent cgroup v2<br/>CPU / memory / swap / PID"]
        C --> A["Sandbox A<br/>Private UID + workspace"]
        C --> D["Sandbox B<br/>Private UID + workspace"]
        C --> E["Sandbox N<br/>Private UID + workspace"]
    end
    R --> C
    C -. "live telemetry" .-> M
    A -. "restricted model requests" .-> B
    D -.-> B
    E -.-> B
    subgraph SH["Controlled Shared Resources"]
        W["Read-only tools & wheelhouse"]
        K["Trusted compiler-cache snapshot"]
        H["Controlled artifact exchange"]
    end
    P --> SH
    W --> A & D & E
    K --> A & D & E
    A & D & E <--> H
    DP --> L["Linux · Docker / runc · namespaces · seccomp · cgroups v2"]
    L --> HW["Host CPU / RAM / Storage"]
    classDef control fill:#dbeafe,stroke:#2563eb,color:#172554;
    classDef sandbox fill:#e2e8f0,stroke:#64748b,color:#0f172a;
    classDef shared fill:#dcfce7,stroke:#16a34a,color:#14532d;
    class API,Q,S,R,M,P,B control;
    class C,A,D,E,L,HW sandbox;
    class W,K,H shared;
```

控制平面負責建立容器、設定資源限制與執行政策；執行平面承載任意一般開發指令或真實 Agent。外部 Agent framework 不應繞過 Sandbox 的資源及隔離政策。容器不持有 Docker socket 或主機模型憑證。

| Component | Responsibility |
| --- | --- |
| Sandbox Runtime | 容器生命週期、命令執行、私有 UID 與 workspace、timeout 清理 |
| Isolation Policy | Namespaces、唯讀 root filesystem、capabilities、seccomp、網路政策 |
| Resource Monitor | 父層及個別 cgroup 的即時 CPU、memory、I/O、PSI 與事件紀錄 |
| Resource Scheduler | 工作佇列、共同預算、固定並行與資源感知准入；評估 feedback |
| Shared Resource Manager | 唯讀依賴、可信編譯快取、共享資源權限 |
| Artifact Exchange | 受控輸出、manifest、完整性及路徑／檔案類型驗證 |
| Model Broker | 為受限容器轉送允許的模型請求，避免直接掛載主機憑證 |
| Experiment Runner | 固定工作負載、策略比較、原始數據及重現設定 |

## 3. Core Mechanisms

### 3.1 Multi-Sandbox Resource Management

一般容器排程由 Linux 管理；本研究在其上加入共同資源預算及工作准入控制，而非重新實作 Linux CPU scheduler。

```mermaid
flowchart TD
    A["New execution request"] --> Q["Pending queue"]
    Q --> D{"Resource admission check"}
    M["Current parent usage + reservations<br/>CPU / memory / PSI"] --> D
    D -->|"Budget available"| R["Start sandbox task"]
    D -->|"Budget insufficient or pressure high"| W["Wait in queue"]
    W -->|"Resource release / new sample"| D
    R --> E["Collect telemetry & result"]
    E --> F["Release reservation"]
    F --> Q
```

| Policy | Description |
| --- | --- |
| Linux Default | 共同父層硬資源限制下，使用原生排程 |
| Static Quota | 固定個別 Sandbox 配額 |
| Fixed Concurrency | 限制同時執行工作數，使用合理調參的對照組 |
| Memory Admission | 根據預算與保留量決定工作能否開始 |
| Feedback | 以即時資源狀態及壓力調整准入，驗證暫停與恢復 |

所有正式策略比較使用相同共同資源預算、隔離及 swap 設定。`memory.peak` 僅用於歷史峰值量測，不用來判斷即時高壓。若 feedback 沒有額外效益，保留負面結果並採用較簡單的策略。

### 3.2 Selective Resource Sharing

共享的是可信且允許重用的資源，不是其他 Agent 的私有 workspace。

```mermaid
flowchart LR
    T["Trusted builder"] -->|"Populate & verify"| C["Published read-only cache"]
    C -->|"Read only"| A["Sandbox A<br/>Private workspace"]
    C -->|"Read only"| B["Sandbox B<br/>Private workspace"]
    W["Read-only wheelhouse"] --> A & B
    A -->|"Approved artifacts"| H["Artifact broker<br/>Validation + manifest"]
    H -->|"Approved import"| B
    A -. "Direct private access denied" .- B
```

- Docker 原生映像層共享在所有對照組中保留。
- Python 依賴採可信 wheelhouse 及離線安裝；C/C++ 使用 ccache 評估跨工作區重用。
- 可信寫入者填入及發布快取；一般 Sandbox 不得修改可信共享快取。
- 每個 Agent 維持獨立工作區，成果交換經過明確政策與驗證。
- 比較冷／熱快取、跨 Sandbox 命中、準備成本、累積重用成本、CPU 時間、磁碟 I/O、空間與建置正確性。

共享 ccache 尚未證明有效跨 Sandbox 加速；此圖描述研究中的目標機制，不代表所有權限邊界或攻擊情境已驗收。

## 4. Research Questions

| ID | Research question |
| --- | --- |
| RQ1 | Native、Bubblewrap、Docker 在隔離、開銷與開發相容性上有何差異？ |
| RQ2 | 多個 Agent 共用有限硬體時，CPU、memory 或 I/O 何者形成瓶頸？ |
| RQ3 | 不同資源管理策略在不同壓力下對吞吐量、延遲、OOM 與公平性有何影響？ |
| RQ4 | 安全的跨 Sandbox 資源共享能減少多少重複工作？代價為何？ |
| RQ5 | 資源管理與共享是互補、互相替代，還是造成新的競爭？ |
| RQ6 | 完整系統是否能支援真實 Agent，同時維持預期的隔離與開發相容性？ |

## 5. Experimental Design

### 5.1 Experiment roadmap

| ID | Experiment | Main comparison / workload | Status |
| --- | --- | --- | --- |
| E0 | Public workload characterization | TraceLab、AgentCgroup traces | 已取得主要資料，分析待補齊 |
| E1 | Sandbox baseline | Native vs. Bubblewrap vs. Docker | 已有 pilot，正式對照待完成 |
| E2 | Single-agent profiling | Git/search、pytest、C/C++ build、dependency install、mixed | 真實工作負載已有，統一 profile 待完成 |
| E3 | Multi-agent contention | 1 / 2 / 4 / 8 / 16 workers，固定總預算 | 已有單策略擴展，公平 baseline 待完成 |
| E4 | Resource management | Default / Static / Fixed / Admission / Feedback | 初步比較已有，高壓驗證及正式矩陣待完成 |
| E5 | Selective sharing | Uncached / Private / Shared，cold / warm | 私有快取初步結果已有，共享命中待驗證 |
| E6 | Integrated evaluation | Resource management × sharing | 正式消融待完成 |
| E7 | Real-agent compatibility | 真實四角色隔離開發、成果交換及獨立測試 | 已有端到端證據，最終版本待驗收 |
| E8 | Isolation & reproducibility | 跨 UID、RO mount、artifact、timeout、重現與清理 | 部分機制已驗證，完整驗收待完成 |

### 5.2 Integrated ablation (2 × 2)

| Group | Resource management | Additional shared resources |
| --- | --- | --- |
| G0 — Baseline | Linux Default | Disabled |
| G1 — Management | Enabled | Disabled |
| G2 — Sharing | Linux Default | Enabled |
| G3 — Integrated | Enabled | Enabled |

```mermaid
flowchart LR
    G0["G0 · Baseline"] -->|"Add management"| G1["G1 · Management"]
    G0 -->|"Add sharing"| G2["G2 · Sharing"]
    G1 -->|"Add sharing"| G3["G3 · Integrated"]
    G2 -->|"Add management"| G3
```

同組工作量、資源預算、隔離政策與到達順序保持一致。比較個別效果與交互作用；不預設 G3 必然勝出。共享準備成本獨立量測，也計入端到端與累積成本。

### 5.3 Workloads and measurements

- **Public traces:** TraceLab、AgentCgroup；區分事件間隔、真實 CPU 時間及實際並行資源需求。
- **Real repositories:** TraceLab、AgentCgroup、Requests、ccache；固定版本、依賴及測試輸入。
- **Replay:** 以固定開發操作測量效能，真實 LLM 協作用於相容性驗證，避免模型隨機性混入主要效能比較。
- **Controlled workloads:** 僅用來驗證資源壓力及控制機制，與真實工作負載結果分開。

| Category | Metrics |
| --- | --- |
| Performance | Startup latency、makespan、successful throughput、P50/P95/P99 latency、slowdown |
| Scheduling | Queue time、maximum waiting、fairness、decision overhead、prediction error（適用時） |
| CPU / memory | CPU time、throttling、memory current/peak、anon/file memory、OOM、PSI |
| I/O & sharing | Read/write bytes、network traffic、cache hit/miss、storage、準備及重用成本 |
| Correctness | Exit status、build/test success、隔離政策測試、artifact 完整性 |

每個正式組別原則上至少五輪，使用固定版本、相同資源邊界及可重現的順序／種子；保存失敗、timeout 和 OOM，避免只分析成功樣本。樣本不足時標示分位數限制。所有量測由原始紀錄計算，不補造缺失數據。

## 6. Security and Compatibility Scope

威脅模型：Sandbox 內的開發程序可能執行不可信指令、嘗試存取其他工作區或消耗過量資源。主機、管理器、容器 runtime 與可信資源發布者屬可信邊界。

| Verification | Expected behavior |
| --- | --- |
| Private workspace / process isolation | 不可直接存取其他 Sandbox 的私有檔案或程序 |
| Shared dependencies and cache | 允許指定讀取，禁止未授權修改 |
| Network | 預設限制；真實模型透過受限 broker |
| Resource exhaustion | 共同父層與個別限制生效，紀錄拒絕、throttling、OOM 等事件 |
| Artifact exchange | 僅允許經核准的成果；驗證 traversal、symlink、特殊檔案、大小及競態邊界 |
| Lifecycle | 正常、timeout 與中斷均清理本專案資源，不影響其他服務 |

測試只使用專案建立的 dummy 資源，不接觸真實主機敏感資料。容器共享主機 kernel；功能性隔離測試不能視為全面的防逃逸或安全認證。

## 7. Preliminary Results

以下為截至 **2026-11-27** 的研究進度快照，來自專案執行報告；此 README 尚未直接重算主機原始資料。Pilot 結果不得視為最終研究結論。

| Item | Reported observation | Limitation |
| --- | --- | --- |
| TraceLab | 743,819 tool calls；741,773 筆有效事件間隔 | 事件間隔不是 CPU 時間，也不能直接推論跨 Agent 資源競爭 |
| AgentCgroup | 227 份 resources.json；peak/sample mean 中位數約 1.375 | 取樣特性及跨檔案比較限制仍需分析 |
| Common cgroup | 一次 run 中 860 個可用 child 樣本位於共同父層下 | 其他正式 run 仍需驗證實際 ancestry 與限制 |
| Real agents | 四角色、兩個實質組合命令區間重疊約 0.568 s、獨立測試 10 passed、8 個產物 hash 一致 | 非精確 pytest 子程序重疊；最終安全與融合效益待驗證 |
| C/C++ compatibility | ccache repository configure / build / CTest 成功；CTest 登記 53/53 passed | 其中 21 個 suite 自行輸出不支援／skip 訊息，不能視為所有檢查皆實際執行 |
| Scaling | 已跑 1/2/4/8/16 worker replay | 主要為 feedback 單策略，規模間預算不同 |

### Resource management pilot

低壓混合工作負載的五輪 makespan 中位數（依執行報告，尚未獨立重算）：

| Policy | Median makespan (s) |
| --- | ---: |
| Fixed Concurrency | 3.266 |
| Memory Admission | 3.243 |
| Feedback | 4.258 |
| Sequential | 4.844 |

此組不足以證明 feedback 優勢。共享模式的標籤與實際掛載尚需核實，因此不作共享效益結論。高壓 feedback 的即時 high → pause → low → resume 尚未完整驗證；歷史 peak 及 OOM 不算成功證據。

### Compiler-cache pilot

修正環境變數傳遞後，各模式一輪 clean rebuild：

| Mode | Rebuild (s) |
| --- | ---: |
| Uncached | 134.04 |
| Private cache | 9.97 |
| Shared read-only | 143.57 |

Private cache 顯示潛在效益；但目前只有單輪，binary hash 差異、共享命中與準備成本仍待核對。**尚不能宣稱跨 Sandbox 共享加速成立。**

## 8. Research Basis

本專題以方法參考及整合為主，完整原始系統重現、程式碼重用與授權狀態應以後續固定版本的實驗紀錄為準。

| Reference | Relevance |
| --- | --- |
| [AgentCgroup](https://github.com/eunomia-bpf/agentcgroup) | Agent 工作負載的資源分析與細粒度管理 |
| [Heracles](https://research.google/pubs/heracles-improving-resource-efficiency-at-scale/) | 回饋式效能隔離及資源控制設計 |
| [TraceLab](https://github.com/uw-syfi/TraceLab) | Agent 工具事件與工作負載分析 |
| [CAID](https://arxiv.org/abs/2603.21489) | 多 Agent 協作情境與獨立工作區參考，非研究主體 |
| [ccache](https://ccache.dev/) | 編譯快取、唯讀重用與快取統計 |
| [Linux cgroup v2](https://docs.kernel.org/admin-guide/cgroup-v2.html) | 共同資源邊界、CPU、memory、I/O 與 PSI 指標 |
| [Docker resource constraints](https://docs.docker.com/engine/containers/resource_constraints/) | 容器資源限制及執行設定 |
| [Bubblewrap](https://github.com/containers/bubblewrap) | 輕量 Linux namespace Sandbox 對照 |

## 9. Development Roadmap

- [ ] E1–E2：統一 Sandbox baseline 與單 Agent resource profile。
- [ ] E3：固定總預算的多 Agent 資源競爭與擴展性比較。
- [ ] E4：完成多策略正式比較及 feedback 機制驗證，選出合適的管理方法。
- [ ] E5：驗證跨 Sandbox 共享快取的正確性、命中及成本。
- [ ] E6：完成資源管理 × 共享的 2×2 消融。
- [ ] E7–E8：最終版本真實 Agent、隔離、重現與清理驗收。
- [ ] 彙整正式結果、統計圖表、重現指令與研究限制。

目前暫停 Dashboard、UI 及 Demo 包裝開發，優先完成實驗。已有四角色真實 Agent 流程保留為 Sandbox 的相容性驗證案例。

## 10. Repository & Reproducibility

此 README 是專題綜覽及實驗規格，不代表本機實作、資料及腳本已同步至此 GitHub Repository。以下為後續建議整理的目錄，非目前已存在的檔案清單。

```text
virtualization-FP/
├── README.md
├── src/           # Sandbox runtime, policies, scheduler, sharing
├── benchmarks/    # Workload definitions and experiment runners
├── experiments/   # Configurations and selected reproducible results
├── analysis/      # Statistics and plots
├── tests/         # Isolation, correctness, integration
└── docs/          # Design, evidence, and reproduction instructions
```

正式發布時須記錄 OS、kernel、Docker/runc 版本、硬體、固定 image digest、repository commit、資源預算、快取狀態及重現指令。公開或提交前，排除模型憑證、私人路徑／資料、未授權原始 trace 及大型暫存檔；第三方程式碼及資料遵循各自授權。

---

**Research focus:** Optimize and evaluate multi-agent sandbox execution under equal resource budgets and explicit isolation policies — not AI task-planning quality or dashboard design.
