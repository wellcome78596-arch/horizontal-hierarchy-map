from __future__ import annotations

import re

from .models import Node
from .time_utils import timestamp_with_zone


CONNECTOR_RE = re.compile(
    r"^[\s　│┃]*(?:├─|└─|├|└|─|──|•|‧|・|●|○|▪|■|-|－|—|–|\*|[0-9０-９]+(?:[.．、][0-9０-９]+)*[.)．、]?)?\s*"
)
NUMBER_PREFIX_RE = re.compile(r"^\s*([0-9０-９]+(?:[.．、][0-9０-９]+)*)(?:[.)．、]|\s+)")
BULLET_RE = re.compile(r"^\s*[•‧・●○▪■\-－—–*]\s+")
ROUTE_WORK_RE = re.compile(r"^【[^】]+路線-作品\s*[0-9０-９]+】")
SMART_CHILD_PREFIXES = ("明確", "衡量", "可行", "相關", "時限")


def normalize_input_text(text: str) -> str:
    text = text.replace("\ufeff", "")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _indent_level(raw_line: str) -> int:
    expanded = raw_line.replace("\t", "    ").replace("　", "  ")
    prefix = len(expanded) - len(expanded.lstrip(" "))
    return max(0, prefix // 2)


def _number_level(raw_line: str) -> int | None:
    match = NUMBER_PREFIX_RE.match(raw_line.replace("　", " "))
    if not match:
        return None
    numbering = match.group(1).replace("．", ".").replace("、", ".")
    parts = [part for part in numbering.split(".") if part]
    if not parts:
        return None
    return max(0, len(parts) - 1)


def _is_route_title(title: str) -> bool:
    if "-作品" in title:
        return False
    if not title.endswith("路線"):
        return False
    if any(marker in title for marker in ("：", ":", "（", "）", "(", ")", "，", ",", "、", "與", "和", "及", "或")):
        return False
    if title.startswith(("可", "能", "需", "須", "支援", "銜接", "作為", "完成", "建立", "取得", "通過", "依據")):
        return False
    core_title = re.sub(r"^[^\w\u4e00-\u9fff]+", "", title).strip()
    return bool(re.fullmatch(r"[\w\u4e00-\u9fff]{2,30}路線", core_title))


def _is_portfolio_section_title(title: str) -> bool:
    core_title = re.sub(r"^[^\w\u4e00-\u9fff]+", "", title).strip()
    return core_title == "實作作品"


def _is_smart_title(title: str) -> bool:
    normalized = re.sub(r"\s+", "", title)
    return "SMART" in normalized.upper() and ("任務規格" in normalized or "任務規則" in normalized)


def _is_smart_child_title(title: str) -> bool:
    core_title = re.sub(r"^[^\w\u4e00-\u9fff]+", "", title).strip()
    return any(core_title.startswith(prefix) for prefix in SMART_CHILD_PREFIXES)


def _apply_smart_child_level(title: str, structural_level: int, level_titles: dict[int, str] | None) -> int:
    if not level_titles or not _is_smart_child_title(title):
        return structural_level
    smart_levels = [level for level, level_title in level_titles.items() if level <= structural_level and _is_smart_title(level_title)]
    if not smart_levels:
        return structural_level
    smart_level = max(smart_levels)
    return max(structural_level, smart_level + 1)


def _line_level(raw_line: str, previous_root_exists: bool = False, level_titles: dict[int, str] | None = None) -> int:
    expanded = raw_line.replace("\t", "    ").replace("　", "  ")
    branch_match = re.search(r"[├└]", expanded)
    if branch_match:
        return _tree_branch_level(expanded[: branch_match.start()])

    vertical_count = expanded.count("│") + expanded.count("┃")
    if vertical_count:
        return vertical_count

    # A line with no "├─", "│", or "└─" tree symbols is always a root item.
    # This rule is intentionally structural and persistent: titles such as
    # "🌐 網路工程師路線" remain L1 because no tree symbol appears before them.
    return 0


def _tree_branch_level(prefix: str) -> int:
    vertical_count = prefix.count("│") + prefix.count("┃")
    leading_spaces = len(prefix) - len(prefix.lstrip(" "))
    indent_depth = leading_spaces // 2

    # A branch after a vertical guide inherits that guide's level. Extra spaces
    # after the last guide indicate a continued child column, e.g. "│   ├─".
    continuation_indent = 0
    if vertical_count:
        last_vertical = max(prefix.rfind("│"), prefix.rfind("┃"))
        trailing = prefix[last_vertical + 1 :]
        trailing_spaces = len(trailing) - len(trailing.rstrip(" "))
        continuation_indent = max(0, (trailing_spaces - 1) // 2)
    return max(vertical_count + continuation_indent, indent_depth) + 1


def _clean_title(raw_line: str) -> str:
    cleaned = CONNECTOR_RE.sub("", raw_line)
    cleaned = cleaned.strip(" \t　")
    cleaned = re.sub(r"^[│┃\s　]+", "", cleaned)
    return cleaned.strip()


def preview_hierarchy_text(text: str) -> tuple[list[dict[str, str | int]], list[str]]:
    preview: list[dict[str, str | int]] = []
    warnings: list[str] = []
    level_stack: dict[int, bool] = {}
    level_titles: dict[int, str] = {}
    normalized = normalize_input_text(text)

    for line_number, raw_line in enumerate(normalized.split("\n"), start=1):
        if not raw_line.strip():
            continue

        title = _clean_title(raw_line)
        if not title:
            warnings.append(f"第 {line_number} 行沒有可解析文字，已略過。")
            continue

        level = _apply_smart_child_level(title, _line_level(raw_line, 0 in level_stack, level_titles), level_titles)
        preview.append({"line": line_number, "level": level, "title": title, "raw": raw_line})
        level_stack[level] = True
        level_titles[level] = title
        for stale_level in [key for key in level_stack if key > level]:
            del level_stack[stale_level]
            level_titles.pop(stale_level, None)

    return preview, warnings


def parse_hierarchy_text(text: str) -> tuple[list[Node], list[str]]:
    warnings: list[str] = []
    nodes: list[Node] = []
    node_by_id: dict[str, Node] = {}
    level_stack: dict[int, str] = {}
    level_titles: dict[int, str] = {}
    normalized = normalize_input_text(text)

    for line_number, raw_line in enumerate(normalized.split("\n"), start=1):
        if not raw_line.strip():
            continue

        title = _clean_title(raw_line)
        if not title:
            warnings.append(f"第 {line_number} 行沒有可解析文字，已略過。")
            continue

        level = _apply_smart_child_level(title, _line_level(raw_line, 0 in level_stack, level_titles), level_titles)
        parent_id = _nearest_parent_id(level, level_stack)
        node = Node(
            id=f"node-{len(nodes) + 1}",
            title=title,
            originalText=raw_line,
            level=level,
            parentId=parent_id,
            collapsed=level >= 1,
            createdAt=timestamp_with_zone(),
            updatedAt=timestamp_with_zone(),
        )
        nodes.append(node)
        node_by_id[node.id] = node

        if parent_id:
            parent = node_by_id.get(parent_id)
            if parent:
                parent.children.append(node.id)

        level_stack[level] = node.id
        level_titles[level] = title
        for stale_level in [key for key in level_stack if key > level]:
            del level_stack[stale_level]
            level_titles.pop(stale_level, None)

    return nodes, warnings


def _nearest_parent_id(level: int, level_stack: dict[int, str]) -> str | None:
    if level <= 0:
        return None
    for parent_level in range(level - 1, -1, -1):
        if parent_level in level_stack:
            return level_stack[parent_level]
    return None


def nodes_to_plain_text(nodes: list[Node]) -> str:
    node_map = {node.id: node for node in nodes}
    roots = [node for node in nodes if not node.parentId]
    lines: list[str] = []

    def walk(node: Node, prefix: str = "", branch: str = "") -> None:
        lines.append(f"{prefix}{branch}{node.title}")
        child_count = len(node.children)
        child_prefix = prefix
        if branch:
            child_prefix += "   " if branch == "└─ " else "│  "
        for index, child_id in enumerate(node.children):
            child = node_map.get(child_id)
            if not child:
                continue
            child_branch = "└─ " if index == child_count - 1 else "├─ "
            walk(child, child_prefix, child_branch)

    for root in roots:
        walk(root)

    return "\n".join(lines)
