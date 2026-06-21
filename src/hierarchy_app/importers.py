from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .models import new_list_document
from .parser import parse_hierarchy_text


JSON_BLOCK_RE = re.compile(r"```json\s*(.*?)```", re.DOTALL | re.IGNORECASE)
JSON_TREE_RE = re.compile(r"## JSON tree\s*```json\s*(.*?)```", re.DOTALL | re.IGNORECASE)
TEXT_BLOCK_RE = re.compile(r"```text\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def document_from_txt(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8-sig")
    text = _strip_export_header(text)
    nodes, warnings = parse_hierarchy_text(text)
    return new_list_document(path.stem, nodes, "txt", str(path), warnings)


def document_from_ai_readable(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8-sig")
    json_match = JSON_TREE_RE.search(text) or JSON_BLOCK_RE.search(text)
    if json_match:
        try:
            data = json.loads(json_match.group(1))
            if isinstance(data, dict) and "nodes" in data:
                return data
        except json.JSONDecodeError:
            pass
    text_match = TEXT_BLOCK_RE.search(text)
    source = text_match.group(1) if text_match else text
    nodes, warnings = parse_hierarchy_text(source)
    return new_list_document(path.stem, nodes, "ai-readable", str(path), warnings)


def document_from_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _strip_export_header(text: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if len(lines) >= 3 and lines[0].startswith("清單標題：") and lines[1].startswith("輸出時間"):
        return "\n".join(lines[3:])
    return text
