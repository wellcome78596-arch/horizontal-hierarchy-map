from __future__ import annotations

import json
import os
import re
import time
import tkinter as tk
import tkinter.font as tkfont
from difflib import SequenceMatcher
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from .exporters import (
    current_stats_for_export,
    export_ai_readable,
    export_basename,
    export_diagram_pdf,
    export_json_backup,
    export_text_pdf,
    export_txt,
)
from .importers import document_from_ai_readable, document_from_json, document_from_txt
from .models import Node, new_list_document, nodes_from_document
from .parser import parse_hierarchy_text, preview_hierarchy_text
from .performance import collect_stats, current_process_memory_gb, estimate_limits
from .search import ancestors_for, search_nodes
from .settings import load_settings, save_settings, validate_memory_settings
from .storage import ensure_data_dirs, load_list_document, save_list_document


def title_should_skip_auto_wrap(title: str) -> bool:
    if "smart" in title.casefold():
        return True
    return any(token in title for token in ("明確（S）", "衡量（M）", "可行（A）", "相關（R）", "時限（T）"))


def title_lines_for_display(title: str, auto_wrap: bool, mode: str = "paren") -> list[str]:
    lines = title.splitlines() or [""]
    if not auto_wrap or mode == "single" or title_should_skip_auto_wrap(title):
        return lines

    wrapped_lines: list[str] = []
    for line in lines:
        if mode == "multi":
            pattern = r"(?<!^)(?=[（【])|(?<=[。；;])"
        else:
            pattern = r"(?<!^)(?=（)"
        wrapped_lines.extend(part for part in re.sub(pattern, "\n", line).split("\n") if part)
    return wrapped_lines or [""]


def manual_entry_line(title: str, level: int) -> str:
    clean_title = " ".join(title.strip().split())
    safe_level = max(1, min(20, int(level)))
    if safe_level <= 1:
        return clean_title
    return f"{'│ ' * (safe_level - 2)}├─ {clean_title}"


