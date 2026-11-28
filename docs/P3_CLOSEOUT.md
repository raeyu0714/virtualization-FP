# P3 資源共享：結案索引

**有限範圍結案**。小型 C 程式的 cross-UID/workspace 共享 ccache 機制與 Private Cold/Warm 對照已成立；非完整匹配 5×3 CPU／準備成本研究。

| Group | n | Wall median (ms) | CPU median (ms) | Evidence |
| --- | ---: | ---: | ---: | --- |
| Private Cold | 5 | 177.113 | 33.271 | miss + write |
| Private Warm | 5 | 156.221 | 15.966 | direct hit |
| Shared Hit | 5 | 150.503 | N/A | direct hit |

全部記錄 compile/link/run 成功、p3-ok、相同 object/executable hashes。Private paired rounds 為最新補測；Shared 為前一批保留組。共享準備成本 N/A；不合併早期錯誤的 read-only private 或 Ninja no-op 作正式比較。跨批次 wall time 只作描述性觀察。

- [機制測試報告](../experiments/p3-shared-cache-20261128-r1/REPORT.md)
- [Shared Hit 與舊對照審核](../experiments/p3-formal-followup-20261128/REPORT.md)
- [Shared Hit raw CSV](../experiments/p3-formal-followup-20261128/p3-formal-20261128-193300/results.csv)
- [Private final report](../experiments/p3-private-final-closeout-20261127T195754Z/REPORT.md)
- [Private raw CSV](../experiments/p3-private-final-closeout-20261127T195754Z/results.csv)
- [Private independent audit](../experiments/p3-private-final-closeout-20261127T195754Z/INDEPENDENT_AUDIT.md)

歷史失敗及產物保留。GitHub 檔案路徑重整不改變 raw 內原始 Desktop 路徑。P4 才驗證較大負載、共同資源競爭及端到端淨收益；不重跑已有效 P3。

## 2026-11-29 P4 大型專案補充

[P4.2 三組匹配比較](../experiments/p4-three-new-rounds-20261129/REPORT.md) 各一輪：Cold/Warm/Shared 命中 0/116、116/116、116/116，build wall 39.762/5.027/5.044 s，CPU 150.933/13.862/13.812 s，記憶體取樣峰值 1185.7/56.3/103.3 MiB。共享唯讀 probe/hash 通過，完整測試無失敗（21 skipped）。單輪最佳命中情境；共享不比合理私有熱快取必然快。P3 不重跑，部分命中與並行成本放入 [P4.3](P4_FINAL_PROTOCOL.md)。
