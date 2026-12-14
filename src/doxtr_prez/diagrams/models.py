"""Picklable data models for compiled diagram boards and zoom manifests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DiagramBoard:
    """One compiled layer/board/page inside a ``prez_diagram_node``."""

    board_id: str
    label: str
    kind: str = "root"  # root | layer | scenario | step | page
    parent_id: str | None = None
    svg_text: str = ""
    asset_path: str | None = None
    dark_asset_path: str | None = None
    pdf_path: str | None = None
    links: dict[str, str] = field(default_factory=dict)


@dataclass
class DiagramBundle:
    """Complete compiled asset bundle for one ``.. slide-diagram::``."""

    diagram_key: str
    source_format: str
    default_board: str = "root"
    boards: list[DiagramBoard] = field(default_factory=list)
    board_map: dict[str, DiagramBoard] = field(default_factory=dict)
    raw_asset_path: str | None = None
    dark_asset_path: str | None = None
    pdf_path: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def get_board(self, board_id: str | None) -> DiagramBoard | None:
        """Resolve a board by exact ID, dotted/slashed layer path, or default fallback."""
        if not self.boards:
            return None
        if not board_id:
            return self.board_map.get(self.default_board) or self.boards[0]
        cleaned = board_id.strip()
        if cleaned in self.board_map:
            return self.board_map[cleaned]
        import re

        slashed = cleaned.replace(".", "/")
        stripped = re.sub(r"(?:^|/)(?:layers|scenarios|steps)(?=/)", "", slashed).lstrip("/")
        for candidate in self.boards:
            bid = candidate.board_id
            bid_no_idx = bid[:-6] if bid.endswith("/index") else bid
            if (
                bid == slashed
                or bid == f"{slashed}/index"
                or bid_no_idx == slashed
                or (
                    stripped
                    and (bid == stripped or bid == f"{stripped}/index" or bid_no_idx == stripped)
                )
                or bid.endswith(f".{cleaned}")
                or bid.endswith(f"/{cleaned}")
                or bid_no_idx.endswith(f"/{cleaned}")
                or candidate.label.lower() == cleaned.lower()
            ):
                return candidate
        return self.board_map.get(self.default_board) or self.boards[0]