class HierarchyApp(tk.Tk):
    DARK_BG = "#05070a"
    PANEL_BG = "#0b0f14"
    APP_BG = PANEL_BG
    SURFACE_BG = "#111827"
    SURFACE_ACTIVE = "#1f2937"
    TEXT_FG = "#f8fafc"
    MUTED_FG = "#cbd5e1"
    BORDER = "#475569"
    ACCENT = "#38bdf8"
    SEARCH_HIT = "#1e3a8a"
    SEARCH_CURRENT = "#7c2d12"
    UI_FONT = ("Microsoft JhengHei UI", 13)
    INPUT_FONT = ("Microsoft JhengHei UI", 13)
    NODE_FONT_SIZE = 13
    NODE_META_FONT_SIZE = 12
    EMPTY_FONT = ("Microsoft JhengHei UI", 14)
    OVERLAY_FONT = ("Times New Roman", 16)

    def __init__(self) -> None:
        super().__init__()
        self.base_dir = Path(__file__).resolve().parents[2]
        ensure_data_dirs(self.base_dir)
        self.settings_path = self.base_dir / "data" / "app-settings.json"
        self.settings, settings_warning = load_settings(self.settings_path)

        self.title("水平階層圖管理器")
        self.geometry("1320x820+40+30")
        self.minsize(960, 640)
        self.state("zoomed")
        self.configure(bg=self.DARK_BG)
        self._setup_dark_theme()

        self.document: dict = new_list_document("水平階層圖", [])
        self.current_list_path: Path | None = None
        self.nodes: list[Node] = []
        self.node_map: dict[str, Node] = {}
        self.visible_nodes: list[Node] = []
        self.node_items: dict[str, int] = {}
        self.node_positions: dict[str, tuple[int, int, int, int]] = {}
        self.node_lines: dict[str, list[int]] = {}
        self.node_ref_targets: dict[str, str] = {}
        self.node_text_widgets: list[tk.Widget] = []
        self.overlay_text_widgets: list[tk.Widget] = []
        self.node_path_cache: dict[str, str] = {}
        self.search_corpus: list[tuple[str, str]] = []
        self.reference_title_map: dict[str, Node] = {}
        self.reference_normalized_map: dict[str, Node] = {}
        self.reference_target_cache: dict[str, str | None] = {}
        self.reference_resolution_cache: dict[tuple[str, str | None], Node | None] = {}
        self.text_measure_cache: dict[tuple[int, str], int] = {}
        self.level_label_width_cache: dict[tuple[int, int, float], int] = {}
        self.node_size_cache: dict[tuple, tuple[int, int]] = {}
        self.last_view_key: tuple | None = None
        self.viewport_redraw_job: str | None = None
        self.viewport_redraw_force = False
        self.search_results: list[str] = []
        self.search_index = -1
        self.input_search_matches: list[tuple[str, str]] = []
        self.input_search_index = -1
        self.search_revision = 0
        self.search_history: list[str] = []
        self.search_submit_guard = 0.0
        self.selected_node_id: str | None = None
        self.hover_node_id: str | None = None
        self.branch_focus_node_id: str | None = None
        self.reference_jump_guard: tuple[str, float] | None = None
        self.canvas_pan_start: tuple[int, int] | None = None
        self.canvas_pan_active = False
        self.canvas_pan_moved = False
        self.large_graph_notice_key: str | None = None
        self.autosave_job: str | None = None
        self.performance_job: str | None = None
        self.expand_level_apply_job: str | None = None
        self.zoom_slider_apply_job: str | None = None
        self.wheel_zoom_apply_job: str | None = None
        self.pending_wheel_zoom: float | None = None
        self.is_closing = False
        last_export = str(self.settings.get("lastExportPath", "")).strip()
        self.last_export_path: Path | None = Path(last_export) if last_export else None
        self.zoom_slider_updating = False
        self.zoom = 1.0
        self.dirty = False
        self.memory_gb = 0.0
        self.memory_is_estimated = False
        self.stats: dict = {}
        self.auto_wrap_node_text = bool(self.settings.get("autoWrapNodeText", True))
        self.node_text_mode = str(self.settings.get("nodeTextMode", "paren"))
        self.wrap_button_text = tk.StringVar()
        self.sidebar_visible = True
        self.sidebar_button_text = tk.StringVar(value="隱藏側欄")
        self.breadcrumb_var = tk.StringVar(value="目前位置：")

        self._build_ui()
        self._bind_events()
        self._load_recent_list()
        self._update_performance_loop()
        if settings_warning:
            messagebox.showwarning("設定提示", settings_warning)

    def _setup_dark_theme(self) -> None:
        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        self.style.configure(".", background=self.PANEL_BG, foreground=self.TEXT_FG, fieldbackground=self.SURFACE_BG, font=self.UI_FONT)
        self.style.configure("TFrame", background=self.PANEL_BG)
        self.style.configure("TLabel", background=self.PANEL_BG, foreground=self.TEXT_FG, font=self.UI_FONT)
        self.style.configure("Search.TLabel", background=self.PANEL_BG, foreground=self.TEXT_FG, font=("Microsoft JhengHei UI", 14))
        self.style.configure("TButton", background=self.SURFACE_BG, foreground=self.TEXT_FG, bordercolor=self.BORDER, focusthickness=1, focuscolor=self.ACCENT, font=self.UI_FONT)
        self.style.map(
            "TButton",
            background=[("active", self.SURFACE_ACTIVE), ("pressed", "#0f172a")],
            foreground=[("active", self.TEXT_FG), ("pressed", self.TEXT_FG)],
        )
        self.style.configure("TEntry", fieldbackground=self.SURFACE_BG, foreground=self.TEXT_FG, insertcolor=self.TEXT_FG, bordercolor=self.BORDER, font=self.UI_FONT)
        self.style.configure("Search.TEntry", fieldbackground=self.SURFACE_BG, foreground=self.TEXT_FG, insertcolor=self.TEXT_FG, bordercolor=self.BORDER, font=("Microsoft JhengHei UI", 14))
        self.style.configure("Breadcrumb.TEntry", fieldbackground=self.SURFACE_BG, foreground=self.TEXT_FG, insertcolor=self.TEXT_FG, bordercolor=self.BORDER, font=("Microsoft JhengHei UI", 16))
        self.style.configure("Status.TEntry", fieldbackground=self.SURFACE_BG, foreground=self.TEXT_FG, insertcolor=self.TEXT_FG, bordercolor=self.BORDER, font=("Microsoft JhengHei UI", 16))
        self.style.configure("TSpinbox", fieldbackground=self.SURFACE_BG, foreground=self.TEXT_FG, insertcolor=self.TEXT_FG, bordercolor=self.BORDER, font=self.UI_FONT)
        self.style.configure("TCheckbutton", background=self.PANEL_BG, foreground=self.TEXT_FG, font=self.UI_FONT)
        self.style.map("TCheckbutton", background=[("active", self.PANEL_BG)], foreground=[("active", self.TEXT_FG)])
        self.style.configure("TPanedwindow", background=self.DARK_BG)
        self.style.configure("TNotebook", background=self.DARK_BG, borderwidth=0)
        self.style.configure("TNotebook.Tab", background=self.DARK_BG, foreground=self.TEXT_FG, font=self.UI_FONT, padding=(10, 5))
        self.style.map(
            "TNotebook.Tab",
            background=[("selected", "#374151"), ("active", "#111827")],
            foreground=[("selected", self.TEXT_FG), ("active", self.TEXT_FG)],
        )
        self.style.configure("TScrollbar", background=self.SURFACE_BG, troughcolor=self.DARK_BG, bordercolor=self.BORDER, arrowcolor=self.TEXT_FG)

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        self.top_bar = ttk.Frame(self)
        self.top_bar.grid(row=0, column=0, sticky="ew", padx=8, pady=(4, 4))
        self.top_bar.columnconfigure(0, weight=1)

        self.ribbon = ttk.Notebook(self.top_bar)
        self.ribbon.grid(row=0, column=0, sticky="ew")

        self.persistent_controls = ttk.Frame(self.top_bar, padding=(8, 6))
        self.persistent_controls.grid(row=0, column=1, sticky="ne", padx=(8, 0))
        ttk.Button(self.persistent_controls, text="最適化顯示", command=self.reset_zoom).grid(row=0, column=0, padx=2, pady=2)
        ttk.Button(self.persistent_controls, textvariable=self.sidebar_button_text, command=self.toggle_sidebar).grid(row=0, column=1, padx=2, pady=2)

        file_tab = ttk.Frame(self.ribbon, padding=(8, 6))
        import_tab = ttk.Frame(self.ribbon, padding=(8, 6))
        manual_tab = ttk.Frame(self.ribbon, padding=(8, 6))
        edit_tab = ttk.Frame(self.ribbon, padding=(8, 6))
        expand_tab = ttk.Frame(self.ribbon, padding=(8, 6))
        view_tab = ttk.Frame(self.ribbon, padding=(8, 6))
        search_tab = ttk.Frame(self.ribbon, padding=(8, 6))
        export_tab = ttk.Frame(self.ribbon, padding=(8, 6))

        for label, tab in (
            ("檔案", file_tab),
            ("匯入", import_tab),
            ("逐條輸入", manual_tab),
            ("編輯", edit_tab),
            ("展開", expand_tab),
            ("檢視", view_tab),
            ("搜尋", search_tab),
            ("匯出", export_tab),
        ):
            self.ribbon.add(tab, text=label)

        for index, (text, command) in enumerate([
            ("新增清單", self.new_list),
            ("開啟清單", self.open_list),
            ("儲存清單", self.save_list),
            ("另存清單", self.save_list_as),
            ("設定", self.open_settings),
        ]):
            ttk.Button(file_tab, text=text, command=command).grid(row=0, column=index, padx=2, pady=2)

        for index, (text, command) in enumerate([
            ("匯入 TXT", self.import_txt),
            ("匯入 PDF", self.import_pdf_notice),
            ("匯入 AI 好理解版本文件", self.import_ai_readable),
            ("匯入 JSON 備份檔", self.import_json_backup),
        ]):
            ttk.Button(import_tab, text=text, command=command).grid(row=0, column=index, padx=2, pady=2)

        manual_tab.columnconfigure(1, weight=1)
        ttk.Label(manual_tab, text="文字").grid(row=0, column=0, sticky="e", padx=(0, 4), pady=2)
        self.manual_entry_text_var = tk.StringVar()
        self.manual_entry_text = ttk.Entry(manual_tab, textvariable=self.manual_entry_text_var, width=44)
        self.manual_entry_text.grid(row=0, column=1, sticky="ew", padx=2, pady=2, ipady=4)
        ttk.Label(manual_tab, text="階層").grid(row=0, column=2, sticky="e", padx=(8, 4), pady=2)
        self.manual_entry_level_var = tk.IntVar(value=1)
        self.manual_entry_level = ttk.Spinbox(manual_tab, from_=1, to=20, textvariable=self.manual_entry_level_var, width=5)
        self.manual_entry_level.grid(row=0, column=3, sticky="w", padx=2, pady=2, ipady=3)
        ttk.Button(manual_tab, text="加入到輸入區", command=self.add_manual_entry_to_input).grid(row=0, column=4, padx=2, pady=2)
        ttk.Button(manual_tab, text="加入並生成階層圖", command=self.add_manual_entry_and_parse).grid(row=0, column=5, padx=2, pady=2)
        self.manual_entry_text.bind("<Return>", self.add_manual_entry_to_input)
        self.manual_entry_level.bind("<Return>", self.add_manual_entry_to_input)

        self._refresh_wrap_button_text()
        for index, (text, command) in enumerate([
            ("解析預覽", self.show_parse_preview),
            ("解析並生成階層圖", self.parse_text),
        ]):
            ttk.Button(edit_tab, text=text, command=command).grid(row=0, column=index, padx=2, pady=2)
        ttk.Button(edit_tab, textvariable=self.wrap_button_text, command=self.toggle_node_text_wrap).grid(row=0, column=2, padx=2, pady=2)

        ttk.Label(expand_tab, text="展開到").grid(row=0, column=0, sticky="e", padx=(0, 4), pady=2)
        self.expand_level_var = tk.IntVar(value=int(self.settings.get("defaultExpandLevel", 2)))
        self.expand_level_control = tk.Frame(expand_tab, bg=self.DARK_BG)
        self.expand_level_control.grid(row=0, column=1, sticky="w", padx=2, pady=2)
        self.expand_level_down_button = tk.Button(
            self.expand_level_control,
            text="-",
            width=3,
            command=lambda: self._change_expand_level(-1),
            takefocus=0,
            bg=self.SURFACE_BG,
            fg=self.TEXT_FG,
            activebackground=self.ACCENT,
            activeforeground="#ffffff",
            relief=tk.FLAT,
            borderwidth=0,
            font=("Microsoft JhengHei UI", 13, "bold"),
            cursor="hand2",
        )
        self.expand_level_down_button.grid(row=0, column=0, sticky="ns", padx=(0, 2), ipady=3)
        self.expand_level_down_button.bind("<ButtonPress-1>", lambda event: self._change_expand_level_from_button(-1, event))
        self.expand_level_entry = tk.Entry(
            self.expand_level_control,
            width=4,
            justify="center",
            textvariable=self.expand_level_var,
            bg=self.SURFACE_BG,
            fg=self.TEXT_FG,
            insertbackground=self.TEXT_FG,
            relief=tk.FLAT,
            font=self.UI_FONT,
        )
        self.expand_level_entry.grid(row=0, column=1, sticky="ns", ipady=5)
        self.expand_level_up_button = tk.Button(
            self.expand_level_control,
            text="+",
            width=3,
            command=lambda: self._change_expand_level(1),
            takefocus=0,
            bg=self.SURFACE_BG,
            fg=self.TEXT_FG,
            activebackground=self.ACCENT,
            activeforeground="#ffffff",
            relief=tk.FLAT,
            borderwidth=0,
            font=("Microsoft JhengHei UI", 13, "bold"),
            cursor="hand2",
        )
        self.expand_level_up_button.grid(row=0, column=2, sticky="ns", padx=(2, 0), ipady=3)
        self.expand_level_up_button.bind("<ButtonPress-1>", lambda event: self._change_expand_level_from_button(1, event))
        self.expand_level_entry.bind("<KeyRelease>", self._schedule_expand_level_apply)
        self.expand_level_entry.bind("<Return>", self._apply_expand_level_from_control)
        self.expand_level_entry.bind("<FocusOut>", self._apply_expand_level_from_control)
        for index, (text, command) in enumerate([
            ("套用層級", self.expand_to_level),
            ("全部展開", self.expand_all),
            ("全部收縮", self.collapse_all),
            ("展開此子樹", self.expand_selected_subtree),
            ("只顯示此分支", self.focus_selected_branch),
            ("回到完整圖", self.show_full_tree),
        ], start=2):
            ttk.Button(expand_tab, text=text, command=command).grid(row=0, column=index, padx=2, pady=2)

        for index, (text, command) in enumerate([
            ("回到根節點", self.go_root),
            ("預設比例顯示", self.reset_view),
        ]):
            ttk.Button(view_tab, text=text, command=command).grid(row=0, column=index, padx=2, pady=2)
        ttk.Button(view_tab, textvariable=self.wrap_button_text, command=self.toggle_node_text_wrap).grid(row=0, column=2, padx=2, pady=2)

        search_tab.columnconfigure(1, weight=1)
        ttk.Label(search_tab, text="搜尋", style="Search.TLabel").grid(row=0, column=0, sticky="e", padx=(0, 4), pady=2)
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(search_tab, textvariable=self.search_var, width=28, style="Search.TEntry")
        self.search_entry.grid(row=0, column=1, sticky="ew", padx=2, pady=2, ipady=5)
        for index, (text, command) in enumerate([
            ("搜尋", self.search),
            ("上一個結果", self.prev_result),
            ("下一個結果", self.next_result),
            ("清除搜尋", self.clear_search),
            ("展開搜尋結果所在路徑", self.expand_search_path),
            ("上一個位置", self.go_back_history),
        ], start=2):
            ttk.Button(search_tab, text=text, command=command).grid(row=0, column=index, padx=2, pady=2)

        for index, (text, command) in enumerate([
            ("輸出文字版PDF", self.export_text_pdf_action),
            ("輸出階層圖版PDF", self.export_diagram_pdf_action),
            ("匯出 TXT", self.export_txt_action),
            ("輸出MD", self.export_ai_action),
            ("匯出 JSON 備份檔", self.export_json_action),
            ("開啟輸出資料夾", self.open_export_folder),
        ]):
            ttk.Button(export_tab, text=text, command=command).grid(row=0, column=index, padx=2, pady=2)

        self.main_pane = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        self.main_pane.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 4))

        self.input_frame = ttk.Frame(self.main_pane)
        self.input_frame.rowconfigure(1, weight=1)
        self.input_frame.rowconfigure(3, weight=0)
        self.input_frame.rowconfigure(5, weight=0)
        self.input_frame.columnconfigure(0, weight=1)
        ttk.Label(self.input_frame, text="貼上或匯入階層文字").grid(row=0, column=0, sticky="w")
        self.input_text = tk.Text(
            self.input_frame,
            width=42,
            wrap="word",
            undo=True,
            font=self.INPUT_FONT,
            bg=self.DARK_BG,
            fg=self.TEXT_FG,
            insertbackground=self.TEXT_FG,
            selectbackground="#334155",
            selectforeground=self.TEXT_FG,
            relief=tk.FLAT,
        )
        self.input_text.grid(row=1, column=0, sticky="nsew")
        input_scroll = ttk.Scrollbar(self.input_frame, command=self.input_text.yview)
        input_scroll.grid(row=1, column=1, sticky="ns")
        self.input_text.configure(yscrollcommand=input_scroll.set)
        ttk.Label(self.input_frame, text="搜尋結果").grid(row=2, column=0, sticky="w", pady=(6, 0))
        self.search_listbox = tk.Listbox(
            self.input_frame,
            height=8,
            bg=self.DARK_BG,
            fg=self.TEXT_FG,
            selectbackground=self.SEARCH_HIT,
            selectforeground=self.TEXT_FG,
            relief=tk.FLAT,
            font=self.UI_FONT,
        )
        self.search_listbox.grid(row=3, column=0, sticky="ew")
        result_scroll = ttk.Scrollbar(self.input_frame, command=self.search_listbox.yview)
        result_scroll.grid(row=3, column=1, sticky="ns")
        self.search_listbox.configure(yscrollcommand=result_scroll.set)
        ttk.Label(self.input_frame, text="瀏覽歷史").grid(row=4, column=0, sticky="w", pady=(6, 0))
        self.history_listbox = tk.Listbox(
            self.input_frame,
            height=5,
            bg=self.DARK_BG,
            fg=self.TEXT_FG,
            selectbackground=self.SEARCH_HIT,
            selectforeground=self.TEXT_FG,
            relief=tk.FLAT,
            font=self.UI_FONT,
        )
        self.history_listbox.grid(row=5, column=0, sticky="ew")
        history_scroll = ttk.Scrollbar(self.input_frame, command=self.history_listbox.yview)
        history_scroll.grid(row=5, column=1, sticky="ns")
        self.history_listbox.configure(yscrollcommand=history_scroll.set)
        self.main_pane.add(self.input_frame, weight=1)

        self.canvas_frame = ttk.Frame(self.main_pane)
        self.canvas_frame.rowconfigure(1, weight=1)
        self.canvas_frame.columnconfigure(0, weight=1)
        self.breadcrumb_entry = ttk.Entry(self.canvas_frame, textvariable=self.breadcrumb_var, state="readonly", style="Breadcrumb.TEntry")
        self.breadcrumb_entry.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 8), ipady=7)
        self.canvas = tk.Canvas(self.canvas_frame, bg=self.DARK_BG, highlightthickness=1, highlightbackground=self.BORDER)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.nav_control = tk.Frame(self.canvas_frame, bg=self.DARK_BG)
        self.nav_control.grid(row=1, column=1, sticky="n", padx=(4, 2), pady=(8, 0))
        self.pan_pad = tk.Canvas(
            self.nav_control,
            width=58,
            height=58,
            bg=self.DARK_BG,
            highlightthickness=0,
            cursor="hand2",
        )
        self.pan_pad.grid(row=0, column=0, pady=(0, 6))
        self._draw_pan_pad()
        self.pan_pad.bind("<Button-1>", self._on_pan_pad_click)
        self.zoom_plus_button = tk.Button(
            self.nav_control,
            text="+",
            width=3,
            height=1,
            command=self.zoom_in,
            takefocus=0,
            bg=self.SURFACE_BG,
            fg=self.TEXT_FG,
            activebackground=self.ACCENT,
            activeforeground="#ffffff",
            relief=tk.FLAT,
            borderwidth=0,
            font=("Times New Roman", 18, "bold"),
            cursor="hand2",
        )
        self.zoom_plus_button.grid(row=1, column=0, sticky="ew", padx=8)
        self.zoom_plus_button.bind("<ButtonPress-1>", self._zoom_in_from_button)
        self.zoom_slider_var = tk.DoubleVar(value=self.zoom * 1000)
        self.zoom_slider = tk.Scale(
            self.nav_control,
            from_=3000,
            to=1,
            variable=self.zoom_slider_var,
            command=self._on_zoom_slider,
            showvalue=False,
            length=125,
            width=12,
            sliderlength=18,
            orient=tk.VERTICAL,
            bg=self.DARK_BG,
            fg=self.TEXT_FG,
            troughcolor=self.SURFACE_BG,
            activebackground=self.ACCENT,
            highlightthickness=0,
            bd=0,
            relief=tk.FLAT,
            cursor="hand2",
        )
        self.zoom_slider.grid(row=2, column=0, sticky="n", pady=2)
        self.zoom_minus_button = tk.Button(
            self.nav_control,
            text="-",
            width=3,
            height=1,
            command=self.zoom_out,
            takefocus=0,
            bg=self.SURFACE_BG,
            fg=self.TEXT_FG,
            activebackground=self.ACCENT,
            activeforeground="#ffffff",
            relief=tk.FLAT,
            borderwidth=0,
            font=("Times New Roman", 18, "bold"),
            cursor="hand2",
        )
        self.zoom_minus_button.grid(row=3, column=0, sticky="ew", padx=8)
        self.zoom_minus_button.bind("<ButtonPress-1>", self._zoom_out_from_button)
        self.v_scroll = ttk.Scrollbar(self.canvas_frame, orient=tk.VERTICAL, command=self._yview)
        self.h_scroll = ttk.Scrollbar(self.canvas_frame, orient=tk.HORIZONTAL, command=self._xview)
        self.minimap = tk.Canvas(self.canvas_frame, width=120, bg="#020617", highlightthickness=1, highlightbackground=self.BORDER)
        self.v_scroll.grid(row=1, column=2, sticky="ns")
        self.h_scroll.grid(row=2, column=0, sticky="ew")
        self.minimap.grid(row=1, column=3, sticky="ns", padx=(4, 0))
        self.canvas.configure(xscrollcommand=self.v_scroll.set if False else self.h_scroll.set, yscrollcommand=self.v_scroll.set)
        self.main_pane.add(self.canvas_frame, weight=3)

        self.status_var = tk.StringVar(value="就緒")
        self.status = ttk.Entry(self, textvariable=self.status_var, state="readonly", style="Status.TEntry")
        self.status.grid(row=2, column=0, sticky="ew", ipady=5)

    def _bind_events(self) -> None:
        self.canvas.bind("<ButtonPress-1>", self._on_canvas_button_press)
        self.canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_canvas_button_release)
        self.canvas.bind("<Button-3>", self._on_canvas_context_menu)
        self.canvas.bind("<Control-Button-1>", self._on_canvas_context_menu)
        self.canvas.bind("<Configure>", lambda _event: self._schedule_viewport_redraw(force=True))
        self.canvas.bind("<Control-MouseWheel>", self._on_ctrl_wheel)
        self.canvas.bind("<Motion>", self._on_canvas_motion)
        self.canvas.bind("<Leave>", self._on_canvas_leave)
        self.search_listbox.bind("<Double-Button-1>", self._on_search_listbox_open)
        self.search_entry.bind("<Return>", self._submit_search_from_entry)
        self.search_entry.bind("<KP_Enter>", self._submit_search_from_entry)
        self.search_entry.bind("<KeyRelease-Return>", self._submit_search_from_entry)
        self.search_entry.bind("<KeyRelease-KP_Enter>", self._submit_search_from_entry)
        self.history_listbox.bind("<Double-Button-1>", self._on_history_listbox_open)
        self.search_listbox.bind("<Control-c>", self._copy_listbox_selection)
        self.search_listbox.bind("<Control-C>", self._copy_listbox_selection)
        self.history_listbox.bind("<Control-c>", self._copy_listbox_selection)
        self.history_listbox.bind("<Control-C>", self._copy_listbox_selection)
        self.minimap.bind("<Button-1>", self._on_minimap_click)
        self.minimap.bind("<B1-Motion>", self._on_minimap_click)
        self.bind_all("<Control-s>", self._shortcut_save)
        self.bind_all("<Control-S>", self._shortcut_save)
        self.bind_all("<Control-f>", self._shortcut_find)
        self.bind_all("<Control-F>", self._shortcut_find)
        self.bind_all("<Control-c>", self._shortcut_copy)
        self.bind_all("<Control-C>", self._shortcut_copy)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _load_recent_list(self) -> None:
        last = str(self.settings.get("lastListPath", ""))
        if last and Path(last).exists():
            try:
                self._set_document(load_list_document(Path(last)), Path(last))
                return
            except Exception:
                messagebox.showwarning("載入提示", "最近開啟的清單無法載入，已建立空白清單。")
        sample = self.base_dir / "samples" / "demo-task-tree.txt"
        if sample.exists():
            self.input_text.insert("1.0", sample.read_text(encoding="utf-8"))

    def new_list(self) -> None:
        if not self._confirm_discard_changes():
            return
        self.document = new_list_document("水平階層圖", [])
        self.current_list_path = None
        self.nodes = []
        self.node_map = {}
        self.input_text.delete("1.0", tk.END)
        self.canvas.delete("all")
        self.dirty = False
        self.status_var.set("已新增空白清單")

    def open_list(self) -> None:
        if not self._confirm_discard_changes():
            return
        path = filedialog.askopenfilename(
            title="開啟清單",
            initialdir=self.base_dir / "data" / "lists",
            filetypes=[("JSON 清單", "*.json"), ("所有檔案", "*.*")],
        )
        if not path:
            return
        try:
            self._set_document(load_list_document(Path(path)), Path(path))
        except Exception:
            messagebox.showerror("開啟失敗", "JSON 損壞或格式不支援。")

    def save_list(self) -> None:
        if not self.nodes:
            messagebox.showinfo("儲存提示", "目前沒有可儲存的階層圖。")
            return
        try:
            self._sync_document_from_nodes()
            self.current_list_path = save_list_document(self.base_dir, self.document, self.current_list_path)
            self.settings["lastListPath"] = str(self.current_list_path)
            save_settings(self.settings_path, self.settings)
            if self.autosave_job:
                self.after_cancel(self.autosave_job)
                self.autosave_job = None
            self.dirty = False
            self.status_var.set(f"手動儲存完成：{self.current_list_path}")
        except Exception:
            messagebox.showerror("儲存失敗", "儲存失敗，請確認程式是否具有寫入權限。")

    def save_list_as(self) -> None:
        path = filedialog.asksaveasfilename(
            title="另存清單",
            initialdir=self.base_dir / "data" / "lists",
            defaultextension=".json",
            filetypes=[("JSON 清單", "*.json")],
        )
        if not path:
            return
        self.current_list_path = Path(path)
        self.save_list()

    def parse_text(self) -> None:
        text = self.input_text.get("1.0", tk.END).strip()
        if not text:
            messagebox.showinfo("解析提示", "請先貼上或匯入階層文字。")
            return
        nodes, warnings = parse_hierarchy_text(text)
        if not nodes:
            messagebox.showwarning("解析提示", "解析結果為空，請確認輸入內容。")
            return
        first_line = next((line.strip() for line in text.splitlines() if line.strip()), "水平階層圖")
        self.document = new_list_document(first_line[:80], nodes, "manual", "", warnings)
        self._set_nodes(nodes, apply_default_expand=True)
        self._mark_dirty("解析完成，已排程自動儲存")
        note = f"已解析 {len(nodes)} 個節點"
        if warnings:
            note += f"，有 {len(warnings)} 個提醒"
        self.status_var.set(note)

    def add_manual_entry_to_input(self, _event=None) -> str:
        title = self.manual_entry_text_var.get().strip()
        if not title:
            messagebox.showinfo("逐條輸入", "請先輸入文字。")
            return "break"
        try:
            level = int(self.manual_entry_level_var.get())
        except (TypeError, ValueError, tk.TclError):
            level = 1
            self.manual_entry_level_var.set(level)
        safe_level = max(1, min(20, level))
        line = manual_entry_line(title, safe_level)
        existing = self.input_text.get("1.0", tk.END)
        if existing.strip():
            if not existing.endswith("\n"):
                self.input_text.insert(tk.END, "\n")
            self.input_text.insert(tk.END, f"{line}\n")
        else:
            self.input_text.insert("1.0", f"{line}\n")
        self.input_text.see(tk.END)
        self.manual_entry_text_var.set("")
        self.manual_entry_text.focus_set()
        self.status_var.set(f"已加入 L{safe_level}：{title}")
        return "break"

    def add_manual_entry_and_parse(self) -> None:
        if self.add_manual_entry_to_input() == "break":
            self.parse_text()

    def show_parse_preview(self) -> None:
        text = self.input_text.get("1.0", tk.END).strip()
        if not text:
            messagebox.showinfo("解析預覽", "請先貼上或匯入階層文字。")
            return
        preview, warnings = preview_hierarchy_text(text)
        if not preview:
            messagebox.showwarning("解析預覽", "沒有可預覽的階層資料。")
            return

        dialog = tk.Toplevel(self)
        dialog.title("解析預覽")
        dialog.geometry("780x560+120+80")
        dialog.configure(bg=self.PANEL_BG)
        dialog.transient(self)

        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text="每一行即將被判定的層級").pack(anchor="w")
        preview_box = ttk.Frame(frame)
        preview_box.pack(fill=tk.BOTH, expand=True, pady=(8, 8))
        preview_box.columnconfigure(0, weight=1)
        preview_box.rowconfigure(0, weight=1)
        preview_text = tk.Text(
            preview_box,
            bg=self.DARK_BG,
            fg=self.TEXT_FG,
            insertbackground=self.TEXT_FG,
            relief=tk.FLAT,
            font=("Microsoft JhengHei UI", 12),
            wrap="none",
        )
        preview_v_scroll = ttk.Scrollbar(preview_box, orient=tk.VERTICAL, command=preview_text.yview)
        preview_h_scroll = ttk.Scrollbar(preview_box, orient=tk.HORIZONTAL, command=preview_text.xview)
        preview_text.configure(yscrollcommand=preview_v_scroll.set, xscrollcommand=preview_h_scroll.set)
        preview_text.grid(row=0, column=0, sticky="nsew")
        preview_v_scroll.grid(row=0, column=1, sticky="ns")
        preview_h_scroll.grid(row=1, column=0, sticky="ew")
        for row in preview:
            preview_text.insert(tk.END, f"第 {row['line']:>4} 行 | L{int(row['level']) + 1:<2} | {row['title']}\n")
        if warnings:
            preview_text.insert(tk.END, "\n提醒：\n")
            for warning in warnings:
                preview_text.insert(tk.END, f"- {warning}\n")
        preview_text.configure(state=tk.DISABLED)
        ttk.Button(frame, text="關閉", command=dialog.destroy).pack(anchor="e")

    def import_txt(self) -> None:
        self._import_document("匯入 TXT", [("文字檔", "*.txt"), ("所有檔案", "*.*")], document_from_txt)

    def import_ai_readable(self) -> None:
        self._import_document("匯入 AI 好理解版本文件", [("Markdown", "*.md"), ("所有檔案", "*.*")], document_from_ai_readable)

    def import_json_backup(self) -> None:
        self._import_document("匯入 JSON 備份檔", [("JSON", "*.json"), ("所有檔案", "*.*")], document_from_json)

    def _import_document(self, title: str, filetypes: list[tuple[str, str]], loader) -> None:
        if not self._confirm_discard_changes():
            return
        path = filedialog.askopenfilename(title=title, filetypes=filetypes)
        if not path:
            return
        try:
            self._set_document(loader(Path(path)), None, apply_default_expand=loader is not document_from_json)
            self._mark_dirty("匯入完成，已排程自動儲存")
            self.status_var.set(f"已匯入：{path}")
        except Exception:
            messagebox.showerror("匯入失敗", "檔案格式不支援或內容損壞。")

    def import_pdf_notice(self) -> None:
        messagebox.showinfo("PDF 匯入", "目前版本不支援掃描型 PDF OCR；PDF 匯入列為第二階段功能。")

    def export_pdf_notice(self) -> None:
        self.export_text_pdf_action()

    def export_text_pdf_action(self) -> None:
        path = self._ask_export_path("輸出文字版PDF", ".pdf", [("PDF", "*.pdf")], "pdf", " 文字版")
        if not path:
            return
        pdf_title = self._ask_pdf_export_title()
        if pdf_title is None:
            return
        self._export(lambda base_dir, document: export_text_pdf(base_dir, document, path, self._timezone_offset(), pdf_title))

    def export_diagram_pdf_action(self) -> None:
        path = self._ask_export_path("\u8f38\u51fa\u968e\u5c64\u5716\u7248PDF", ".pdf", [("PDF", "*.pdf")], "pdf", " \u968e\u5c64\u5716\u7248")
        if not path:
            return
        self._sync_document_from_nodes()
        try:
            page_choice = self._ask_diagram_pdf_page_layout()
        except Exception as exc:
            messagebox.showerror("階層圖 PDF 版面設定失敗", f"無法開啟版面設定視窗。\n\n錯誤：{exc}")
            return
        if not page_choice:
            return
        pdf_title = self._ask_pdf_export_title()
        if pdf_title is None:
            return
        self._export(
            lambda base_dir, document: export_diagram_pdf(
                base_dir,
                document,
                path,
                self._timezone_offset(),
                page_choice["pageSize"],
                page_choice["orientation"],
                pdf_title,
            )
        )

    def _ask_diagram_pdf_page_layout(self) -> dict[str, str] | None:
        dialog = tk.Toplevel(self)
        dialog.withdraw()
        dialog.title("\u968e\u5c64\u5716 PDF \u7248\u9762\u8a2d\u5b9a")
        dialog.configure(bg=self.APP_BG)
        dialog.transient(self)
        dialog.resizable(False, False)

        result: dict[str, str] | None = None
        page_var = tk.StringVar(master=dialog, value="B4")
        orientation_var = tk.StringVar(master=dialog, value="landscape")
        body_font = ("Microsoft JhengHei UI", 13)
        title_font = ("Microsoft JhengHei UI", 15, "bold")

        panel = tk.Frame(dialog, bg=self.APP_BG, padx=18, pady=16)
        panel.grid(row=0, column=0, sticky="nsew")
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(0, weight=1)

        tk.Label(
            panel,
            text="\u8acb\u9078\u64c7\u968e\u5c64\u5716 PDF \u7684\u8f38\u51fa\u7248\u9762",
            bg=self.APP_BG,
            fg=self.TEXT_FG,
            font=title_font,
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        tk.Label(
            panel,
            text="\u9810\u8a2d\u70ba B4 \u6a6b\u5f0f\u3002PDF \u6703\u4fdd\u6301\u6a6b\u5411\u968e\u5c64\u5716\uff0c\u53ea\u5728\u63a5\u8fd1\u7d19\u5f35\u53f3\u5074\u6975\u9650\u6642\u5f37\u5236\u63db\u884c\u3002",
            bg=self.APP_BG,
            fg=self.TEXT_FG,
            font=body_font,
            anchor="w",
            justify=tk.LEFT,
            wraplength=500,
        ).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 14))

        radio_options = {
            "bg": self.APP_BG,
            "fg": self.TEXT_FG,
            "selectcolor": self.SURFACE_BG,
            "activebackground": self.APP_BG,
            "activeforeground": self.TEXT_FG,
            "font": body_font,
        }

        paper_box = tk.Frame(panel, bg=self.APP_BG, highlightbackground=self.BORDER, highlightthickness=1, padx=10, pady=8)
        paper_box.grid(row=2, column=0, sticky="nsew", padx=(0, 10), pady=(0, 12))
        direction_box = tk.Frame(panel, bg=self.APP_BG, highlightbackground=self.BORDER, highlightthickness=1, padx=10, pady=8)
        direction_box.grid(row=2, column=1, sticky="nsew", pady=(0, 12))
        panel.columnconfigure(0, weight=1)
        panel.columnconfigure(1, weight=1)

        tk.Label(paper_box, text="\u7d19\u5f35\u5927\u5c0f", bg=self.APP_BG, fg=self.TEXT_FG, font=body_font, anchor="w").pack(fill=tk.X, pady=(0, 4))
        tk.Radiobutton(paper_box, text="A4", variable=page_var, value="A4", **radio_options).pack(anchor="w", pady=2)
        tk.Radiobutton(paper_box, text="B4", variable=page_var, value="B4", **radio_options).pack(anchor="w", pady=2)

        tk.Label(direction_box, text="\u65b9\u5411", bg=self.APP_BG, fg=self.TEXT_FG, font=body_font, anchor="w").pack(fill=tk.X, pady=(0, 4))
        tk.Radiobutton(direction_box, text="\u76f4\u5f0f", variable=orientation_var, value="portrait", **radio_options).pack(anchor="w", pady=2)
        tk.Radiobutton(direction_box, text="\u6a6b\u5f0f", variable=orientation_var, value="landscape", **radio_options).pack(anchor="w", pady=2)

        tk.Label(
            panel,
            text="\u8f38\u51fa\u6642\u6703\u4f9d\u7167\u6240\u9078\u7248\u9762\u81ea\u52d5\u63db\u884c\u3002",
            bg=self.APP_BG,
            fg=self.TEXT_FG,
            font=body_font,
            anchor="w",
        ).grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 14))

        button_row = tk.Frame(panel, bg=self.APP_BG)
        button_row.grid(row=4, column=0, columnspan=2, sticky="e")

        def confirm() -> None:
            nonlocal result
            result = {"pageSize": page_var.get(), "orientation": orientation_var.get()}
            dialog.destroy()

        def cancel() -> None:
            dialog.destroy()

        tk.Button(button_row, text="\u53d6\u6d88", command=cancel, bg=self.SURFACE_BG, fg=self.TEXT_FG, activebackground=self.PANEL_BG, activeforeground=self.TEXT_FG, font=body_font, width=10).pack(side=tk.RIGHT, padx=(8, 0))
        tk.Button(button_row, text="\u8f38\u51fa", command=confirm, bg=self.ACCENT, fg="#000000", activebackground="#7dd3fc", activeforeground="#000000", font=body_font, width=10).pack(side=tk.RIGHT)

        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.update_idletasks()
        width = max(560, dialog.winfo_reqwidth())
        height = max(300, dialog.winfo_reqheight())
        x = self.winfo_rootx() + max(40, (self.winfo_width() - width) // 2)
        y = self.winfo_rooty() + max(40, (self.winfo_height() - height) // 2)
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        dialog.deiconify()
        dialog.lift()
        dialog.focus_force()
        dialog.grab_set()
        dialog.wait_window()
        return result

    def _ask_pdf_export_title(self) -> str | None:
        default_title = export_basename(self._timezone_offset())
        dialog = tk.Toplevel(self)
        dialog.withdraw()
        dialog.title("PDF 標題")
        dialog.configure(bg=self.PANEL_BG)
        dialog.transient(self)
        dialog.resizable(False, False)

        result: str | None = None
        title_var = tk.StringVar(master=dialog, value=default_title)
        body_font = ("Microsoft JhengHei UI", 13)

        frame = ttk.Frame(dialog, padding=14)
        frame.grid(row=0, column=0, sticky="nsew")
        frame.columnconfigure(0, weight=1)

        ttk.Label(frame, text="請輸入 PDF 最上方標題：").grid(row=0, column=0, sticky="w", pady=(0, 8))
        entry = ttk.Entry(frame, textvariable=title_var, width=64, font=body_font)
        entry.grid(row=1, column=0, sticky="ew", ipady=5)

        button_row = ttk.Frame(frame)
        button_row.grid(row=2, column=0, sticky="e", pady=(12, 0))

        def confirm(_event=None) -> str:
            nonlocal result
            result = " ".join(title_var.get().strip().split()) or default_title
            dialog.destroy()
            return "break"

        def cancel(_event=None) -> str:
            dialog.destroy()
            return "break"

        ttk.Button(button_row, text="OK", command=confirm).grid(row=0, column=0, padx=(0, 8))
        ttk.Button(button_row, text="Cancel", command=cancel).grid(row=0, column=1)
        entry.bind("<Return>", confirm)
        dialog.bind("<Escape>", cancel)
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.update_idletasks()

        width = max(520, dialog.winfo_reqwidth())
        height = max(150, dialog.winfo_reqheight())
        x = self.winfo_rootx() + max(40, (self.winfo_width() - width) // 2)
        y = self.winfo_rooty() + max(40, (self.winfo_height() - height) // 2)
        dialog.geometry(f"{width}x{height}+{x}+{y}")
        dialog.deiconify()
        dialog.lift()
        entry.focus_set()
        entry.selection_range(0, tk.END)
        dialog.grab_set()
        dialog.wait_window()
        return result

    def export_txt_action(self) -> None:
        path = self._ask_export_path("匯出 TXT", ".txt", [("文字檔", "*.txt")], "txt")
        if path:
            self._export(lambda base_dir, document: export_txt(base_dir, document, path, self._timezone_offset()))

    def export_ai_action(self) -> None:
        path = self._ask_export_path("輸出MD", ".md", [("Markdown", "*.md")], "ai-readable")
        if not path:
            return
        self._sync_document_from_nodes()
        stats = current_stats_for_export(self.document, self.memory_gb, self._available_gb())
        try:
            path = export_ai_readable(self.base_dir, self.document, stats, path, self._timezone_offset())
            self._record_export_path(path)
            self.status_var.set(f"已匯出：{path}")
            messagebox.showinfo("匯出完成", f"已匯出：\n{path}")
        except Exception as exc:
            messagebox.showerror("匯出失敗", f"匯出失敗，請確認程式是否具有寫入權限。\n\n錯誤：{exc}")

    def export_json_action(self) -> None:
        path = self._ask_export_path("匯出 JSON 備份檔", ".json", [("JSON", "*.json")], "json")
        if path:
            self._export(lambda base_dir, document: export_json_backup(base_dir, document, path, self._timezone_offset()))

    def _export(self, exporter) -> None:
        if not self.nodes:
            messagebox.showinfo("匯出提示", "目前沒有可匯出的階層圖。")
            return
        self._sync_document_from_nodes()
        try:
            path = exporter(self.base_dir, self.document)
            self._record_export_path(path)
            self.status_var.set(f"已匯出：{path}")
            messagebox.showinfo("匯出完成", f"已匯出：\n{path}")
        except Exception:
            messagebox.showerror("匯出失敗", "匯出失敗，請確認程式是否具有寫入權限。")

    def _record_export_path(self, path: Path) -> None:
        export_path = Path(path)
        self.last_export_path = export_path
        self.settings["lastExportPath"] = str(export_path)
        self.settings["lastExportFolder"] = str(export_path.parent)
        try:
            save_settings(self.settings_path, self.settings)
        except Exception:
            pass

    def open_export_folder(self) -> None:
        self._refresh_export_path_from_settings()
        folder = self._export_folder_to_open()
        if not folder.exists():
            folder = self.base_dir / "data" / "exports"
            folder.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(folder))
            self.status_var.set(f"?????????{folder}")
        except OSError:
            messagebox.showerror("????", f"????????\n{folder}")

    def _refresh_export_path_from_settings(self) -> None:
        try:
            settings, _warning = load_settings(self.settings_path)
        except Exception:
            return
        self.settings.update(settings)
        last_export = str(self.settings.get("lastExportPath", "")).strip()
        self.last_export_path = Path(last_export) if last_export else None

    def _export_folder_to_open(self) -> Path:
        exports_root = self.base_dir / "data" / "exports"
        path_candidates: list[Path] = []
        folder_candidates: list[Path] = []
        if self.last_export_path:
            path_candidates.append(self.last_export_path)
        saved_path = str(self.settings.get("lastExportPath", "")).strip()
        if saved_path:
            path_candidates.append(Path(saved_path))
        for path_candidate in path_candidates:
            folder = self._folder_from_export_path(path_candidate)
            if folder and folder.exists() and folder.is_dir():
                return folder
        saved_folder = str(self.settings.get("lastExportFolder", "")).strip()
        if saved_folder:
            folder_candidates.append(Path(saved_folder))
        latest_folder = self._latest_export_file_folder(exports_root)
        if latest_folder:
            folder_candidates.append(latest_folder)
        for child_name in ("pdf", "txt", "ai-readable", "json"):
            folder_candidates.append(exports_root / child_name)
        folder_candidates.append(exports_root)
        for candidate in folder_candidates:
            if candidate.exists() and candidate.is_dir() and candidate != exports_root:
                return candidate
        return exports_root

    def _folder_from_export_path(self, export_path: Path) -> Path | None:
        if export_path.exists() and export_path.is_dir():
            return export_path
        if export_path.suffix:
            return export_path.parent
        return export_path if export_path.exists() else None

    def _latest_export_file_folder(self, exports_root: Path) -> Path | None:
        if not exports_root.exists():
            return None
        try:
            files = [
                path
                for path in exports_root.rglob("*")
                if path.is_file() and not path.name.lower().endswith(".tmp")
            ]
        except OSError:
            return None
        if not files:
            return None
        latest: Path | None = None
        latest_mtime = -1.0
        for path in files:
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if mtime > latest_mtime:
                latest = path
                latest_mtime = mtime
        return latest.parent if latest else None

    def _ask_export_path(self, title: str, extension: str, filetypes: list[tuple[str, str]], export_kind: str, name_suffix: str = "") -> Path | None:
        default_dir = self.base_dir / "data" / "exports" / export_kind
        default_dir.mkdir(parents=True, exist_ok=True)
        base_name = export_basename(self._timezone_offset())
        initial_file = f"{base_name}{name_suffix}{extension}"
        path = filedialog.asksaveasfilename(
            title=title,
            initialdir=default_dir,
            initialfile=initial_file,
            defaultextension=extension,
            filetypes=filetypes + [("所有檔案", "*.*")],
        )
        return Path(path) if path else None

    def _timezone_offset(self) -> float:
        try:
            return float(self.settings.get("timezoneOffsetHours", 8))
        except (TypeError, ValueError):
            return 8.0

    def expand_all(self) -> None:
        for node in self.nodes:
            node.collapsed = False
        self._after_tree_change("已全部展開")

    def collapse_all(self) -> None:
        for node in self.nodes:
            node.collapsed = bool(node.parentId)
        self._after_tree_change("已全部收縮到第一階層")

    def expand_to_level(self) -> None:
        level = self._normalized_expand_level()
        self._set_expand_to_level(level, render=True)
        self._after_tree_change(f"已展開到 L{level}")

    def _schedule_expand_level_apply(self, _event=None) -> str | None:
        if self.expand_level_apply_job:
            self.after_cancel(self.expand_level_apply_job)
        self.expand_level_apply_job = self.after(180, self._apply_expand_level_from_control)
        return None

    def _change_expand_level(self, delta: int) -> None:
        level = max(1, min(20, self._normalized_expand_level() + delta))
        self.expand_level_var.set(level)
        self._apply_expand_level_from_control()

    def _change_expand_level_from_button(self, delta: int, _event=None) -> str:
        self._change_expand_level(delta)
        return "break"

    def _apply_expand_level_from_control(self, _event=None) -> str | None:
        if self.expand_level_apply_job:
            self.after_cancel(self.expand_level_apply_job)
            self.expand_level_apply_job = None
        level = self._normalized_expand_level()
        if self.expand_level_var.get() != level:
            self.expand_level_var.set(level)
        if not self.nodes:
            return "break" if _event else None
        before = tuple(node.collapsed for node in self.nodes)
        self._set_expand_to_level(level, render=False)
        after = tuple(node.collapsed for node in self.nodes)
        if before != after:
            self._after_tree_change(f"已展開到 L{level}")
        return "break" if _event else None

    def _normalized_expand_level(self) -> int:
        try:
            level = int(self.expand_level_var.get())
        except (tk.TclError, ValueError):
            level = int(self.settings.get("defaultExpandLevel", 2))
        return max(1, min(20, level))

    def _set_expand_to_level(self, max_level: int, render: bool = False) -> None:
        for node in self.nodes:
            node.collapsed = bool(node.children and node.level + 1 >= max_level)
        if render:
            self.render_tree()

    def toggle_sidebar(self) -> None:
        if self.sidebar_visible:
            self.main_pane.forget(self.input_frame)
            self.sidebar_visible = False
            self.sidebar_button_text.set("顯示側欄")
            self.status_var.set("已隱藏側欄")
        else:
            self.main_pane.insert(0, self.input_frame, weight=1)
            self.sidebar_visible = True
            self.sidebar_button_text.set("隱藏側欄")
            self.status_var.set("已顯示側欄")
        self.after_idle(lambda: self._redraw_tree_viewport(force=True))

    def expand_selected_subtree(self) -> None:
        node_id = self.selected_node_id or self.hover_node_id
        if not node_id or node_id not in self.node_map:
            self.status_var.set("請先選取要展開的節點")
            return
        changed = self._apply_expand_subtree(node_id)
        if not changed:
            self.status_var.set("此節點沒有可展開的子節點")
            return
        self._after_tree_change("已展開此子樹")
        self._scroll_to_node(node_id)

    def _apply_expand_subtree(self, node_id: str) -> int:
        changed = 0
        for current_id in [node_id] + self._descendant_ids(node_id):
            node = self.node_map.get(current_id)
            if node and node.children and node.collapsed:
                node.collapsed = False
                changed += 1
        return changed

    def _descendant_ids(self, node_id: str) -> list[str]:
        result: list[str] = []
        root = self.node_map.get(node_id)
        if not root:
            return result
        stack = list(reversed(root.children))
        while stack:
            current_id = stack.pop()
            result.append(current_id)
            child = self.node_map.get(current_id)
            if child:
                stack.extend(reversed(child.children))
        return result

    def focus_selected_branch(self) -> None:
        node_id = self.selected_node_id or self.hover_node_id
        if not node_id or node_id not in self.node_map:
            self.status_var.set("請先選取要單獨顯示的分支")
            return
        self.branch_focus_node_id = node_id
        node = self.node_map[node_id]
        if node.children:
            node.collapsed = False
        self.render_tree()
        self._scroll_to_node(node_id)
        self._update_breadcrumb()
        self.status_var.set(f"目前只顯示此分支：{node.title}")

    def show_full_tree(self) -> None:
        if not self.branch_focus_node_id:
            self.status_var.set("目前已是完整圖")
            return
        self.branch_focus_node_id = None
        self.render_tree()
        if self.selected_node_id:
            self._scroll_to_node(self.selected_node_id)
        self._update_breadcrumb()
        self.status_var.set("已回到完整圖")

    def go_root(self) -> None:
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self._draw_overlay()
        self._redraw_tree_viewport(force=True)

    def reset_view(self) -> None:
        self.zoom = float(self.settings.get("defaultZoom", 1.0))
        self.go_root()
        self.render_tree()

    def zoom_in(self) -> None:
        self._set_zoom(self.zoom * self._zoom_factor(1))

    def zoom_out(self) -> None:
        self._set_zoom(self.zoom * self._zoom_factor(-1))

    def _zoom_in_from_button(self, _event=None) -> str:
        self.zoom_in()
        return "break"

    def _zoom_out_from_button(self, _event=None) -> str:
        self.zoom_out()
        return "break"

    def reset_zoom(self) -> None:
        self.visible_nodes = self._visible_nodes()
        if not self.visible_nodes:
            self._set_zoom(1.0)
            return
        viewport_w = max(1, self.canvas.winfo_width())
        viewport_h = max(1, self.canvas.winfo_height())
        if viewport_w <= 1 or viewport_h <= 1:
            self._set_zoom(1.0)
            return
        self._set_zoom(self._fit_view_zoom(viewport_w, viewport_h))
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self._redraw_tree_viewport(force=True)
        self.status_var.set("已最適化顯示目前展開的階層圖")

    def _draw_pan_pad(self) -> None:
        self.pan_pad.delete("all")
        self.pan_pad.create_oval(4, 4, 54, 54, fill=self.SURFACE_BG, outline=self.BORDER, width=2)
        self.pan_pad.create_oval(20, 20, 38, 38, fill="#dbeafe", outline="#94a3b8")
        self.pan_pad.create_text(29, 12, text="▲", fill=self.ACCENT, font=("Microsoft JhengHei UI", 9, "bold"))
        self.pan_pad.create_text(29, 46, text="▼", fill=self.ACCENT, font=("Microsoft JhengHei UI", 9, "bold"))
        self.pan_pad.create_text(12, 29, text="◀", fill=self.ACCENT, font=("Microsoft JhengHei UI", 9, "bold"))
        self.pan_pad.create_text(46, 29, text="▶", fill=self.ACCENT, font=("Microsoft JhengHei UI", 9, "bold"))
        self.pan_pad.create_text(29, 29, text="手", fill="#1e3a8a", font=("Microsoft JhengHei UI", 8, "bold"))

    def _on_pan_pad_click(self, event) -> str:
        dx = event.x - 29
        dy = event.y - 29
        if dx * dx + dy * dy <= 100:
            self.go_root()
            self.status_var.set("已回到根節點")
            return "break"
        if abs(dx) > abs(dy):
            self._pan_canvas(1 if dx > 0 else -1, 0)
        else:
            self._pan_canvas(0, 1 if dy > 0 else -1)
        return "break"

    def _pan_canvas(self, dx: int, dy: int) -> None:
        scroll_region = self.canvas.cget("scrollregion")
        if not scroll_region:
            return
        sx0, sy0, sx1, sy1 = [float(part) for part in str(scroll_region).split()]
        content_w = max(1.0, sx1 - sx0)
        content_h = max(1.0, sy1 - sy0)
        view_w = max(1, self.canvas.winfo_width())
        view_h = max(1, self.canvas.winfo_height())
        current_x = self.canvas.canvasx(0) - sx0
        current_y = self.canvas.canvasy(0) - sy0
        target_x = max(0.0, min(max(0.0, content_w - view_w), current_x + dx * view_w * 0.45))
        target_y = max(0.0, min(max(0.0, content_h - view_h), current_y + dy * view_h * 0.45))
        self.canvas.xview_moveto(target_x / content_w)
        self.canvas.yview_moveto(target_y / content_h)
        self._redraw_tree_viewport(force=True)
        direction = {(0, -1): "上", (0, 1): "下", (-1, 0): "左", (1, 0): "右"}.get((dx, dy), "")
        self.status_var.set(f"已向{direction}移動畫面" if direction else "已移動畫面")

    def _on_zoom_slider(self, value) -> None:
        if self.zoom_slider_updating:
            return
        if self.zoom_slider_apply_job:
            self.after_cancel(self.zoom_slider_apply_job)
        self.zoom_slider_apply_job = self.after(90, self._apply_zoom_slider_value)

    def _apply_zoom_slider_value(self) -> None:
        self.zoom_slider_apply_job = None
        try:
            target_zoom = float(self.zoom_slider_var.get()) / 1000
        except (TypeError, ValueError):
            return
        self._set_zoom(target_zoom)

    def _sync_zoom_slider(self) -> None:
        if not hasattr(self, "zoom_slider_var"):
            return
        self.zoom_slider_updating = True
        try:
            self.zoom_slider_var.set(max(1, min(3000, self.zoom * 1000)))
        finally:
            self.zoom_slider_updating = False

    def _is_zoom_text_unreadable(self) -> bool:
        base_size = float(self.settings.get("nodeFontSize", self.NODE_FONT_SIZE))
        return base_size * self.zoom < 6

    def _zoom_factor(self, direction: int) -> float:
        step = 0.15
        if self._is_zoom_text_unreadable():
            step *= 3
        return 1 + step if direction > 0 else max(0.05, 1 - step)

    def _set_zoom(self, value: float) -> None:
        self.pending_wheel_zoom = None
        if self.wheel_zoom_apply_job:
            try:
                self.after_cancel(self.wheel_zoom_apply_job)
            except tk.TclError:
                pass
            self.wheel_zoom_apply_job = None
        self._apply_zoom(value)

    def _apply_zoom(self, value: float) -> None:
        is_zooming_out = value < self.zoom
        if value < self.zoom:
            value = self._clamp_zoom_out_to_fit_floor(value)
        self.zoom = max(0.001, min(3.0, value))
        self.document.setdefault("viewState", {})["zoom"] = self.zoom
        self.render_tree()
        self._sync_zoom_slider()
        if is_zooming_out and self._tree_fits_current_view():
            self.canvas.xview_moveto(0)
            self.canvas.yview_moveto(0)
            self._redraw_tree_viewport(force=True)

    def _clamp_zoom_out_to_fit_floor(self, requested_zoom: float) -> float:
        if not self.visible_nodes:
            self.visible_nodes = self._visible_nodes()
        if not self.visible_nodes:
            return requested_zoom

        viewport_w = max(1, self.canvas.winfo_width())
        viewport_h = max(1, self.canvas.winfo_height())
        if viewport_w <= 1 or viewport_h <= 1:
            return requested_zoom

        current_zoom = max(self.zoom, 0.001)
        if self._tree_fits_view_for_zoom(current_zoom, viewport_w, viewport_h):
            return self.zoom

        requested_zoom = max(0.001, requested_zoom)
        if not self._tree_fits_view_for_zoom(requested_zoom, viewport_w, viewport_h):
            return requested_zoom

        lo = requested_zoom
        hi = current_zoom
        for _ in range(18):
            mid = (lo + hi) / 2
            if self._tree_fits_view_for_zoom(mid, viewport_w, viewport_h):
                lo = mid
            else:
                hi = mid
        return lo

    def _refresh_wrap_button_text(self) -> None:
        self.wrap_button_text.set("自動換行：開" if self.auto_wrap_node_text else "自動換行：關")

    def toggle_node_text_wrap(self) -> None:
        self.auto_wrap_node_text = not self.auto_wrap_node_text
        self.settings["autoWrapNodeText"] = self.auto_wrap_node_text
        save_settings(self.settings_path, self.settings)
        self._clear_layout_caches()
        self._refresh_wrap_button_text()
        self.render_tree()
        self.status_var.set("節點文字自動換行已開啟" if self.auto_wrap_node_text else "節點文字自動換行已關閉")

    def _on_ctrl_wheel(self, event) -> str:
        base_zoom = self.pending_wheel_zoom if self.pending_wheel_zoom is not None else self.zoom
        direction = 1 if event.delta > 0 else -1
        self.pending_wheel_zoom = base_zoom * self._zoom_factor(direction)
        if not self.wheel_zoom_apply_job:
            self.wheel_zoom_apply_job = self.after(8, self._apply_pending_wheel_zoom)
        return "break"

    def _apply_pending_wheel_zoom(self) -> None:
        self.wheel_zoom_apply_job = None
        if self.pending_wheel_zoom is None:
            return
        target_zoom = self.pending_wheel_zoom
        self.pending_wheel_zoom = None
        self._apply_zoom(target_zoom)

    def search(self) -> None:
        raw_keyword = self.search_var.get().strip()
        keyword = raw_keyword.casefold()
        self._highlight_input_search(raw_keyword)
        if not keyword:
            self.search_results = []
        elif self.search_corpus:
            self.search_results = [node_id for node_id, searchable in self.search_corpus if keyword in searchable]
        else:
            self.search_results = search_nodes(self.nodes, self.search_var.get())
        self.search_index = 0 if self.search_results else -1
        self.search_revision += 1
        self._refresh_search_listbox()
        if not self.search_results:
            self.render_tree()
            if self.input_search_matches:
                self.status_var.set(self._search_status_text("右側階層圖找不到搜尋結果"))
            else:
                self.status_var.set("找不到搜尋結果")
            return
        self._focus_search_result()
        self.status_var.set(self._search_status_text(f"搜尋結果：{self.search_index + 1} / {len(self.search_results)}"))

    def _submit_search_from_entry(self, _event=None) -> str:
        now = time.monotonic()
        if now - self.search_submit_guard < 0.2:
            return "break"
        self.search_submit_guard = now
        self.after(1, self.search)
        return "break"

    def next_result(self) -> None:
        if not self.search_results and not self.input_search_matches:
            self.search()
            return
        if self.search_results:
            self.search_index = (self.search_index + 1) % len(self.search_results)
            self._focus_search_result()
        if self.input_search_matches:
            self._move_input_search_current(1)
        self.status_var.set(self._search_status_text(
            f"搜尋結果：{self.search_index + 1} / {len(self.search_results)}" if self.search_results else "右側階層圖找不到搜尋結果"
        ))

    def prev_result(self) -> None:
        if not self.search_results and not self.input_search_matches:
            self.search()
            return
        if self.search_results:
            self.search_index = (self.search_index - 1) % len(self.search_results)
            self._focus_search_result()
        if self.input_search_matches:
            self._move_input_search_current(-1)
        self.status_var.set(self._search_status_text(
            f"搜尋結果：{self.search_index + 1} / {len(self.search_results)}" if self.search_results else "右側階層圖找不到搜尋結果"
        ))

    def clear_search(self) -> None:
        self.search_results = []
        self.search_index = -1
        self._clear_input_search_highlights()
        self.search_revision += 1
        self.search_var.set("")
        self.search_listbox.delete(0, tk.END)
        self.render_tree()
        self.status_var.set("已清除搜尋")

    def _highlight_input_search(self, query: str) -> None:
        self._clear_input_search_highlights()
        if not query:
            return
        self.input_text.tag_configure("input_search_hit", background="#7c2d12", foreground=self.TEXT_FG)
        self.input_text.tag_configure("input_search_current", background="#facc15", foreground="#020617")
        start = "1.0"
        while True:
            pos = self.input_text.search(query, start, stopindex=tk.END, nocase=True)
            if not pos:
                break
            end = f"{pos}+{len(query)}c"
            self.input_text.tag_add("input_search_hit", pos, end)
            self.input_search_matches.append((pos, end))
            start = end
        if self.input_search_matches:
            self.input_text.tag_raise("input_search_current")
            self._set_input_search_current(0)

    def _clear_input_search_highlights(self) -> None:
        self.input_text.tag_remove("input_search_hit", "1.0", tk.END)
        self.input_text.tag_remove("input_search_current", "1.0", tk.END)
        self.input_search_matches = []
        self.input_search_index = -1

    def _set_input_search_current(self, index: int) -> None:
        if not self.input_search_matches:
            self.input_search_index = -1
            return
        self.input_text.tag_remove("input_search_current", "1.0", tk.END)
        self.input_search_index = index % len(self.input_search_matches)
        pos, end = self.input_search_matches[self.input_search_index]
        self.input_text.tag_add("input_search_current", pos, end)
        self.input_text.see(pos)

    def _move_input_search_current(self, delta: int) -> None:
        if self.input_search_matches:
            self._set_input_search_current(self.input_search_index + delta)

    def _search_status_text(self, right_text: str) -> str:
        if self.input_search_matches:
            return f"{right_text}；左側輸入區：{self.input_search_index + 1} / {len(self.input_search_matches)}"
        return f"{right_text}；左側輸入區找不到搜尋文字" if self.search_var.get().strip() else right_text

    def expand_search_path(self) -> None:
        if self.search_index < 0 or not self.search_results:
            return
        target_id = self.search_results[self.search_index]
        for ancestor_id in ancestors_for(target_id, self.node_map):
            self.node_map[ancestor_id].collapsed = False
        self.render_tree()

    def _focus_search_result(self) -> None:
        target_id = self.search_results[self.search_index]
        self._push_history(self.selected_node_id, target_id)
        self.selected_node_id = target_id
        for ancestor_id in ancestors_for(target_id, self.node_map):
            self.node_map[ancestor_id].collapsed = False
        self.render_tree()
        self._scroll_to_node(target_id)
        self._update_breadcrumb()
        self.status_var.set(f"搜尋結果：{self.search_index + 1} / {len(self.search_results)}")

    def _refresh_search_listbox(self) -> None:
        self.search_listbox.delete(0, tk.END)
        for index, node_id in enumerate(self.search_results, start=1):
            node = self.node_map.get(node_id)
            if node:
                self.search_listbox.insert(tk.END, f"{index}. L{node.level + 1} {self._node_path(node_id)}")

    def _on_search_listbox_open(self, _event) -> None:
        selection = self.search_listbox.curselection()
        if not selection:
            return
        self.search_index = selection[0]
        self._focus_search_result()

    def go_back_history(self) -> None:
        while self.search_history:
            node_id = self.search_history.pop()
            if node_id in self.node_map:
                self.selected_node_id = node_id
                for ancestor_id in ancestors_for(node_id, self.node_map):
                    self.node_map[ancestor_id].collapsed = False
                self.render_tree()
                self._scroll_to_node(node_id)
                self._refresh_history_listbox()
                self._update_breadcrumb()
                self.status_var.set("已回到上一個位置")
                return
        self.status_var.set("沒有上一個位置")

    def _push_history(self, previous_id: str | None, next_id: str | None = None) -> None:
        if previous_id and previous_id != next_id and previous_id in self.node_map:
            self.search_history.append(previous_id)
            self.search_history = self.search_history[-50:]
            self._refresh_history_listbox()

    def _refresh_history_listbox(self) -> None:
        if not hasattr(self, "history_listbox"):
            return
        self.history_listbox.delete(0, tk.END)
        for index, node_id in enumerate(reversed(self.search_history), start=1):
            path = self._node_path(node_id)
            if path:
                self.history_listbox.insert(tk.END, f"{index}. {path}")

    def _on_history_listbox_open(self, _event) -> None:
        selection = self.history_listbox.curselection()
        if not selection:
            return
        history_ids = list(reversed(self.search_history))
        if selection[0] >= len(history_ids):
            return
        target_id = history_ids[selection[0]]
        if target_id not in self.node_map:
            return
        self._push_history(self.selected_node_id, target_id)
        self.selected_node_id = target_id
        for ancestor_id in ancestors_for(target_id, self.node_map):
            self.node_map[ancestor_id].collapsed = False
        self.render_tree()
        self._scroll_to_node(target_id)
        self._update_breadcrumb()
        self.status_var.set("已跳到瀏覽歷史位置")

    def _node_path(self, node_id: str) -> str:
        cached = self.node_path_cache.get(node_id)
        if cached:
            return cached
        node = self.node_map.get(node_id)
        if not node:
            return ""
        parts = [node.title]
        while node and node.parentId:
            node = self.node_map.get(node.parentId)
            if node:
                parts.append(node.title)
        return " > ".join(reversed(parts))

    def _update_breadcrumb(self) -> None:
        if not self.selected_node_id:
            self.breadcrumb_var.set("目前位置：")
            return
        path = self._node_path(self.selected_node_id)
        self.breadcrumb_var.set(f"目前位置：{path}" if path else "目前位置：")

    def open_settings(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("設定")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        dialog.configure(bg=self.PANEL_BG)
        frame = ttk.Frame(dialog, padding=16)
        frame.grid(row=0, column=0, sticky="nsew")

        ttk.Label(frame, text="電腦記憶體容量").grid(row=0, column=0, sticky="w", pady=4)
        user_var = tk.StringVar(value=str(self.settings.get("userMemoryGB", 16)))
        ttk.Entry(frame, textvariable=user_var, width=18).grid(row=0, column=1, sticky="w", pady=4)
        ttk.Label(frame, text="GB").grid(row=0, column=2, sticky="w", pady=4)

        ttk.Label(frame, text="Windows 系統保留記憶體").grid(row=1, column=0, sticky="w", pady=4)
        reserved_var = tk.StringVar(value=str(self.settings.get("windowsReservedMemoryGB", 10)))
        ttk.Entry(frame, textvariable=reserved_var, width=18).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Label(frame, text="GB").grid(row=1, column=2, sticky="w", pady=4)

        overlay_var = tk.BooleanVar(value=bool(self.settings.get("memoryLimitOverlayEnabled", True)))
        ttk.Checkbutton(frame, text="顯示效能資訊浮層", variable=overlay_var).grid(row=2, column=0, columnspan=3, sticky="w", pady=8)

        ttk.Label(frame, text="預設展開層級").grid(row=3, column=0, sticky="w", pady=4)
        default_expand_var = tk.StringVar(value=str(self.settings.get("defaultExpandLevel", 2)))
        ttk.Entry(frame, textvariable=default_expand_var, width=18).grid(row=3, column=1, sticky="w", pady=4)
        ttk.Label(frame, text="層").grid(row=3, column=2, sticky="w", pady=4)

        ttk.Label(frame, text="節點寬度").grid(row=4, column=0, sticky="w", pady=4)
        node_width_var = tk.StringVar(value=str(self.settings.get("nodeWidth", 240)))
        ttk.Entry(frame, textvariable=node_width_var, width=18).grid(row=4, column=1, sticky="w", pady=4)
        ttk.Label(frame, text="px").grid(row=4, column=2, sticky="w", pady=4)

        ttk.Label(frame, text="節點字級").grid(row=5, column=0, sticky="w", pady=4)
        node_font_var = tk.StringVar(value=str(self.settings.get("nodeFontSize", 13)))
        ttk.Entry(frame, textvariable=node_font_var, width=18).grid(row=5, column=1, sticky="w", pady=4)

        ttk.Label(frame, text="預設縮放比例").grid(row=6, column=0, sticky="w", pady=4)
        default_zoom_var = tk.StringVar(value=str(self.settings.get("defaultZoom", 1.0)))
        ttk.Entry(frame, textvariable=default_zoom_var, width=18).grid(row=6, column=1, sticky="w", pady=4)
        ttk.Label(frame, text="例如 1.0").grid(row=6, column=2, sticky="w", pady=4)

        ttk.Label(frame, text="長節點顯示模式").grid(row=7, column=0, sticky="w", pady=4)
        text_mode_labels = {"paren": "括號換行", "single": "單行", "multi": "較完整分行"}
        text_mode_var = tk.StringVar(value=text_mode_labels.get(str(self.settings.get("nodeTextMode", "paren")), "括號換行"))
        ttk.Combobox(frame, textvariable=text_mode_var, values=list(text_mode_labels.values()), state="readonly", width=16).grid(row=7, column=1, sticky="w", pady=4)

        ttk.Label(frame, text="版面密度").grid(row=8, column=0, sticky="w", pady=4)
        density_labels = {"compact": "緊湊", "normal": "標準", "loose": "寬鬆"}
        density_var = tk.StringVar(value=density_labels.get(str(self.settings.get("layoutDensity", "normal")), "標準"))
        ttk.Combobox(frame, textvariable=density_var, values=list(density_labels.values()), state="readonly", width=16).grid(row=8, column=1, sticky="w", pady=4)

        ttk.Label(frame, text="輸出檔名與時間時區").grid(row=9, column=0, sticky="w", pady=4)
        timezone_labels = {
            "UTC-12": -12,
            "UTC-8": -8,
            "UTC-5": -5,
            "UTC+0": 0,
            "UTC+1": 1,
            "UTC+8": 8,
            "UTC+9": 9,
            "UTC+10": 10,
        }
        current_tz = float(self.settings.get("timezoneOffsetHours", 8))
        timezone_var = tk.StringVar(value=next((label for label, offset in timezone_labels.items() if offset == current_tz), "UTC+8"))
        ttk.Combobox(frame, textvariable=timezone_var, values=list(timezone_labels.keys()), state="readonly", width=16).grid(row=9, column=1, sticky="w", pady=4)

        preview = ttk.Label(frame, justify="left")
        preview.grid(row=10, column=0, columnspan=3, sticky="w", pady=8)

        def refresh_preview() -> None:
            total, reserved, error = validate_memory_settings(user_var.get(), reserved_var.get())
            if error:
                preview.configure(text=error)
                return
            available = max(total - reserved, 0)
            limits = estimate_limits(available)
            selected_tz = timezone_labels.get(timezone_var.get(), 8)
            preview.configure(
                text=(
                    f"目前推薦上限預覽區\n"
                    f"非 Windows 系統需求可用記憶體：{available:.2f}GB\n"
                    f"建議文字上限：{limits.textChars:,} 字\n"
                    f"建議總節點上限：{limits.totalNodes:,}\n"
                    f"建議第一階層節點上限：{limits.firstLevelNodes:,}\n"
                    f"建議同時展開節點上限：{limits.expandedNodes:,}\n"
                    f"目前預設輸出檔名：{export_basename(selected_tz)}"
                )
            )

        def save() -> None:
            total, reserved, error = validate_memory_settings(user_var.get(), reserved_var.get())
            if error:
                messagebox.showerror("設定錯誤", error)
                return
            if total < 4:
                messagebox.showwarning("設定提醒", "低於 4GB 可能不適合載入大型階層圖，建議減少同時展開節點。")
            if total > 256:
                messagebox.showinfo("設定提醒", "超過 256GB 可能不是一般個人電腦常見配置，程式仍會保存此設定。")
            try:
                default_expand = max(1, int(float(default_expand_var.get())))
                node_width = max(160, min(520, int(float(node_width_var.get()))))
                node_font = max(10, min(28, int(float(node_font_var.get()))))
                default_zoom = max(0.001, min(3.0, float(default_zoom_var.get())))
            except ValueError:
                messagebox.showerror("設定錯誤", "展開層級、節點寬度、節點字級與縮放比例都必須是數字。")
                return
            self.settings["userMemoryGB"] = total
            self.settings["windowsReservedMemoryGB"] = reserved
            self.settings["memoryLimitOverlayEnabled"] = overlay_var.get()
            self.settings["defaultExpandLevel"] = default_expand
            self.settings["nodeWidth"] = node_width
            self.settings["nodeFontSize"] = node_font
            self.settings["defaultZoom"] = default_zoom
            self.settings["nodeTextMode"] = next((key for key, label in text_mode_labels.items() if label == text_mode_var.get()), "paren")
            self.settings["layoutDensity"] = next((key for key, label in density_labels.items() if label == density_var.get()), "normal")
            self.settings["timezoneOffsetHours"] = timezone_labels.get(timezone_var.get(), 8)
            self.node_text_mode = str(self.settings["nodeTextMode"])
            self._clear_layout_caches()
            try:
                save_settings(self.settings_path, self.settings)
            except Exception:
                messagebox.showerror("設定錯誤", "設定儲存失敗，請確認程式是否具有寫入權限。")
                return
            self.expand_level_var.set(default_expand)
            dialog.destroy()
            self.update_stats()
            self.render_tree()

        def restore_default() -> None:
            user_var.set("16")
            reserved_var.set("10")
            overlay_var.set(True)
            default_expand_var.set("2")
            node_width_var.set("240")
            node_font_var.set("13")
            default_zoom_var.set("1.0")
            text_mode_var.set("括號換行")
            density_var.set("標準")
            timezone_var.set("UTC+8")
            refresh_preview()

        for variable in (user_var, reserved_var, timezone_var):
            variable.trace_add("write", lambda *_args: refresh_preview())
        refresh_preview()

        button_row = ttk.Frame(frame)
        button_row.grid(row=11, column=0, columnspan=3, sticky="e", pady=(12, 0))
        ttk.Button(button_row, text="還原預設值", command=restore_default).pack(side=tk.LEFT, padx=4)
        ttk.Button(button_row, text="取消", command=dialog.destroy).pack(side=tk.LEFT, padx=4)
        ttk.Button(button_row, text="儲存設定", command=save).pack(side=tk.LEFT, padx=4)

    def _set_document(self, document: dict, path: Path | None, apply_default_expand: bool = False) -> None:
        self.document = document
        self.current_list_path = path
        nodes = nodes_from_document(document)
        self._set_nodes(nodes, apply_default_expand=apply_default_expand)
        self.input_text.delete("1.0", tk.END)
        if nodes:
            self.input_text.insert("1.0", "\n".join(node.originalText for node in nodes))
        if path:
            self.settings["lastListPath"] = str(path)
            save_settings(self.settings_path, self.settings)
        self.dirty = False
        self.status_var.set(f"已載入 {len(nodes)} 個節點")

    def _set_nodes(self, nodes: list[Node], apply_default_expand: bool = False) -> None:
        self.nodes = nodes
        self.node_map = {node.id: node for node in nodes}
        self._rebuild_node_indexes()
        self._clear_layout_caches()
        self.zoom = float(self.document.get("viewState", {}).get("zoom", 1.0))
        self.search_results = []
        self.search_index = -1
        if hasattr(self, "input_text"):
            self._clear_input_search_highlights()
        self.search_revision += 1
        self.search_history = []
        self.selected_node_id = None
        self.hover_node_id = None
        self.branch_focus_node_id = None
        if apply_default_expand:
            self._set_expand_to_level(int(self.settings.get("defaultExpandLevel", 2)), render=False)
        if hasattr(self, "search_listbox"):
            self.search_listbox.delete(0, tk.END)
        self._refresh_history_listbox()
        self._update_breadcrumb()
        self.update_stats()
        self.render_tree()
        self._maybe_prompt_large_graph_strategy()

    def _maybe_prompt_large_graph_strategy(self) -> None:
        threshold = int(float(self.settings.get("largeGraphNodePromptThreshold", 10000)))
        if len(self.nodes) < threshold:
            return
        key = f"{self.document.get('listId', '')}:{len(self.nodes)}"
        message = (
            f"此清單共有 {len(self.nodes):,} 個節點。建議預設只展開到 L2，"
            "需要局部查看時使用「只顯示此分支」或「展開此子樹」。"
        )
        self.status_var.set(message)
        if self.large_graph_notice_key == key:
            return
        self.large_graph_notice_key = key
        messagebox.showinfo(
            "大型階層圖建議",
            (
                f"此清單共有 {len(self.nodes):,} 個節點。\n\n"
                "建議維持預設只展開到 L2。\n"
                "查看局部內容時，可先選取節點後使用「只顯示此分支」或「展開此子樹」。\n"
                "需要恢復全貌時，使用「回到完整圖」。"
            ),
        )

    def _rebuild_node_indexes(self) -> None:
        self.node_path_cache.clear()
        self.reference_title_map.clear()
        self.reference_normalized_map.clear()
        self.reference_target_cache.clear()
        self.reference_resolution_cache.clear()
        self.search_corpus.clear()
        for node in self.nodes:
            parent_path = self.node_path_cache.get(node.parentId or "")
            path = f"{parent_path} > {node.title}" if parent_path else self._build_node_path(node.id)
            self.node_path_cache[node.id] = path
            self.search_corpus.append((node.id, f"{node.title}\n{path}".casefold()))
            self.reference_title_map.setdefault(node.title, node)
            self.reference_normalized_map.setdefault(self._normalize_reference_title(node.title), node)

    def _build_node_path(self, node_id: str) -> str:
        node = self.node_map.get(node_id)
        if not node:
            return ""
        parts = [node.title]
        seen = {node.id}
        while node and node.parentId and node.parentId not in seen:
            seen.add(node.parentId)
            node = self.node_map.get(node.parentId)
            if node:
                parts.append(node.title)
        return " > ".join(reversed(parts))

    def _clear_layout_caches(self) -> None:
        self.text_measure_cache.clear()
        self.node_size_cache.clear()
        self.level_label_width_cache.clear()
        self.last_view_key = None

    def _sync_document_from_nodes(self) -> None:
        self.document["nodes"] = [node.to_dict() for node in self.nodes]
        self.document.setdefault("viewState", {})["zoom"] = self.zoom
        self.document["memoryStatusSnapshot"] = self.stats

    def render_tree(self) -> None:
        self._destroy_node_text_widgets()
        self._destroy_overlay_text_widgets()
        self.canvas.delete("all")
        self.node_items.clear()
        self.node_lines.clear()
        self.node_positions.clear()
        self.node_ref_targets.clear()
        self.visible_nodes = self._visible_nodes()
        self._enforce_fit_view_zoom_floor()
        layout = self._tree_layout_for_zoom(self.zoom, self.visible_nodes)
        self.node_positions = layout["node_positions"]

        if self.visible_nodes:
            self.canvas.configure(scrollregion=(0, 0, layout["scroll_width"], layout["scroll_height"]))
            self.last_view_key = None
            self._draw_tree_viewport(layout["label_font"], layout["meta_font"], force=True)
        else:
            self.canvas.create_text(40, 40, text="請貼上階層文字，或匯入 TXT 後解析。", anchor="nw", fill=self.TEXT_FG, font=self.EMPTY_FONT)
            self.canvas.configure(scrollregion=(0, 0, 900, 600))

        self.update_stats()
        self._draw_overlay()
        self._sync_zoom_slider()
        view_label = "分支模式" if self.branch_focus_node_id else "完整圖"
        self.status_var.set(
            f"節點 {len(self.nodes)}；顯示 {len(self.visible_nodes)}；{view_label}；縮放 {int(self.zoom * 100)}%；狀態 {self.stats.get('status', '安全')}"
        )

    def _enforce_fit_view_zoom_floor(self) -> None:
        if not self.visible_nodes:
            return
        viewport_w = max(1, self.canvas.winfo_width())
        viewport_h = max(1, self.canvas.winfo_height())
        if viewport_w <= 1 or viewport_h <= 1:
            return
        width, height = self._tree_scroll_size_for_zoom(self.zoom)
        if width >= viewport_w or height >= viewport_h:
            return
        self.zoom = self._fit_view_zoom(viewport_w, viewport_h)
        self.document.setdefault("viewState", {})["zoom"] = self.zoom

    def _tree_fits_view_for_zoom(self, z: float, viewport_w: int, viewport_h: int) -> bool:
        width, height = self._tree_scroll_size_for_zoom(z)
        return width <= viewport_w and height <= viewport_h

    def _tree_fits_current_view(self) -> bool:
        return self._tree_fits_view_for_zoom(
            self.zoom,
            max(1, self.canvas.winfo_width()),
            max(1, self.canvas.winfo_height()),
        )

    def _tree_scroll_size_for_zoom(self, z: float) -> tuple[int, int]:
        visible_nodes = self.visible_nodes or self._visible_nodes()
        if not visible_nodes:
            return (1, 1)
        layout = self._tree_layout_for_zoom(z, visible_nodes)
        return (layout["scroll_width"], layout["scroll_height"])

    def _tree_layout_for_zoom(self, z: float, visible_nodes: list[Node]) -> dict[str, object]:
        base_node_w = int(float(self.settings.get("nodeWidth", 240)) * z)
        y_gap = self._layout_gap(z)
        x_gap = int(70 * z)
        margin = int(24 * z)
        font_size = max(1, int(float(self.settings.get("nodeFontSize", self.NODE_FONT_SIZE)) * z))
        label_font = ("Microsoft JhengHei UI", font_size)
        meta_font = ("Times New Roman", max(1, int(self.NODE_META_FONT_SIZE * z)))
        label_measure = tkfont.Font(font=label_font)
        node_sizes: dict[str, tuple[int, int]] = {}

        for node in visible_nodes:
            ref_target = self._extract_reference_target(node.title)
            node_w = self._node_width(node, base_node_w, label_measure, z, bool(ref_target))
            node_h = self._node_height(node, node_w, font_size, z)
            node_sizes[node.id] = (node_w, node_h)

        positions = self._layout_visible_tree(node_sizes, margin, x_gap, y_gap, visible_nodes)
        node_positions = {
            node_id: (x, y, x + w, y + h)
            for node_id, (x, y, w, h) in positions.items()
        }
        width = max((box[2] for box in node_positions.values()), default=1) + margin
        height = max((box[3] for box in node_positions.values()), default=1) + self._blank_row_height(font_size, z)
        return {
            "node_positions": node_positions,
            "scroll_width": width,
            "scroll_height": height,
            "label_font": label_font,
            "meta_font": meta_font,
        }


    def _fit_view_zoom(self, viewport_w: int, viewport_h: int) -> float:
        lo = 0.001
        hi = max(self.zoom, 0.001)
        while self._tree_fits_view_for_zoom(hi, viewport_w, viewport_h) and hi < 3.0:
            hi = min(3.0, hi * 1.5)
            if hi == 3.0:
                break
        if self._tree_fits_view_for_zoom(hi, viewport_w, viewport_h):
            return hi
        for _ in range(18):
            mid = (lo + hi) / 2
            if self._tree_fits_view_for_zoom(mid, viewport_w, viewport_h):
                lo = mid
            else:
                hi = mid
        return lo

    def _blank_row_height(self, font_size: int, z: float) -> int:
        return self._node_height_from_lines([""], font_size, z)

    def _layout_gap(self, z: float) -> int:
        density = str(self.settings.get("layoutDensity", "normal"))
        base_gap = {"compact": 14, "normal": 24, "loose": 38}.get(density, 24)
        return int(base_gap * z)

    def _layout_visible_tree(
        self,
        node_sizes: dict[str, tuple[int, int]],
        margin: int,
        x_gap: int,
        y_gap: int,
        visible_nodes: list[Node] | None = None,
    ) -> dict[str, tuple[int, int, int, int]]:
        positions: dict[str, tuple[int, int, int, int]] = {}
        active_nodes = visible_nodes if visible_nodes is not None else self.visible_nodes
        visible_ids = {node.id for node in active_nodes}
        roots = [node for node in active_nodes if not node.parentId or node.parentId not in visible_ids]

        def visible_children(node: Node) -> list[Node]:
            if node.collapsed:
                return []
            return [self.node_map[child_id] for child_id in node.children if child_id in visible_ids and child_id in self.node_map]

        def place(node: Node, x: int, y_cursor: int) -> int:
            node_w, node_h = node_sizes[node.id]
            children = visible_children(node)
            if not children:
                positions[node.id] = (x, y_cursor, node_w, node_h)
                return y_cursor + node_h + y_gap

            child_cursor = y_cursor
            child_x = x + node_w + x_gap
            for child in children:
                child_cursor = place(child, child_x, child_cursor)

            first_child = positions[children[0].id]
            node_y = first_child[1]
            positions[node.id] = (x, node_y, node_w, node_h)
            return max(child_cursor, node_y + node_h + y_gap)

        y_cursor = margin
        for root in roots:
            y_cursor = place(root, margin, y_cursor)
        return positions

    def _redraw_tree_viewport(self, force: bool = False) -> None:
        if not self.visible_nodes:
            return
        z = self.zoom
        font_size = max(1, int(float(self.settings.get("nodeFontSize", self.NODE_FONT_SIZE)) * z))
        label_font = ("Microsoft JhengHei UI", font_size)
        meta_font = ("Times New Roman", max(1, int(self.NODE_META_FONT_SIZE * z)))
        view_key = self._viewport_view_key()
        if not force and view_key == self.last_view_key:
            self._draw_overlay()
            self._draw_minimap()
            return
        self.canvas.delete("tree")
        self._destroy_node_text_widgets()
        self.node_items.clear()
        self.node_lines.clear()
        self._draw_tree_viewport(label_font, meta_font, force=True)
        self._draw_overlay()
        self._draw_minimap()

    def _destroy_node_text_widgets(self) -> None:
        for widget in self.node_text_widgets:
            try:
                widget.destroy()
            except tk.TclError:
                pass
        self.node_text_widgets.clear()

    def _destroy_overlay_text_widgets(self) -> None:
        for widget in self.overlay_text_widgets:
            try:
                widget.destroy()
            except tk.TclError:
                pass
        self.overlay_text_widgets.clear()

    def _schedule_viewport_redraw(self, delay: int = 45, force: bool = False) -> None:
        if self.is_closing:
            return
        if force:
            self.viewport_redraw_force = True
        if self.viewport_redraw_job:
            self.after_cancel(self.viewport_redraw_job)
        self.viewport_redraw_job = self.after(delay, self._run_scheduled_viewport_redraw)

    def _run_scheduled_viewport_redraw(self) -> None:
        self.viewport_redraw_job = None
        force = self.viewport_redraw_force
        self.viewport_redraw_force = False
        self._redraw_tree_viewport(force=force)

    def _viewport_draw_sets(self) -> tuple[set[str], set[str]]:
        viewport = self._viewport_box(180)
        visible_ids = {node.id for node in self.visible_nodes if self._intersects(self.node_positions.get(node.id), viewport)}
        relation_ids = set(visible_ids)
        for node_id in list(visible_ids):
            node = self.node_map.get(node_id)
            if node and node.parentId:
                relation_ids.add(node.parentId)
            if node:
                relation_ids.update(node.children)
        return visible_ids, relation_ids

    def _viewport_view_key(self) -> tuple:
        visible_ids, relation_ids = self._viewport_draw_sets()
        return (
            tuple(sorted(visible_ids)),
            tuple(sorted(relation_ids)),
            self.selected_node_id,
            self.hover_node_id,
            self.search_revision,
            self.search_index,
            round(self.zoom, 3),
        )

    def _draw_tree_viewport(self, label_font, meta_font, force: bool = False) -> None:
        visible_ids, relation_ids = self._viewport_draw_sets()
        self.last_view_key = self._viewport_view_key()

        z = self.zoom
        label_font_size = int(label_font[1]) if len(label_font) > 1 else self.NODE_FONT_SIZE
        lightweight_labels = self._use_lightweight_node_labels(len(visible_ids), label_font_size)
        for node in self.visible_nodes:
            if node.id not in relation_ids or node.parentId not in self.node_positions or node.id not in self.node_positions:
                continue
            if node.parentId:
                parent_box = self.node_positions[node.parentId]
                child_box = self.node_positions[node.id]
                color = self.ACCENT if self._is_hover_related(node.id) else "#64748b"
                width = max(1, int((3 if self._is_hover_related(node.id) else 2) * z))
                p_mid_y = (parent_box[1] + parent_box[3]) // 2
                c_mid_y = (child_box[1] + child_box[3]) // 2
                mid_x = parent_box[2] + int(28 * z)
                line = self.canvas.create_line(
                    parent_box[2],
                    p_mid_y,
                    mid_x,
                    p_mid_y,
                    mid_x,
                    c_mid_y,
                    child_box[0],
                    c_mid_y,
                    fill=color,
                    width=width,
                    tags=("tree", "line", node.id),
                )
                self.node_lines.setdefault(node.id, []).append(line)

        for node in self.visible_nodes:
            if node.id not in visible_ids:
                continue
            x0, y0, x1, y1 = self.node_positions[node.id]
            is_hit = node.id in self.search_results
            is_current = self.search_index >= 0 and self.search_index < len(self.search_results) and node.id == self.search_results[self.search_index]
            is_selected = node.id == self.selected_node_id
            is_hover = self._is_hover_related(node.id)
            fill = self.SEARCH_CURRENT if is_current else self.SEARCH_HIT if is_hit else self.SURFACE_BG
            outline = "#facc15" if is_selected else self.ACCENT if is_hit or is_hover else self.BORDER
            rect = self.canvas.create_rectangle(x0, y0, x1, y1, fill=fill, outline=outline, width=3 if is_selected else 2, tags=("tree", "node", node.id))
            self.node_items[node.id] = rect
            prefix = self._node_prefix(node)
            ref_target = self._extract_reference_target(node.title)
            level_slot_w = self._level_label_slot_width(node, z)
            text_w = max(1, int((x1 - x0) - (56 if ref_target else 20) * z - level_slot_w))
            text_h = max(1, int((y1 - y0) - 24 * z))
            node_text = "\n".join(self._node_text_lines(node.title, prefix))
            if lightweight_labels:
                self.canvas.create_text(
                    x0 + max(1, int(10 * z)),
                    y0 + max(1, int(10 * z)),
                    anchor="nw",
                    text=node_text,
                    fill=self.TEXT_FG,
                    font=label_font,
                    width=text_w,
                    tags=("tree", "node", node.id),
                )
            else:
                text_widget = self._create_selectable_text_widget(
                    node_text,
                    label_font,
                    fill,
                    self.TEXT_FG,
                )
                text_widget.bind("<Enter>", lambda _event, node_id=node.id: self._set_hover_node(node_id))
                text_widget.bind("<Leave>", lambda _event: self._set_hover_node(None))
                text_widget.bind("<Button-1>", lambda _event, node_id=node.id: self._activate_node(node_id))
                text_widget.bind("<Button-3>", lambda event, node_id=node.id: self._show_node_level_menu(event, node_id))
                text_widget.bind("<Control-Button-1>", lambda event, node_id=node.id: self._show_node_level_menu(event, node_id))
                self.node_text_widgets.append(text_widget)
                self.canvas.create_window(
                    x0 + 10 * z,
                    y0 + 10 * z,
                    anchor="nw",
                    window=text_widget,
                    width=text_w,
                    height=text_h,
                    tags=("tree", "node", node.id),
                )
            if ref_target:
                self.node_ref_targets[node.id] = ref_target
                ref_exists = self._find_reference_node(ref_target, node.id) is not None
                bx0 = x1 - int(38 * z)
                by0 = y0 + int(8 * z)
                bx1 = x1 - int(10 * z)
                by1 = y0 + int(34 * z)
                button_w = max(24, bx1 - bx0)
                button_h = max(22, by1 - by0)
                ref_button = tk.Button(
                    self.canvas,
                    text="↗" if ref_exists else "!",
                    command=lambda node_id=node.id: self._request_reference_jump(node_id),
                    takefocus=0,
                    cursor="hand2",
                    bg="#0f766e" if ref_exists else "#7c2d12",
                    fg=self.TEXT_FG,
                    activebackground="#14b8a6" if ref_exists else "#b45309",
                    activeforeground=self.TEXT_FG,
                    disabledforeground=self.MUTED_FG,
                    relief="solid",
                    bd=1,
                    highlightthickness=1,
                    highlightbackground=self.ACCENT if ref_exists else "#facc15",
                    highlightcolor=self.ACCENT if ref_exists else "#facc15",
                    font=("Times New Roman", max(9, int(14 * z)), "bold"),
                    padx=0,
                    pady=0,
                )
                ref_button.bind("<ButtonPress-1>", lambda _event, node_id=node.id: self._request_reference_jump(node_id), add="+")
                ref_button.bind("<ButtonRelease-1>", lambda _event, node_id=node.id: self._request_reference_jump(node_id), add="+")
                self.node_text_widgets.append(ref_button)
                self.canvas.create_window(
                    (bx0 + bx1) // 2,
                    (by0 + by1) // 2,
                    width=button_w,
                    height=button_h,
                    window=ref_button,
                    tags=("tree", "node", "ref", node.id),
                )
            if lightweight_labels:
                self.canvas.create_text(
                    x1 - max(1, int(8 * z)),
                    y1 - max(1, int(8 * z)),
                    anchor="se",
                    text=f"L{node.level + 1}",
                    fill=self.MUTED_FG,
                    font=meta_font,
                    tags=("tree", "node", "level", node.id),
                )
            else:
                level_widget = self._create_selectable_text_widget(
                    f"L{node.level + 1}",
                    meta_font,
                    fill,
                    self.MUTED_FG,
                    justify="right",
                )
                level_widget.bind("<Enter>", lambda _event, node_id=node.id: self._set_hover_node(node_id))
                level_widget.bind("<Leave>", lambda _event: self._set_hover_node(None))
                level_widget.bind("<Button-1>", lambda _event, node_id=node.id: self._select_node_without_toggle(node_id))
                level_widget.bind("<Button-3>", lambda event, node_id=node.id: self._show_node_level_menu(event, node_id))
                level_widget.bind("<Control-Button-1>", lambda event, node_id=node.id: self._show_node_level_menu(event, node_id))
                level_widget.bind("<FocusIn>", lambda _event, node_id=node.id: self._select_node_without_toggle(node_id))
                self.node_text_widgets.append(level_widget)
                self.canvas.create_window(
                    x1 - 8 * z,
                    y1 - 8 * z,
                    anchor="se",
                    window=level_widget,
                    width=level_slot_w,
                    height=max(1, int(22 * z)),
                    tags=("tree", "node", node.id),
                )
        self._draw_minimap()

    def _use_lightweight_node_labels(self, visible_count: int, font_size: int) -> bool:
        return font_size <= 5 or (visible_count >= 500 and font_size <= 8)

    def _create_selectable_text_widget(self, text: str, font, bg: str, fg: str, justify: str = "left") -> tk.Text:
        widget = tk.Text(
            self.canvas,
            wrap="none",
            height=max(1, text.count("\n") + 1),
            width=1,
            borderwidth=0,
            highlightthickness=0,
            padx=0,
            pady=0,
            bg=bg,
            fg=fg,
            insertbackground=fg,
            selectbackground="#facc15",
            selectforeground="#020617",
            font=font,
            cursor="xterm",
            takefocus=True,
        )
        widget.insert("1.0", text)
        widget.tag_add("all_text", "1.0", "end-1c")
        widget.tag_configure("all_text", justify=justify)
        widget.bind("<Control-a>", self._select_all_text_widget)
        widget.bind("<Control-A>", self._select_all_text_widget)
        widget.bind("<KeyPress>", self._block_selectable_text_edit)
        return widget

    def _select_all_text_widget(self, event) -> str:
        widget = event.widget
        widget.tag_add(tk.SEL, "1.0", "end-1c")
        widget.mark_set(tk.INSERT, "end-1c")
        widget.see(tk.INSERT)
        return "break"

    def _block_selectable_text_edit(self, event) -> str | None:
        if event.state & 0x4 and event.keysym.lower() in {"a", "c"}:
            return None
        if event.keysym in {"Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next"}:
            return None
        return "break"

    def _node_prefix(self, node: Node) -> str:
        return "＋ " if node.children and node.collapsed else "－ " if node.children else "  "

    def _node_text_lines(self, title: str, prefix: str = "") -> list[str]:
        lines = title_lines_for_display(title, self.auto_wrap_node_text, self.node_text_mode)
        if prefix:
            lines[0] = f"{prefix}{lines[0]}"
        return lines

    def _node_width(self, node: Node, base_node_w: int, label_measure: tkfont.Font, z: float, has_ref_button: bool) -> int:
        font_size = label_measure.cget("size")
        meta_font_size = max(1, int(self.NODE_META_FONT_SIZE * z))
        cache_key = (
            node.id,
            node.title,
            bool(node.children),
            node.collapsed,
            base_node_w,
            int(font_size),
            meta_font_size,
            round(z, 3),
            has_ref_button,
            self.auto_wrap_node_text,
            self.node_text_mode,
        )
        if cache_key in self.node_size_cache:
            return self.node_size_cache[cache_key][0]
        lines = self._node_text_lines(node.title, self._node_prefix(node))
        text_w = max((self._measure_text(line, label_measure) for line in lines), default=0)
        last_line_w = self._measure_text(lines[-1] if lines else "", label_measure)
        level_slot_w = self._level_label_slot_width(node, z)
        side_padding = int((28 + (46 if has_ref_button else 0)) * z)
        level_gap = int(18 * z)
        width = max(base_node_w, text_w + side_padding + level_slot_w, last_line_w + side_padding + level_gap + level_slot_w)
        height = self._node_height_from_lines(lines, int(font_size), z)
        self.node_size_cache[cache_key] = (width, height)
        return width

    def _level_label_slot_width(self, node: Node, z: float) -> int:
        meta_font_size = max(10, int(self.NODE_META_FONT_SIZE * z))
        cache = self.__dict__.get("level_label_width_cache")
        cache_key = (node.level, meta_font_size, round(z, 3))
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        meta_measure = tkfont.Font(family="Times New Roman", size=meta_font_size)
        level_w = self._measure_text(f"L{node.level + 1}", meta_measure)
        width = max(1, int(level_w + 24 * z))
        if cache is not None:
            cache[cache_key] = width
        return width

    def _node_height(self, node: Node, node_w: int, font_size: int, z: float) -> int:
        cache_key = (
            node.id,
            node.title,
            bool(node.children),
            node.collapsed,
            node_w,
            font_size,
            round(z, 3),
            self.auto_wrap_node_text,
            self.node_text_mode,
        )
        if cache_key in self.node_size_cache:
            return self.node_size_cache[cache_key][1]
        lines = self._node_text_lines(node.title, self._node_prefix(node))
        height = self._node_height_from_lines(lines, font_size, z)
        self.node_size_cache[cache_key] = (node_w, height)
        return height

    def _node_height_from_lines(self, lines: list[str], font_size: int, z: float) -> int:
        line_count = max(1, len(lines))
        line_gap = max(0, int(8 * z))
        vertical_padding = max(0, int(30 * z))
        return max(1, int(64 * z), int(line_count * (font_size + line_gap) + vertical_padding))

    def _measure_text(self, text: str, label_measure: tkfont.Font) -> int:
        font_size = int(label_measure.cget("size"))
        cache_key = (font_size, text)
        cached = self.text_measure_cache.get(cache_key)
        if cached is not None:
            return cached
        width = label_measure.measure(text)
        self.text_measure_cache[cache_key] = width
        return width

    def _viewport_box(self, pad: int = 0) -> tuple[float, float, float, float]:
        left = self.canvas.canvasx(0) - pad
        top = self.canvas.canvasy(0) - pad
        right = self.canvas.canvasx(self.canvas.winfo_width()) + pad
        bottom = self.canvas.canvasy(self.canvas.winfo_height()) + pad
        return left, top, right, bottom

    def _intersects(self, box: tuple[int, int, int, int] | None, viewport: tuple[float, float, float, float]) -> bool:
        if not box:
            return False
        x0, y0, x1, y1 = box
        vx0, vy0, vx1, vy1 = viewport
        return x1 >= vx0 and x0 <= vx1 and y1 >= vy0 and y0 <= vy1

    def _is_hover_related(self, node_id: str) -> bool:
        if not self.hover_node_id:
            return False
        if node_id == self.hover_node_id:
            return True
        hover = self.node_map.get(self.hover_node_id)
        return bool(hover and (node_id == hover.parentId or node_id in hover.children))

    def _visible_nodes(self) -> list[Node]:
        if self.branch_focus_node_id in self.node_map:
            roots = [self.node_map[self.branch_focus_node_id]]
        else:
            roots = [node for node in self.nodes if not node.parentId]
        result: list[Node] = []

        def walk(node: Node) -> None:
            result.append(node)
            if node.collapsed:
                return
            for child_id in node.children:
                child = self.node_map.get(child_id)
                if child:
                    walk(child)

        for root in roots:
            walk(root)
        return result

    def _canvas_top_tags_at_event(self, event) -> tuple[str, ...]:
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        items = self.canvas.find_overlapping(x, y, x, y)
        if not items:
            return ()
        return self.canvas.gettags(items[-1])

    def _on_canvas_button_press(self, event) -> str | None:
        tags = self._canvas_top_tags_at_event(event)
        node_id = next((tag for tag in tags if tag.startswith("node-")), None)
        if node_id:
            self.canvas_pan_active = False
            self.canvas_pan_start = None
            self.canvas_pan_moved = False
            return None
        self.canvas_pan_active = True
        self.canvas_pan_moved = False
        self.canvas_pan_start = (event.x, event.y)
        self.canvas.scan_mark(event.x, event.y)
        self.canvas.configure(cursor="fleur")
        return "break"

    def _on_canvas_drag(self, event) -> str | None:
        if not self.canvas_pan_active or not self.canvas_pan_start:
            return None
        start_x, start_y = self.canvas_pan_start
        if abs(event.x - start_x) > 3 or abs(event.y - start_y) > 3:
            self.canvas_pan_moved = True
        self.canvas.scan_dragto(event.x, event.y, gain=1)
        self._schedule_viewport_redraw(delay=20, force=True)
        return "break"

    def _on_canvas_button_release(self, event) -> str | None:
        if self.canvas_pan_active:
            moved = self.canvas_pan_moved
            self.canvas_pan_active = False
            self.canvas_pan_moved = False
            self.canvas_pan_start = None
            self.canvas.configure(cursor="")
            self._redraw_tree_viewport(force=True)
            if moved:
                self.status_var.set("已移動畫面")
            else:
                self._clear_node_selection()
            return "break"
        self._on_canvas_click(event)
        return None

    def _on_canvas_click(self, event) -> None:
        tags = self._canvas_top_tags_at_event(event)
        if not tags:
            self._clear_node_selection()
            return
        node_id = next((tag for tag in tags if tag.startswith("node-")), None)
        if not node_id:
            self._clear_node_selection()
            return
        if "ref" in tags:
            self._jump_to_reference(node_id)
            return
        if "level" in tags:
            self._select_node_without_toggle(node_id)
            return
        self._activate_node(node_id)

    def _on_canvas_context_menu(self, event) -> str | None:
        tags = self._canvas_top_tags_at_event(event)
        node_id = next((tag for tag in tags if tag.startswith("node-")), None)
        if not node_id:
            return None
        return self._show_node_level_menu(event, node_id)

    def _show_node_level_menu(self, event, node_id: str) -> str:
        node = self.node_map.get(node_id)
        if not node:
            return "break"
        self._select_node_without_toggle(node_id)
        menu = tk.Menu(
            self,
            tearoff=0,
            bg=self.SURFACE_BG,
            fg=self.TEXT_FG,
            activebackground=self.SURFACE_ACTIVE,
            activeforeground=self.TEXT_FG,
            font=("Microsoft JhengHei UI", 13),
        )
        menu.add_command(label="增加階層", command=lambda node_id=node_id: self._change_node_level_from_menu(node_id, 1))
        menu.add_command(label="降低階層", command=lambda node_id=node_id: self._change_node_level_from_menu(node_id, -1))
        menu.add_separator()
        menu.add_command(label="手動輸入階層", command=lambda node_id=node_id: self._prompt_node_level_from_menu(node_id))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def _change_node_level_from_menu(self, node_id: str, delta: int) -> None:
        self._apply_node_level_delta(node_id, delta)

    def _prompt_node_level_from_menu(self, node_id: str) -> None:
        node = self.node_map.get(node_id)
        if not node:
            return
        target_level = simpledialog.askinteger(
            "手動輸入階層",
            "請輸入新的階層（1-20）：",
            initialvalue=node.level + 1,
            minvalue=1,
            maxvalue=20,
            parent=self,
        )
        if target_level is None:
            return
        self._apply_node_level_delta(node_id, int(target_level) - (node.level + 1))

    def _apply_node_level_delta(self, node_id: str, delta: int) -> None:
        node = self.node_map.get(node_id)
        if not node or delta == 0:
            return
        subtree_ids = self._subtree_node_ids(node_id)
        subtree_nodes = [item for item in self.nodes if item.id in subtree_ids]
        if not subtree_nodes:
            return
        min_level = min(item.level for item in subtree_nodes)
        max_level = max(item.level for item in subtree_nodes)
        adjusted_delta = max(-min_level, min(delta, 19 - max_level))
        if adjusted_delta == 0:
            self.status_var.set("此節點已在可調整的階層邊界。")
            return
        for item in subtree_nodes:
            item.level += adjusted_delta
            item.originalText = manual_entry_line(item.title, item.level + 1)
            item.updatedAt = time.strftime("%Y-%m-%d %H:%M:%S")
        self._rebuild_tree_relationships_from_levels()
        self._sync_input_text_from_nodes()
        self._rebuild_node_indexes()
        self._clear_layout_caches()
        self.search_results = []
        self.search_index = -1
        self.search_revision += 1
        self.selected_node_id = node_id
        self.update_stats()
        self._after_tree_change(f"已調整階層：{node.title} -> L{node.level + 1}")

    def _subtree_node_ids(self, node_id: str) -> set[str]:
        result: set[str] = set()

        def walk(current_id: str) -> None:
            if current_id in result:
                return
            result.add(current_id)
            current = self.node_map.get(current_id)
            if not current:
                return
            for child_id in current.children:
                walk(child_id)

        walk(node_id)
        return result

    def _rebuild_tree_relationships_from_levels(self) -> None:
        level_stack: dict[int, str] = {}
        for node in self.nodes:
            node.children = []
            node.parentId = None
        for node in self.nodes:
            node.level = max(0, min(19, int(node.level)))
            parent_id = next((level_stack[level] for level in range(node.level - 1, -1, -1) if level in level_stack), None)
            if parent_id is None and node.level > 0:
                node.level = 0
            else:
                node.parentId = parent_id
                if parent_id and parent_id in self.node_map:
                    self.node_map[parent_id].children.append(node.id)
            node.originalText = manual_entry_line(node.title, node.level + 1)
            level_stack[node.level] = node.id
            for stale_level in [level for level in level_stack if level > node.level]:
                del level_stack[stale_level]

    def _sync_input_text_from_nodes(self) -> None:
        if not hasattr(self, "input_text"):
            return
        self.input_text.delete("1.0", tk.END)
        if self.nodes:
            self.input_text.insert("1.0", "\n".join(node.originalText for node in self.nodes))

    def _clear_node_selection(self) -> None:
        if not self.selected_node_id:
            return
        self.selected_node_id = None
        self._update_breadcrumb()
        self._schedule_viewport_redraw(delay=20, force=True)
        self.status_var.set("已取消選取")

    def _activate_node(self, node_id: str) -> str:
        node = self.node_map.get(node_id)
        if node and node.children:
            node.collapsed = not node.collapsed
            self._after_tree_change("已更新展開/收縮狀態")
        else:
            self.status_var.set(f"此節點沒有子階層：{node.title if node else node_id}")
        return "break"

    def _select_node_without_toggle(self, node_id: str) -> str:
        if self.selected_node_id != node_id:
            self._push_history(self.selected_node_id, node_id)
            self.selected_node_id = node_id
            self._update_breadcrumb()
            self._schedule_viewport_redraw(delay=20, force=True)
        node = self.node_map.get(node_id)
        self.status_var.set(f"已選取：{node.title if node else node_id}")
        return "break"

    def _set_hover_node(self, node_id: str | None) -> None:
        if node_id != self.hover_node_id:
            self.hover_node_id = node_id
            self._schedule_viewport_redraw(delay=20, force=True)

    def _extract_reference_target(self, title: str) -> str | None:
        cache = self.__dict__.get("reference_target_cache")
        if cache is not None and title in cache:
            return cache[title]
        match = re.search(r"詳細資訊請參考[:：]\s*([^）)\n]+)", title)
        if not match:
            if cache is not None:
                cache[title] = None
            return None
        target = match.group(1).strip()
        if cache is not None:
            cache[title] = target
        return target

    def _jump_to_reference(self, source_node_id: str) -> None:
        target_title = self.node_ref_targets.get(source_node_id)
        if not target_title:
            return
        target = self._find_reference_node(target_title, source_node_id)
        if not target:
            self.status_var.set(f"找不到參考目標：{target_title}")
            return
        self._push_history(self.selected_node_id, target.id)
        self.selected_node_id = target.id
        self.branch_focus_node_id = None
        for ancestor_id in ancestors_for(target.id, self.node_map):
            ancestor = self.node_map.get(ancestor_id)
            if ancestor:
                ancestor.collapsed = False
        self.render_tree()
        self._scroll_to_node(target.id)
        self._update_breadcrumb()
        self.status_var.set(f"已跳到參考目標：{target.title}")

    def _request_reference_jump(self, source_node_id: str) -> None:
        now = time.monotonic()
        if self.reference_jump_guard:
            last_node_id, last_time = self.reference_jump_guard
            if last_node_id == source_node_id and now - last_time < 0.35:
                return
        self.reference_jump_guard = (source_node_id, now)
        self.after(1, lambda: self._jump_to_reference(source_node_id))

    def _find_reference_node(self, target_title: str, source_node_id: str | None = None) -> Node | None:
        cache = self.__dict__.get("reference_resolution_cache")
        cache_key = (target_title, source_node_id)
        if cache is not None and cache_key in cache:
            return cache[cache_key]
        source = self.node_map.get(source_node_id or "")
        if source:
            contextual = self._find_contextual_reference_node(target_title, source)
            if contextual:
                if cache is not None:
                    cache[cache_key] = contextual
                return contextual
        normalized_target = self._normalize_reference_title(target_title)
        target = self.reference_title_map.get(target_title) or self.reference_normalized_map.get(normalized_target)
        if cache is not None:
            cache[cache_key] = target
        return target

    def _find_contextual_reference_node(self, target_title: str, source: Node) -> Node | None:
        normalized_target = self._normalize_reference_title(target_title)
        source_signature = self._reference_signature(source.title)
        source_number = self._reference_number(source.title)
        source_parent_label = self._reference_parent_label(source)
        best: tuple[float, Node] | None = None
        for candidate in self.nodes:
            if candidate.id == source.id:
                continue
            candidate_normalized = self._normalize_reference_title(candidate.title)
            if normalized_target and normalized_target not in candidate_normalized:
                continue
            score = self._reference_candidate_score(
                source,
                candidate,
                normalized_target,
                source_signature,
                source_number,
                source_parent_label,
            )
            if best is None or score > best[0]:
                best = (score, candidate)
        if best and best[0] >= 2.0:
            return best[1]
        return None

    def _reference_candidate_score(
        self,
        source: Node,
        candidate: Node,
        normalized_target: str,
        source_signature: tuple[str, str] | None,
        source_number: int | None,
        source_parent_label: str,
    ) -> float:
        source_title = self._strip_reference_suffix(self._normalize_reference_title(source.title))
        candidate_title = self._strip_reference_suffix(self._normalize_reference_title(candidate.title))
        score = SequenceMatcher(None, source_title, candidate_title).ratio()
        if normalized_target and normalized_target in candidate_title:
            score += 1.0
        if self._node_is_under_reference_target(candidate, normalized_target):
            score += 2.0
            if self._reference_signature(candidate.title) or self._reference_number(candidate.title) is not None:
                score += 2.5
            elif source_signature:
                score -= 1.0
        if self._extract_reference_target(candidate.title):
            score -= 3.0
        else:
            score += 1.25
        candidate_parent_label = self._reference_parent_label(candidate)
        if source_parent_label and candidate_parent_label == source_parent_label:
            score += 1.5
        elif candidate.parentId == source.parentId:
            score += 0.25
        candidate_signature = self._reference_signature(candidate.title)
        if source_signature and candidate_signature == source_signature:
            score += 2.0
        candidate_number = self._reference_number(candidate.title)
        if source_number is not None and candidate_number is not None:
            distance = abs(candidate_number - source_number)
            score += 2.0 if distance == 0 else max(0.0, 1.25 - distance * 0.25)
            if candidate_number > source_number:
                score += 0.15
        return score

    def _node_is_under_reference_target(self, node: Node, normalized_target: str) -> bool:
        if not normalized_target:
            return False
        current: Node | None = node
        seen: set[str] = set()
        while current and current.id not in seen:
            seen.add(current.id)
            if self._normalize_reference_title(current.title) == normalized_target:
                return True
            current = self.node_map.get(current.parentId or "")
        return False

    def _reference_parent_label(self, node: Node) -> str:
        parent = self.node_map.get(node.parentId or "")
        if not parent:
            return ""
        return self._normalize_reference_title(parent.title)

    def _reference_signature(self, title: str) -> tuple[str, str] | None:
        match = re.search(r"【([^】]+)】", title)
        if not match:
            return None
        label = match.group(1)
        label = re.sub(r"\s*\d+\s*$", "", label).strip()
        if "-" not in label:
            return (self._normalize_reference_title(label), "")
        route, category = label.split("-", 1)
        category = re.sub(r"\s*\d+\s*$", "", category).strip()
        return (self._normalize_reference_title(route), self._normalize_reference_title(category))

    def _reference_number(self, title: str) -> int | None:
        match = re.search(r"【[^】]*?(\d+)】", title)
        if not match:
            return None
        return int(match.group(1))

    def _strip_reference_suffix(self, title: str) -> str:
        return re.sub(r"（\s*詳細資訊請參考[:：].*?）", "", title).strip()

    def _normalize_reference_title(self, title: str) -> str:
        text = self._strip_reference_suffix(title)
        text = re.sub(r"^[^\w\u4e00-\u9fff]+", "", text).strip()
        return re.sub(r"\s+", " ", text)

    def _on_canvas_motion(self, event) -> None:
        item = self.canvas.find_closest(self.canvas.canvasx(event.x), self.canvas.canvasy(event.y))
        node_id = None
        if item:
            tags = self.canvas.gettags(item[0])
            node_id = next((tag for tag in tags if tag.startswith("node-")), None)
        self._set_hover_node(node_id)

    def _on_canvas_leave(self, _event) -> None:
        self._set_hover_node(None)

    def _after_tree_change(self, message: str) -> None:
        self._mark_dirty(message)
        self.render_tree()
        self._update_breadcrumb()
        self.status_var.set(message)

    def _mark_dirty(self, message: str = "已有未儲存變更") -> None:
        if self.is_closing:
            return
        self.dirty = True
        self.status_var.set(message)
        self._schedule_autosave()

    def _schedule_autosave(self) -> None:
        if self.is_closing:
            return
        if self.autosave_job:
            self.after_cancel(self.autosave_job)
        self.autosave_job = self.after(1800, self._autosave)

    def _autosave(self) -> None:
        self.autosave_job = None
        if not self.nodes:
            return
        try:
            self._sync_document_from_nodes()
            target = self.base_dir / "data" / "lists" / "autosave-current.json"
            save_list_document(self.base_dir, self.document, target)
            self.status_var.set(f"已自動儲存草稿：{target}")
        except Exception:
            self.status_var.set("自動儲存失敗，請使用手動儲存。")

    def _shortcut_save(self, _event) -> str:
        self.save_list()
        return "break"

    def _shortcut_find(self, _event) -> str:
        if self.focus_get() == self.input_text:
            self._open_input_find()
            return "break"
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, tk.END)
        return "break"

    def _shortcut_copy(self, _event) -> str | None:
        if self.focus_get() == self.input_text:
            return None
        focused = self.focus_get()
        if isinstance(focused, tk.Listbox):
            return self._copy_listbox_selection_from_widget(focused)
        if isinstance(focused, tk.Text):
            try:
                if focused.tag_ranges(tk.SEL):
                    return None
            except tk.TclError:
                pass
        node_id = self.selected_node_id or self.hover_node_id
        node = self.node_map.get(node_id or "")
        if not node:
            return None
        text = f"{node.title}\n完整路徑：{self._node_path(node.id)}"
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_var.set("已複製右側節點文字與完整路徑")
        return "break"

    def _copy_listbox_selection(self, event) -> str:
        return self._copy_listbox_selection_from_widget(event.widget)

    def _copy_listbox_selection_from_widget(self, widget: tk.Listbox) -> str:
        selection = widget.curselection()
        if not selection:
            return "break"
        text = widget.get(selection[0])
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status_var.set("已複製選取項目")
        return "break"

    def _open_input_find(self) -> None:
        dialog = tk.Toplevel(self)
        dialog.title("搜尋左側輸入文字")
        dialog.transient(self)
        dialog.configure(bg=self.PANEL_BG)
        dialog.resizable(False, False)
        frame = ttk.Frame(dialog, padding=12)
        frame.grid(row=0, column=0, sticky="nsew")
        ttk.Label(frame, text="搜尋文字").grid(row=0, column=0, sticky="w", padx=(0, 6))
        query_var = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=query_var, width=32)
        entry.grid(row=0, column=1, sticky="ew", padx=(0, 6))

        def find_next() -> None:
            query = query_var.get()
            self.input_text.tag_remove("input_find", "1.0", tk.END)
            self.input_text.tag_configure("input_find", background="#7c2d12", foreground=self.TEXT_FG)
            if not query:
                return
            start = self.input_text.index(tk.INSERT)
            pos = self.input_text.search(query, start, stopindex=tk.END, nocase=True)
            if not pos:
                pos = self.input_text.search(query, "1.0", stopindex=tk.END, nocase=True)
            if not pos:
                self.status_var.set("左側輸入區找不到搜尋文字")
                return
            end = f"{pos}+{len(query)}c"
            self.input_text.tag_add("input_find", pos, end)
            self.input_text.mark_set(tk.INSERT, end)
            self.input_text.see(pos)
            self.input_text.focus_set()
            self.status_var.set(f"左側輸入區已找到：{query}")

        ttk.Button(frame, text="找下一個", command=find_next).grid(row=0, column=2, padx=(0, 6))
        ttk.Button(frame, text="關閉", command=dialog.destroy).grid(row=0, column=3)
        entry.bind("<Return>", lambda _event: find_next())
        entry.focus_set()

    def _scroll_to_node(self, node_id: str) -> None:
        box = self.node_positions.get(node_id)
        if not box:
            self.render_tree()
            box = self.node_positions.get(node_id)
        if not box:
            return
        x0, y0, x1, y1 = box
        scroll_region = self.canvas.cget("scrollregion")
        if not scroll_region:
            return
        sx0, sy0, sx1, sy1 = [float(part) for part in str(scroll_region).split()]
        view_w = max(1, self.canvas.winfo_width())
        view_h = max(1, self.canvas.winfo_height())
        target_x = max(0, min(1, (x0 - sx0 - view_w * 0.25) / max(1, sx1 - sx0)))
        target_y = max(0, min(1, (y0 - sy0 - view_h * 0.35) / max(1, sy1 - sy0)))
        self.canvas.xview_moveto(target_x)
        self.canvas.yview_moveto(target_y)
        self._redraw_tree_viewport(force=True)

    def _draw_overlay(self) -> None:
        self.canvas.delete("overlay")
        self._destroy_overlay_text_widgets()
        if not self.settings.get("memoryLimitOverlayEnabled", True):
            return
        self.update_stats()
        width = self.canvas.winfo_width()
        if width < 100:
            return
        x_right = self.canvas.canvasx(width - 14)
        y_top = self.canvas.canvasy(14)
        overlay_w = 390
        overlay_h = 64
        x_left = x_right - overlay_w
        self.canvas.create_rectangle(
            x_left,
            y_top,
            x_right,
            y_top + overlay_h,
            fill=self.SURFACE_BG,
            outline=self.BORDER,
            stipple="gray25",
            tags="overlay",
        )
        line1 = f"記憶體：{self.memory_gb:.2f}GB / {self._available_gb():.2f}GB"
        line2 = f"狀態：{self.stats.get('status', '安全')}；節點：{self.stats.get('totalNodes', 0)} / {self.stats.get('limitTotalNodes', 0)}"
        overlay_text = self._create_selectable_text_widget(f"{line1}\n{line2}", self.OVERLAY_FONT, self.SURFACE_BG, self.TEXT_FG)
        self.overlay_text_widgets.append(overlay_text)
        self.canvas.create_window(
            x_left + 12,
            y_top + 8,
            anchor="nw",
            window=overlay_text,
            width=overlay_w - 24,
            height=overlay_h - 16,
            tags="overlay",
        )

    def _draw_minimap(self) -> None:
        self.minimap.delete("all")
        if not self.node_positions:
            self.minimap.create_text(60, 24, text="定位", fill=self.MUTED_FG, font=self.UI_FONT)
            return
        geometry = self._minimap_geometry()
        if not geometry:
            return
        sx0, sy0, sx1, sy1, scale, offset_x, offset_y, content_w, content_h = geometry
        for node in self.visible_nodes:
            box = self.node_positions.get(node.id)
            if not box:
                continue
            x0, y0, x1, y1 = box
            color = self.ACCENT if node.id == self.selected_node_id else "#64748b"
            self.minimap.create_rectangle(
                offset_x + (x0 - sx0) * scale,
                offset_y + (y0 - sy0) * scale,
                offset_x + max((x0 - sx0) * scale + 2, (x1 - sx0) * scale),
                offset_y + max((y0 - sy0) * scale + 2, (y1 - sy0) * scale),
                fill=color,
                outline="",
            )
        vx0, vy0, vx1, vy1 = self._viewport_box(0)
        self.minimap.create_rectangle(
            offset_x + (vx0 - sx0) * scale,
            offset_y + (vy0 - sy0) * scale,
            offset_x + (vx1 - sx0) * scale,
            offset_y + (vy1 - sy0) * scale,
            outline="#facc15",
            width=2,
        )

    def _on_minimap_click(self, event) -> None:
        geometry = self._minimap_geometry()
        if not geometry:
            return
        sx0, sy0, sx1, sy1, scale, offset_x, offset_y, content_w, content_h = geometry
        x_ratio = max(0, min(1, (event.x - offset_x) / max(1, content_w * scale)))
        y_ratio = max(0, min(1, (event.y - offset_y) / max(1, content_h * scale)))
        view_w = max(1, self.canvas.winfo_width())
        view_h = max(1, self.canvas.winfo_height())
        self.canvas.xview_moveto(max(0, min(1, (x_ratio * content_w - view_w / 2) / content_w)))
        self.canvas.yview_moveto(max(0, min(1, (y_ratio * content_h - view_h / 2) / content_h)))
        self._redraw_tree_viewport(force=True)

    def _minimap_geometry(self) -> tuple[float, float, float, float, float, float, float, float, float] | None:
        scroll_region = self.canvas.cget("scrollregion")
        if not scroll_region:
            return None
        sx0, sy0, sx1, sy1 = [float(part) for part in str(scroll_region).split()]
        content_w = max(1, sx1 - sx0)
        content_h = max(1, sy1 - sy0)
        mini_w = max(1, self.minimap.winfo_width() - 12)
        mini_h = max(1, self.minimap.winfo_height() - 12)
        scale = min(mini_w / content_w, mini_h / content_h)
        offset_x = 6 + (mini_w - content_w * scale) / 2
        offset_y = 6 + (mini_h - content_h * scale) / 2
        return sx0, sy0, sx1, sy1, scale, offset_x, offset_y, content_w, content_h

    def update_stats(self) -> None:
        self.stats = collect_stats(self.nodes, self.memory_gb, self._available_gb())

    def _update_performance_loop(self) -> None:
        if self.is_closing:
            return
        self.memory_gb, self.memory_is_estimated = current_process_memory_gb()
        self.update_stats()
        self._draw_overlay()
        self.performance_job = self.after(4000, self._update_performance_loop)

    def _available_gb(self) -> float:
        return max(float(self.settings.get("availableNonWindowsMemoryGB", 12)), 0.1)

    def _xview(self, *args) -> None:
        self.canvas.xview(*args)
        self._schedule_viewport_redraw()

    def _yview(self, *args) -> None:
        self.canvas.yview(*args)
        self._schedule_viewport_redraw()

    def _confirm_discard_changes(self) -> bool:
        if not self.dirty:
            return True
        choice = messagebox.askyesnocancel("尚未儲存", "目前清單尚未儲存，是否先儲存？")
        if choice is None:
            return False
        if choice:
            self.save_list()
        return True

    def _on_close(self) -> None:
        if not self._confirm_discard_changes():
            return
        self.is_closing = True
        for job_name in ("autosave_job", "viewport_redraw_job", "performance_job", "expand_level_apply_job", "zoom_slider_apply_job", "wheel_zoom_apply_job"):
            job = getattr(self, job_name, None)
            if job:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, job_name, None)
        self._destroy_node_text_widgets()
        self._destroy_overlay_text_widgets()
        self.destroy()


def main() -> None:
    app = HierarchyApp()
    app.mainloop()
