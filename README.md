# Horizontal Hierarchy Map

Windows 桌面版階層文字整理工具。它可以把縮排、符號、樹狀線條或手動輸入的任務文字解析成階層圖，並輸出 TXT、JSON、AI-readable Markdown、文字版 PDF 與階層圖版 PDF。

本專案以本機離線使用為主：不需要瀏覽器、不需要 Web Server、不呼叫 AI API，也不主動上傳使用者資料。所有輸入、匯出檔案與程式設定均儲存於本機 `data/` 資料夾，不會被上傳至 GitHub。

## 功能亮點

- 將階層文字解析成可展開、收合、搜尋、定位的右側階層圖。
- 支援 `|`、`+`、`-`、`├─`、`└─` 等常見樹狀文字格式。
- 支援手動輸入階層，並可把輸入內容同步加入左側文字區。
- 右鍵點選節點可調整階層：`增加階層`、`降低階層`、`手動輸入階層`。
- 針對 `任務規格（SMART）` / `任務規則（SMART）` 進行階層判讀：`明確（S）`、`衡量（M）`、`可行（A）`、`相關（R）`、`時限（T）` 會作為下一層節點。
- 可匯出文字版 PDF 與階層圖版 PDF；階層圖版 PDF 會保留圖形化節點與連線。
- 可輸出 AI-readable Markdown，方便後續交給大型語言模型閱讀。

## 安裝

### 系統需求

- **Windows 11**
- **Python 3.10 或更新版本**

### 安裝依賴

建議建立虛擬環境：

```powershell
# 建立虛擬環境
py -3 -m venv .venv

# 啟動虛擬環境
.\.venv\Scripts\Activate.ps1

# 安裝依賴
pip install -r requirements.txt
```

**不使用虛擬環境的替代方式：**

```powershell
py -3 -m pip install -r requirements.txt
```

### 依賴說明

- **ReportLab** — 用於 PDF 輸出（文字版與階層圖版）；若缺少此套件，執行時會出現 `ModuleNotFoundError: No module named 'reportlab'`
- **Tkinter** — GUI 框架，通常隨 Windows Python 安裝一起提供；若缺少，執行時會出現 `ModuleNotFoundError: No module named 'tkinter'`

## 啟動

### 標準啟動（推薦）

```text
run_windows.bat
```

會開啟命令列視窗與應用程式，方便查看啟動訊息。

### 無主控台啟動

```text
run_windows_silent.vbs
```

直接啟動應用程式，不顯示命令列視窗。適合日常使用。

### 從終端機啟動（開發/除錯）

```powershell
python main.py
```

在 PowerShell 或 CMD 中執行，可即時查看詳細的程式輸出與錯誤訊息。

## 基本流程

1. 將階層文字貼到左側文字區，或使用「匯入」功能載入 TXT / JSON / AI-readable Markdown。
2. 點選「解析並生成階層圖」產生右側階層圖。
3. 在右側階層圖中搜尋、展開、收合或右鍵調整節點階層。
4. 使用匯出功能產生 TXT、JSON、Markdown 或 PDF。

範例文字可參考：

```text
samples/demo-task-tree.txt
```

## 匯出資料位置

所有輸出檔案（TXT、JSON、Markdown、PDF）預設儲存在：

```text
data/exports/
```

各格式按子資料夾整理：

- `data/exports/txt/` — TXT 文字檔
- `data/exports/json/` — JSON 備份檔
- `data/exports/ai-readable/` — AI-readable Markdown 文件
- `data/exports/pdf/` — PDF 檔案（文字版與階層圖版）

執行程式後請直接進入此資料夾查看結果。

## 本機資料與隱私

下列檔案與資料夾**不應提交到 GitHub**（已包含在 `.gitignore` 中）：

### 使用者資料與輸出

- `data/dev-token-log.jsonl` — 開發用 token 紀錄
- `data/exports/**` — 使用者輸出的檔案（TXT、JSON、Markdown、PDF）
- `data/lists/autosave-current.json` — 自動儲存的工作階段

### Python 環境與快取

- `tmp/` — 暫存檔案
- `__pycache__/` — Python 位元組碼快取
- `.venv/` — 虛擬環境

