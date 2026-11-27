<div align="center">

# virtualization-FP

### AI Coding Agent 執行沙箱：隔離、效能與相容性評估

**Resource-Aware Multi-Agent Sandbox with Selective Resource Sharing**

![Status](https://img.shields.io/badge/Research-In%20Progress-D97706?style=flat-square) ![Linux](https://img.shields.io/badge/Platform-Linux-334155?style=flat-square) ![Docker](https://img.shields.io/badge/Runtime-Docker%20%2F%20runc-2563EB?style=flat-square) ![cgroups](https://img.shields.io/badge/Resource%20Control-cgroups%20v2-0D9488?style=flat-square)

虛擬化期末專題｜Linux Sandbox · Resource Management · Isolation · Performance

[研究目標](#1-研究背景與目標) · [系統架構](#2-系統架構) · [論文融合](#3-研究方法與論文融合) · [實驗流程](#5-完整實驗設計) · [現有結果](#6-現有研究成果) · [剩餘工作](#8-剩餘工作與驗收)

</div>

> **目前狀態（2026-11-28）**：Sandbox 核心、共同資源限制、資源監控、多種准入策略、唯讀依賴及真實 Agent 協作已有實作或實測證據。正式三環境 Baseline、跨 Sandbox 編譯快取、資源管理的公平比較及完整融合效益仍待完成。本文件包含研究規格與既有成果，不代表所有目標均已驗收。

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

```mermaid
flowchart TB
    subgraph BASE["原始 Docker · Baseline"]
        direction TB
        BQ["相同工作負載"]
        BR["直接提交<br/>Linux default scheduling"]
        BQ --> BR
        BR --> BA["Sandbox A<br/>Private workspace + cache"]
        BR --> BB["Sandbox B<br/>Private workspace + cache"]
        BA --> BC["Docker / runc<br/>共同 cgroup 資源預算"]
        BB --> BC
    end
    subgraph OUR["本研究 · Resource-aware Sandbox"]
        direction TB
        OQ["相同工作負載"]
        OM["Resource Management<br/>Profiling · Admission · Feedback"]
        OQ --> OM
        OM --> OA["Sandbox A<br/>Private workspace"]
        OM --> OB["Sandbox B<br/>Private workspace"]
        OA --> OC["Docker / runc<br/>共同 cgroup 資源預算"]
        OB --> OC
        OS["Trusted Shared Resources<br/>Dependencies · Build cache"] -.-> OA
        OS -.-> OB
    end
    BC --> H["相同 Host CPU / RAM / Storage"]
    OC --> H
    classDef neutral fill:#E2E8F0,stroke:#64748B,color:#0F172A,stroke-width:1.2px;
    classDef control fill:#DBEAFE,stroke:#2563EB,color:#172554,stroke-width:1.8px;
    classDef share fill:#CCFBF1,stroke:#0D9488,color:#134E4A,stroke-width:1.6px;
    classDef host fill:#334155,stroke:#475569,color:#FFFFFF;
    class BQ,BR,BA,BB,BC,OQ,OA,OB,OC neutral;
    class OM control;
    class OS share;
    class H host;
```

兩側保留相同 Docker 原生映像層共享及隔離設定。左側可以有合理的私有快取及固定資源限制；不刻意削弱 Baseline。右側增加的管理與共享機制是我們要驗證的部分。

### 2.2 完整系統架構

```mermaid
flowchart TB
    W["WORKLOADS<br/>Coding agents · CLI · deterministic replay"]
    subgraph CP["01 · Trusted control plane"]
        direction TB
        Q["Execution interface / task queue"]
        S["Resource scheduler<br/>Profile · Admission · Feedback"]
        R["Runtime & isolation policy"]
        M["Telemetry monitor<br/>CPU · Memory · I/O · PSI"]
        Q --> S --> R
        M -->|"Current resource state"| S
    end
    subgraph EP["02 · Isolated execution plane"]
        direction TB
        C["Common parent cgroup v2<br/>CPU · Memory · Swap · PID budget"]
        C --> A["Sandbox A<br/>Private UID / workspace"]
        C --> B["Sandbox B<br/>Private UID / workspace"]
        C --> N["Sandbox N<br/>Private UID / workspace"]
    end
    subgraph SP["03 · Controlled resource plane"]
        direction LR
        D["Read-only<br/>Dependencies"]
        K["Trusted read-only<br/>Compiler cache"]
        X["Artifact broker<br/>Validated exchange"]
        MB["Restricted<br/>Model broker"]
    end
    W --> Q
    R --> C
    C -.->|"Telemetry"| M
    D -.-> A & B & N
    K -.-> A & B & N
    A --> X
    X --> B
    X --> N
    B -.-> MB
    A --> L["Docker / runc · Linux namespaces · seccomp"]
    B --> L
    N --> L
    L --> H["HOST<br/>CPU / RAM / Storage"]
    classDef input fill:#334155,stroke:#64748B,color:#FFFFFF;
    classDef control fill:#DBEAFE,stroke:#2563EB,color:#172554,stroke-width:1.5px;
    classDef runtime fill:#E2E8F0,stroke:#64748B,color:#0F172A;
    classDef sharing fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
    classDef pending fill:#FEF3C7,stroke:#D97706,color:#78350F,stroke-dasharray:5 3;
    class W,H input;
    class Q,S,R,M control;
    class C,A,B,N,L runtime;
    class D,X,MB sharing;
    class K pending;
```

**圖例：** 藍色是管理機制；青綠色是受控共享與服務；灰色是執行隔離層；黃色虛線是目前尚待完成有效重用驗證的共享編譯快取。Feedback 已有實作，但其控制效益仍需驗證。圖示為目標架構而非全部功能已完成的證明。

| 元件 | 職責 | 現有狀態 |
| --- | --- | --- |
| Sandbox Runtime | 啟動、執行、終止、清理容器及設定隔離政策 | 已有實作及成功案例 |
| Isolation Policy | UID、workspace、namespace、唯讀 root、capability、網路限制 | 基礎機制已有，最終安全驗收待完成 |
| Resource Monitor | 父層和子層 cgroup 採樣及事件紀錄 | 已有實作 |
| Scheduler | 固定配額、固定並行、Memory Admission、Feedback | 已有策略，效益待驗證 |
| Sharing Manager | 唯讀依賴、可信快取及權限 | wheelhouse 已有；共享 ccache 待修復 |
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

```mermaid
flowchart LR
    A["AgentCgroup<br/>Resource profiling"]
    H["Heracles<br/>Feedback control"]
    T["TideSand<br/>Performance interference"]
    C["CAID<br/>Isolated delegation"]
    K["ccache / wheelhouse<br/>Reuse primitives"]
    A --> R["Resource<br/>management"]
    H --> R
    T --> R
    C --> I["Isolated collaboration"]
    K --> S["Selective<br/>sharing"]
    R --> F["Integrated<br/>Multi-Agent Sandbox"]
    I --> F
    S --> F
    F --> V["Matched evaluation<br/>vs. original Docker"]
    classDef paper fill:#E0E7FF,stroke:#6366F1,color:#312E81;
    classDef method fill:#DBEAFE,stroke:#2563EB,color:#172554;
    classDef sharing fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
    classDef main fill:#1E3A5F,stroke:#2563EB,color:#FFFFFF,stroke-width:2px;
    class A,H,T,C,K paper;
    class R,I method;
    class S sharing;
    class F,V main;
```

**與原始論文的差異：**

- AgentCgroup 的完整 eBPF controller、細粒度優先權控制等不在目前已驗證範圍內。
- Heracles 原本針對 latency-critical / batch co-location；我們將回饋理念簡化為 Sandbox 工作准入，不宣稱重現其 SLO controller。
- TideSand 的完整 performance-accurate multiplexing 並未重現；我們採用效能干擾與單獨執行基準的評估觀點。相關 fidelity 結論仍待量測。
- CAID 是工作負載與協作設計來源，不是新的虛擬化機制。
- 若要聲稱優於某篇論文的原始系統，須另外執行其原始實作並匹配實驗；現階段的主要比較是 Docker 與我們的簡化整合方法。

## 4. 核心機制

### 4.1 Resource Management

Linux scheduler 仍負責真正的 CPU 排程。上層管理器決定 **何時讓新的 Sandbox 工作進入共同預算**，不是重寫 kernel scheduler。

```mermaid
flowchart TD
    A["Task arrival"] --> Q["Pending queue"]
    Q --> D{"Resource budget<br/>and pressure check"}
    M["Parent cgroup telemetry<br/>memory.current / PSI / events"] --> D
    P["Workload profile<br/>and outstanding reservations"] --> D
    D -->|"Admit"| R["Execute isolated task"]
    D -->|"Insufficient budget"| W["Keep pending"]
    W -->|"New telemetry or release"| D
    R --> F["Result / resource release"]
    F --> Q
    R -.-> M
    classDef input fill:#E2E8F0,stroke:#64748B,color:#0F172A;
    classDef check fill:#DBEAFE,stroke:#2563EB,color:#172554;
    classDef good fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
    classDef wait fill:#FEF3C7,stroke:#D97706,color:#78350F;
    class A,Q,M,P input;
    class D check;
    class R,F good;
    class W wait;
```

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

```mermaid
flowchart TB
    T["Trusted builder<br/>Pinned source + toolchain"]
    T -->|"Populate and verify"| K["Published cache snapshot<br/>Read-only"]
    W["Trusted wheelhouse<br/>Read-only dependencies"]
    K -->|"RO reuse"| A["Sandbox A<br/>UID A · Private workspace"]
    K -->|"RO reuse"| B["Sandbox B<br/>UID B · Private workspace"]
    W --> A & B
    A -->|"Approved export"| H["Artifact broker<br/>Path / type / size / integrity checks"]
    H -->|"Approved import"| B
    A -.->|"Direct private access denied by policy"| B
    classDef trusted fill:#DBEAFE,stroke:#2563EB,color:#172554;
    classDef shared fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
    classDef private fill:#E2E8F0,stroke:#64748B,color:#0F172A;
    classDef pending fill:#FEF3C7,stroke:#D97706,color:#78350F,stroke-dasharray:5 3;
    class T trusted;
    class W,H shared;
    class A,B private;
    class K pending;
```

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

```mermaid
flowchart TD
    P0["P0 · Workload characterization<br/>現有 trace / profile，直接重用"]
    P1["P1 · Sandbox baseline<br/>補 Bubblewrap / Docker 失敗組"]
    P2["P2 · Resource management<br/>公平策略比較與干擾量測"]
    P3["P3 · Resource sharing<br/>跨 Sandbox cache 重用"]
    P4["P4 · Integrated evaluation<br/>2 × 2 matched ablation"]
    P5["P5 · Final validation<br/>Isolation / real-agent compatibility"]
    P0 --> P1
    P1 --> P2
    P1 --> P3
    P2 --> P4
    P3 --> P4
    P4 --> P5
    classDef done fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
    classDef partial fill:#DBEAFE,stroke:#2563EB,color:#172554;
    classDef gap fill:#FEF3C7,stroke:#D97706,color:#78350F;
    classDef final fill:#334155,stroke:#475569,color:#FFFFFF;
    class P0 done;
    class P1,P2,P5 partial;
    class P3 gap;
    class P4 final;
```

P 編號是最新研究流程，保留本機歷史 E1–E6 及其他實驗目錄名稱，不重新命名或因此重跑。P2、P3 可以獨立推進；實際優先順序為 P1 → P3 → P2 → P4 → P5。

| 階段 | 已有證據 | 最小必要補充 | 預期／待驗證結論 |
| --- | --- | --- | --- |
| **P0** 工作負載特性 | 兩套公開資料分析；TraceLab 四操作五輪 | 整理分布與資源指標，重用現有 profile | 操作需求存在差異；不能只靠事件時間推論 CPU 或跨 Agent 競爭 |
| **P1** Sandbox Baseline | Native 35/35；bwrap/Docker fixture 成功 | 修正正式 Benchmark 相容性失敗；僅補缺失組別 | 量化隔離初始化、執行成本與相容性 |
| **P2** 資源管理 | 五種策略、多批 pressure、1–16 worker replay | 匹配共同預算、負載與快取；補 live transition、slowdown | 低壓可能沒有收益；高壓可能減少 OOM 或改善成功吞吐 |
| **P3** 資源共享 | wheelhouse、private cache、共享讀取與既有對照 | 修正跨 UID cache hit、正確性及成本，補必要重複 | 減少重複編譯；可能有 I/O 或準備開銷 |
| **P4** 融合 | 已有候選個別組別及部分 ablation | 同條件完整四組；優先重用有效既有組別 | 評估兩種方法的主效應、交互作用及完整系統收益 |
| **P5** 最終驗收 | 真實四角色、10 passed、8 hash 一致 | 最終版本變動及新信任邊界的回歸驗收 | 維持隔離及開發相容性，無重大回歸 |

### 5.3 P1：底層虛擬化 Baseline

| 組別 | 執行方式 |
| --- | --- |
| B0 | Native（無 Sandbox 的效能參考） |
| B1 | Bubblewrap（輕量 namespace Sandbox） |
| B2 | Docker / runc（主要後續執行環境） |

七種既有操作：Git search、Git add、Git status、search、pytest、build、run。固定輸入、toolchain、依賴、資源配置、快取狀態與計時範圍；每操作五輪有效量測。分開記錄冷啟動／每次指令啟動成本。Native 已有紀錄，匹配時不重跑。隔離能力不同須如實記錄，不假設三種環境有相同安全保證。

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

共享快取的研究價值不是 ccache 本身，而是**原本互相隔離的 Sandbox 能安全重用相同建置結果**。私有熱快取是強對照；不能只對無快取宣稱加速。

### 5.6 P4：最終核心對照與 2 × 2 消融

```mermaid
flowchart TD
    W["Same workload · Same total budget<br/>Same Docker / runc · Same isolation"]
    W --> G0["G0 · Original Docker<br/>Management OFF / Sharing OFF"]
    W --> G1["G1 · Management only<br/>Management ON / Sharing OFF"]
    W --> G2["G2 · Sharing only<br/>Management OFF / Sharing ON"]
    W --> G3["G3 · Integrated sandbox<br/>Management ON / Sharing ON"]
    G0 --> E["Evaluation<br/>Makespan · Throughput · CPU · OOM<br/>Latency · Cache reuse · Correctness"]
    G1 --> E
    G2 --> E
    G3 --> E
    classDef base fill:#E2E8F0,stroke:#64748B,color:#0F172A;
    classDef mgmt fill:#DBEAFE,stroke:#2563EB,color:#172554;
    classDef share fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
    classDef integrated fill:#1E3A5F,stroke:#2563EB,color:#FFFFFF,stroke-width:2px;
    class W,G0,E base;
    class G1 mgmt;
    class G2 share;
    class G3 integrated;
```

| Group | Resource management | Additional sharing |
| --- | --- | --- |
| G0 | Linux Default | OFF：合理私有資源 |
| G1 | P2 選出的策略 | OFF：同 G0 |
| G2 | Linux Default | ON：P3 驗證的共享 |
| G3 | 同 G1 | 同 G2 |

G1 vs G0：管理效益；G2 vs G0：共享效益；G3 vs G1 / G2：各方法的額外效益；**G3 vs G0：完整系統相較原始 Docker 的結果**。

工作負載優先重用現有 memory-intensive mixed、repeated C/C++ build 與包含 build/test/search 的 mixed development pipeline。相同工作分派與到達順序；先採四 worker、至少五輪獨立重複，八 worker 視研究缺口補充。可完全匹配的 P2/P3 組別直接納入。

對於每個「越低越好」指標 Y，可用差中差描述交互作用：**(Y11 − Y10) − (Y01 − Y00)**。同時報告絕對值、相對改善、各輪分布與不確定性，不預設融合必然勝出。

### 5.7 P5：最終相容性與隔離

```mermaid
flowchart TD
    P["Planner · Task decomposition"]
    P --> A["Implementer<br/>Sandbox A"]
    P --> B["Test Writer<br/>Sandbox B"]
    A --> X["Controlled artifact handoff"]
    B --> X
    X --> I["Integrator<br/>Independent sandbox"]
    I --> V["Final tests + artifact verification"]
    classDef role fill:#DBEAFE,stroke:#2563EB,color:#172554;
    classDef share fill:#CCFBF1,stroke:#0D9488,color:#134E4A;
    classDef test fill:#334155,stroke:#475569,color:#FFFFFF;
    class P,A,B,I role;
    class X share;
    class V test;
```

既有四角色 run 已經成功，不重新開發 Agent workflow。僅在最終版本需要驗收變動的管理、共享及隔離機制時，執行最小必要案例。主要效能實驗使用固定 replay，真實模型因推理延遲與輸出隨機性不同，用於相容性證明而非主要 speedup benchmark。

## 6. 現有研究成果

以下為目前分析快照，來源是 2026-11-27 盤點、既有執行報告與 offline analysis CSV。**已驗證的有限範圍結果、描述性結果和待補測結論分開保留。** GitHub 尚未同步全部原始資料；以下不能視為可獨立重現的公開完整數據集。

| 201 | 7,378 | 1,103 | 143 |
| :---: | :---: | :---: | :---: |
| 既有實驗目錄 | 已解析 JSONL 行 | 標準化紀錄 | 統計群組 |

標準化資料來自 35 個實驗來源；JSONL 行可能包含排程事件等，並不等於獨立試驗次數。

### 6.1 公開資料與單 Agent Profile（P0）

TraceLab：743,819 個工具呼叫；741,773 個有效事件間隔。AgentCgroup：227 份資源紀錄，峰值／取樣平均比的中位數約 1.375。這些是特定資料集的觀察，事件間隔不是 CPU 時間，也不能直接推論真實跨 Agent 資源競爭。

TraceLab 固定公開 checkout、每操作五輪（20/20 exit 0）：

| 操作 | Median elapsed | Median peak RSS |
| --- | ---: | ---: |
| Git status | 4.284 ms | 4.94 MiB |
| Python search | 3.478 ms | 2.59 MiB |
| Trace parse | 12.921 ms | 10.57 MiB |
| pytest（指定子集） | 436.032 ms | 31.37 MiB |

該 profile 已可保留；不代表所有真實 Agent 工作負載。

### 6.2 正式 Sandbox Baseline（P1）

| Arm | r2 | r4 | 判讀 |
| --- | ---: | ---: | --- |
| Native | 35/35 | 35/35 | 七操作各五輪 |
| Bubblewrap | 0/5 | 0/5 | Workspace/Git 步驟失敗 |
| Docker | 0/5 | 0/5 | Workspace/Git 步驟失敗 |

早期 fixture 的成功仍有效，但無法取代正式相同操作的三組比較。現在尚不能提出 Native、Bubblewrap、Docker 的完整 speed ranking。

### 6.3 資源管理與擴展性（P2）

低壓混合工作負載既有報告（五輪，Makespan 中位數；匹配條件待核對）：

| Policy | Makespan (s) |
| --- | ---: |
| Sequential | 4.844 |
| Fixed Concurrency | 3.266 |
| Memory Admission | 3.243 |
| Feedback | 4.258 |

Memory Admission 與 Fixed Concurrency 差距約 0.7%，目前沒有證據證明顯著加速；Feedback 在此觀察較慢。

壓力實驗：單任務執行時間中位數，並非整批 Makespan。

| Policy | Pressure (s) | High pressure (s) |
| --- | ---: | ---: |
| Fixed Concurrency | 2.888 | 2.920 |
| Memory Admission | 2.895 | 2.983 |
| Feedback | 3.000 | 2.995 |

每組 20 筆成功任務，記錄共同預算 512 MiB、個別上限 128 MiB；尚需確認其他條件一致，故不支持正式因果排序。Feedback 的即時父層壓力觸發及恢復尚未完整驗證。

Mixed workload scaling（現有 replay）：

| Workers | Successful tasks | Median task time |
| ---: | ---: | ---: |
| 2 | 10/10 | 1.636 s |
| 4 | 20/20 | 1.712 s |
| 8 | 40/40 | 1.874 s |
| 16 | 80/80 | 2.280 s |

另有 1/2/4/8/16 worker × 16/48/96 MiB 的 15 個 feedback 實驗條件、465 筆成功任務。人工 worker working-set 大小不是父層實際 watermark；不同規模資源預算不完全一致。可作描述性擴展結果，不能宣稱優於原始 Docker。

### 6.4 共享與編譯快取（P3）

最新 envfix pilot，每模式一輪，clean build/rebuild：

| Mode | Cold build (s) | Clean warm rebuild (s) | Interpretation |
| --- | ---: | ---: | --- |
| Uncached | 134.28 | 134.04 | 無快取對照 |
| Private cache | 143.70 | 9.97 | 私有快取顯示潛在收益 |
| Shared read-only | 143.54 | 143.57 | 尚未證明有效跨 Sandbox 重用 |

私有快取相對無快取的 warm rebuild 約 13.44× 是單輪觀察，**不是我們共享技術的加速比**。共享模式觀察到 reads/zero writes，但 reads 不等於 hits。輸出 hash 差異、準備成本及跨工作區 key/content 正確性仍需釐清。其他 shared/private 比較已有紀錄，但準備成本不完全對稱，暫不支持共享效益結論。

### 6.5 真實 Agent 與功能性隔離（P5）

- 共同父層 cgroup：一次 run 內 860 個有效 child 樣本確認實際 ancestry。
- CPU、memory、PID、swap 限制及 OOM 機制已有實測。
- Docker、Bubblewrap 基本開發 fixture 已有成功案例。
- ccache repository 完成 configure/build/CTest，53/53 登記測試成功；其中 21 個 suite 自行輸出 skip/unsupported，不可聲稱每個內部檢查均實際執行。
- 兩次不同 run-38 audit 分別記錄最終 6 passed 與 10 passed；不能合併成同一案例。
- formal/parallel-demo 的四角色案例最終獨立測試 10 passed、8 個產物 hash 一致；兩個實質組合工具命令區間重疊約 0.568 秒，不代表特定 pytest 子程序精確重疊。

### 6.6 現階段結論

目前已證明基本執行、隔離控制與真實 Agent 相容性的可行性。**尚未證明完整系統比原始 Docker 更快、共享 ccache 有穩定加速，或 Feedback 能改善高壓效能。** 這正是剩餘實驗的重點，而非重新實作基本 Sandbox。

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
| 1 | P1 正式 Baseline | 三環境相同操作可比較；缺失組五輪量測、失敗紀錄及重現指令 | 已匹配 Native 及 fixture |
| 2 | P3 Shared ccache | 跨 UID/workspace 真正命中、正確建置／測試、唯讀邊界、匹配成本比較 | wheelhouse、私有快取基本機制 |
| 3 | P2 管理策略 | 補匹配策略與 slowdown；如保留 Feedback，取得同 run 的即時高壓／恢復證據，並評估實際收益 | 五種策略的重寫、全部 scaling |
| 4 | P4 2×2 融合 | 四組同條件、有完整成本及正確性數據 | 可匹配的既有對照組 |
| 5 | P5 最終驗收 | 新增信任邊界及最終版本相容、清理、重現、最終統計 | 已驗收且未受變動影響的功能 |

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

目前此 GitHub README 是研究綜覽；本機原始碼、分析檔及實驗紀錄尚未全部同步。以下為目前使用的證據檔案名稱，**不是已上傳的連結**：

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
