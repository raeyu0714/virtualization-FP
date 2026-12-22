# 快取狀態與准入控制 · 2026-12-21

[離線展示](showcase/demo.html) · [畫面來源](showcase/README.md) · [逐批 CSV](summary.csv) · [校準設定](profile.json) · [四角色重播](handoff.json) · [原始紀錄](evidence.zip) · [重現指令](../../docs/WSL_DEMO.md)

在本機的 12 個冷快取 A 任務中，原策略完成 1 個，Cache-aware 完成 12 個。兩者在暖快取下都完成 12 個。這項改善來自冷快取時改為一次執行一個任務，耗時與保守策略相近。原策略的失敗任務提前結束，不能用較短的批次時間宣稱它更快。

| 組別 | 策略 | 任務 | 快取 | 成功 | OOM 終止行程 | 最高並行 | 每批耗時中位數 |
|---|---|---|---|---:|---:|---:|---:|
| E1 | Full-cap | AAAA | 暖 | 12/12 | 0 | 1 | 250.9 s |
| E2 | Fixed-2 | AAAA | 暖 | 12/12 | 0 | 2 | 127.0 s |
| E3 | Adaptive | AAAA | 暖 | 12/12 | 0 | 4 | 74.2 s |
| E4 | Cache-aware | AAAA | 暖 | 12/12 | 0 | 4 | 73.5 s |
| E5 | Adaptive | AAAA | 冷 | 1/12 | 12 | 4 | 28.7 s |
| E6 | Cache-aware | AAAA | 冷 | 12/12 | 0 | 1 | 470.5 s |
| E7 | Full-cap | AAAA | 冷 | 12/12 | 0 | 1 | 471.7 s |
| E8 | Cache-aware | ABAB | 暖 | 12/12 | 0 | 2 | 164.3 s |

每組三批，每批四個任務。E5 三批依序完成 0、0、1 個任務，核心分別終止 5、4、3 個行程。共 11 個任務因 OOM 失敗，其中一個任務有兩個行程遭終止。全部 24 批均未超過 670 秒期限。暖快取 E3、E4 的時間差很小，未做統計顯著性推論。

## 獨立校準

| 輸入 | ccache 命中 | 子層峰值 | 預留量 |
|---|---:|---:|---:|
| 暖 A | 115/116 | 399.7 MiB | 576 MiB |
| 暖 B | 93/116 | 1290.8 MiB | 1728 MiB |
| 冷 A | 0/116 | 1270.1 MiB | 1664 MiB |

正式環境為 WSL2 Linux 6.18.33.2、Docker systemd driver、cgroup v2、Debian trixie 容器。使用原始 ccache revision 與反向補丁，重建工具鏈和 seed。早期試跑發現直接寫入父層限制會被 systemd 重設，因此捨棄試跑，改用暫時性 systemd slice，重跑校準和角色交接。正式批次啟動子容器時及每次輪詢均檢查限制。歷史實驗的映像與校準數據未混入本表。

## 影片與原始證據

展示頁中的曲線取自第一輪 E3、E5、E6，畫面標示倍速與原始計時。12 月 21 日 19:44 和 21:15 的兩次四角色重播均通過 19 項 pytest。第 4 頁使用 21:15 的整合者輸出。第 3 頁的短片另於 12 月 22 日執行，未計入上述 24 批。容器按角色取得歷史檔案，沒有即時呼叫模型。

在專案根目錄可離線解壓、核對及重播。

```bash
python3 -m zipfile -e results/wsl-demo/evidence.zip demo-runs/archive
run=demo-runs/archive/matrix-20261221-194953-ba11f
python3 scripts/verify_demo.py "$run"
python3 demo.py replay "$run/R1E5" --speed 2
python3 demo.py replay demo-runs/archive/handoff-20261221-211533-c7cde --speed 1
```
