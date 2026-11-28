# P2 結案：既有資源管理實驗

**有限範圍結案；後續 matched 高壓 replay 已取得可靠性成果。**

[分析報告](../experiments/p2-existing-analysis-20261127/REPORT.md) · [270 筆任務摘錄](../experiments/p2-existing-analysis-20261127/policy_tasks.csv) · [19 組統計](../experiments/p2-existing-analysis-20261127/policy_summary.csv) · [Feedback 決策](../experiments/p2-existing-analysis-20261127/feedback_decisions.csv)

P2 共 19 組、270 筆選定歷史任務紀錄，每組五輪；全部 exit/cleanup/inspect 為 0。另有 15 個 feedback scaling 條件及四個 mixed scaling 摘要（不能與任務紀錄相加）。四 worker 的六組 pressure/high-pressure 資料有共同父層 2 CPU / 512 MiB / 144 PID 設定紀錄；其他有效限制、來源、到達序與快取等完整原始證據未全部同步。

| Policy | Pressure 任務中位數 | High pressure 任務中位數 |
| --- | ---: | ---: |
| R2 Fixed | 2.888 s | 2.920 s |
| R3 Admission | 2.895 s | 2.983 s |
| R4 Feedback | 3.000 s | 2.995 s |

**負面結果也是研究成果：** 既有觀察不支持 Admission/Feedback 的明顯延遲改善。R3 在此與 R2 接近；R4 額外控制成本未顯示收益。61 個唯一決策中 19 次因 metrics unavailable 暫停、0 次已記錄高壓觸發暫停，不能當作真正壓力恢復驗證。

P4 保留 R3 為研究候選（非勝出者）、R2 為強對照，R4 不納入主要融合組。用匹配 Docker R0 及共同預算、工作順序、cache、隔離條件評估 G0–G3；未有證據的 batch makespan、slowdown、成功吞吐、OOM、準備/CPU 成本於 P4 核對並量測。若 R3 無益，保留負結果。不要為樣本數再跑 P2，也不宣稱完整 R0–R4 公平驗收。

來源是既有 normalized analysis archive，非 Desktop 完整 raw logs；專案擁有者確認原始實驗公平，現有檔案僅能獨立核對上述範圍。原始 manifest 尚未同步的部分不得補值。

## 2026-11-29 補充

[600 MiB 高壓 matched replay](../experiments/p2-high-pressure-600-20261129/SUMMARY.md)：各三輪、每輪兩任務、同 traces/512 MiB child cap/zero swap，Fixed 0/6、6 OOM kills；Admission 6/6、0 OOM kills、makespan median 4.798 s。768 MiB 各一輪均 2/2，Fixed 2.476 s vs Admission 4.835 s。Full-cap reservation 序列化；不代表優於合理 fixed-1。歷史 270 筆與新批次分開，不相加。P4.3 規格見 [protocol](P4_FINAL_PROTOCOL.md)。
