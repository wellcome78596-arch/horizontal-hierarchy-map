from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .time_utils import format_filename_time, timestamp_with_zone


def ensure_data_dirs(base_dir: Path) -> None:
    for relative in [
        "data/lists",
        "data/exports/pdf",
        "data/exports/txt",
        "data/exports/ai-readable",
        "data/exports/json",
    ]:
        (base_dir / relative).mkdir(parents=True, exist_ok=True)


def save_list_document(base_dir: Path, document: dict[str, Any], path: Path | None = None) -> Path:
    ensure_data_dirs(base_dir)
    document["updatedAt"] = timestamp_with_zone()
    target = path or base_dir / "data" / "lists" / f"list-{format_filename_time()}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def load_list_document(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
