# 開發說明

## 技術方向

第一版使用 Python Tkinter 製作 Windows 桌面工具。

- 不需要 Web Server。
- 不需要瀏覽器。
- 不需要 CDN 或外部網路資源。
- PDF 輸出使用 ReportLab。

## 本機開發

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## 驗證

```powershell
python scripts/verify_core.py
python -m py_compile main.py src/hierarchy_app/app.py src/hierarchy_app/parser.py src/hierarchy_app/exporters.py scripts/verify_core.py
```

## GitHub 發布注意事項

- 不提交本機輸出檔、設定檔、autosave 或 token 紀錄。
- README 應與目前 UI、PDF 規則和啟動方式一致。
- 若日後打包成 Windows 執行檔，可再新增 PyInstaller 流程。