### 應用程式設定

- `data/app-settings.json` — 本機應用程式設定（視窗尺寸、預設值等）

### 上傳前驗證

公開發布前，請執行以下命令檢查未被追蹤的檔案：

```powershell
git status --ignored --short
```

若有非預期的檔案出現，請檢視 `.gitignore` 並確認未誤提交本機資料。

**本公開 repository 不包含使用者輸出資料、本機設定檔與開發紀錄。**

## PDF 輸出規則

### 文字版 PDF

文字版 PDF 會沿用 TXT 匯出的階層文字格式，加上標題與時間戳記。

### 階層圖版 PDF

階層圖版 PDF 目前支援以下配置：

**紙張與方向：**

- 紙張：A4、B4
- 方向：直式、橫式
- 預設：B4 橫式
- 邊界：上下左右 2 cm

**標題與頁碼：**

- 標題：第一頁上方置中，18 級粗體
- 標題預設格式：`階層圖 YYYY-MM-DD_HH-MM-SS`
- 第二頁之後不重複顯示標題
- 每頁顯示頁碼

**字體與排版：**

- 主要字體：Times New Roman；中文字以系統 CJK 字體繪製
- L1、L2：直式書寫
- L3：不換行
- L4：盡量不換行；若真的放不下才換行，`（SMART）` 可獨立成行
- L5：允許換行
- L5 字體為 12 級；沒有 L5 子節點的 L4 也使用 12 級
- 其他 PDF 節點字體最低維持 13 級

**版面配置：**

- 框與框的左右間距至少 0.8 cm
- 子層級節點不得排到父層級左側

**頁面自適應：**

若 A4 或 B4 版面仍放不下內容，匯出器會以加寬節點、換行與分頁策略處理，而不是壓縮文字。

## 專案結構

```text
main.py                         程式入口
run_windows.bat                 Windows 啟動器
run_windows_silent.vbs          無主控台啟動器
requirements.txt                Python 依賴

src/hierarchy_app/              應用程式原始碼
  app.py                        GUI 應用程式與互動邏輯
  parser.py                     階層文字解析器
  exporters.py                  TXT、JSON、Markdown、PDF 匯出器
  models.py                     資料模型
  importers.py                  TXT、JSON、Markdown 匯入器
  storage.py                    清單檔案儲存管理
  settings.py                   應用程式設定管理
  search.py                     節點搜尋功能
  performance.py                效能監測與記憶體限制
  time_utils.py                 時間格式化工具

scripts/verify_core.py          核心驗證腳本

samples/                        公開範例資料
docs/                           使用、隱私與開發說明
data/                           本機資料與匯出資料夾
  app-settings.json             應用程式設定（不提交）
  dev-token-log.jsonl           開發紀錄（不提交）
  lists/                        使用者清單檔案
  exports/                      匯出檔案資料夾
    txt/                        TXT 匯出
    json/                       JSON 匯出
    ai-readable/                Markdown 匯出
    pdf/                        PDF 匯出
```

`data/` 內的使用者資料、設定、輸出檔與開發 token 紀錄預設不提交到 Git。公開 GitHub 前仍建議再次確認 `git status --ignored --short`。

## 驗證

修改程式後，可執行以下命令進行語法檢查與核心功能驗證：

```powershell
# 執行核心功能驗證腳本
python scripts/verify_core.py

# 檢查所有主要模組的語法
python -m py_compile main.py src/hierarchy_app/app.py src/hierarchy_app/parser.py src/hierarchy_app/exporters.py scripts/verify_core.py
```

若未出現錯誤訊息，表示基本語法與邏輯檢查已通過。

驗證腳本會檢查：

- 階層文字解析邏輯（中性與 SMART 識別）
- 手動輸入行與階層轉換
- PDF 頁面大小與字體設定
- PDF 版面配置與間距規則
- 長文本換行與分頁行為
- 匯出與匯入的往返一致性
- 大型資料集（4000+ 節點）的處理能力

## GitHub 上傳前檢查

公開發布前，請執行以下確認清單：

