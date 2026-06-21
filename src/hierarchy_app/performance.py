from __future__ import annotations

import ctypes
from dataclasses import dataclass

from .models import Node


@dataclass
class Limits:
    textChars: int
    totalNodes: int
    firstLevelNodes: int
    expandedNodes: int


def estimate_limits(available_gb: float) -> Limits:
    if available_gb < 4:
        return Limits(30000, 600, 50, 150)
    if available_gb < 8:
        return Limits(50000, 1000, 80, 300)
    if available_gb < 16:
        return Limits(150000, 3000, 150, 800)
    if available_gb < 32:
        return Limits(400000, 8000, 300, 2000)
    return Limits(1000000, 20000, 800, 5000)


def current_process_memory_gb() -> tuple[float, bool]:
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
        if ok:
            return counters.WorkingSetSize / (1024 ** 3), False
    except Exception:
        pass
    return 0.05, True


def collect_stats(nodes: list[Node], memory_gb: float, available_gb: float) -> dict[str, float | int | str]:
    limits = estimate_limits(available_gb)
    text_chars = sum(len(node.title) for node in nodes)
    total_nodes = len(nodes)
    first_level = sum(1 for node in nodes if not node.parentId)
    expanded = sum(1 for node in nodes if not node.collapsed)
    ratios = [
        text_chars / limits.textChars if limits.textChars else 0,
        total_nodes / limits.totalNodes if limits.totalNodes else 0,
        first_level / limits.firstLevelNodes if limits.firstLevelNodes else 0,
        expanded / limits.expandedNodes if limits.expandedNodes else 0,
        memory_gb / available_gb if available_gb else 1,
    ]
    max_ratio = max(ratios) if ratios else 0
    if max_ratio < 0.60:
        status = "安全"
    elif max_ratio < 0.85:
        status = "接近上限"
    elif max_ratio <= 1:
        status = "建議收縮"
    else:
        status = "可能卡頓"

    return {
        "textChars": text_chars,
        "totalNodes": total_nodes,
        "firstLevelNodes": first_level,
        "expandedNodes": expanded,
        "memoryGB": memory_gb,
        "availableGB": available_gb,
        "status": status,
        "limitTextChars": limits.textChars,
        "limitTotalNodes": limits.totalNodes,
        "limitFirstLevelNodes": limits.firstLevelNodes,
        "limitExpandedNodes": limits.expandedNodes,
    }
