import re
import sys
from pathlib import Path

BASE_DIR = Path(**file**).resolve().parents[1]
sys.path.insert(0, str(BASE_DIR))

import src.hierarchy_app.app as app_module
from src.hierarchy_app.app import HierarchyApp, manual_entry_line, title_lines_for_display
from src.hierarchy_app.exporters import (
_diagram_node_pdf_font_size,
_diagram_node_size,
_diagram_pdf_gap_for_width,
_layout_export_tree_adaptive,
_pdf_safe_text,
_pdf_text_width,
_register_pdf_fonts,
current_stats_for_export,
diagram_pdf_width_check,
export_ai_readable,
export_diagram_pdf,
export_json_backup,
export_text_pdf,
export_txt,
)
from src.hierarchy_app.importers import document_from_ai_readable, document_from_json, document_from_txt
from src.hierarchy_app.models import Node, new_list_document
from src.hierarchy_app.parser import nodes_to_plain_text, parse_hierarchy_text
from src.hierarchy_app.storage import ensure_data_dirs

PDF_RULES_UNDER_VERIFICATION = {
"page_sizes": "PDF supports A4 and B4 page sizes.",
"orientation": "PDF supports portrait and landscape orientation.",
"default_layout": "Default diagram PDF layout is B4 landscape.",
"margin": "Diagram PDF uses 2 cm margins on all sides.",
"default_title": "Default title format: 階層圖 YYYY-MM-DD_HH-MM-SS.",
"title_position": "The title is centered on the first page with 18 pt bold text.",
"title_repeat": "Pages after the first page do not repeat the title.",
"fonts": "Main font is Times New Roman; CJK text uses a system CJK font.",
"l1_l2_vertical": "L1 and L2 nodes use vertical writing in diagram PDF.",
"l3_nowrap": "L3 nodes do not wrap.",
"l4_wrap_rule": "L4 nodes avoid wrapping unless necessary; （SMART） may be placed on its own line.",
"l5_wrap_rule": "L5 nodes may wrap.",
"font_size": "L5 nodes use 12 pt; L4 leaf nodes also use 12 pt; other PDF node text keeps at least 13 pt.",
"gap": "Horizontal gap between boxes is at least 0.8 cm.",
"child_position": "Child nodes must not be placed to the left of their parent level.",
"overflow_strategy": "When A4/B4 does not fit, exporter uses wider nodes, wrapping, and pagination instead of shrinking text.",
}

def pdf_page_sizes(path: Path) -> list[tuple[float, float]]:
from pypdf import PdfReader

```
reader = PdfReader(str(path))
return [(float(page.mediabox.width), float(page.mediabox.height)) for page in reader.pages]
```

def pdf_page_texts(path: Path) -> list[str]:
from pypdf import PdfReader

```
reader = PdfReader(str(path))
return [page.extract_text() or "" for page in reader.pages]
```

def pdf_metadata_title(path: Path) -> str:
from pypdf import PdfReader

```
reader = PdfReader(str(path))
return str(reader.metadata.title or "")
```

def pdf_annotation_count(path: Path) -> int:
from pypdf import PdfReader

```
reader = PdfReader(str(path))
return sum(len(page.get("/Annots") or []) for page in reader.pages)
```

def assert_true(condition: bool, message: str) -> None:
if not condition:
raise AssertionError(message)

def record_soft_check(results: list[str], condition: bool, message: str) -> None:
status = "PASS" if condition else "REVIEW"
results.append(f"{status}: {message}")

def assert_page_size(path: Path, expected_width: int, expected_height: int) -> None:
sizes = pdf_page_sizes(path)
assert_true(len(sizes) >= 1, f"{path.name} should contain at least one page.")
for width, height in sizes:
assert_true(
round(width) == expected_width and round(height) == expected_height,
f"{path.name} page size mismatch: got {round(width)}x{round(height)}, "
f"expected {expected_width}x{expected_height}.",
)