1. ✅ 執行驗證腳本，確保無語法與邏輯錯誤
2. ✅ 執行 `git status --ignored --short`，確認未誤提交本機資料
3. ✅ 確認 README.md 中的 PDF 規則與實際程式代碼一致
4. ✅ 確認 `.gitignore` 已正確排除：
   - `data/dev-token-log.jsonl`
   - `data/exports/**` 的實際輸出檔
   - `data/lists/autosave-current.json`
   - `tmp/`、`__pycache__/`、`.venv/`

## License

MIT License. See [LICENSE](LICENSE).

---

# Horizontal Hierarchy Map (English)

A Windows desktop tool for organizing hierarchical text. It parses indentation, symbols, tree-like text, or manually entered task text into a hierarchical diagram, and exports to TXT, JSON, AI-readable Markdown, text-based PDF, and diagram-based PDF.

This project is designed for local offline use: no browser, no Web Server, no AI API calls, and no automatic user data uploads. All input, exported files, and program settings are stored in the local `data/` folder and are not uploaded to GitHub.

## Key Features

- Parse hierarchical text into an expandable, collapsible, searchable, and navigable right-side hierarchy diagram.
- Support common tree-like text formats including `|`, `+`, `-`, `├─`, `└─`.
- Support manual layer input with synchronization to the left text area.
- Right-click nodes to adjust hierarchy: `Increase Level`, `Decrease Level`, `Manual Level Input`.
- Auto-detect `Task Specification (SMART)` / `Task Rules (SMART)` patterns: `Specific (S)`, `Measurable (M)`, `Achievable (A)`, `Relevant (R)`, `Time-bound (T)` become child nodes.
- Export to text-based PDF and diagram-based PDF with preserved graphical nodes and connection lines.
- Export to AI-readable Markdown for easy integration with large language models.

## Installation

### System Requirements

- **Windows 11**
- **Python 3.10 or later**

### Install Dependencies

Recommended: Create a virtual environment:

```powershell
# Create virtual environment
py -3 -m venv .venv

# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Install dependencies
pip install -r requirements.txt
```

**Alternative: Without virtual environment:**

```powershell
py -3 -m pip install -r requirements.txt
```

### Dependency Notes

- **ReportLab** — Required for PDF export (text and diagram versions); missing this package will raise `ModuleNotFoundError: No module named 'reportlab'` at runtime.
- **Tkinter** — GUI framework, typically included with Windows Python; if missing, will raise `ModuleNotFoundError: No module named 'tkinter'` at runtime.

## Launching

### Standard Launch (Recommended)

```text
run_windows.bat
```

Opens a command-line window along with the application for easy monitoring of startup messages.

### Silent Launch (No Console)

```text
run_windows_silent.vbs
```

Launches the application without displaying a console window. Suitable for daily use.

### Launch from Terminal (Development/Debugging)

```powershell
python main.py
```

Run in PowerShell or CMD to view detailed program output and error messages in real time.

## Basic Workflow

1. Paste hierarchical text into the left text area, or use the Import function to load TXT / JSON / AI-readable Markdown files.
2. Click `Parse and Generate Hierarchy Diagram` to create the right-side hierarchy diagram.
3. Search, expand, collapse, or right-click nodes in the right diagram to adjust their hierarchy.
4. Use the Export function to generate TXT, JSON, Markdown, or PDF files.

Sample text can be found at:

```text
samples/demo-task-tree.txt
```

## Export File Location

All output files (TXT, JSON, Markdown, PDF) are stored by default in:

```text
data/exports/
```

Files are organized by format in subfolders:

- `data/exports/txt/` — TXT text files
- `data/exports/json/` — JSON backup files
- `data/exports/ai-readable/` — AI-readable Markdown documents
- `data/exports/pdf/` — PDF files (text and diagram versions)

After running the program, you can navigate directly to this folder to view your results.

## Local Data and Privacy

The following files and folders **should not be committed to GitHub** (already included in `.gitignore`):

### User Data and Exports

- `data/dev-token-log.jsonl` — Development token log
- `data/exports/**` — User-exported files (TXT, JSON, Markdown, PDF)
- `data/lists/autosave-current.json` — Auto-saved session data

### Python Environment and Cache

- `tmp/` — Temporary files
- `__pycache__/` — Python bytecode cache
- `.venv/` — Virtual environment

### Application Settings

