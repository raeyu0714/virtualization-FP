# WSL2 實作展示

在專案根目錄執行。這套入口使用 WSL2 內的 Docker Engine、systemd driver、cgroup v2 及 PSI。需要 Python 3.10+、Git、curl、tar、可使用 Docker 的一般使用者和 WSL interop。Docker daemon 必須和監控程式看得到同一棵 cgroup 樹。管理指令使用 `wsl.exe -d $WSL_DISTRO_NAME -u root --exec` 建立與停止隨機命名的暫時性 slice。編譯和測試使用一般 UID。請先確認主機能提供 4 核心和足夠記憶體，建種階段單獨使用 3072 MiB。

```bash
# 在已下載的專案根目錄執行
PYTHONPATH=runtime/scripts python3 -m unittest discover -s runtime/tests
python3 -m unittest discover -s tests -p test_demo.py
bash runtime/prepare-demo.sh
python3 demo.py doctor
python3 demo.py handoff
python3 demo.py calibrate
python3 demo.py run --policy adaptive --workload ABAB --cache warm
python3 demo.py run --policy cache-aware --workload AAAA --cache cold
python3 -u demo.py matrix > demo-runs/matrix.log 2>&1
```

第一次準備需要連網下載 Debian 映像、套件與 ccache 的 GitHub 封存檔。採用既有 revision `14cda36b68ca5df18f78837e2f0a771009bdbb53`，核對封存檔 SHA-256，再分別反向套用 A 和 B。A 修改局部實作，B 影響共用標頭。基準版本產生的 seed 與空目錄分別供 warm 和 cold 使用，兩者皆唯讀。輸入位於 WSL 的 `~/.cache/vfp/current`，避免把大量編譯 I/O 放在 Windows 掛載點。重新準備會保留舊目錄並切換連結，請重做校準。套件版本可能更新，Docker 映像 ID 與本機雜湊以實際輸出為準。

## 檢查與重播

每次執行的資料夾都會在開頭印出。互動終端顯示即時監控，重新導向時保留摘要並持續寫入 frames.jsonl。以下以單一批次資料夾重播，請將 matrix 路徑換成該次目錄。

```bash
run=$(ls -dt demo-runs/matrix-*/ | head -1)
python3 scripts/verify_demo.py "$run"
python3 demo.py replay "${run}R1E5" --speed 8
python3 demo.py replay "${run}R1E6" --speed 16
```

- `profile.json` 保存校準來源、預留量、期限與輸入雜湊。每次正式批次的前後都比對輸入。執行前已指定的 seed 決定查表鍵，事後命中率只用於驗證。這依賴可信主機，無法預測部分失效。
- `result.json` 保存決策與實際狀態。每批使用新 slice，控制器在派發、等候及回收時輪詢父層。CPU 為相鄰取樣的核心用量，短取樣可有瞬時尖峰。PSI 為 memory.some avg10。peak 取核心 memory.peak，圖表取樣可能漏掉短峰值。並行度計入啟動與清理時間。
- `parent.json` 與各 worker 的 JSON 保存 cgroup 資料。每批另有編譯與測試 log 及可用的 ccache 記錄。OOM kills 計算核心殺死的行程數，同一 worker 可有多筆。單批 run 未全部成功會回傳非零。matrix 保留預期 OOM，最後使用驗證腳本檢查所有批次。
- `handoff` 為 P5 產物重播，角色各自使用獨立容器、私有暫存空間及唯讀輸入。主機依固定清單交付歷史檔案，角色循序執行。此路徑沒有啟用即時模型或自適應排程。P6 排程另以真實 C++ 編譯量測。

## 對照設計

每個 worker 皆有 2048 MiB 硬上限、4 CPU、512 PID、零 swap。父層 2432 MiB、4 CPU、零 swap，保留 128 MiB。容器關閉網路、移除 capabilities、限制取得新權限並使用唯讀根檔案系統。每個 worker 以 Ninja 平行度 4 進行 Release 建置，隨後執行 CTest。平台不適用的項目依 CTest 日誌列為 skipped。

Full-cap 每次預留 2048 MiB，Fixed-2 每個名額記帳 1152 MiB，兩者不採壓力回饋。Adaptive 以相同類別的 warm 數據估算，Cache-aware 加入快取狀態。每種校準各量一次，預留量採峰值乘 1.3 後進位至 64 MiB 的倍數，最高 2048 MiB，未知組合取上限。兩種自適應策略共用 FIFO 與既有壓力遲滯判斷。每批期限取 600 秒和最慢校準耗時六倍的較大值。只在各組相同環境內比較，固定順序與有限樣本不支持普遍效能保證。
