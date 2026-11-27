# P2 資源管理：歷史最小補測規格

> 更新：既有 270 筆任務分析已有限範圍結案。見 [P2_CLOSEOUT.md](P2_CLOSEOUT.md)。以下原方案保留作歷史規格；未驗證的公平 batch 指標於 P4 處理，不重新啟動整套 P2。

狀態：已有策略與描述性實驗；正式匹配比較未完成。依 2026-11-27 本機盤點及分析包（非目前 GitHub 原始資料），不將未審閱目錄視為未執行。GitHub 尚缺 P2 原始結果及 runner，正式補測前先在 Desktop 核對既有檔案。

[已同步的歷史分析摘錄](../experiments/p2-existing-analysis-20261127/README.md)：190 筆任務及 scaling 統計，非原始 Desktop logs。

## 可沿用的既有成果

- 共同父層 cgroup、資源監控與准入策略已有實作；不重寫架構。
- 既有 feedback scaling 與 mixed-scale 2/4/8/16 worker 為描述性結果，不作不同策略優劣的證明。
- 從 analysis/pressure_actions.csv 依 experiment/source/record_index 去除展開事件重複列後，四 worker 的 fixed/admission/feedback 各 20 筆成功任務，配置記錄 parent 512 MiB、child 128 MiB。

| Policy | Pressure task median (s) | High pressure task median (s) |
| --- | ---: | ---: |
| Fixed | 2.888 | 2.920 |
| Admission | 2.895 | 2.983 |
| Feedback | 3.000 | 2.995 |

這些是任務時間，不是整批 makespan。歷史資料未建立全部控制條件一致。舊 schedule decision rows 的 parent current 欄位缺失，不能用 peak 或人工 working set 代替。低壓既有 makespan 報告亦未證明 Feedback 有收益。

## 最小補測

1. **先查現有資料。** 核對 formal-parent-pressure-*、core-mixed-real-20261127-*、formal-parent-live-feedback-*、formal-pressure-recovery-r3 的原始 manifest、實際父層 ancestry/limits、arrival、cache、計時邊界及 cleanup。最後一項僅有 bounded release transition 的盤點紀錄；若原始檔已滿足需求則沿用，不重跑。
2. **匹配主要策略。** 保留 R0 原始 Docker/Linux Default（相同共同父層限制）、R1 Static Quota、R2 合理 Fixed Concurrency、R3 Admission、R4 Admission+Feedback。先用既有 mixed workload 的 4 worker、低壓與高壓兩種設定，各 5 輪；只補缺失或不可比的 cell。高壓應有實際 parent-current/PSI 證據；若需要突發測試或 8 worker，僅在能改變結論時補。固定輸入、arrival、image、隔離、cache、共同 CPU/RAM/PID/swap。
3. **干擾與結果。** 沿用或補匹配的單獨執行時間；比較 co-located execution slowdown，另報 queue、end-to-end、makespan、成功吞吐、OOM/失敗、CPU/peak/PSI。不能只看成功任務時間；以獨立 run 為單位。
4. **Feedback 去留。** 若保留 R4，驗證同一次 run 內即時父層 current 高壓 → 暫停新准入 → 壓力降低 → 恢復准入 → 任務完成；不要靠歷史 peak 或 OOM 當作成功。先查已有 recovery-r3。若效益不明顯或機制無法穩定驗證，選 R2/R3 中較可靠策略，保留負結果，不必強求 Feedback 勝出。

## 給執行 Agent 的停止條件

先核對舊 raw，僅補必要組別；每個 pilot 最多重試一次；預先設定單次任務及外層整體 watchdog（依既有 workload 時間設定，建議每批上限 120 秒、整體 30 分鐘）。逾時只清理本次專案容器及 cgroup，保留紀錄，跳過阻塞組別。成功組別不得重跑。若無法建立匹配環境，保留實驗限制而非改寫整個 runner。輸出正式對照、原始紀錄、限制與 P4 策略選擇；達停止條件即停止，不做 P3/P4/P5 或 dashboard。

以上是建議的驗收範圍，不是已執行的 P2 結果。
