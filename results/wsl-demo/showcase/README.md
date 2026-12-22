# 展示畫面與資料來源

下載 [demo.html](demo.html) 的原始檔即可離線觀看。HTML 內含無聲短片和量測紀錄，供真人解說。T 開始定時播放，M 切換手動，方向鍵換頁，R 重播本頁，E 跳到片段最後。

## 第 3 頁 · Windows Terminal 原生視窗錄影

2026 年 12 月 22 日，在獨立的 Windows Terminal 視窗啟動 WSL2。保留原生分頁列、視窗按鈕、Bash 提示符號與程式輸出。影片由腳本自動輸入指令，沒有錄下真人打字或其他桌面內容。

| 影片時間 | 實際執行的指令 | 可核對的結果 |
|---|---|---|
| 0–5 秒 | `ls -d demo.py runtime/ tests/ results/`、`python3 demo.py doctor \| head -n 2` | WSL 核心、systemd 驅動和父層資源限制 |
| 5–10 秒 | `sed -n '98,104p' demo.py` | [Docker 參數](../../../demo.py#L98-L104)，包括網路、唯讀根目錄與共同父層 |
| 10–19 秒 | `python3 demo.py handoff` | 四個隔離容器依序重播既有 AI 產物。[整合者輸出](integrator.log)顯示 19 項測試通過 |
| 19–27 秒 | `python3 demo.py run --policy cache-aware --workload ABAB --cache warm` | A1 和 B2 先執行，A3 和 B4 等待。[完整執行紀錄](abab.json)保留後續決策 |

短片節錄 ABAB 啟動階段。完整工作耗時 174.906 秒，4/4 完成，父層峰值 1672.4 MiB，沒有 OOM 終止或逾時。這是錄影當天的額外執行，未納入正式 24 批。

### 錄製方式

- [drive.py](recording/drive.py) 透過 PTY 將指令送入互動式 Bash，原生終端顯示 Bash 與工作程式的輸出。
- [grab.py](recording/grab.py) 以 Win32 視窗類別和標題鎖定專案視窗，透過 PrintWindow 取得影像，依視窗邊界裁切。
- [record.py](recording/record.py) 每秒擷取 10 幀，共 270 幀。FFmpeg 將影像直接編為無聲 H.264 影片，然後嵌入離線 HTML。
- 這三份檔案是本次錄製的腳本快照，依賴本機錄製工作目錄、Windows、Pillow 和 FFmpeg。重跑專案實驗只需參考[環境指南](../../../docs/WSL_DEMO.md)，不用執行錄影腳本。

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
    "51e47c9d93c1181ef4cf01373c91a35db510f5a80c646434db27fb3a1bdeeb0f"
)
with zipfile.ZipFile(root / "evidence.zip") as archive:
    for i in (3, 5, 6):
        path = f"matrix-20261221-194953-ba11f/R1E{i}/frames.jsonl"
        frames = [json.loads(line) for line in archive.read(path).splitlines()]
        assert json.dumps(frames, separators=(",", ":")).encode() in page
print("Verified")
```
