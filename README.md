# Resource-Aware Multi-Agent Sandbox

虛擬化技術應用導論期末專題｜Docker 隔離、唯讀快取共享與資源准入控制

[離線展示](results/wsl-demo/showcase/demo.html) · [畫面來源與驗證](results/wsl-demo/showcase/README.md) · [24 批結果](results/wsl-demo/README.md) · [重現指南](docs/WSL_DEMO.md) · [AI 使用說明](AI_USAGE.md) · [原始研究全文](RESEARCH.md)

四個沙箱共用一台主機。修改同一份 C++ 程式時，暖快取可以重用多數編譯結果，但清空快取後，單一任務的記憶體峰值從 400 MiB 上升到 1270 MiB。原排程器仍同時放行四個任務，導致記憶體不足（OOM）。

**本機冷快取測試中，加入快取狀態後，完成任務數由 1/12 提高到 12/12。** 代價是任務要排隊。暖快取下兩種策略都完成 12/12，並保留四個任務同時執行的能力。

## 如何看展示

1. 從上方「離線展示」下載原始 HTML（GitHub 的 Download raw file），以 Edge 或 Chrome 開啟。影片和量測資料已內嵌，觀看不需要 Docker。
2. 按 **F** 全螢幕，按 **T** 依 4 分 25 秒的講解節奏播放，或用方向鍵換頁。第 11 頁停留供講者收尾。展示頁無旁白。
3. 第 3 頁內嵌 27 秒的 **Windows Terminal 原生視窗錄影**。腳本在互動式 Bash 輸入指令，WSL2 實際啟動 Docker 容器與編譯工作。第 6、7、9 頁則重播第一輪實測曲線。詳細來源見[錄製與驗證紀錄](results/wsl-demo/showcase/README.md)。

## 系統如何運作

| 實驗 | 執行方式 | 驗證內容 |
|---|---|---|
| [歷史 P5](experiments/p5-e2e-acceptance-20261130/P5_REPORT.md) | 模型驅動 Planner、Implementer、Test Writer 和 Integrator | 四角色合作、授權交接及成果驗證。當時沒有共同父層限制 |
| [本機四角色重播](results/wsl-demo/handoff.json) | 重新啟動四個隔離容器，依序交付既有產物，沒有即時呼叫模型 | 共用父層、唯讀寫入檢查、SHA-256 核對、整合者 19 項測試通過 |
| [本機 E1–E8](results/wsl-demo/summary.csv) | 腳本執行真正的 C++ 編譯和 CTest | 比較排程策略對並行度、記憶體、OOM 與完成率的影響 |

兩條本機流程分開啟動，各自建立暫時性的 systemd slice。只有編譯流程使用快取感知排程。

```text
主機
├── 角色交接：授權檔案清單 → 唯讀收件區 → 驗證與整合測試
└── 編譯排程：FIFO 佇列 → 查詢資源預留量 → 准入控制器
                                    ↑
                  cgroup v2 記憶體用量、PSI 與 OOM 回饋

每批父層 4 CPU、2432 MiB、零 swap
└── 每個 Docker 容器最多 4 CPU、2048 MiB、512 PID
    ├── 不開放網路、移除 capabilities、唯讀根檔案系統
    └── 獨立工作區，編譯時掛載唯讀原始碼與唯讀快取
```

### 決定一次放行幾個任務

父層保留 128 MiB，剩餘 **2304 MiB** 可供預留。控制器先以單一容器校準，峰值乘 1.3 後向上取整到 64 MiB 的倍數，最多預留 2048 MiB。未知組合使用上限。預留量只影響啟動時機，不更改容器硬上限。

| 輸入 | 快取命中 | 峰值 | 原策略預留 | Cache-aware 預留 |
|---|---:|---:|---:|---:|
| 暖 A，局部修改 | 115/116 | 399.7 MiB | 576 MiB | 576 MiB |
| 冷 A，局部修改 | 0/116 | 1270.1 MiB | 576 MiB | 1664 MiB |
| 暖 B，共用標頭修改 | 93/116 | 1290.8 MiB | 1728 MiB | 1728 MiB |

