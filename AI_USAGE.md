# AI 使用與驗證

## 實驗中的 AI

[歷史 P5](experiments/p5-e2e-acceptance-20261130/P5_REPORT.md) 記錄模型驅動的 Planner、Core Implementer、Test Writer 和 Integrator。此次 `python3 demo.py handoff` 讀取該次留存的 PLAN.md、Python 模組及測試。主機按角色複製指定檔案，逐一啟動四個 Docker 容器，核對 SHA-256、檢查唯讀掛載，最後在 Integrator 執行 pytest。沒有連線模型、發送提示詞或產生新程式碼。這條路徑驗證既有成果的交接與執行，無法評估模型決策品質或並行協作效能。

P6 與本機 E1–E8 都由腳本驅動編譯、CTest 與排程。記憶體與 OOM 指標取自 Linux cgroup v2，快取紀錄取自 ccache。這些工作代表 coding agent 可能執行的工具操作，沒有 LLM 推論負載。

## 開發中的 AI

使用者提供評分規則、既有研究與本機環境，核准精簡實驗計畫。ChatGPT 協助討論研究問題及展示順序。Codex 協助檢查環境、重建工作負載、實作排程與儀表板、撰寫測試、執行實驗、整理數據與製作展示素材。

## 展示畫面

第 3 頁錄下 Windows Terminal 原生視窗。腳本將指令自動輸入 WSL2 的互動式 Bash，終端顯示實際執行結果。錄製工具每秒擷取該視窗 10 次，產生 27 秒無聲影片。講者自行解說。第 6、7、9 頁用既有實驗的逐幀數據重繪曲線。完整說明見[錄製與驗證紀錄](results/wsl-demo/showcase/README.md)。

## 組員可重查的證據

1. 對照 `profile.json` 和三組獨立校準的 `result.json`，以實際峰值重算預留量。
2. 對照每批 `parent.json` 的 memory_events.oom_kill、worker 記錄、編譯日誌與 CTest 結尾。略過的平台專屬測試不計為通過。
3. 比較 `handoff.json` 和歷史 P5 檔案雜湊，檢查 Integrator 的 pytest 輸出。
4. 檢視影片的倍速、重播與數據範圍標示。自動檢查無法取代組員對結論及繳交內容的確認。
