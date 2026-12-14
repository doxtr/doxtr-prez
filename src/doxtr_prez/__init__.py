"""``doxtr-prez`` — Theme-aware embedded & standalone presentations for Sphinx and Doxtr."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

__version__ = "0.1.0"

if TYPE_CHECKING:
    from sphinx.application import Sphinx


def _is_epub_builder(builder: Any) -> bool:
    name = str(getattr(builder, "name", "") or "").lower()
    return name.startswith("epub")


def _wrap_html_epub_visitor(html_fn: Any, epub_fn: Any) -> Any:
    """Delegate ``html`` translator calls to EPUB visitors when running under ``epub``/``epub3``."""
    if html_fn is None:
        return None

    def _dispatch(self: Any, node: Any) -> Any:
        if _is_epub_builder(getattr(self, "builder", None)):
            if epub_fn is None:
                return None
            return epub_fn(self, node)
        return html_fn(self, node)

    return _dispatch


def _soft_autoload_theme_core(app: Sphinx) -> None:
    import importlib.util

    if not getattr(app.config, "doxtr_prez_autoload_theme_core", True):
        return
    if "doxtr_theme_core" in getattr(app, "extensions", {}):
        return
    if importlib.util.find_spec("doxtr_theme_core") is None:
        return
    try:
        app.setup_extension("doxtr_theme_core")
    except Exception:
        pass


def _on_config_inited(app: Sphinx, config: Any) -> None:
    from doxtr_prez.builders.latex import inject_latex_preamble

    inject_latex_preamble(app, config)


def _on_builder_inited(app: Sphinx) -> None:
    from doxtr_prez.builders.epub import register_epub_assets
    from doxtr_prez.builders.html import register_html_assets
    from doxtr_prez.nodes import reset_builder_env_cache

    reset_builder_env_cache(app.env)

    bname = str(getattr(app.builder, "name", "") or "").lower()
    if _is_epub_builder(app.builder):
        register_epub_assets(app)
    elif bname in {"html", "dirhtml", "singlehtml", "readthedocs"}:
        register_html_assets(app)


def setup(app: Sphinx) -> dict[str, Any]:
    """Sphinx extension entry point for ``doxtr_prez``."""
    from doxtr_prez.builders.beamer_builder import PrezBeamerBuilder, export_html_beamer_pdfs
    from doxtr_prez.builders.confluence import PrezConfluencePostTransform
    from doxtr_prez.builders.epub import (
        depart_box_epub,
        depart_column_epub,
        depart_columns_epub,
        depart_deck_epub,
        depart_fragment_epub,
        depart_fx_inline_epub,
        depart_link_epub,
        depart_notes_epub,
        depart_slide_epub,
        depart_text_epub,
        visit_audio_epub,
        visit_box_epub,
        visit_column_epub,
        visit_columns_epub,
        visit_deck_epub,
        visit_diagram_epub,
        visit_fragment_epub,
        visit_fx_inline_epub,
        visit_link_epub,
        visit_notes_epub,
        visit_slide_epub,
        visit_text_epub,
        visit_video_epub,
        visit_youtube_epub,
        visit_zoom_step_epub,
    )
    from doxtr_prez.builders.html import (
        depart_box_html,
        depart_column_html,
        depart_columns_html,
        depart_deck_html,
        depart_fragment_html,
        depart_fx_inline_html,
        depart_link_html,
        depart_notes_html,
        depart_slide_html,
        depart_text_html,
        visit_audio_html,
        visit_box_html,
        visit_column_html,
        visit_columns_html,
        visit_deck_html,
        visit_diagram_html,
        visit_fragment_html,
        visit_fx_inline_html,
        visit_link_html,
        visit_notes_html,
        visit_slide_html,
        visit_text_html,
        visit_video_html,
        visit_youtube_html,
        visit_zoom_step_html,
    )
    from doxtr_prez.builders.latex import LATEX_NODE_VISITORS
    from doxtr_prez.builders.text import TEXT_NODE_VISITORS
    from doxtr_prez.config import register_config_values
    from doxtr_prez.directives import (
        FragmentDirective,
        NotesDirective,
        PresentationDirective,
        PrezLinkResolverTransform,
        SlideAudioDirective,
        SlideBoxDirective,
        SlideColumnDirective,
        SlideColumnsDirective,
        SlideDiagramDirective,
        SlideDirective,
        SlideTextDirective,
        SlideVideoDirective,
        SlideYouTubeDirective,
        ZoomStepDirective,
        prez_link_role,
        slide_fx_role,
    )
    from doxtr_prez.nodes import (
        PrezCollector,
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

    register_config_values(app)
    _soft_autoload_theme_core(app)

    html_epub_map = {
        prez_deck_node: ((visit_deck_html, depart_deck_html), (visit_deck_epub, depart_deck_epub)),
        prez_slide_node: (
            (visit_slide_html, depart_slide_html),
            (visit_slide_epub, depart_slide_epub),
        ),
        prez_diagram_node: ((visit_diagram_html, None), (visit_diagram_epub, None)),
        prez_zoom_step_node: ((visit_zoom_step_html, None), (visit_zoom_step_epub, None)),
        prez_video_node: ((visit_video_html, None), (visit_video_epub, None)),
        prez_audio_node: ((visit_audio_html, None), (visit_audio_epub, None)),
        prez_youtube_node: ((visit_youtube_html, None), (visit_youtube_epub, None)),
        prez_columns_node: (
            (visit_columns_html, depart_columns_html),
            (visit_columns_epub, depart_columns_epub),
        ),
        prez_column_node: (
            (visit_column_html, depart_column_html),
            (visit_column_epub, depart_column_epub),
        ),
        prez_box_node: ((visit_box_html, depart_box_html), (visit_box_epub, depart_box_epub)),
        prez_fragment_node: (
            (visit_fragment_html, depart_fragment_html),
            (visit_fragment_epub, depart_fragment_epub),
        ),
        prez_notes_node: (
            (visit_notes_html, depart_notes_html),
            (visit_notes_epub, depart_notes_epub),
        ),
        prez_text_node: ((visit_text_html, depart_text_html), (visit_text_epub, depart_text_epub)),
        prez_fx_inline_node: (
            (visit_fx_inline_html, depart_fx_inline_html),
            (visit_fx_inline_epub, depart_fx_inline_epub),
        ),
        prez_link_node: ((visit_link_html, depart_link_html), (visit_link_epub, depart_link_epub)),
    }

    for node_cls, (html_pair, epub_pair) in html_epub_map.items():
        wrapped_html = (
            _wrap_html_epub_visitor(html_pair[0], epub_pair[0]),
            _wrap_html_epub_visitor(html_pair[1], epub_pair[1]),
        )
        latex_pair = LATEX_NODE_VISITORS[node_cls]
        text_pair = TEXT_NODE_VISITORS[node_cls]
        app.add_node(
            node_cls,
            html=wrapped_html,
            epub=epub_pair,
            latex=latex_pair,
            text=text_pair,
            man=text_pair,
            texinfo=text_pair,
        )

    for name in ("presentation", "deck", "prez"):
        app.add_directive(name, PresentationDirective)
    app.add_directive("slide", SlideDirective)
    app.add_directive("slide-diagram", SlideDiagramDirective)
    app.add_directive("zoom-step", ZoomStepDirective)
    app.add_directive("slide-video", SlideVideoDirective)
    app.add_directive("slide-audio", SlideAudioDirective)
    app.add_directive("slide-youtube", SlideYouTubeDirective)
    app.add_directive("slide-columns", SlideColumnsDirective)
    app.add_directive("slide-column", SlideColumnDirective)
    app.add_directive("slide-box", SlideBoxDirective)
    app.add_directive("fragment", FragmentDirective)
    app.add_directive("notes", NotesDirective)
    app.add_directive("slide-text", SlideTextDirective)

    app.add_role("slide-fx", slide_fx_role)
    app.add_role("prez-link", prez_link_role)
    app.add_role("prez", prez_link_role)

    app.add_env_collector(PrezCollector)
    app.add_post_transform(PrezLinkResolverTransform)
    app.add_post_transform(PrezConfluencePostTransform)

    app.add_builder(PrezBeamerBuilder)
    if "beamer" not in app.registry.builders:

        class _BeamerAliasBuilder(PrezBeamerBuilder):
            name = "beamer"

        app.add_builder(_BeamerAliasBuilder)

    app.connect("config-inited", _on_config_inited, priority=920)
    app.connect("builder-inited", _on_builder_inited)
    app.connect("build-finished", export_html_beamer_pdfs)

    return {
        "version": __version__,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