[原策略與新策略的查表實作](demo.py#L136-L146)共用壓力回饋與 FIFO 規則。原策略只查暖快取資料，新策略依主機即將掛載的基準快取或空目錄選擇校準值。兩個冷 A 需要預留 3328 MiB，因此後一個必須等待。暖 A 與暖 B 合計剛好 2304 MiB，可以一起放行。

## 主要結果

八組配置各三批，每批四個任務，共 96 個任務，沒有逾時。以下五組使用相同的 AAAA 工作負載。

| 策略 | 快取 | 完成 | OOM 終止行程 | 每批耗時中位數 |
|---|---|---:|---:|---:|
| Adaptive | 冷 | 1/12 | 12 | 28.7 秒 |
| Cache-aware | 冷 | 12/12 | 0 | 470.5 秒 |
| Full-cap | 冷 | 12/12 | 0 | 471.7 秒 |
| Adaptive | 暖 | 12/12 | 0 | 74.2 秒 |
| Cache-aware | 暖 | 12/12 | 0 | 73.5 秒 |

原策略在冷快取下有 11 個任務提早失敗，其中一個任務有兩個行程被終止。短時間反映失敗提早發生。新策略完成全部任務，耗時接近保守策略。暖快取兩組耗時相近。詳見[完整八組結果](results/wsl-demo/README.md)及[逐批 CSV](results/wsl-demo/summary.csv)。

## 快速驗證

在專案根目錄以 Python 3.10 以上版本核對已保存的 24 批紀錄，不必啟動 Docker。下載專案時請保留完整目錄。

```bash
python3 -m zipfile -e results/wsl-demo/evidence.zip demo-runs/archive
run=demo-runs/archive/matrix-20261221-194953-ba11f
python3 scripts/verify_demo.py "$run"
python3 demo.py replay "$run/R1E5" --speed 2
python3 demo.py replay "$run/R1E6" --speed 20
```

在 WSL2 重建實驗前，請先閱讀[環境、權限與資源需求](docs/WSL_DEMO.md)。需要 Docker Engine、systemd、cgroup v2、PSI 和 WSL interop。管理腳本透過 WSL root 建立與停止暫時性 slice。建置需要網路。冷快取的原策略測試會刻意重現容器內的 OOM。

```bash
PYTHONPATH=runtime/scripts python3 -m unittest discover -s runtime/tests
python3 -m unittest discover -s tests -p test_demo.py
bash runtime/prepare-demo.sh
python3 demo.py doctor
python3 demo.py handoff
python3 demo.py calibrate
python3 demo.py run --policy cache-aware --workload ABAB --cache warm
```

完整矩陣使用 `python3 demo.py matrix`。每次執行都另存至 `demo-runs/`，不覆蓋正式證據。

## 原始研究與程式索引

| 路徑 | 內容 |
|---|---|
| [原始研究全文](RESEARCH.md) · [歷史實驗索引](experiments/README.md) | P0–P6 的研究脈絡、原始數據、失敗紀錄、限制與參考資料 |
| [P4 正式 2×2 消融](experiments/p431-factorial-final-20261129/REPORT.md) | 80 個 worker，比較資源治理與唯讀快取共享。共享每批減少約 12.60 MiB 邏輯副本，未觀察到大幅額外加速 |
| [P5 合作驗證](experiments/p5-e2e-acceptance-20261130/P5_REPORT.md) · [P6.3.1 冷快取](experiments/p631-recovery-20261130/REPORT.md) | 既有 Agent 成果與本次改善的問題來源 |
| [runtime](runtime/README.md) · [fixtures](fixtures/README.md) · [歷史結果](results/README.md) | 既有控制器、工作負載補丁、整理過的研究表格 |
| [demo.py](demo.py) · [執行指南](docs/WSL_DEMO.md) · [驗證腳本](scripts/verify_demo.py) | 新入口沿用原壓力判斷與量測函式，另行實作本機排程流程 |

**研究界線**　本機重建工具鏈後重新校準，未與舊機器的數據合併。每組僅三批，快取狀態取自主機掛載設定，尚未測試部分快取失效、任意新工作負載或即時模型並行排程。隔離檢查只涵蓋列出的行為。
