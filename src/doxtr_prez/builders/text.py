"""Plain-text fallback visitors for ``text``, ``man``, and ``texinfo`` builders."""

from __future__ import annotations

from typing import Any

from docutils import nodes

from doxtr_prez.media import build_youtube_watch_url
from doxtr_prez.nodes import (
    prez_audio_node,
    prez_box_node,
    prez_column_node,
    prez_columns_node,
    prez_deck_node,
    prez_diagram_node,
    prez_fragment_node,
    prez_fx_inline_node,
    prez_link_node,
    prez_notes_node,
    prez_slide_node,
    prez_text_node,
    prez_video_node,
    prez_youtube_node,
    prez_zoom_step_node,
)


def visit_deck_text(self: Any, node: prez_deck_node) -> None:
    title = str(node.get("title", "") or "Presentation")
    self.add_text(f"[Presentation: {title}]\n")


def depart_deck_text(self: Any, node: prez_deck_node) -> None:
    self.add_text("\n")


def visit_slide_text(self: Any, node: prez_slide_node) -> None:
    title = str(node.get("title", "") or "Slide")
    self.add_text(f"\n--- {title} ---\n")


def depart_slide_text(self: Any, node: prez_slide_node) -> None:
    self.add_text("\n")


def visit_diagram_text(self: Any, node: prez_diagram_node) -> None:
    fmt = str(node.get("format", "d2"))
    alt = str(node.get("caption") or node.get("alt") or "diagram")
    self.add_text(f"[{fmt} diagram: {alt}]\n")
    raise nodes.SkipNode


def visit_zoom_step_text(self: Any, node: prez_zoom_step_node) -> None:
    raise nodes.SkipNode


def visit_video_text(self: Any, node: prez_video_node) -> None:
    self.add_text(f"[Video: {node.get('source', '')}]\n")
    raise nodes.SkipNode


def visit_audio_text(self: Any, node: prez_audio_node) -> None:
    self.add_text(f"[Audio: {node.get('source', '')}]\n")
    raise nodes.SkipNode


def visit_youtube_text(self: Any, node: prez_youtube_node) -> None:
    url = build_youtube_watch_url(str(node["video_id"]), start=node.get("start"))
    self.add_text(f"[YouTube: {url}]\n")
    raise nodes.SkipNode


def visit_passthrough_text(self: Any, node: Any) -> None:
    pass


def depart_passthrough_text(self: Any, node: Any) -> None:
    pass


def visit_box_text(self: Any, node: prez_box_node) -> None:
    if node.get("title"):
        self.add_text(f"{node['title']}:\n")


def visit_notes_text(self: Any, node: prez_notes_node) -> None:
    self.add_text("Notes: ")


def depart_notes_text(self: Any, node: prez_notes_node) -> None:
    self.add_text("\n")


def visit_inline_text(self: Any, node: Any) -> None:
    pass


def depart_inline_text(self: Any, node: Any) -> None:
    pass


TEXT_NODE_VISITORS: dict[type[nodes.Node], tuple[Any, Any]] = {
    prez_deck_node: (visit_deck_text, depart_deck_text),
    prez_slide_node: (visit_slide_text, depart_slide_text),
    prez_diagram_node: (visit_diagram_text, None),
    prez_zoom_step_node: (visit_zoom_step_text, None),
    prez_video_node: (visit_video_text, None),
    prez_audio_node: (visit_audio_text, None),
    prez_youtube_node: (visit_youtube_text, None),
    prez_columns_node: (visit_passthrough_text, depart_passthrough_text),
    prez_column_node: (visit_passthrough_text, depart_passthrough_text),
    prez_box_node: (visit_box_text, depart_passthrough_text),
    prez_fragment_node: (visit_passthrough_text, depart_passthrough_text),
    prez_notes_node: (visit_notes_text, depart_notes_text),
    prez_text_node: (visit_passthrough_text, depart_passthrough_text),
    prez_fx_inline_node: (visit_inline_text, depart_inline_text),
    prez_link_node: (visit_inline_text, depart_inline_text),
}
