from __future__ import annotations

import json
import re
import textwrap
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Any

from .models import nodes_from_document
from .parser import nodes_to_plain_text
from .performance import collect_stats
from .time_utils import format_filename_time, timestamp_with_zone, timezone_label


def export_basename(timezone_offset_hours: float = 8) -> str:
    return f"階層圖 {format_filename_time(offset_hours=timezone_offset_hours)}"


def export_txt(base_dir: Path, document: dict[str, Any], target_path: Path | None = None, timezone_offset_hours: float = 8) -> Path:
    nodes = nodes_from_document(document)
    out_dir = base_dir / "data" / "exports" / "txt"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = target_path or out_dir / f"{export_basename(timezone_offset_hours)}.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = nodes_to_plain_text(nodes)
    content = (
        f"清單標題：{document.get('listTitle', '水平階層圖')}\n"
        f"輸出時間：{timezone_label(timezone_offset_hours)}；{timestamp_with_zone(offset_hours=timezone_offset_hours).rsplit(' ', 1)[0]}\n\n"
        f"{body}\n"
    )
    path.write_text(content, encoding="utf-8")
    return path


def export_ai_readable(base_dir: Path, document: dict[str, Any], stats: dict[str, Any], target_path: Path | None = None, timezone_offset_hours: float = 8) -> Path:
    nodes = nodes_from_document(document)
    out_dir = base_dir / "data" / "exports" / "ai-readable"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = target_path or out_dir / f"{export_basename(timezone_offset_hours)}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    plain_text = nodes_to_plain_text(nodes)
    path_lines = build_path_lines(nodes)
    nodes_with_paths = build_nodes_with_paths(nodes)
    content = (
        f"# {document.get('listTitle', '水平階層圖')}\n\n"
        f"輸出時間：{timezone_label(timezone_offset_hours)}；{timestamp_with_zone(offset_hours=timezone_offset_hours).rsplit(' ', 1)[0]}\n\n"
        f"總節點數：{stats.get('totalNodes', len(nodes))}\n\n"
        f"第一階層節點數：{stats.get('firstLevelNodes', 0)}\n\n"
        "## 解析與使用說明\n\n"
        "每一個節點都保留階層、父節點與完整路徑，方便其他工具理解父子關係。\n\n"
        "## 階層文字內容\n\n"
        "```text\n"
        f"{plain_text}\n"
        "```\n\n"
        "## 節點完整路徑\n\n"
        "```text\n"
        f"{path_lines}\n"
        "```\n\n"
        "## nodesWithFullPath\n\n"
        "```json\n"
        f"{json.dumps(nodes_with_paths, ensure_ascii=False, indent=2)}\n"
        "```\n\n"
        "## JSON tree\n\n"
        "```json\n"
        f"{json.dumps(document, ensure_ascii=False, indent=2)}\n"
        "```\n"
    )
    path.write_text(content, encoding="utf-8")
    return path


def export_json_backup(base_dir: Path, document: dict[str, Any], target_path: Path | None = None, timezone_offset_hours: float = 8) -> Path:
    out_dir = base_dir / "data" / "exports" / "json"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = target_path or out_dir / f"{export_basename(timezone_offset_hours)}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def export_text_pdf(
    base_dir: Path,
    document: dict[str, Any],
    target_path: Path | None = None,
    timezone_offset_hours: float = 8,
    pdf_title: str | None = None,
) -> Path:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
        from reportlab.pdfgen import canvas
    except Exception as exc:
        raise RuntimeError("PDF 輸出需要 reportlab。") from exc

    nodes = nodes_from_document(document)
    out_dir = base_dir / "data" / "exports" / "pdf"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = target_path or out_dir / f"{export_basename(timezone_offset_hours)}.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)

    fonts = _register_pdf_fonts()
    times_font = fonts["times"]
    times_bold_font = fonts["times_bold"]
    cjk_font = fonts["cjk"]
    cjk_bold_font = fonts["cjk_bold"]
    page_w, page_h = A4
    margin = 20 * mm
    title = _pdf_export_title(pdf_title, timezone_offset_hours)
    title_size = 18
    body_size = 13
    page_number_size = 13
    line_h = 18
    max_chars = 74
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setTitle(title)

    content = (
        f"清單標題：{document.get('listTitle', '水平階層圖')}\n"
        f"輸出時間：{timezone_label(timezone_offset_hours)}；{timestamp_with_zone(offset_hours=timezone_offset_hours).rsplit(' ', 1)[0]}\n\n"
        f"{nodes_to_plain_text(nodes)}\n"
    )

    def draw_header(page_number: int) -> float:
        y = page_h - margin
        if page_number == 1:
            _draw_mixed_text_centered(pdf, page_w / 2, y, title, title_size, times_bold_font, cjk_bold_font)
        pdf.setFont(times_font, page_number_size)
        pdf.drawRightString(page_w - margin, y, f"第 {page_number} 頁")
        return y - 28

    page_number = 1
    y = draw_header(page_number)
    for line in content.splitlines():
        leading = line[: len(line) - len(line.lstrip(" 笏や莫笏披楳"))]
        wrapped = textwrap.wrap(line, width=max_chars, subsequent_indent=leading) if line else [""]
        for part in wrapped:
            if y < margin:
                pdf.showPage()
                page_number += 1
                y = draw_header(page_number)
            _draw_mixed_text(pdf, margin, y, part, body_size, times_font, cjk_font)
            y -= line_h

    pdf.save()
    return path


