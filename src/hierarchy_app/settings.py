from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .time_utils import timestamp_with_zone


DEFAULT_SETTINGS = {
    "userMemoryGB": 16.0,
    "windowsReservedMemoryGB": 10.0,
    "availableNonWindowsMemoryGB": 6.0,
    "memoryLimitOverlayEnabled": True,
    "lastUpdatedAt": "",
    "lastListPath": "",
    "lastExportPath": "",
    "lastExportFolder": "",
    "defaultExpandLevel": 2,
    "nodeWidth": 240,
    "nodeFontSize": 13,
    "defaultZoom": 1.0,
    "autoWrapNodeText": True,
    "nodeTextMode": "paren",
    "layoutDensity": "normal",
    "largeGraphNodePromptThreshold": 10000,
    "timezoneOffsetHours": 8,
}


def default_settings() -> dict[str, Any]:
    data = DEFAULT_SETTINGS.copy()
    data["lastUpdatedAt"] = timestamp_with_zone(offset_hours=float(data.get("timezoneOffsetHours", 8)))
    return data


def validate_memory_settings(user_memory: str, reserved_memory: str) -> tuple[float, float, str | None]:
    if not user_memory.strip():
        total = 16.0
    else:
        try:
            total = float(user_memory)
        except ValueError:
            return 0, 0, "請輸入有效的記憶體容量數字。"

    if not reserved_memory.strip():
        reserved = 10.0
    else:
        try:
            reserved = float(reserved_memory)
        except ValueError:
            return 0, 0, "請輸入有效的記憶體容量數字。"

    if total <= 0:
        return total, reserved, "記憶體容量必須大於 0GB。"
    if reserved >= total:
        return total, reserved, "Windows 系統保留記憶體不可大於或等於總記憶體。"
    return total, reserved, None


def load_settings(path: Path) -> tuple[dict[str, Any], str | None]:
    if not path.exists():
        settings = default_settings()
        save_settings(path, settings)
        return settings, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        settings = default_settings()
        save_settings(path, settings)
        return settings, "設定檔損壞，已恢復預設設定。"

    settings = default_settings()
    settings.update(data)
    return settings, None


def save_settings(path: Path, settings: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    user_memory = float(settings.get("userMemoryGB", 16))
    reserved = float(settings.get("windowsReservedMemoryGB", 10))
    settings["availableNonWindowsMemoryGB"] = max(user_memory - reserved, 0)
    settings["lastUpdatedAt"] = timestamp_with_zone(offset_hours=float(settings.get("timezoneOffsetHours", 8)))
    path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