- `data/app-settings.json` — Local application settings (window size, defaults, etc.)

### Pre-Upload Verification

Before public release, run the following command to check for untracked files:

```powershell
git status --ignored --short
```

If any unexpected files appear, review `.gitignore` and ensure local data is not accidentally committed.

**This public repository does not include user export data, local settings files, or development logs.**

## PDF Export Rules

### Text-Based PDF

Text-based PDF follows the same hierarchical text format as TXT export, with added title and timestamp.

### Diagram-Based PDF

Diagram-based PDF supports the following configurations:

**Paper and Orientation:**

- Paper sizes: A4, B4
- Orientation: Portrait, Landscape
- Default: B4 Landscape
- Margins: 2 cm on all sides

**Title and Page Numbers:**

- Title: Centered at the top of the first page, 18 pt bold
- Default title format: `Hierarchy Diagram YYYY-MM-DD_HH-MM-SS`
- Title does not repeat on pages after the first page
- Page numbers displayed on every page

**Fonts and Typography:**

- Primary font: Times New Roman; CJK characters use system CJK font
- L1, L2: Vertical writing
- L3: No wrapping
- L4: Avoid wrapping when possible; wrap only if necessary, with `（SMART）` allowed on its own line
- L5: Wrapping allowed
- L5 font size: 12 pt; L4 leaf nodes also use 12 pt; other PDF node text maintains minimum 13 pt
- Horizontal gap between boxes: at least 0.8 cm
- Child nodes cannot be positioned to the left of parent nodes

**Page Adaptation:**

If A4 or B4 layout cannot accommodate all content, the exporter uses node widening, wrapping, and pagination strategies instead of text compression.

## Project Structure

```text
main.py                         Program entry point
run_windows.bat                 Windows launcher
run_windows_silent.vbs          Silent launcher (no console)
requirements.txt                Python dependencies

src/hierarchy_app/              Application source code
  app.py                        GUI application and interaction logic
  parser.py                     Hierarchy text parser
  exporters.py                  TXT, JSON, Markdown, PDF exporters
  models.py                     Data models
  importers.py                  TXT, JSON, Markdown importers
  storage.py                    List file storage management
  settings.py                   Application settings management
  search.py                     Node search functionality
  performance.py                Performance monitoring and memory limits
  time_utils.py                 Time formatting utilities

scripts/verify_core.py          Core verification script

samples/                        Public sample data
docs/                           Usage, privacy, and development documentation
data/                           Local data and export folders
  app-settings.json             Application settings (not committed)
  dev-token-log.jsonl           Development log (not committed)
  lists/                        User list files
  exports/                      Export file folders
    txt/                        TXT exports
    json/                       JSON exports
    ai-readable/                Markdown exports
    pdf/                        PDF exports
```

User data, settings, export files, and development logs in the `data/` folder are not committed to Git by default. Before public release, verify with `git status --ignored --short`.

## Verification

After modifying the program, run the following commands to check syntax and core functionality:

```powershell
# Run core functionality verification script
python scripts/verify_core.py

# Check syntax of all main modules
python -m py_compile main.py src/hierarchy_app/app.py src/hierarchy_app/parser.py src/hierarchy_app/exporters.py scripts/verify_core.py
```

If no error messages appear, basic syntax and logic checks have passed.

The verification script checks:

- Hierarchy text parsing logic (SMART pattern detection)
- Manual input line and hierarchy conversion
- PDF page size and font settings
- PDF layout and spacing rules
- Long text wrapping and pagination behavior
- Export and import round-trip consistency
- Large dataset handling (4000+ nodes)

## Pre-GitHub Upload Checklist

Before public release, complete the following verification checklist:

1. ✅ Run verification script to ensure no syntax or logic errors
2. ✅ Run `git status --ignored --short` to confirm local data is not accidentally committed
3. ✅ Verify README.md PDF rules match actual program code
4. ✅ Confirm `.gitignore` correctly excludes:
   - `data/dev-token-log.jsonl`
   - Actual output files in `data/exports/**`
   - `data/lists/autosave-current.json`
   - `tmp/`, `__pycache__/`, `.venv/`

## License

MIT License. See [LICENSE](LICENSE).