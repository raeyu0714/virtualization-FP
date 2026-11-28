# P4.3 最終融合實驗規格（2026-11-29）
 
## 範圍與目前證據

P0–P3 不重跑；P4.1/P4.2 已完成可行性比較。下一步只做完整系統融合與 P5 最終安全/相容性驗收，不開發新 kernel、runtime 或 scheduler。Cache-aware reservation 若需要新演算法，僅列為未來工作，不是本輪必要條件。

- [AgentCgroup v3 §3–4](https://arxiv.org/html/2602.09345v3) 報告 144 個 SWE-rebench 任務、CPU 平均低於 13% 而峰值超過 175%、約 185 MB framework baseline、記憶體峰值 2–4 GB、最高 15.4× peak/average；這不是 compiler-cache hit rate。
- 公開 AgentCgroup repo 在 pin `65442d21fa5980fba76c45e67e5dcf559b8264be` 的 [Dask resources.json](https://github.com/eunomia-bpf/agentcgroup/blob/65442d21fa5980fba76c45e67e5dcf559b8264be/experiments/all_images_haiku/dask__dask-11628/attempt_1/resources.json) 與 [GitHub3 resources.json](https://github.com/eunomia-bpf/agentcgroup/blob/65442d21fa5980fba76c45e67e5dcf559b8264be/experiments/all_images_haiku/sigmavirus24__github3.py-673/attempt_1/resources.json) 記錄 timestamp/epoch、mem_usage、mem_percent、cpu_percent 和摘要，不含 ccache hits/misses；[official replay](https://github.com/eunomia-bpf/agentcgroup/blob/65442d21fa5980fba76c45e67e5dcf559b8264be/agentcg/memcg/multi_tenant_test/trace_replay.py) 重播記憶體分配，雖解析 CPU 欄位但不重播真實 CPU 工作或編譯。不得把 Trace 記憶體、CPU 利用率、LLM KV/prefix cache 或 page cache 當作 compiler-cache hit rate。
- P4.2 真實 C++ build（各一輪）已證明 0% 與 100% 命中端點的資源差異，尚無部分命中的分布或安全預留額度。詳見 [三組報告](../experiments/p4-three-new-rounds-20261129/REPORT.md)。

## 快取條件：先量測，不假定真實命中率

命中率 = 本輪 ccache hits / (hits + misses)，用獨立 `CCACHE_STATSLOG` / `--show-log-stats`，同時報告不可快取呼叫、建置/測試成功。任務數不是 compiler invocation 數。

- 0% / 100% 為現有已量測端點，不必重跑 P4.2。
- 部分命中以約 50% 作為**敏感度測試的規劃參考**（可接受自然產生的其他比例；不是硬性驗收門檻，不是 AgentCgroup 統計）。若既有真實 patch 的實測比例不同，照實報告，不修改工作負載追求數字。
- 使用既有同版本 C++ 專案，固定四份獨立工作區與固定 patch/操作序列：不修改的重建、局部 source 修改、共用 header 修改或其他真實較重建置；先驗證 patch 合法且測試通過。完整重建使用新的 build directory，不用 Ninja no-op 當作 ccache hit。保留相同容器內路徑、compiler、flags、seed provenance。
- 主要四組沿用相同任務、提交順序、前置編譯歷史與可信 seed 生成規則；私有組保留各自合理的已建快取，並非刻意清空 warm cache；共享組只允許讀取經批准的共同快取。記錄前置工作成本、seed/copy bytes、每組實際命中率及差異。若 private 與 shared 都命中，接受無速度優勢的結果。

## 壓力條件：有限父層預算，不需要填滿整台機器

資源壓力與命中率為不同變因。以固定工作負載在相同 child 限制下的單獨執行 peak/timeline 校準；記錄每個任務 CPU time、memory.current 時序與 kernel memory.peak。以高需求重建或多任務時間重疊造成競爭，而不是增加無關 malloc stress。父層預算 B 按固定參考工作負載的無競爭/高預算 pilot 決定，不能為不同策略分別調整；例如以該參考的共同需求峰值 D 選擇約 B=0.8D 的受限情境（設計值，非實測），另保留 B>=D 的參考條件若時間允許。至少確保 B 能容納最大單任務的保守預留；若不可能，先重新定義合理 child cap 並記錄，而不是令所有任務必然 OOM。D 若取個別峰值總和，只是同步峰值的保守代理，不是實際共同峰值。高壓由 live parent memory.current/peak、memory.events、PSI、cpu.stat throttling 與成功率判定，不用主機整體利用率或預設 OOM 當作必要成功條件。所有比較固定 CPU/RAM/swap/PID、隔離與 arrival order。CPU quota 和 build -j 一致。禁止全域 cache drop/host swap 修改；Host MemAvailable >=8 GiB。

## P4.3 核心四組

| Group | Admission | Cache |
| --- | --- | --- |
| G0 | 原始 Docker：直接提交 | 合理私有 cache |
| G1 | 現有 P2 full-cap Admission | 同 G0 |
| G2 | 原始 Docker：直接提交 | 可信 readonly shared cache |
| G3 | 同 G1 | 同 G2 |

先各一輪 pilot；如條件匹配且執行安全，正式每組累計五輪（獨立批次，依預先固定順序輪替）。原始 Docker 並非毫無資源限制；共同父層與 child controls 相同。必要時列合理固定並行（例如序列）為額外強對照，但不阻塞四組 Pilot。現有 full-cap Admission 不會因實際 cache hits 自動增加並行度，故不可將預期 Cache-aware Admission 效果當作本輪結果。不同組若有 OOM/失敗，也保留；不只計算成功任務的速度。量測 batch makespan、成功吞吐、成功率、OOM、queue time、最大實際並行數、CPU/memory/PSI、cache hits/misses、seed/copy cost、測試正確性與快取完整性。報告實際數據，不要求融合一定勝出。

## 下一個 bounded goal

先完成四組 pilot，不在同一輪執行五倍重複或 P5。總時間上限 20 分鐘（最後 3 分鐘整理、清理、提交）；每批含排隊 timeout 180 秒；同一技術問題最多修正兩次；四組各一輪完成立即停止。安全條件違反立即停止，效能不理想或符合條件的 OOM 是結果而非重試理由。若工作量無法在時限內完成，保留可用數據與缺口；不要自行延伸範圍。所有容器使用 project-owned 資源並在 timeout/中斷後驗證清理。

P5 只驗證最終版本跨 workspace/UID、唯讀 cache、資源限制、網路/憑證邊界、授權 artifact 交接、異常清理與既有四角色 demo。功能性測試不等於完整 sandbox escape 防護。完成後直接報告。
