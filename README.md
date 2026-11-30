# Resource-Aware Multi-Agent Sandbox
**安全隔離、可信快取共享與異質資源感知准入**

虛擬化技術應用導論期末專題。研究證據版本 `c62f9f0`（2026-11-30）。本專題採 Docker/runc 與 Linux cgroup v2，研究隔離 Agent 如何安全協作、重用資源並在有限共同預算下選擇並行度。不是新的容器 runtime，也不是已證明全面防逃逸的系統。

## 研究問題與三項貢獻

1. **Secure multi-agent collaboration**：非特權 UID、私有 workspace、read-only root、network=none、capability 限制、受控 Artifact Broker 與可信唯讀 Cache。真實四角色 Demo 的 Test Writer、Integrator 各 19 tests passed，8 個 artifact hashes 一致；實際跨角色 DAC 測試與受控 runner normal/OOM/timeout 容器清理通過。
2. **Resource-aware adaptive admission**：根據歷史建置峰值乘 1.3 並向上取整至 64 MiB，得到 A=576 MiB、B=1536 MiB；未知類別=2048 MiB。父層 2432 MiB 扣 128 MiB headroom，依 FIFO 與 reservation sum 准入，不改子層 2048 MiB hard cap；實測 AAAA/BBBB/ABAB 最大 worker-interval concurrency 為 4/1/2。
3. **Cache-induced prediction error**：相同 Patch A 在 warm 114/116 hits 與 cold 0/116 hits 的情況下，實際記憶體峰值由約 423 MiB 增至 1183 MiB。原 576 MiB 預留失準；Feedback OFF/ON 均僅 1/4 成功，顯示反應式准入無法救回已派發的任務。

## 架構與邊界

```text
Trusted host
  ├─ Artifact / model broker ── authorized handoff ── private UID workspaces (P5)
  └─ FIFO reservation controller ── parent cgroup v2 ── child cgroups (P4/P6)
                                     └─ trusted seed (read-only)
```

以上是兩條分別驗證的實作路徑；真實 P5 Demo 沒有共同 cgroup-parent。Feedback 監測 memory.current、PSI-some delta、OOM events，85% 高水位暫停、70% 低水位恢復，但沒有觀察到實際 pause/resume 控制收益。cgroup 限制資源，不是逃逸防護。

## 主要實驗結果

### 資源治理與共享：正式 2×2 消融

同 parent 2432 MiB、child 2048 MiB、4 CPU、zero swap，四組各五批、共 80 workers。

| Group | Success | OOM workers | Makespan median (s) | Parent peak median (MiB) |
|---|---:|---:|---:|---:|
| G0 Fixed-4 / Private warm | 10/20 | 10 | 62.33 | 2432 |
| G1 Full-cap / Private warm | 20/20 | 0 | 197.06 | 1180 |
| G2 Fixed-4 / Shared RO | 8/20 | 12 | 60.78 | 2432 |
| G3 Full-cap / Shared RO | 20/20 | 0 | 195.96 | 1163 |

Fixed makespan 包含提早 OOM，不是等工作量加速。Shared 相較 private warm 每批避免約 12.60 MiB 邏輯副本，未呈現大幅額外加速。P2 高壓 replay 600 MiB 為 Fixed 0/6、Admission 6/6；完整 C++ 與 Python 共享對照詳見 P4.2。

### Adaptive admission：固定 warm-cache profile

P6.1 AABB，每組單輪：Fixed-1 194.74 s、Fixed-2 119.83 s、Fixed-4 60.88 s（2/4 success）、Full-cap 194.33 s、Adaptive 156.54 s（4/4，peak concurrency 2）。Adaptive 比 Full-cap 快 19.45%，但輸給 Fixed-2。

P6.2，每格單輪、均 4/4 完成、零 OOM：

| Workload | Fixed-2 (s) | Full-cap (s) | Adaptive (s) | Adaptive peak concurrency |
|---|---:|---:|---:|---:|
| AAAA | 97.71 | 174.06 | 70.94 | 4 |
| BBBB | 141.97 | 215.29 | 215.19 | 1 |
| ABAB | 122.03 | 194.47 | 121.95 | 2 |

AAAA 比 Fixed-2 快 27.4%；BBBB 以時間換取較低 RAM peak（約 49.6%）。未證明普遍優於固定並行。

### Robustness：未知與 cache 失效

P6.3 CCCC 未知工作負載 62/116 hits，fallback 2048 MiB，Feedback OFF/ON 均 4/4 完成但序列化；沒有 pressure-triggered waits。P6.3.1 冷 cache 校準 116 misses、1183 MiB，兩個正式消融各 1/4 成功、3 OOM workers、0 pressure waits；未證明 Feedback 改善可靠性。既有研究不含 P6.4 重複量測，不將 pilots 稱為統計顯著。

## Repository 結構與執行

```text
runtime/       selected executable source, config, unit tests, bounded entry point
fixtures/      small historical workload patches
results/       curated exact summary tables and provenance
experiments/   original raw data, manifests, checkpoints, failures (preserved)
docs/          design, protocol and historical closeouts
scripts/       existing research runners and tooling
analysis/      existing analysis
tests/         existing tests
tools/         existing third-party tooling
```

- [Runtime quick start and prerequisites](runtime/README.md)
- [Selected summary tables](results/README.md)
- [Canonical experiment index](experiments/README.md)
- [Full P4 evaluation](experiments/p431-factorial-final-20261129/REPORT.md)
- [P5 E2E acceptance](experiments/p5-e2e-acceptance-20261130/P5_REPORT.md)
- [P6.1 pilots](experiments/p61-adaptive-20261130/REPORT.md) / [P6.2 workload mix](experiments/p62-generalization-20261130/REPORT.md) / [P6.3 unknown](experiments/p63-feedback-20261130/REPORT.md) / [P6.3.1 cold cache](experiments/p631-recovery-20261130/REPORT.md)

## Research limitations

P5 Demo shared parent integration、通用 Broker 硬化、多檔案原子交付、跨 Runtime escape/VM 提權實測仍未完成；seccomp 啟用不代表完整 policy audit。P6 為單批 pilot，歷史固定 reservation 非線上學習；cache stale profile 可造成 OOM，Feedback 未展示真實 pause/recovery/resume。P4/P6 編譯 Worker 與模型驅動四角色 Demo 不能視為同一實驗。其他 runtime（gVisor、Kata、Firecracker）只做架構比較。原始報告及失敗 checkpoint 不刪除，避免破壞重現。

## References

[AgentCgroup](https://arxiv.org/abs/2602.09345), [Heracles](https://research.google/pubs/heracles-improving-resource-efficiency-at-scale/), [TideSand](https://arxiv.org/abs/2611.31118), [CAID](https://arxiv.org/abs/2603.21489), [Linux cgroup v2](https://docs.kernel.org/admin-guide/cgroup-v2.html), [ccache documentation](https://ccache.dev/manual/latest.html). Paper-inspired engineering and experimental analysis; no claim of reproducing upstream systems.
