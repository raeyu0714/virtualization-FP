# 展示畫面與資料來源

下載 [demo.html](demo.html) 的原始檔即可離線觀看。HTML 內含無聲短片和量測紀錄，供真人解說。T 開始定時播放，M 切換手動，方向鍵換頁，R 重播本頁，E 跳到片段最後。

## 第 3 頁的畫面為什麼和 Windows Terminal 不同？

1. [terminal.py](terminal.py) 在 WSL2 使用 Python 的 `pty.fork()` 產生虛擬終端。腳本印出提示符號與指令，接著以 Bash 執行，依序列出專案檔案、檢查環境、讀取 Docker 參數、執行四角色交接，再啟動 ABAB 編譯。為了節省畫面空間，環境檢查只顯示前兩行。
2. [capture.cjs](capture.cjs) 將即時標準輸出送到 Edge 的自訂網頁。標題列與字體來自網頁，遇到清屏控制碼會切換到新內容。可見區過長會裁去上方舊行。這是腳本執行與輸出擷取，沒有錄製 Windows 桌面或真人鍵盤操作。
3. Playwright 每秒擷取 5 張，錄製 36 秒，FFmpeg 將前 27 秒編成無聲 H.264 短片，內嵌於 HTML。兩個腳本保留錄製當時的工作目錄與本機 Playwright 依賴假設，僅供查閱。重跑實驗請使用[公開操作指南](../../../docs/WSL_DEMO.md)。

| 短片時段 | 執行項目 | 可交叉核對的內容 |
|---|---|---|
| 約 0–5 秒 | 專案目錄和 `python3 demo.py doctor` | WSL 核心版本與父層 cgroup |
| 約 5–9 秒 | `sed -n '98,104p' demo.py` | [Docker 參數](../../../demo.py#L98-L104) |
| 約 9–18 秒 | `python3 demo.py handoff` | [本次整合者輸出](integrator.log)，19 項測試通過 |
| 約 18–27 秒 | `python3 demo.py run --policy cache-aware --workload ABAB --cache warm` | [本次執行摘要及事件](abab.json)，A1 和 B2 先執行，A3 等候 |

影片只涵蓋 ABAB 啟動階段。完整工作另跑到 172.352 秒，4/4 完成，峰值 1681 MiB，無 OOM 終止。這是為錄影進行的額外執行，未計入 E1–E8 的 24 批正式實驗。

## 第 6、7、9 頁的動態曲線

三頁分別讀取 [evidence.zip](../evidence.zip) 中第一輪 R1E3、R1E5、R1E6 的 `frames.jsonl`。HTML 依時間戳重播觀測值，沒有在觀看者電腦重新啟動 Docker。第 10 頁使用[三輪的摘要](../summary.csv)。

在專案根目錄執行以下程式，可核對內嵌短片的 SHA-256 及三組資料是否與封存紀錄一致。這些檢查確認檔案一致性，無法單獨證明執行環境的真實性。

```python
from pathlib import Path
import base64, hashlib, json, re, zipfile

root = Path("results/wsl-demo")
page = (root / "showcase/demo.html").read_bytes()
video = re.search(rb'src="data:video/mp4;base64,([^"]+)"', page)[1]
assert hashlib.sha256(base64.b64decode(video)).hexdigest() == (
    "7cd44184d71801b009ebc733cd947ab9c7503e1718be7e4fc04df1cdeef3b883"
)
with zipfile.ZipFile(root / "evidence.zip") as archive:
    for i in (3, 5, 6):
        path = f"matrix-20261221-194953-ba11f/R1E{i}/frames.jsonl"
        frames = [json.loads(line) for line in archive.read(path).splitlines()]
        assert json.dumps(frames, separators=(",", ":")).encode() in page
print("Verified")
```
