# 隱私說明

本程式以本機離線使用為設計前提。

- 不需要網路連線。
- 不需要瀏覽器。
- 不呼叫 AI API。
- 不主動上傳使用者資料。
- 使用者的清單、設定、匯出檔與開發紀錄會保存在本機 `data/` 資料夾。

公開上傳 GitHub 前，請確認不要提交：

- `data/dev-token-log.jsonl`
- `data/app-settings.json`
- `data/lists/autosave-current.json`
- `data/exports/**`
- `tmp/`
- `__pycache__/`

本專案的 `.gitignore` 已預設排除上述本機資料，但仍建議上傳前檢查 `git status --ignored --short`。
