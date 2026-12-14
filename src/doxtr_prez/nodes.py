"""Picklable docutils AST nodes and parallel-safe Sphinx environment collector."""

from __future__ import annotations

from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from docutils import nodes
from sphinx.environment.collectors import EnvironmentCollector

if TYPE_CHECKING:
    from sphinx.application import Sphinx
    from sphinx.environment import BuildEnvironment


class prez_deck_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Top-level embedded or standalone presentation container."""


class prez_slide_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Single presentation slide (may contain nested vertical ``prez_slide_node``s)."""


class prez_diagram_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Interactive zoomable diagram stage supporting multiple diagram backends."""


class prez_zoom_step_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Guided fragment zoom step inside a ``prez_diagram_node``."""


class prez_video_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Embedded local or remote video asset."""


class prez_audio_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Embedded local or remote audio asset."""


class prez_youtube_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Embedded YouTube video with privacy-enhanced playback and static poster fallback."""


class prez_columns_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Multi-column slide layout container."""


class prez_column_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Single column inside ``prez_columns_node``."""


class prez_box_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Themed card / callout box inside a slide."""


class prez_fragment_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Incremental reveal container (Reveal fragment / Beamer overlay)."""


class prez_notes_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Speaker notes container."""


class prez_text_node(nodes.General, nodes.Element):  # type: ignore[misc]
    """Block styled text element with kinetic / typographic effects."""


class prez_fx_inline_node(nodes.Inline, nodes.TextElement):  # type: ignore[misc]
    """Inline styled text role (``:slide-fx:``)."""


class prez_link_node(nodes.Inline, nodes.TextElement):  # type: ignore[misc]
    """Cross-reference link that opens a presentation directly in fullscreen mode."""


ALL_PREZ_NODES: tuple[type[nodes.Node], ...] = (
    prez_deck_node,
    prez_slide_node,
    prez_diagram_node,
    prez_zoom_step_node,
    prez_video_node,
    prez_audio_node,
    prez_youtube_node,
    prez_columns_node,
    prez_column_node,
    prez_box_node,
    prez_fragment_node,
    prez_notes_node,
    prez_text_node,
    prez_fx_inline_node,
    prez_link_node,
)


@dataclass
class DeckRecord:
    """Metadata stored in ``BuildEnvironment`` for cross-doc linking and standalone builds."""

    deck_id: str
    title: str
    docname: str
    aspect_ratio: str = "16:9"
    transition: str | None = None
    transition_speed: str | None = None
    slide_count: int = 0
    pdf_filename: str | None = None


@dataclass
class PrezEnvState:
    """Picklable presentation registry attached to ``env.doxtr_prez_state``."""

    decks: dict[str, DeckRecord] = field(default_factory=dict)
    doc_decks: dict[str, list[str]] = field(default_factory=dict)


def get_prez_env(env: BuildEnvironment) -> PrezEnvState:
    """Return or initialize ``PrezEnvState`` on *env*."""
    state = getattr(env, "doxtr_prez_state", None)
    if not isinstance(state, PrezEnvState):
        state = PrezEnvState()
        env.doxtr_prez_state = state  # type: ignore[attr-defined]
    return state


def count_slides(deck_node: prez_deck_node) -> int:
    """Count total slide nodes (including nested vertical sub-slides) in a deck."""
    return sum(1 for _ in deck_node.findall(prez_slide_node))


def register_deck_record(env: BuildEnvironment, record: DeckRecord) -> None:
    """Store a ``DeckRecord`` in *env* indexed by both deck_id and docname."""
    state = get_prez_env(env)
    state.decks[record.deck_id] = record
    doc_list = state.doc_decks.setdefault(record.docname, [])
    if record.deck_id not in doc_list:
        doc_list.append(record.deck_id)


class PrezCollector(EnvironmentCollector):
    """Collect presentation declarations across documents safely during parallel builds."""

    def clear_doc(self, app: Sphinx, env: BuildEnvironment, docname: str) -> None:
        state = get_prez_env(env)
        for deck_id in state.doc_decks.pop(docname, []):
            existing = state.decks.get(deck_id)
            if existing is not None and existing.docname == docname:
                del state.decks[deck_id]

    def merge_other(
        self,
        app: Sphinx,
        env: BuildEnvironment,
        docnames: AbstractSet[str],
        other: BuildEnvironment,
    ) -> None:
        state = get_prez_env(env)
        other_state = get_prez_env(other)
        for docname in docnames:
            deck_ids = other_state.doc_decks.get(docname, [])
            if deck_ids:
                state.doc_decks[docname] = list(deck_ids)
                for deck_id in deck_ids:
                    if deck_id in other_state.decks:
                        state.decks[deck_id] = other_state.decks[deck_id]

    def process_doc(self, app: Sphinx, doctree: nodes.document) -> None:
        env = app.env
        for deck in doctree.findall(prez_deck_node):
            deck_id = str(deck.get("deck_id", "")).strip()
            if not deck_id:
                continue
            record = DeckRecord(
                deck_id=deck_id,
                title=str(deck.get("title", "")),
                docname=env.docname,
                aspect_ratio=str(deck.get("aspect_ratio", "16:9")),
                transition=deck.get("transition"),
                transition_speed=deck.get("transition_speed"),
                slide_count=count_slides(deck),
            )
            register_deck_record(env, record)

    def get_updated_docs(self, app: Sphinx, env: BuildEnvironment) -> list[str]:
        return []


def iter_top_slides(deck: prez_deck_node) -> list[prez_slide_node]:
    """Return top-level horizontal slides inside *deck*."""
    return [child for child in deck.children if isinstance(child, prez_slide_node)]


def iter_vertical_slides(slide: prez_slide_node) -> list[prez_slide_node]:
    """Return nested vertical sub-slides inside *slide*."""
    return [child for child in slide.children if isinstance(child, prez_slide_node)]


def non_slide_children(slide: prez_slide_node) -> list[nodes.Node]:
    """Return content nodes inside *slide* excluding nested vertical ``prez_slide_node``s."""
    return [child for child in slide.children if not isinstance(child, prez_slide_node)]


def flatten_slides(deck: prez_deck_node) -> list[tuple[prez_slide_node, str]]:
    """Flatten horizontal + vertical slides into an ordered list with ``h[.v]`` indices."""
    result: list[tuple[prez_slide_node, str]] = []
    for h_idx, h_slide in enumerate(iter_top_slides(deck)):
        v_slides = iter_vertical_slides(h_slide)
        if v_slides:
            if non_slide_children(h_slide):
                result.append((h_slide, f"{h_idx}.0"))
            for v_idx, v_slide in enumerate(
                v_slides, start=1 if non_slide_children(h_slide) else 0
            ):
                result.append((v_slide, f"{h_idx}.{v_idx}"))
        else:
            result.append((h_slide, str(h_idx)))
    return result


def get_builder_env_cache(env: Any, key: str) -> Any:
    """Return a mutable per-build scratch dict on *env* safely."""
    cache = getattr(env, "_doxtr_prez_build_cache", None)
    if not isinstance(cache, dict):
        cache = {}
        env._doxtr_prez_build_cache = cache
    if key not in cache:
        cache[key] = {}
    return cache[key]


def reset_builder_env_cache(env: Any) -> None:
    """Clear scratch caches at ``builder-inited``."""
    env._doxtr_prez_build_cache = {}