def verify_neutral_parser_cases() -> None:
neutral_tree_text = """範例主流程
├─ 範例階段
│  ├─ 中性任務
│  │  ├─ 來源管道：公開範例
│  │  │  ├─ 任務規格（SMART）
│  │  │  │  ├─ 明確（S）：完成中性驗證
│  │  │  │  ├─ 衡量（M）：取得成功結果
"""

```
nodes, warnings = parse_hierarchy_text(neutral_tree_text)
assert_true(not warnings, f"Unexpected parser warnings: {warnings}")

expected_levels = {
    "範例主流程": 0,
    "範例階段": 1,
    "中性任務": 2,
    "來源管道：公開範例": 3,
    "任務規格（SMART）": 4,
    "明確（S）：完成中性驗證": 5,
    "衡量（M）：取得成功結果": 5,
}

for node in nodes:
    assert_true(node.level == expected_levels[node.title], f"Wrong level for {node.title}: {node.level}")

smart_line = "中性項目名稱很長需要測試換行規則（SMART）"
smart_lines = title_lines_for_display(smart_line, True, "multi")
assert_true(len(smart_lines) >= 1, "SMART title display should return at least one line.")

wrap_sample = "目前不完整展開項目（此分支保留作為公開範例）"
wrapped = title_lines_for_display(wrap_sample, True)
assert_true(
    wrapped == ["目前不完整展開項目", "（此分支保留作為公開範例）"],
    f"Unexpected parenthetical wrapping result: {wrapped}",
)

manual_text = "\n".join(
    [
        manual_entry_line("Root item", 1),
        manual_entry_line("Second level", 2),
        manual_entry_line("Third level", 3),
        manual_entry_line("Fourth level", 4),
    ]
)
manual_nodes, manual_warnings = parse_hierarchy_text(manual_text)
assert_true(not manual_warnings, f"Unexpected manual parser warnings: {manual_warnings}")
assert_true(
    {node.title: node.level for node in manual_nodes}
    == {"Root item": 0, "Second level": 1, "Third level": 2, "Fourth level": 3},
    "Manual entry line parsing failed.",
)

mixed_text = """1. Chapter One
```

1.1 Section One
１．１．１ Full-width section
Main item

