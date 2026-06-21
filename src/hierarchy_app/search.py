from __future__ import annotations

from .models import Node


def search_nodes(nodes: list[Node], query: str) -> list[str]:
    keyword = query.strip().casefold()
    if not keyword:
        return []
    return [node.id for node in nodes if keyword in node.title.casefold()]


def ancestors_for(node_id: str, node_map: dict[str, Node]) -> list[str]:
    result: list[str] = []
    current = node_map.get(node_id)
    while current and current.parentId:
        result.append(current.parentId)
        current = node_map.get(current.parentId)
    return result