def export_diagram_pdf(
    base_dir: Path,
    document: dict[str, Any],
    target_path: Path | None = None,
    timezone_offset_hours: float = 8,
    page_size_name: str | None = None,
    orientation: str | None = None,
    pdf_title: str | None = None,
) -> Path:
    try:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.units import mm
        from reportlab.pdfgen import canvas
    except Exception as exc:
        raise RuntimeError("PDF 輸出需要 reportlab。") from exc

    nodes = nodes_from_document(document)
    out_dir = base_dir / "data" / "exports" / "pdf"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = target_path or out_dir / f"{export_basename(timezone_offset_hours)}.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)

    visible_nodes = _visible_nodes_for_export(nodes)
    fonts = _register_pdf_fonts()
    times_font = fonts["times"]
    times_bold_font = fonts["times_bold"]
    cjk_font = fonts["cjk"]
    cjk_bold_font = fonts["cjk_bold"]

    margin = 20 * mm
    title = _pdf_export_title(pdf_title, timezone_offset_hours)
    title_size = 18
    header_h = title_size + 18
    page_w = page_h = None
    if page_size_name:
        page_w, page_h = _pdf_page_dimensions(page_size_name, orientation or "portrait")
    base_node_w = 240
    x_gap = 70
    y_gap = 24
    body_size = 13
    meta_size = 13
    blank_row_h = _diagram_node_height("", body_size)

    def build_layout(node_w, gap: int, max_w):
        def width_for(node):
            if isinstance(node_w, dict):
                level = getattr(node, "level", 0)
                return node_w.get(level, node_w.get(max(node_w), base_node_w))
            return node_w

        def max_width_for(node):
            if isinstance(max_w, dict):
                level = getattr(node, "level", 0)
                return max_w.get(level, max_w.get(max(max_w), base_node_w))
            return max_w

        sizes = {
            node.id: _diagram_node_size(node, width_for(node), body_size, meta_size, times_font, cjk_font, max_width_for(node))
            for node in visible_nodes
        }
        layout = _layout_export_tree(visible_nodes, nodes, sizes, int(margin + header_h), gap, y_gap)
        if not layout:
            return sizes, layout, A4[0], A4[1]
        width = max(x + w for x, _, w, _ in layout.values()) + margin
        height = max(y + h for _, y, _, h in layout.values()) + margin + blank_row_h
        return sizes, layout, width, height

    def build_adaptive_layout(gap: int):
        right_limit = (page_w or A4[0]) - margin
        sizes, layout = _layout_export_tree_adaptive(
            visible_nodes,
            nodes,
            int(margin + header_h),
            gap,
            y_gap,
            right_limit,
            body_size,
            meta_size,
            times_font,
            cjk_font,
        )
        if not layout:
            return sizes, layout, A4[0], A4[1]
        width = max(x + w for x, _, w, _ in layout.values()) + margin
        height = max(y + h for _, y, _, h in layout.values()) + margin + blank_row_h
        return sizes, layout, width, height

    depth_count = max(1, _visible_tree_depth(visible_nodes, nodes))
    if page_size_name:
        usable_w = max(1, page_w - margin * 2)
        x_gap = _diagram_pdf_gap_for_width(usable_w, depth_count)
        node_sizes, positions, content_w, content_h = build_adaptive_layout(x_gap)
    else:
        node_sizes, positions, content_w, content_h = build_layout(base_node_w, x_gap, None)
    if not page_size_name:
        portrait_w, portrait_h = A4
        landscape_w, landscape_h = landscape(A4)
        if content_w <= portrait_w:
            page_w, page_h = portrait_w, portrait_h
        elif content_w <= landscape_w:
            page_w, page_h = landscape_w, landscape_h
        else:
            page_w = max(landscape_w, content_w)
            page_h = landscape_h
    page_span_h = max(1, page_h - margin * 2 - header_h)
    page_count = max(1, int((content_h + page_span_h - 1) // page_span_h))

    pdf = canvas.Canvas(str(path), pagesize=(page_w, page_h))
    pdf.setTitle(title)
    pdf.setFillColorRGB(1, 1, 1)
    pdf.rect(0, 0, page_w, page_h, stroke=0, fill=1)

    node_map = {node.id: node for node in nodes}
    reference_resolver = _ReferenceResolver(nodes)

    def page_top(index: int) -> float:
        return index * page_span_h

    def py(y: float, offset_y: float) -> float:
        return page_h - (y - offset_y + margin)

    def intersects_page(y0: float, y1: float, offset_y: float) -> bool:
        page_y0 = offset_y
        page_y1 = offset_y + page_span_h
        return y1 >= page_y0 and y0 <= page_y1

    text_lines_cache: dict[tuple[str, int, int, int], list[str]] = {}

    def text_lines_for_node(node, node_body_size: int, node_meta_size: int, node_w: float) -> list[str]:
        key = (node.id, node_body_size, node_meta_size, int(round(node_w)))
        cached = text_lines_cache.get(key)
        if cached is not None:
            return cached
        lines = _diagram_node_text_lines(node, node_body_size, node_meta_size, times_font, cjk_font, node_w)
        text_lines_cache[key] = lines
        return lines

    for page_index in range(page_count):
        offset_y = page_top(page_index)
        if page_index:
            pdf.showPage()
            pdf.setPageSize((page_w, page_h))
        pdf.setFillColorRGB(1, 1, 1)
        pdf.rect(0, 0, page_w, page_h, stroke=0, fill=1)
        if page_index == 0:
            _draw_mixed_text_centered(pdf, page_w / 2, page_h - margin, title, title_size, times_bold_font, cjk_bold_font)

        for node in visible_nodes:
            if node.parentId and node.parentId in positions and node.id in positions:
                px, py0, pw, ph = positions[node.parentId]
                cx, cy, _, ch = positions[node.id]
                parent_mid_y = py0 + ph / 2
                child_mid_y = cy + ch / 2
                if not intersects_page(min(parent_mid_y, child_mid_y), max(parent_mid_y, child_mid_y), offset_y):
                    continue
                mid_x = (px + pw + cx) / 2
                pdf.setStrokeColorRGB(0.42, 0.48, 0.56)
                pdf.setLineWidth(1.2)
                pdf.line(px + pw, py(parent_mid_y, offset_y), mid_x, py(parent_mid_y, offset_y))
                pdf.line(mid_x, py(parent_mid_y, offset_y), mid_x, py(child_mid_y, offset_y))
                pdf.line(mid_x, py(child_mid_y, offset_y), cx, py(child_mid_y, offset_y))

        for node in visible_nodes:
            if node.id not in positions:
                continue
            x, y, w, h = positions[node.id]
            if not intersects_page(y, y + h, offset_y):
                continue
            if y >= offset_y and y < offset_y + page_span_h:
                pdf.bookmarkPage(_pdf_bookmark(node.id), fit="XYZ", left=x, top=py(y, offset_y), zoom=0)
            pdf.setStrokeColorRGB(0.08, 0.35, 0.55)
            pdf.setFillColorRGB(1, 1, 1)
            pdf.setLineWidth(1.4)
            pdf.rect(x, py(y + h, offset_y), w, h, stroke=1, fill=1)
            text_x = x + _diagram_node_text_inset(node)
            text_y = y + 20
            ref_target = _extract_reference_target(node.title)
            node_body_size = _diagram_node_pdf_font_size(node, body_size)
            node_meta_size = _diagram_node_pdf_font_size(node, meta_size)
            text_lines = text_lines_for_node(node, node_body_size, node_meta_size, w)
            for line in text_lines:
                _draw_mixed_text(pdf, text_x, py(text_y, offset_y), line, node_body_size, times_font, cjk_font)
                text_y += node_body_size + 6
            if not _diagram_node_forced_vertical(node):
                pdf.setFont(times_font, node_meta_size)
                pdf.setFillColorRGB(0, 0, 0)
                pdf.drawRightString(x + w - 8, py(y + h - 12, offset_y), f"L{node.level + 1}")
            if ref_target:
                target = reference_resolver.find(ref_target, node.id)
                bx0 = x + w - 34
                by0 = y + 8
                bx1 = x + w - 10
                by1 = y + 32
                pdf.setFillColorRGB(0.9, 0.97, 1)
                pdf.setStrokeColorRGB(0.08, 0.35, 0.55)
                pdf.rect(bx0, py(by1, offset_y), bx1 - bx0, by1 - by0, stroke=1, fill=1)
                pdf.setFont(cjk_font, 14)
                pdf.setFillColorRGB(0.08, 0.35, 0.55)
                pdf.drawCentredString((bx0 + bx1) / 2, py(by0 + 18, offset_y), ">")
                if target and target.id in positions:
                    pdf.linkRect("", _pdf_bookmark(target.id), Rect=(bx0, py(by1, offset_y), bx1, py(by0, offset_y)), relative=0, thickness=0)

    pdf.save()
    return path


def export_pdf(
    base_dir: Path,
    document: dict[str, Any],
    target_path: Path | None = None,
    timezone_offset_hours: float = 8,
    pdf_title: str | None = None,
) -> Path:
    return export_text_pdf(base_dir, document, target_path, timezone_offset_hours, pdf_title)


def diagram_pdf_width_check(
    document: dict[str, Any],
    page_size_name: str = "A4",
    orientation: str = "landscape",
    wrap_to_page: bool = False,
) -> dict[str, Any]:
    try:
        from reportlab.lib.units import mm
    except Exception as exc:
        raise RuntimeError("PDF 輸出需要 reportlab。") from exc

    page_w, page_h = _pdf_page_dimensions(page_size_name, orientation)
    margin = 20 * mm
    usable_w = page_w - margin * 2
    content_w, content_h = _diagram_pdf_content_size(document, usable_w if wrap_to_page else None)
    return {
        "pageSize": page_size_name,
        "orientation": orientation,
        "contentWidth": content_w,
        "contentHeight": content_h,
        "pageWidth": page_w,
        "pageHeight": page_h,
        "usableWidth": usable_w,
        "fitsWidth": content_w <= page_w,
        "overflowWidth": max(0, content_w - page_w),
    }


def diagram_pdf_suggested_page(document: dict[str, Any]) -> dict[str, Any] | None:
    for page_size_name in ("A4", "B4"):
        for orientation in ("portrait", "landscape"):
            check = diagram_pdf_width_check(document, page_size_name, orientation, wrap_to_page=True)
            if check["fitsWidth"]:
                return check
    return None


def _diagram_pdf_content_size(document: dict[str, Any], max_node_w: float | None = None) -> tuple[float, float]:
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.units import mm
    except Exception as exc:
        raise RuntimeError("PDF 輸出需要 reportlab。") from exc

    nodes = nodes_from_document(document)
    visible_nodes = _visible_nodes_for_export(nodes)
    fonts = _register_pdf_fonts()
    times_font = fonts["times"]
    cjk_font = fonts["cjk"]
    margin = 20 * mm
    base_node_w = 240
    x_gap = 70
    y_gap = 24
    body_size = 13
    meta_size = 13
    def build_layout(node_w, gap: int, max_w):
        def width_for(node):
            if isinstance(node_w, dict):
                level = getattr(node, "level", 0)
                return node_w.get(level, node_w.get(max(node_w), base_node_w))
            return node_w

        def max_width_for(node):
            if isinstance(max_w, dict):
                level = getattr(node, "level", 0)
                return max_w.get(level, max_w.get(max(max_w), base_node_w))
            return max_w

        sizes = {
            node.id: _diagram_node_size(node, width_for(node), body_size, meta_size, times_font, cjk_font, max_width_for(node))
            for node in visible_nodes
        }
        return _layout_export_tree(visible_nodes, nodes, sizes, int(margin), gap, y_gap)

    def build_adaptive_layout(gap: int, right_limit: float):
        _sizes, layout = _layout_export_tree_adaptive(
            visible_nodes,
            nodes,
            int(margin),
            gap,
            y_gap,
            right_limit,
            body_size,
            meta_size,
            times_font,
            cjk_font,
        )
        return layout

    if max_node_w:
        depth_count = max(1, _visible_tree_depth(visible_nodes, nodes))
        x_gap = _diagram_pdf_gap_for_width(max_node_w, depth_count)
        positions = build_adaptive_layout(x_gap, margin + max_node_w)
    else:
        positions = build_layout(base_node_w, x_gap, None)
    blank_row_h = _diagram_node_height("", body_size)
    if not positions:
        return A4
    content_w = max(x + w for x, _, w, _ in positions.values()) + margin
    content_h = max(y + h for _, y, _, h in positions.values()) + margin + blank_row_h
    return content_w, content_h


def _pdf_page_dimensions(page_size_name: str, orientation: str) -> tuple[float, float]:
    from reportlab.lib.pagesizes import A4, B4, landscape

    page_sizes = {
        "A4": A4,
        "B4": B4,
    }
    base = page_sizes.get(page_size_name.upper(), A4)
    if orientation == "landscape":
        return landscape(base)
    return base


def _register_pdf_fonts() -> dict[str, str]:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    times_font = "Times-Roman"
    times_bold_font = "Times-Bold"
    cjk_font = "STSong-Light"
    cjk_bold_font = "STSong-Light"
    for name, font_path in (
        ("TimesNewRoman", Path("C:/Windows/Fonts/times.ttf")),
        ("TimesNewRomanBold", Path("C:/Windows/Fonts/timesbd.ttf")),
        ("HierarchyCJK", Path("C:/Windows/Fonts/msjh.ttc")),
        ("HierarchyCJKBold", Path("C:/Windows/Fonts/msjhbd.ttc")),
    ):
        if font_path.exists():
            try:
                pdfmetrics.registerFont(TTFont(name, str(font_path)))
                if name == "TimesNewRoman":
                    times_font = name
                elif name == "TimesNewRomanBold":
                    times_bold_font = name
                elif name == "HierarchyCJK":
                    cjk_font = name
                else:
                    cjk_bold_font = name
            except Exception:
                continue
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    except Exception:
        pass
    return {"times": times_font, "times_bold": times_bold_font, "cjk": cjk_font, "cjk_bold": cjk_bold_font}


def _pdf_export_title(pdf_title: str | None, timezone_offset_hours: float = 8) -> str:
    title = " ".join(str(pdf_title or "").strip().split())
    return title or export_basename(timezone_offset_hours)


def _draw_mixed_text(pdf, x: float, y: float, text: str, size: int, times_font: str, cjk_font: str) -> None:
    from reportlab.pdfbase import pdfmetrics

    text = _pdf_safe_text(text)
    size = max(12, int(size))
    cursor = x
    buffer = ""
    current_font = None

    def font_for(ch: str) -> str:
        return times_font if ord(ch) < 256 else cjk_font

    def flush() -> None:
        nonlocal cursor, buffer, current_font
        if not buffer or not current_font:
            return
        pdf.setFont(current_font, size)
        pdf.setFillColorRGB(0, 0, 0)
        pdf.drawString(cursor, y, buffer)
        cursor += pdfmetrics.stringWidth(buffer, current_font, size)
        buffer = ""

    for ch in text:
        next_font = font_for(ch)
        if current_font and next_font != current_font:
            flush()
        current_font = next_font
        buffer += ch
    flush()


def _draw_mixed_text_centered(pdf, center_x: float, y: float, text: str, size: int, times_font: str, cjk_font: str) -> None:
    width = _pdf_text_width(text, max(13, int(size)), times_font, cjk_font)
    _draw_mixed_text(pdf, center_x - width / 2, y, text, size, times_font, cjk_font)


@lru_cache(maxsize=20000)
def _pdf_text_width(text: str, size: int, times_font: str, cjk_font: str) -> float:
    from reportlab.pdfbase import pdfmetrics

    width = 0.0
    for ch in _pdf_safe_text(text):
        font_name = times_font if ord(ch) < 256 else cjk_font
        width += pdfmetrics.stringWidth(ch, font_name, size)
    return width


def _pdf_safe_text(text: str) -> str:
    cleaned: list[str] = []
    last_was_space = False
    for ch in text:
        if _is_unsafe_pdf_symbol(ch):
            if cleaned and not last_was_space:
                cleaned.append(" ")
                last_was_space = True
            continue
        cleaned.append(ch)
        last_was_space = ch.isspace()
    return re.sub(r" {2,}", " ", "".join(cleaned)).strip()


def _is_unsafe_pdf_symbol(ch: str) -> bool:
    code = ord(ch)
    category = unicodedata.category(ch)
    if category in {"Cc", "Cf", "Co", "Cs"}:
        return True
    if 0x1F000 <= code <= 0x1FAFF:
        return True
    if 0xE000 <= code <= 0xF8FF:
        return True
    if 0xF0000 <= code <= 0xFFFFD or 0x100000 <= code <= 0x10FFFD:
        return True
    if 0xFE00 <= code <= 0xFE0F:
        return True
    if 0x2600 <= code <= 0x27BF:
        return True
    return False


def _visible_nodes_for_export(nodes):
    node_map = {node.id: node for node in nodes}
    roots = [node for node in nodes if not node.parentId]
    result = []

    def walk(node) -> None:
        result.append(node)
        if node.collapsed:
            return
        for child_id in node.children:
            child = node_map.get(child_id)
            if child:
                walk(child)

    for root in roots:
        walk(root)
    return result


def _visible_tree_depth(visible_nodes, all_nodes) -> int:
    visible_ids = {node.id for node in visible_nodes}
    node_map = {node.id: node for node in all_nodes}
    max_depth = 1
    for node in visible_nodes:
        depth = 1
        parent_id = node.parentId
        seen = {node.id}
        while parent_id and parent_id in visible_ids and parent_id not in seen:
            seen.add(parent_id)
            depth += 1
            parent = node_map.get(parent_id)
            parent_id = parent.parentId if parent else None
        max_depth = max(max_depth, depth)
    return max_depth


def _diagram_pdf_gap_for_width(usable_w: float, depth_count: int) -> int:
    min_gap = 23
    if depth_count <= 1:
        return 70
    min_path_w = sum(_diagram_pdf_min_width_for_level(level) for level in range(depth_count))
    for gap in (70, 48, 36, min_gap):
        if usable_w - gap * (depth_count - 1) >= min_path_w:
            return gap
    return min_gap


def _diagram_pdf_min_width_for_level(level: int) -> int:
    if level <= 1:
        return 44
    if level <= 3:
        return 110
    return 80


def _diagram_node_required_width(node, body_size: int, times_font: str, cjk_font: str) -> int:
    level = getattr(node, "level", 0)
    return _diagram_pdf_min_width_for_level(level)


def _diagram_node_preferred_width(node, body_size: int, times_font: str, cjk_font: str) -> int:
    level = getattr(node, "level", 0)
    if level >= 2:
        body_size = _diagram_node_pdf_font_size(node, body_size)
        prefix = "+ " if node.children and node.collapsed else "- " if node.children else "  "
        natural_lines = _diagram_pdf_text_lines(f"{prefix}{node.title}", node)
        text_w = max((_pdf_text_width(line, body_size, times_font, cjk_font) for line in natural_lines), default=0)
        return int(max(_diagram_pdf_min_width_for_level(level), text_w + _diagram_node_side_padding(node) + 2))
    return _diagram_pdf_min_width_for_level(level)


def _diagram_pdf_column_width(usable_w: float, depth_count: int, x_gap: int, base_node_w: int) -> int:
    if depth_count <= 0:
        return base_node_w
    available = usable_w - x_gap * max(0, depth_count - 1)
    return int(max(110, available / depth_count))


def _diagram_pdf_level_widths(usable_w: float, depth_count: int, x_gap: int, base_node_w: int) -> dict[int, int]:
    if depth_count <= 0:
        return {0: base_node_w}
    vertical_w = 44
    vertical_count = min(2, depth_count)
    horizontal_count = max(0, depth_count - vertical_count)
    widths = {level: vertical_w for level in range(vertical_count)}
    if not horizontal_count:
        return widths
    gaps_w = x_gap * max(0, depth_count - 1)
    remaining_w = usable_w - gaps_w - vertical_w * vertical_count
    horizontal_w = int(max(110, remaining_w / horizontal_count))
    for level in range(vertical_count, depth_count):
        widths[level] = horizontal_w
    return widths


def _layout_export_tree(visible_nodes, all_nodes, node_sizes, margin: int, x_gap: int, y_gap: int):
    positions = {}
    visible_ids = {node.id for node in visible_nodes}
    node_map = {node.id: node for node in all_nodes}
    roots = [node for node in visible_nodes if not node.parentId or node.parentId not in visible_ids]

    def visible_children(node):
        if node.collapsed:
            return []
        return [node_map[child_id] for child_id in node.children if child_id in visible_ids and child_id in node_map]

    def place(node, x: int, y_cursor: int) -> int:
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


def _layout_export_tree_adaptive(
    visible_nodes,
    all_nodes,
    margin: int,
    x_gap: int,
    y_gap: int,
    right_limit: float,
    body_size: int,
    meta_size: int,
    times_font: str,
    cjk_font: str,
):
    positions = {}
    sizes = {}
    visible_ids = {node.id for node in visible_nodes}
    node_map = {node.id: node for node in all_nodes}
    roots = [node for node in visible_nodes if not node.parentId or node.parentId not in visible_ids]

    def visible_children(node):
        if node.collapsed:
            return []
        return [node_map[child_id] for child_id in node.children if child_id in visible_ids and child_id in node_map]

    reserve_cache: dict[str, float] = {}

    def descendant_reserve(node) -> float:
        if node.id in reserve_cache:
            return reserve_cache[node.id]
        children = visible_children(node)
        if not children:
            reserve_cache[node.id] = 0
            return 0
        reserve = max(
            x_gap
            + _diagram_node_preferred_width(child, body_size, times_font, cjk_font)
            + descendant_reserve(child)
            for child in children
        )
        reserve_cache[node.id] = reserve
        return reserve

    def entry_width(node) -> float:
        return _diagram_node_required_width(node, body_size, times_font, cjk_font)

    def size_for(node, x: float) -> tuple[int, int]:
        min_w = _diagram_node_required_width(node, body_size, times_font, cjk_font)
        max_w = max(min_w, right_limit - x - descendant_reserve(node))
        size = _diagram_node_size(node, min_w, body_size, meta_size, times_font, cjk_font, max_w)
        sizes[node.id] = size
        return size

    def place(node, x: float, y_cursor: int) -> int:
        node_w, node_h = size_for(node, x)
        children = visible_children(node)
        if not children:
            positions[node.id] = (x, y_cursor, node_w, node_h)
            return y_cursor + node_h + y_gap
        child_x = x + node_w + x_gap
        wrap_children = getattr(node, "level", 0) >= 1 and child_x + max((entry_width(child) for child in children), default=0) > right_limit
        if wrap_children:
            positions[node.id] = (x, y_cursor, node_w, node_h)
            child_cursor = y_cursor + node_h + y_gap
            child_x = max(margin, x + x_gap)
            for child in children:
                child_cursor = place(child, child_x, child_cursor)
            return child_cursor
        child_cursor = y_cursor
        for child in children:
            child_cursor = place(child, child_x, child_cursor)
        first_child = positions[children[0].id]
        node_y = first_child[1]
        positions[node.id] = (x, node_y, node_w, node_h)
        return max(child_cursor, node_y + node_h + y_gap)

    y_cursor = margin
    for root in roots:
        y_cursor = place(root, margin, y_cursor)
    return sizes, positions


def _diagram_text_lines(text: str) -> list[str]:
    return text.splitlines() or [""]


def _diagram_node_height(title: str, body_size: int) -> int:
    return _diagram_node_height_for_lines(_diagram_text_lines(title), body_size)


def _diagram_node_height_for_lines(lines: list[str], body_size: int) -> int:
    line_count = max(1, len(lines))
    return max(58, 28 + line_count * (body_size + 6))


def _diagram_node_size(
    node,
    base_node_w: int,
    body_size: int,
    meta_size: int,
    times_font: str,
    cjk_font: str,
    max_node_w: float | None = None,
) -> tuple[int, int]:
    body_size = _diagram_node_pdf_font_size(node, body_size)
    meta_size = _diagram_node_pdf_font_size(node, meta_size)
    prefix = "+ " if node.children and node.collapsed else "- " if node.children else "  "
    ref_target = _extract_reference_target(node.title)
    side_padding = _diagram_node_side_padding(node)
    level_padding = 0
    natural_lines = _diagram_pdf_text_lines(f"{prefix}{node.title}", node)
    if _diagram_node_forced_vertical(node):
        lines = _vertical_pdf_lines(natural_lines, f"L{node.level + 1}")
        width = int(max(44, max((_pdf_text_width(line, body_size, times_font, cjk_font) for line in lines), default=0) + 24))
        height = _diagram_node_height_for_lines(lines, body_size)
        return width, height
    natural_text_w = max((_pdf_text_width(line, body_size, times_font, cjk_font) for line in natural_lines), default=0)
    text_area_limit = None if max_node_w is None else max(20, max_node_w - side_padding - level_padding)
    no_wrap = _diagram_node_never_wrap(node) or (_diagram_node_wrap_only_if_needed(node) and (text_area_limit is None or natural_text_w <= text_area_limit + 2))
    if no_wrap:
        width = max(base_node_w, int(natural_text_w + side_padding + level_padding + 2))
        if max_node_w and not _diagram_node_never_wrap(node):
            width = min(width, int(max(base_node_w, max_node_w)))
        height = _diagram_node_height_for_lines(natural_lines, body_size)
        return width, height
    width = max(base_node_w, int(natural_text_w + side_padding + level_padding + 2))
    if max_node_w:
        width = min(width, int(max(base_node_w, max_node_w)))
    text_area_w = max(20, width - side_padding - level_padding)
    lines = _wrap_pdf_lines(natural_lines, text_area_w, body_size, times_font, cjk_font)
    height = _diagram_node_height_for_lines(lines, body_size)
    return width, height


def _diagram_node_text_lines(node, body_size: int, meta_size: int, times_font: str, cjk_font: str, node_w: float) -> list[str]:
    prefix = "+ " if node.children and node.collapsed else "- " if node.children else "  "
    natural_lines = _diagram_pdf_text_lines(f"{prefix}{node.title}", node)
    if _diagram_node_forced_vertical(node):
        return _vertical_pdf_lines(natural_lines, f"L{node.level + 1}")
    ref_target = _extract_reference_target(node.title)
    side_padding = _diagram_node_side_padding(node)
    level_padding = 0
    text_area_w = max(20, node_w - side_padding - level_padding)
    natural_text_w = max((_pdf_text_width(line, body_size, times_font, cjk_font) for line in natural_lines), default=0)
    if _diagram_node_never_wrap(node) or (_diagram_node_wrap_only_if_needed(node) and natural_text_w <= text_area_w + 2):
        return natural_lines
    return _wrap_pdf_lines(natural_lines, text_area_w, body_size, times_font, cjk_font)


def _diagram_node_forced_vertical(node) -> bool:
    return getattr(node, "level", 0) <= 1


def _diagram_node_never_wrap(node) -> bool:
    return getattr(node, "level", 0) == 2


def _diagram_node_wrap_only_if_needed(node) -> bool:
    return getattr(node, "level", 0) == 3


def _diagram_node_pdf_font_size(node, default_size: int) -> int:
    level = getattr(node, "level", 0)
    if level >= 4 or (level == 3 and not getattr(node, "children", [])):
        return 12
    return default_size


def _diagram_node_side_padding(node) -> int:
    ref_target = _extract_reference_target(node.title)
    return _diagram_node_text_inset(node) * 2 + (38 if ref_target else 0)


def _diagram_node_text_inset(node) -> int:
    return 4 if _diagram_node_forced_vertical(node) else 3


def _diagram_pdf_text_lines(text: str, node=None) -> list[str]:
    lines = _diagram_text_lines(text)
    if node is not None and getattr(node, "level", 0) == 3:
        return _split_smart_parenthetical_lines(lines)
    return lines


def _split_smart_parenthetical_lines(lines: list[str]) -> list[str]:
    result: list[str] = []
    pattern = re.compile(r"SMART", re.IGNORECASE)
    for line in lines:
        cursor = 0
        matched = False
        for match in pattern.finditer(line):
            before = re.sub(r"[\s(（]+$", "", line[cursor : match.start()].strip())
            if before:
                result.append(before)
            result.append("(SMART)")
            cursor = match.end()
            matched = True
        after = re.sub(r"^[\s)）]+", "", line[cursor:].strip())
        if after:
            result.append(after)
        elif not matched and not line:
            result.append("")
    return result or [""]


def _vertical_pdf_lines(lines: list[str], level_label: str | None = None) -> list[str]:
    vertical: list[str] = []
    for line in lines:
        safe_line = _pdf_safe_text(line)
        if not safe_line:
            vertical.append("")
            continue
        vertical.extend(ch for ch in safe_line if not ch.isspace())
    if level_label:
        vertical.append(level_label)
    return vertical or [""]


def _wrap_pdf_lines(lines: list[str], max_width: float, size: int, times_font: str, cjk_font: str) -> list[str]:
    wrapped: list[str] = []
    for line in lines:
        safe_line = _pdf_safe_text(line)
        if not safe_line:
            wrapped.append("")
            continue
        current = ""
        for ch in safe_line:
            candidate = current + ch
            if current and _pdf_text_width(candidate, size, times_font, cjk_font) > max_width:
                wrapped.append(current)
                current = ch
            else:
                current = candidate
        if current:
            wrapped.append(current)
    return wrapped or [""]


def _extract_reference_target(title: str) -> str | None:
    match = re.search(r"詳細資訊請參考[:：]\s*([^）)\n]+)", title)
    return match.group(1).strip() if match else None


def _strip_reference_suffix(title: str) -> str:
    return re.sub(r"[（(]\s*詳細資訊請參考[:：].*?[）)]", "", title).strip()


def _normalize_reference_title(title: str) -> str:
    text = _strip_reference_suffix(title)
    text = re.sub(r"^[^\w\u4e00-\u9fff]+", "", text).strip()
    return re.sub(r"\s+", " ", text)


def _reference_signature(title: str) -> tuple[str, str] | None:
    match = re.search(r"【([^】]+)】", title)
    if not match:
        match = re.search(r"\[([^\]]+)\]", title)
    if not match:
        return None
    label = re.sub(r"\s*\d+\s*$", "", match.group(1)).strip()
    if "-" not in label:
        return (_normalize_reference_title(label), "")
    route, category = label.split("-", 1)
    category = re.sub(r"\s*\d+\s*$", "", category).strip()
    return (_normalize_reference_title(route), _normalize_reference_title(category))


def _reference_number(title: str) -> int | None:
    match = re.search(r"[【\[][^\]】]*?(\d+)[^\]】]*[】\]]", title)
    return int(match.group(1)) if match else None


def _pdf_bookmark(node_id: str) -> str:
    return f"node_{re.sub(r'[^A-Za-z0-9_]', '_', node_id)}"


class _ReferenceResolver:
    def __init__(self, nodes) -> None:
        self.nodes = nodes
        self.node_map = {node.id: node for node in nodes}
        self.normalized_map = {_normalize_reference_title(node.title): node for node in nodes}

    def find(self, target_title: str, source_node_id: str):
        source = self.node_map.get(source_node_id)
        if not source:
            return self.normalized_map.get(_normalize_reference_title(target_title))
        normalized_target = _normalize_reference_title(target_title)
        source_signature = _reference_signature(source.title)
        source_number = _reference_number(source.title)
        best = None
        for candidate in self.nodes:
            if candidate.id == source.id:
                continue
            candidate_normalized = _normalize_reference_title(candidate.title)
            if normalized_target and normalized_target not in candidate_normalized and not self._is_under_target(candidate, normalized_target):
                continue
            score = SequenceMatcher(None, _strip_reference_suffix(_normalize_reference_title(source.title)), _strip_reference_suffix(candidate_normalized)).ratio()
            if self._is_under_target(candidate, normalized_target):
                score += 4.0
            if _extract_reference_target(candidate.title):
                score -= 3.0
            candidate_signature = _reference_signature(candidate.title)
            if source_signature and candidate_signature == source_signature:
                score += 2.0
            candidate_number = _reference_number(candidate.title)
            if source_number is not None and candidate_number is not None:
                distance = abs(candidate_number - source_number)
                score += 2.0 if distance == 0 else max(0.0, 1.25 - distance * 0.25)
            if best is None or score > best[0]:
                best = (score, candidate)
        if best and best[0] >= 2.0:
            return best[1]
        return self.normalized_map.get(normalized_target)

    def _is_under_target(self, node, normalized_target: str) -> bool:
        current = node
        seen = set()
        while current and current.id not in seen:
            seen.add(current.id)
            if _normalize_reference_title(current.title) == normalized_target:
                return True
            current = self.node_map.get(current.parentId or "")
        return False


def build_path_lines(nodes) -> str:
    node_map = {node.id: node for node in nodes}
    lines: list[str] = []
    for node in nodes:
        parts = [node.title]
        parent_id = node.parentId
        while parent_id:
            parent = node_map.get(parent_id)
            if not parent:
                break
            parts.append(parent.title)
            parent_id = parent.parentId
        lines.append(f"{node.id} | L{node.level + 1} | {' > '.join(reversed(parts))}")
    return "\n".join(lines)


def build_nodes_with_paths(nodes) -> list[dict[str, Any]]:
    node_map = {node.id: node for node in nodes}
    result: list[dict[str, Any]] = []
    for node in nodes:
        parts = [node.title]
        parent_id = node.parentId
        while parent_id:
            parent = node_map.get(parent_id)
            if not parent:
                break
            parts.append(parent.title)
            parent_id = parent.parentId
        result.append(
            {
                "id": node.id,
                "level": node.level + 1,
                "title": node.title,
                "parentId": node.parentId,
                "fullPath": " > ".join(reversed(parts)),
            }
        )
    return result


def current_stats_for_export(document: dict[str, Any], memory_gb: float, available_gb: float) -> dict[str, Any]:
    return collect_stats(nodes_from_document(document), memory_gb, available_gb)

