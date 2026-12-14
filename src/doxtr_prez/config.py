"""Sphinx configuration schema and option constants for ``doxtr-prez``."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from sphinx.application import Sphinx

RebuildFlag = Literal["", "env", "epub", "gettext", "html", "applehelp", "devhelp"]

VALID_ASPECT_RATIOS: dict[str, tuple[int, int]] = {
    "16:9": (16, 9),
    "16:10": (16, 10),
    "4:3": (4, 3),
}

VALID_PDF_MODES = frozenset({"frames", "pages", "handout"})
VALID_CONFLUENCE_STYLES = frozenset({"article", "panels"})
VALID_SLIDE_LAYOUTS = frozenset({"default", "title", "section", "two-column", "media", "blank"})
VALID_BOX_TONES = frozenset(
    {"surface", "primary", "secondary", "info", "success", "warning", "danger"}
)
VALID_FRAGMENT_EFFECTS = frozenset(
    {"fade-in", "fade-up", "fade-down", "zoom-in", "highlight", "strike", "typewriter"}
)

CONFIG_DEFAULTS: list[tuple[str, Any, RebuildFlag, tuple[type[Any], ...]]] = [
    ("doxtr_prez_transition", "slide", "env", (str,)),
    ("doxtr_prez_transition_speed", "default", "env", (str,)),
    ("doxtr_prez_background_transition", "fade", "env", (str,)),
    ("doxtr_prez_aspect_ratio", "16:9", "env", (str,)),
    ("doxtr_prez_controls", True, "html", (bool,)),
    ("doxtr_prez_progress", True, "html", (bool,)),
    ("doxtr_prez_slide_number", True, "html", (bool, str)),
    ("doxtr_prez_show_notes", False, "env", (bool,)),
    ("doxtr_prez_autoload_theme_core", True, "env", (bool,)),
    ("doxtr_prez_pdf_embed_mode", "frames", "env", (str,)),
    ("doxtr_prez_pdf_columns", 1, "env", (int,)),
    ("doxtr_prez_pdf_transitions", True, "env", (bool,)),
    ("doxtr_prez_export_beamer_pdf", True, "env", (bool,)),
    ("doxtr_prez_lualatex_binary", "lualatex", "env", (str,)),
    ("doxtr_prez_beamer_compile", "auto", "env", (str, bool)),
    ("doxtr_prez_extra_fonts", {}, "env", (dict,)),
    ("doxtr_prez_epub_native_media", False, "epub", (bool,)),
    ("doxtr_prez_confluence_style", "article", "env", (str,)),
    ("doxtr_prez_confluence_notes", True, "env", (bool,)),
    ("doxtr_prez_confluence_youtube_macro", False, "env", (bool,)),
    ("doxtr_prez_youtube_privacy_enhanced", True, "html", (bool,)),
    ("doxtr_prez_youtube_facade", False, "html", (bool,)),
]


def add_config_value_if_missing(
    app: Sphinx,
    name: str,
    default: Any,
    rebuild: RebuildFlag,
    types: tuple[type[Any], ...] = (),
) -> None:
    """Register a Sphinx config value only if not already registered."""
    if name in app.config.values:
        return
    if isinstance(default, (dict, list, set)):
        default = default.copy()
    if types:
        app.add_config_value(name, default, rebuild, types=types)
    else:
        app.add_config_value(name, default, rebuild)


def register_config_values(app: Sphinx) -> None:
    """Register all ``doxtr_prez_*`` Sphinx configuration options."""
    for name, default, rebuild, types in CONFIG_DEFAULTS:
        add_config_value_if_missing(app, name, default, rebuild, types=types)