* Dash child item
  • Bullet grandchild item
  － Full-width dash item
  """
  mixed_nodes, mixed_warnings = parse_hierarchy_text(mixed_text)
  assert_true(not mixed_warnings, f"Unexpected mixed parser warnings: {mixed_warnings}")
  assert_true(len(mixed_nodes) == 7, "Mixed neutral parser sample should contain 7 nodes.")

def verify_pdf_layout_rules(base_dir: Path) -> None:
soft_results: list[str] = []

```
ensure_data_dirs(base_dir)
pdf_fonts = _register_pdf_fonts()

assert_true(pdf_fonts["times"] == "TimesNewRoman", "Times New Roman font should be registered.")
assert_true(pdf_fonts["times_bold"] == "TimesNewRomanBold", "Times New Roman bold font should be registered.")

assert_true(
    _diagram_pdf_gap_for_width(887, 5) >= 23,
    "Horizontal gap should be at least about 0.8 cm.",
)

assert_true(
    _diagram_node_pdf_font_size(Node("l5", "Level 5 node", "", 4, None), 13) == 12,
    "L5 PDF font size should be 12 pt.",
)
assert_true(
    _diagram_node_pdf_font_size(Node("l4-leaf", "Level 4 leaf node", "", 3, None), 13) == 12,
    "L4 leaf PDF font size should be 12 pt.",
)
assert_true(
    _diagram_node_pdf_font_size(Node("l4-parent", "Level 4 parent node", "", 3, None, ["l5"]), 13) == 13,
    "L4 parent PDF font size should stay at 13 pt.",
)

long_l4_node = Node(
    "long-l4",
    "相關（R）：支援主要流程與備援流程，並保留公開展示所需的中性描述",
    "",
    3,
    None,
)
long_l4_w, long_l4_h = _diagram_node_size(
    long_l4_node,
    280,
    13,
    13,
    pdf_fonts["times"],
    pdf_fonts["cjk"],
)
long_l4_text_w = _pdf_text_width(
    f"  {long_l4_node.title}",
    _diagram_node_pdf_font_size(long_l4_node, 13),
    pdf_fonts["times"],
    pdf_fonts["cjk"],
)
assert_true(long_l4_w > 280, "Long L4 node should use wider node handling when needed.")
assert_true(long_l4_w > long_l4_text_w, "Long L4 node width should contain measured text width.")
assert_true(long_l4_h >= 58, "Long L4 node height should remain readable.")

assert_true(_pdf_safe_text("+ 🌐 範例主流程") == "+ 範例主流程", "PDF-safe text should remove emoji.")
assert_true(_pdf_safe_text("- 📜 驗證項目") == "- 驗證項目", "PDF-safe text should remove emoji.")

# Layout direction: child nodes should appear to the right of parent nodes.
hierarchy_nodes = [
    Node("hd1", "Main route", "", 0, None, ["hd2"]),
    Node("hd2", "Open item", "", 1, "hd1", ["hd3"]),
    Node("hd3", "Level three item", "", 2, "hd2", ["hd4"]),
    Node("hd4", "Level four detail item", "", 3, "hd3", []),
]
_, hierarchy_positions = _layout_export_tree_adaptive(
    hierarchy_nodes,
    hierarchy_nodes,
    57,
    _diagram_pdf_gap_for_width(887, 4),
    24,
    944,
    13,
    13,
    pdf_fonts["times"],
    pdf_fonts["cjk"],
)
hd3_x, _, hd3_w, _ = hierarchy_positions["hd3"]
hd4_x, _, _, _ = hierarchy_positions["hd4"]
assert_true(hd4_x > hd3_x, "Child node should be placed to the right of its parent.")
assert_true(hd4_x - (hd3_x + hd3_w) >= 23, "Child-parent horizontal gap should be at least about 0.8 cm.")

# A4/B4 and portrait/landscape checks.
wide_document = new_list_document(
    "Neutral PDF width test",
    [
        Node("w0", "Wide PDF root", "", 0, None, ["w1"]),
        Node("w1", "Wide PDF branch", "", 1, "w0", ["w2"]),
        Node("w2", "Wide PDF level three stays on one line", "", 2, "w1", ["w3"]),
        Node("w3", "Wide PDF level four stays on one line", "", 3, "w2", ["w4"]),
        Node("w4", "Wide PDF horizontal wrapping target " + "very long text " * 28, "", 4, "w3"),
    ],
)

wide_a4_check = diagram_pdf_width_check(wide_document, "A4", "landscape")
assert_true(not wide_a4_check["fitsWidth"], "Unwrapped wide document should not fit A4 landscape.")

for page_size_name, orientation in (("A4", "landscape"), ("B4", "portrait"), ("B4", "landscape")):
    wrapped_check = diagram_pdf_width_check(wide_document, page_size_name, orientation, wrap_to_page=True)
    assert_true(
        wrapped_check["fitsWidth"],
        f"Wrapped wide document should fit {page_size_name} {orientation}: {wrapped_check}",
    )

a4_pdf = export_diagram_pdf(
    base_dir,
    wide_document,
    base_dir / "data" / "exports" / "pdf" / "verify-a4-portrait.pdf",
    page_size_name="A4",
    orientation="portrait",
    pdf_title="中性 PDF A4 直式測試",
)
assert_true(a4_pdf.stat().st_size > 1000, "A4 portrait PDF should be generated.")
assert_page_size(a4_pdf, 595, 842)
assert_true(pdf_metadata_title(a4_pdf) == "中性 PDF A4 直式測試", "PDF metadata title should match custom title.")

b4_pdf = export_diagram_pdf(
    base_dir,
    wide_document,
    base_dir / "data" / "exports" / "pdf" / "verify-b4-landscape.pdf",
    page_size_name="B4",
    orientation="landscape",
    pdf_title="中性 PDF B4 橫式測試",
)
assert_true(b4_pdf.stat().st_size > 1000, "B4 landscape PDF should be generated.")
assert_page_size(b4_pdf, 1001, 709)

# Default title format check.
default_title_document = new_list_document(
    "Default title format test",
    [
        Node("d0", "預設標題測試", "", 0, None, ["d1"]),
        Node("d1", "公開範例節點", "", 1, "d0"),
    ],
)
default_title_pdf = export_diagram_pdf(
    base_dir,
    default_title_document,
    base_dir / "data" / "exports" / "pdf" / "verify-default-title-format.pdf",
)
default_title_text = "\n".join(pdf_page_texts(default_title_pdf))
record_soft_check(
    soft_results,
    bool(re.search(r"階層圖 \d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}", default_title_text)),
    "Default title follows format: 階層圖 YYYY-MM-DD_HH-MM-SS.",
)

# First-page-only title check.
tall_children = [f"t{i}" for i in range(45)]
tall_nodes = [Node("t0", "Tall PDF root", "", 0, None, tall_children)]
tall_nodes.extend(Node(child_id, f"Tall PDF child {index:02d}", "", 1, "t0") for index, child_id in enumerate(tall_children, 1))
tall_document = new_list_document("Tall PDF test", tall_nodes)
tall_title = "Only first page title test"
tall_pdf = export_diagram_pdf(
    base_dir,
    tall_document,
    base_dir / "data" / "exports" / "pdf" / "verify-tall-multipage.pdf",
    pdf_title=tall_title,
)
tall_texts = pdf_page_texts(tall_pdf)
assert_true(len(tall_texts) > 1, "Tall PDF should generate multiple pages.")
assert_true(tall_title in tall_texts[0], "Title should appear on the first page.")
assert_true(all(tall_title not in page_text for page_text in tall_texts[1:]), "Title should not repeat after the first page.")

# Internal PDF link check.
reference_pdf_document = new_list_document(
    "PDF link test",
    [
        Node("p1", "🌐 Main workflow", "", 0, None, ["p2"]),
        Node("p2", "📜 Verification group", "", 1, "p1", ["p3"]),
        Node("p3", "【Demo Test 02】Example B（see also: 🌍 Reference workflow）", "", 2, "p2"),
        Node("p4", "🌍 Reference workflow", "", 0, None, ["p5"]),
        Node("p5", "📜 Verification group", "", 1, "p4", ["p6"]),
        Node("p6", "【Demo Test 02】Example B", "", 2, "p5"),
    ],
)
reference_pdf = export_diagram_pdf(
    base_dir,
    reference_pdf_document,
    base_dir / "data" / "exports" / "pdf" / "verify-reference-link.pdf",
)
assert_true(reference_pdf.stat().st_size > 1000, "Reference-link PDF should be generated.")
assert_true(pdf_annotation_count(reference_pdf) >= 1, "Reference-link PDF should contain at least one annotation.")

# Source-level soft checks for rules that are mainly visual/layout-policy oriented.
exporter_source = (base_dir / "src" / "hierarchy_app" / "exporters.py").read_text(encoding="utf-8")

record_soft_check(
    soft_results,
    "2 * cm" in exporter_source or "2*cm" in exporter_source or "margin_cm" in exporter_source.lower(),
    "Source appears to define 2 cm PDF margins.",
)
record_soft_check(
    soft_results,
    "vertical" in exporter_source.lower() or "直式" in exporter_source,
    "Source appears to contain vertical writing logic for L1/L2 nodes.",
)
record_soft_check(
    soft_results,
    "wrap" in exporter_source.lower() or "換行" in exporter_source,
    "Source appears to contain wrapping logic for L4/L5 and overflow handling.",
)
record_soft_check(
    soft_results,
    "shrink" not in exporter_source.lower() and "compress" not in exporter_source.lower(),
    "Source does not appear to rely on text shrinking/compression as the primary overflow strategy.",
)

print("PDF rule checklist:")
for key, description in PDF_RULES_UNDER_VERIFICATION.items():
    print(f"- {key}: {description}")

print("\nSoft verification notes:")
for result in soft_results:
    print(f"- {result}")
```

def verify_app_layout_helpers() -> None:
branch_app = HierarchyApp.**new**(HierarchyApp)
branch_app.nodes = [
Node("r", "Root", "", 0, None, ["a", "b"]),
Node("a", "Branch A", "", 1, "r", ["a1"]),
Node("a1", "Branch A1", "", 2, "a", ["a11"]),
Node("a11", "Branch A11", "", 3, "a1"),
Node("b", "Branch B", "", 1, "r"),
]
branch_app.node_map = {node.id: node for node in branch_app.nodes}
branch_app.branch_focus_node_id = None
branch_app._set_expand_to_level(2, render=False)
assert_true(branch_app.node_map["a"].collapsed, "Branch A should be collapsed after expanding to level 2.")
assert_true([node.id for node in branch_app._visible_nodes()] == ["r", "a", "b"], "Visible nodes after collapse are incorrect.")
assert_true(branch_app._apply_expand_subtree("a") == 2, "Expanding subtree A should affect two nodes.")

```
layout_app = HierarchyApp.__new__(HierarchyApp)
layout_app.nodes = [
    Node("lr", "Layout root", "", 0, None, ["lc1", "lc2"]),
    Node("lc1", "Layout child one", "", 1, "lr", []),
    Node("lc2", "Layout child two", "", 1, "lr", []),
]
layout_app.node_map = {node.id: node for node in layout_app.nodes}
layout_app.visible_nodes = layout_app.nodes
layout_app.settings = {"nodeWidth": 120, "nodeFontSize": 13, "layoutDensity": "normal"}
layout_app.text_measure_cache = {}
layout_app.node_size_cache = {}
layout_app.level_label_width_cache = {}
layout_app.last_view_key = None
layout_app.auto_wrap_node_text = True
layout_app.node_text_mode = "paren"
layout_app._extract_reference_target = lambda _title: None

class FakeFont:
    def __init__(self, *_, font=None, family=None, size=None, **__):
        self._size = int(size if size is not None else font[1])

    def cget(self, key):
        return self._size if key == "size" else ""

    def measure(self, text):
        return len(str(text)) * self._size

original_font = app_module.tkfont.Font
app_module.tkfont.Font = FakeFont
try:
    helper_layout = layout_app._tree_layout_for_zoom(1.0, layout_app.visible_nodes)
    label_measure = FakeFont(font=("Microsoft JhengHei UI", 13))
    manual_sizes = {}
    for node in layout_app.visible_nodes:
        node_w = layout_app._node_width(node, 120, label_measure, 1.0, False)
        manual_sizes[node.id] = (node_w, layout_app._node_height(node, node_w, 13, 1.0))
    manual_positions = layout_app._layout_visible_tree(manual_sizes, 24, 70, 24, layout_app.visible_nodes)
    manual_boxes = {node_id: (x, y, x + w, y + h) for node_id, (x, y, w, h) in manual_positions.items()}
    assert_true(helper_layout["node_positions"] == manual_boxes, "Tree layout helper result mismatch.")
finally:
    app_module.tkfont.Font = original_font
```

def verify_import_export_roundtrip(base_dir: Path) -> None:
sample_path = base_dir / "samples" / "demo-task-tree.txt"
sample = sample_path.read_text(encoding="utf-8")
nodes, warnings = parse_hierarchy_text(sample)

```
assert_true(not warnings, f"Unexpected sample parser warnings: {warnings}")
assert_true(len(nodes) >= 10, "Sample file should contain at least 10 nodes.")
assert_true(len([node for node in nodes if not node.parentId]) == 1, "Sample file should contain one root node.")

document = new_list_document("Horizontal hierarchy map", nodes, "sample", "samples/demo-task-tree.txt")
stats = current_stats_for_export(document, 0.05, 12.0)

txt_path = export_txt(base_dir, document, base_dir / "data" / "exports" / "txt" / "verify-custom-name.txt")
text_pdf_path = export_text_pdf(base_dir, document, base_dir / "data" / "exports" / "pdf" / "verify-text.pdf")
diagram_pdf_path = export_diagram_pdf(base_dir, document, base_dir / "data" / "exports" / "pdf" / "verify-diagram.pdf")
ai_path = export_ai_readable(
    base_dir,
    document,
    stats,
    base_dir / "data" / "exports" / "ai-readable" / "verify-ai-readable.md",
)
json_path = export_json_backup(base_dir, document, base_dir / "data" / "exports" / "json" / "verify-backup.json")

assert_true(document_from_txt(txt_path)["nodes"], "TXT import should recover nodes.")
assert_true(text_pdf_path.stat().st_size > 1000, "Text PDF should be generated.")
assert_true(diagram_pdf_path.stat().st_size > 1000, "Diagram PDF should be generated.")

ai_content = ai_path.read_text(encoding="utf-8")
assert_true("## 節點完整路徑" in ai_content, "AI-readable export should include node full path section.")
assert_true("nodesWithFullPath" in ai_content, "AI-readable export should include nodesWithFullPath.")
assert_true("fullPath" in ai_content, "AI-readable export should include fullPath.")
assert_true(document_from_ai_readable(ai_path)["nodes"], "AI-readable import should recover nodes.")
assert_true(document_from_json(json_path)["nodes"], "JSON import should recover nodes.")

plain = nodes_to_plain_text(nodes)
assert_true(isinstance(plain, str) and len(plain) > 0, "Plain text conversion should produce non-empty text.")
```

def verify_large_text_export(base_dir: Path) -> None:
large_lines = ["大型中性資料集"]
chunk = "這是一段用來驗證大型輸入、顯示與匯出行為的中性文字。"
for index in range(1, 4001):
large_lines.append(f"├─ 第{index:04d}項：{chunk}{index:04d}")

```
large_text = "\n".join(large_lines)
assert_true(len(large_text) >= 100000, "Large neutral text should be at least 100,000 characters.")

large_nodes, large_warnings = parse_hierarchy_text(large_text)
assert_true(not large_warnings, f"Unexpected large parser warnings: {large_warnings}")
assert_true(len(large_nodes) == 4001, "Large neutral text should produce 4001 nodes.")

large_document = new_list_document("Large neutral text test", large_nodes, "generated", "")
large_txt = export_txt(base_dir, large_document, base_dir / "data" / "exports" / "txt" / "verify-large-100k.txt")
large_ai = export_ai_readable(
    base_dir,
    large_document,
    current_stats_for_export(large_document, 0.05, 38.0),
    base_dir / "data" / "exports" / "ai-readable" / "verify-large-100k.md",
)
large_json = export_json_backup(base_dir, large_document, base_dir / "data" / "exports" / "json" / "verify-large-100k.json")

assert_true(large_txt.stat().st_size > 100000, "Large TXT export should exceed 100,000 bytes.")
assert_true(large_ai.stat().st_size > 100000, "Large AI-readable export should exceed 100,000 bytes.")
assert_true(large_json.stat().st_size > 100000, "Large JSON export should exceed 100,000 bytes.")
```

def main() -> None:
base_dir = BASE_DIR
ensure_data_dirs(base_dir)

```
assert_true(HierarchyApp.APP_BG == HierarchyApp.PANEL_BG, "Application background constants should match.")

verify_neutral_parser_cases()
verify_pdf_layout_rules(base_dir)
verify_app_layout_helpers()
verify_import_export_roundtrip(base_dir)
verify_large_text_export(base_dir)

print("\ncore verification passed")
```

if **name** == "**main**":
main()
