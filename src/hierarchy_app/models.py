from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .time_utils import timestamp_with_zone


@dataclass
class Node:
    id: str
    title: str
    originalText: str
    level: int
    parentId: str | None
    children: list[str] = field(default_factory=list)
    collapsed: bool = False
    createdAt: str = field(default_factory=timestamp_with_zone)
    updatedAt: str = field(default_factory=timestamp_with_zone)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "originalText": self.originalText,
            "level": self.level,
            "parentId": self.parentId,
            "children": self.children,
            "collapsed": self.collapsed,
            "createdAt": self.createdAt,
            "updatedAt": self.updatedAt,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Node":
        return cls(
            id=str(data.get("id", "")),
            title=str(data.get("title", "")),
            originalText=str(data.get("originalText", data.get("title", ""))),
            level=int(data.get("level", 0)),
            parentId=data.get("parentId"),
            children=[str(child) for child in data.get("children", [])],
            collapsed=bool(data.get("collapsed", False)),
            createdAt=str(data.get("createdAt", timestamp_with_zone())),
            updatedAt=str(data.get("updatedAt", timestamp_with_zone())),
        )


def new_list_document(
    title: str,
    nodes: list[Node],
    source_type: str = "manual",
    source_file_path: str = "",
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    now = timestamp_with_zone()
    return {
        "listId": f"list-{now.replace(':', '').replace(' ', '-').replace('UTC+8', '').strip()}",
        "listTitle": title or "水平階層圖",
        "createdAt": now,
        "updatedAt": now,
        "sourceType": source_type,
        "sourceFilePath": source_file_path,
        "timezone": "UTC+8",
        "nodes": [node.to_dict() for node in nodes],
        "viewState": {"zoom": 1.0, "scrollX": 0, "scrollY": 0},
        "searchState": {"query": "", "currentIndex": -1, "resultIds": []},
        "parserWarnings": warnings or [],
        "memoryStatusSnapshot": {},
    }


def nodes_from_document(document: dict[str, Any]) -> list[Node]:
    return [Node.from_dict(item) for item in document.get("nodes", [])]
