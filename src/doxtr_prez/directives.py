"""Sphinx directives, roles, and cross-document link resolution for ``doxtr-prez``."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from docutils import nodes
from docutils.parsers.rst import directives
from docutils.statemachine import StringList
from sphinx.transforms.post_transforms import SphinxPostTransform
from sphinx.util import logging
from sphinx.util.docutils import SphinxDirective

from doxtr_prez.config import (
    VALID_ASPECT_RATIOS,
    VALID_BOX_TONES,
    VALID_CONFLUENCE_STYLES,
    VALID_FRAGMENT_EFFECTS,
    VALID_PDF_MODES,
    VALID_SLIDE_LAYOUTS,
)
from doxtr_prez.media import is_remote_url, parse_timestamp, parse_youtube_id, resolve_local_path
from doxtr_prez.nodes import (
    DeckRecord,
    get_prez_env,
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
    register_deck_record,
)
from doxtr_prez.transitions import validate_speed, validate_transition

logger = logging.getLogger(__name__)

_LINK_TARGET_RE = re.compile(r"^(.+?)\s*<([^<>]+)>$")


def _flag_or_bool(argument: str | None) -> bool:
    """Parse a Sphinx flag option that accepts empty, true/false, or yes/no."""
    if argument is None or argument.strip() == "":
        return True
    low = argument.strip().lower()
    if low in {"true", "1", "yes", "on"}:
        return True
    if low in {"false", "0", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean value: {argument!r}")


def _nonneg_int(argument: str) -> int:
    val = int(argument.strip())
    if val < 0:
        raise ValueError("must be >= 0")
    return val


def _pos_int(argument: str) -> int:
    val = int(argument.strip())
    if val <= 0:
        raise ValueError("must be > 0")
    return val


def _float_0_1(argument: str) -> float:
    val = float(argument.strip())
    if not 0.0 <= val <= 1.0:
        raise ValueError("must be between 0.0 and 1.0")
    return val


def _layout_choice(argument: str) -> str:
    val = argument.strip().lower()
    if val not in VALID_SLIDE_LAYOUTS:
        raise ValueError(f"must be one of {sorted(VALID_SLIDE_LAYOUTS)}")
    return val


def _aspect_choice(argument: str) -> str:
    val = argument.strip()
    if val not in VALID_ASPECT_RATIOS:
        raise ValueError(f"must be one of {sorted(VALID_ASPECT_RATIOS)}")
    return val


def _pdf_mode_choice(argument: str) -> str:
    val = argument.strip().lower()
    if val not in VALID_PDF_MODES:
        raise ValueError(f"must be one of {sorted(VALID_PDF_MODES)}")
    return val


def _confluence_style_choice(argument: str) -> str:
    val = argument.strip().lower()
    if val not in VALID_CONFLUENCE_STYLES:
        raise ValueError(f"must be one of {sorted(VALID_CONFLUENCE_STYLES)}")
    return val


def _tone_choice(argument: str) -> str:
    val = argument.strip().lower()
    if val not in VALID_BOX_TONES:
        raise ValueError(f"must be one of {sorted(VALID_BOX_TONES)}")
    return val


def _color_scheme_choice(argument: str) -> str:
    val = argument.strip().lower()
    if val not in {"inherit", "auto", "light", "dark"}:
        raise ValueError("must be inherit, auto, light, or dark")
    return val


def _diagram_mode_choice(argument: str) -> str:
    val = argument.strip().lower()
    if val not in {"interactive", "tour", "static"}:
        raise ValueError("must be interactive, tour, or static")
    return val


def _note_if_local(directive: SphinxDirective, source: str | None) -> str | None:
    """Resolve and register a Sphinx dependency when *source* is a local file."""
    if not source:
        return None
    cleaned = source.strip()
    if not cleaned or is_remote_url(cleaned):
        return cleaned
    abs_path = resolve_local_path(cleaned, directive.env.docname, Path(directive.env.srcdir))
    directive.env.note_dependency(str(abs_path))
    return cleaned


def _detect_diagram_format(source: str | None, explicit: str | None) -> str:
    if explicit:
        return explicit.strip().lower()
    if source:
        ext = Path(source.strip()).suffix.lower()
        mapping = {
            ".d2": "d2",
            ".drawio": "drawio",
            ".dio": "drawio",
            ".mmd": "mermaid",
            ".mermaid": "mermaid",
            ".puml": "plantuml",
            ".plantuml": "plantuml",
            ".iuml": "plantuml",
            ".dot": "graphviz",
            ".gv": "graphviz",
            ".svg": "svg",
            ".png": "raster",
            ".jpg": "raster",
            ".jpeg": "raster",
            ".webp": "raster",
        }
        if ext in mapping:
            return mapping[ext]
    return "d2"


def _unique_deck_id(directive: SphinxDirective, raw_id: str | None, title: str) -> str:
    base = nodes.make_id(raw_id or title or "presentation")
    if not base:
        base = "presentation"
    state = get_prez_env(directive.env)
    docname = directive.env.docname
    candidate = base
    counter = 2
    while candidate in state.decks and state.decks[candidate].docname == docname:
        if raw_id and counter == 2:
            logger.warning(
                "Duplicate presentation ID %r in %s; disambiguating.",
                raw_id,
                docname,
                location=(docname, directive.lineno),
            )
        candidate = f"{base}-{counter}"
        counter += 1
    return str(candidate)


def _parse_fx_spec(raw_spec: str) -> tuple[list[str], dict[str, str]]:
    """Parse ``gradient,glow,color:dd:primary,font:Orbitron,size:2xl`` specs."""
    effects: list[str] = []
    params: dict[str, str] = {}
    for token in (part.strip() for part in raw_spec.split(",") if part.strip()):
        if ":" in token:
            key, val = token.split(":", 1)
            k_norm = key.strip().lower()
            v_norm = val.strip()
            if k_norm in {"color", "bg", "font", "size", "tone", "delay"}:
                params[k_norm] = v_norm
                continue
        effects.append(token.lower())
    return effects, params


class PresentationDirective(SphinxDirective):
    """Embed a presentation in documentation (``.. presentation::`` / ``.. deck::``)."""

    required_arguments = 0
    optional_arguments = 1
    final_argument_whitespace = True
    has_content = True
    option_spec = {
        "id": directives.unchanged,
        "name": directives.unchanged,
        "file": directives.unchanged,
        "author": directives.unchanged,
        "subtitle": directives.unchanged,
        "aspect-ratio": _aspect_choice,
        "transition": directives.unchanged,
        "transition-speed": directives.unchanged,
        "background-transition": directives.unchanged,
        "theme": directives.unchanged,
        "color-scheme": _color_scheme_choice,
        "font-body": directives.unchanged,
        "font-heading": directives.unchanged,
        "font-mono": directives.unchanged,
        "controls": _flag_or_bool,
        "progress": _flag_or_bool,
        "slide-number": _flag_or_bool,
        "show-notes": _flag_or_bool,
        "pdf-mode": _pdf_mode_choice,
        "pdf-columns": _pos_int,
        "confluence-style": _confluence_style_choice,
        "height": directives.unchanged,
        "class": directives.class_option,
        "caption": directives.unchanged,
    }

    def run(self) -> list[nodes.Node]:
        title = self.arguments[0].strip() if self.arguments else ""
        deck_id = _unique_deck_id(self, self.options.get("id") or self.options.get("name"), title)

        trans_opt = self.options.get("transition")
        if trans_opt is not None:
            norm_t, ok_t = validate_transition(trans_opt)
            if not ok_t:
                logger.warning(
                    "Invalid presentation transition %r in %s; falling back to %r.",
                    trans_opt,
                    self.env.docname,
                    norm_t,
                    location=(self.env.docname, self.lineno),
                )
            trans_opt = norm_t

        speed_opt = self.options.get("transition-speed")
        if speed_opt is not None:
            norm_s, ok_s = validate_speed(speed_opt)
            if not ok_s:
                logger.warning(
                    "Invalid presentation transition-speed %r in %s; falling back to %r.",
                    speed_opt,
                    self.env.docname,
                    norm_s,
                    location=(self.env.docname, self.lineno),
                )
            speed_opt = norm_s

        bg_trans_opt = self.options.get("background-transition")
        if bg_trans_opt is not None:
            norm_bt, ok_bt = validate_transition(bg_trans_opt, fallback="fade")
            if not ok_bt:
                logger.warning(
                    "Invalid background-transition %r in %s; falling back to %r.",
                    bg_trans_opt,
                    self.env.docname,
                    norm_bt,
                    location=(self.env.docname, self.lineno),
                )
            bg_trans_opt = norm_bt

        deck = prez_deck_node()
        deck["deck_id"] = deck_id
        deck["title"] = title
        deck["docname"] = self.env.docname
        deck["author"] = self.options.get("author", "")
        deck["subtitle"] = self.options.get("subtitle", "")
        deck["aspect_ratio"] = self.options.get(
            "aspect-ratio", getattr(self.config, "doxtr_prez_aspect_ratio", "16:9")
        )
        deck["transition"] = trans_opt
        deck["transition_speed"] = speed_opt
        deck["background_transition"] = bg_trans_opt
        deck["theme"] = self.options.get("theme")
        deck["color_scheme"] = self.options.get("color-scheme", "inherit")
        deck["font_body"] = self.options.get("font-body")
        deck["font_heading"] = self.options.get("font-heading")
        deck["font_mono"] = self.options.get("font-mono")
        deck["controls"] = self.options.get("controls")
        deck["progress"] = self.options.get("progress")
        deck["slide_number"] = self.options.get("slide-number")
        deck["show_notes"] = self.options.get("show-notes")
        deck["pdf_mode"] = self.options.get("pdf-mode")
        deck["pdf_columns"] = self.options.get("pdf-columns")
        deck["confluence_style"] = self.options.get("confluence-style")
        deck["height"] = self.options.get("height", "")
        deck["caption"] = self.options.get("caption", "")
        deck["classes"].extend(self.options.get("class", []))
        deck["ids"].append(f"prez-{deck_id}")

        file_opt = self.options.get("file")
        if file_opt and self.content:
            logger.warning(
                "Presentation %r specifies both :file: and inline body; using inline body.",
                deck_id,
                location=(self.env.docname, self.lineno),
            )
            self.state.nested_parse(self.content, self.content_offset, deck)
        elif file_opt:
            abs_path = resolve_local_path(file_opt, self.env.docname, Path(self.env.srcdir))
            if not abs_path.is_file():
                return [
                    self.state.document.reporter.error(
                        f"Presentation file not found: {file_opt}",
                        line=self.lineno,
                    )
                ]
            self.env.note_dependency(str(abs_path))
            raw_lines = abs_path.read_text(encoding="utf-8").splitlines()
            slist = StringList(raw_lines, source=str(abs_path))
            self.state.nested_parse(slist, 0, deck)
        elif self.content:
            self.state.nested_parse(self.content, self.content_offset, deck)

        if deck.children and not any(isinstance(c, prez_slide_node) for c in deck.children):
            wrapper = prez_slide_node()
            wrapper["title"] = title
            wrapper["layout"] = "default"
            wrapper["docname"] = self.env.docname
            for child in list(deck.children):
                deck.remove(child)
                wrapper += child
            deck += wrapper

        register_deck_record(
            self.env,
            DeckRecord(
                deck_id=deck_id,
                title=title,
                docname=self.env.docname,
                aspect_ratio=str(deck["aspect_ratio"]),
                transition=trans_opt,
                transition_speed=speed_opt,
                slide_count=sum(1 for _ in deck.findall(prez_slide_node)),
            ),
        )
        return [deck]


class SlideDirective(SphinxDirective):
    """Single presentation slide (nestable inside another ``.. slide::`` for vertical slides)."""

    required_arguments = 0
    optional_arguments = 1
    final_argument_whitespace = True
    has_content = True
    option_spec = {
        "id": directives.unchanged,
        "name": directives.unchanged,
        "layout": _layout_choice,
        "transition": directives.unchanged,
        "transition-speed": directives.unchanged,
        "background-transition": directives.unchanged,
        "background-image": directives.unchanged,
        "background-video": directives.unchanged,
        "background-color": directives.unchanged,
        "background-gradient": directives.unchanged,
        "background-size": directives.unchanged,
        "background-position": directives.unchanged,
        "background-opacity": _float_0_1,
        "background-overlay": directives.unchanged,
        "font-body": directives.unchanged,
        "font-heading": directives.unchanged,
        "font-mono": directives.unchanged,
        "auto-animate": _flag_or_bool,
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        title = self.arguments[0].strip() if self.arguments else ""
        trans_opt = self.options.get("transition")
        if trans_opt is not None:
            norm_t, ok_t = validate_transition(trans_opt)
            if not ok_t:
                logger.warning(
                    "Invalid slide transition %r in %s; falling back to %r.",
                    trans_opt,
                    self.env.docname,
                    norm_t,
                    location=(self.env.docname, self.lineno),
                )
            trans_opt = norm_t

        speed_opt = self.options.get("transition-speed")
        if speed_opt is not None:
            norm_s, ok_s = validate_speed(speed_opt)
            if not ok_s:
                logger.warning(
                    "Invalid slide transition-speed %r in %s; falling back to %r.",
                    speed_opt,
                    self.env.docname,
                    norm_s,
                    location=(self.env.docname, self.lineno),
                )
            speed_opt = norm_s

        bg_trans_opt = self.options.get("background-transition")
        if bg_trans_opt is not None:
            norm_bt, ok_bt = validate_transition(bg_trans_opt, fallback="fade")
            if not ok_bt:
                norm_bt = "fade"
            bg_trans_opt = norm_bt

        slide = prez_slide_node()
        slide["title"] = title
        slide["slide_id"] = self.options.get("id") or self.options.get("name") or ""
        slide["docname"] = self.env.docname
        slide["layout"] = self.options.get("layout", "default")
        slide["transition"] = trans_opt
        slide["transition_speed"] = speed_opt
        slide["background_transition"] = bg_trans_opt
        slide["background_image"] = _note_if_local(self, self.options.get("background-image"))
        slide["background_video"] = _note_if_local(self, self.options.get("background-video"))
        slide["background_color"] = self.options.get("background-color")
        slide["background_gradient"] = self.options.get("background-gradient")
        slide["background_size"] = self.options.get("background-size", "cover")
        slide["background_position"] = self.options.get("background-position", "center")
        slide["background_opacity"] = self.options.get("background-opacity")
        slide["background_overlay"] = self.options.get("background-overlay")
        slide["font_body"] = self.options.get("font-body")
        slide["font_heading"] = self.options.get("font-heading")
        slide["font_mono"] = self.options.get("font-mono")
        slide["auto_animate"] = bool(self.options.get("auto-animate", False))
        slide["classes"].extend(self.options.get("class", []))

        if self.content:
            self.state.nested_parse(self.content, self.content_offset, slide)
        return [slide]


class SlideDiagramDirective(SphinxDirective):
    """Interactive zoomable diagram stage (D2, draw.io, Mermaid, PlantUML, Graphviz, SVG, Raster)."""

    required_arguments = 0
    optional_arguments = 1
    final_argument_whitespace = True
    has_content = True
    option_spec = {
        "format": directives.unchanged,
        "diagram-id": directives.unchanged,
        "board": directives.unchanged,
        "layer": directives.unchanged,
        "scenario": directives.unchanged,
        "step": directives.unchanged,
        "page": directives.unchanged,
        "layers": directives.unchanged,
        "focus": directives.unchanged,
        "from-focus": directives.unchanged,
        "padding": _nonneg_int,
        "mode": _diagram_mode_choice,
        "caption": directives.unchanged,
        "alt": directives.unchanged,
        "width": directives.unchanged,
        "height": directives.unchanged,
        "theme": _nonneg_int,
        "dark-theme": _nonneg_int,
        "layout": directives.unchanged,
        "sketch": _flag_or_bool,
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        source_file = self.arguments[0].strip() if self.arguments else None
        inline_code = ""

        dnode = prez_diagram_node()
        dnode["docname"] = self.env.docname
        dnode["source_file"] = _note_if_local(self, source_file) if source_file else None
        dnode["format"] = _detect_diagram_format(source_file, self.options.get("format"))
        dnode["diagram_id"] = self.options.get("diagram-id", "")
        dnode["board"] = (
            self.options.get("board")
            or self.options.get("layer")
            or self.options.get("scenario")
            or self.options.get("step")
            or self.options.get("page")
            or ""
        )
        dnode["scenario"] = self.options.get("scenario", "")
        dnode["step"] = self.options.get("step", "")
        dnode["page"] = self.options.get("page", "")
        dnode["layers"] = self.options.get("layers", "")
        dnode["focus"] = self.options.get("focus", "")
        dnode["from_focus"] = self.options.get("from-focus", "")
        dnode["padding"] = self.options.get("padding", 8)
        dnode["mode"] = self.options.get("mode", "interactive")
        dnode["caption"] = self.options.get("caption", "")
        dnode["alt"] = (
            self.options.get("alt") or self.options.get("caption") or "Presentation diagram"
        )
        dnode["width"] = self.options.get("width", "")
        dnode["height"] = self.options.get("height", "")
        dnode["d2_theme"] = self.options.get("theme")
        dnode["d2_dark_theme"] = self.options.get("dark-theme")
        dnode["d2_layout"] = self.options.get("layout")
        dnode["d2_sketch"] = bool(self.options.get("sketch", False))
        dnode["classes"].extend(self.options.get("class", []))

        if source_file:
            if self.content:
                self.state.nested_parse(self.content, self.content_offset, dnode)
        else:
            if not self.content:
                logger.warning(
                    "slide-diagram requires either a file argument or inline diagram content.",
                    location=(self.env.docname, self.lineno),
                )
                return []
            inline_code = "\n".join(self.content)

        dnode["inline_code"] = inline_code
        return [dnode]


class ZoomStepDirective(SphinxDirective):
    """Guided fragment zoom step inside ``.. slide-diagram::``."""

    required_arguments = 0
    optional_arguments = 0
    has_content = False
    option_spec = {
        "board": directives.unchanged,
        "layer": directives.unchanged,
        "scenario": directives.unchanged,
        "step": directives.unchanged,
        "page": directives.unchanged,
        "layers": directives.unchanged,
        "focus": directives.unchanged,
        "from-focus": directives.unchanged,
        "padding": _nonneg_int,
        "caption": directives.unchanged,
        "index": _nonneg_int,
    }

    def run(self) -> list[nodes.Node]:
        znode = prez_zoom_step_node()
        znode["board"] = (
            self.options.get("board")
            or self.options.get("layer")
            or self.options.get("scenario")
            or self.options.get("step")
            or self.options.get("page")
            or ""
        )
        znode["scenario"] = self.options.get("scenario", "")
        znode["step"] = self.options.get("step", "")
        znode["page"] = self.options.get("page", "")
        znode["layers"] = self.options.get("layers", "")
        znode["focus"] = self.options.get("focus", "")
        znode["from_focus"] = self.options.get("from-focus", "")
        znode["padding"] = self.options.get("padding", 8)
        znode["caption"] = self.options.get("caption", "")
        znode["index"] = self.options.get("index")
        return [znode]


class _MediaBaseDirective(SphinxDirective):
    """Shared base for ``slide-video`` and ``slide-audio``."""

    required_arguments = 1
    optional_arguments = 0
    final_argument_whitespace = True
    has_content = False

    def _populate_common(self, node: nodes.Element) -> list[nodes.Node] | None:
        src = self.arguments[0].strip()
        node["docname"] = self.env.docname
        node["source"] = _note_if_local(self, src)
        node["autoplay"] = bool(self.options.get("autoplay", False))
        node["loop"] = bool(self.options.get("loop", False))
        node["muted"] = bool(self.options.get("muted", False))
        node["controls"] = bool(self.options.get("controls", True))
        try:
            node["start"] = parse_timestamp(self.options.get("start"))
            node["end"] = parse_timestamp(self.options.get("end"))
        except ValueError as exc:
            return [self.state.document.reporter.error(str(exc), line=self.lineno)]
        node["caption"] = self.options.get("caption", "")
        node["alt"] = self.options.get("alt") or node["caption"] or src
        node["classes"].extend(self.options.get("class", []))
        return None


class SlideVideoDirective(_MediaBaseDirective):
    """Embed local or remote video inside a slide."""

    option_spec = {
        "autoplay": _flag_or_bool,
        "loop": _flag_or_bool,
        "muted": _flag_or_bool,
        "controls": _flag_or_bool,
        "poster": directives.unchanged,
        "start": directives.unchanged,
        "end": directives.unchanged,
        "width": directives.unchanged,
        "height": directives.unchanged,
        "caption": directives.unchanged,
        "alt": directives.unchanged,
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        vnode = prez_video_node()
        err = self._populate_common(vnode)
        if err is not None:
            return err
        vnode["poster"] = _note_if_local(self, self.options.get("poster"))
        vnode["width"] = self.options.get("width", "")
        vnode["height"] = self.options.get("height", "")
        return [vnode]


class SlideAudioDirective(_MediaBaseDirective):
    """Embed local or remote audio inside a slide."""

    option_spec = {
        "autoplay": _flag_or_bool,
        "loop": _flag_or_bool,
        "muted": _flag_or_bool,
        "controls": _flag_or_bool,
        "start": directives.unchanged,
        "end": directives.unchanged,
        "caption": directives.unchanged,
        "alt": directives.unchanged,
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        anode = prez_audio_node()
        err = self._populate_common(anode)
        if err is not None:
            return err
        return [anode]


class SlideYouTubeDirective(SphinxDirective):
    """Embed a YouTube video (privacy-enhanced iframe in HTML, poster+QR card in PDF)."""

    required_arguments = 1
    optional_arguments = 0
    final_argument_whitespace = True
    has_content = False
    option_spec = {
        "start": directives.unchanged,
        "end": directives.unchanged,
        "autoplay": _flag_or_bool,
        "muted": _flag_or_bool,
        "loop": _flag_or_bool,
        "controls": _flag_or_bool,
        "aspect": _aspect_choice,
        "facade": _flag_or_bool,
        "poster": directives.unchanged,
        "title": directives.unchanged,
        "caption": directives.unchanged,
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        raw_target = self.arguments[0].strip()
        yt_id = parse_youtube_id(raw_target)
        if not yt_id:
            return [
                self.state.document.reporter.error(
                    f"Invalid YouTube video ID or URL: {raw_target!r}",
                    line=self.lineno,
                )
            ]
        try:
            start = parse_timestamp(self.options.get("start"))
            end = parse_timestamp(self.options.get("end"))
        except ValueError as exc:
            return [self.state.document.reporter.error(str(exc), line=self.lineno)]

        ynode = prez_youtube_node()
        ynode["docname"] = self.env.docname
        ynode["video_id"] = yt_id
        ynode["raw_target"] = raw_target
        ynode["start"] = start
        ynode["end"] = end
        ynode["autoplay"] = bool(self.options.get("autoplay", False))
        ynode["muted"] = bool(self.options.get("muted", False))
        ynode["loop"] = bool(self.options.get("loop", False))
        ynode["controls"] = bool(self.options.get("controls", True))
        ynode["aspect"] = self.options.get("aspect", "16:9")
        ynode["facade"] = self.options.get("facade")
        ynode["poster"] = _note_if_local(self, self.options.get("poster"))
        ynode["title"] = (
            self.options.get("title") or self.options.get("caption") or f"YouTube ({yt_id})"
        )
        ynode["caption"] = self.options.get("caption", "")
        ynode["classes"].extend(self.options.get("class", []))
        return [ynode]


class SlideColumnsDirective(SphinxDirective):
    """Multi-column slide layout container."""

    required_arguments = 0
    optional_arguments = 0
    has_content = True
    option_spec = {
        "widths": directives.unchanged,
        "align": lambda x: directives.choice(x, ("top", "center", "bottom")),
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        cnode = prez_columns_node()
        cnode["widths"] = self.options.get("widths", "")
        cnode["align"] = self.options.get("align", "top")
        cnode["classes"].extend(self.options.get("class", []))
        if self.content:
            self.state.nested_parse(self.content, self.content_offset, cnode)
        return [cnode]


class SlideColumnDirective(SphinxDirective):
    """Single column inside ``.. slide-columns::``."""

    required_arguments = 0
    optional_arguments = 0
    has_content = True
    option_spec = {
        "width": directives.unchanged,
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        col = prez_column_node()
        col["width"] = self.options.get("width", "")
        col["classes"].extend(self.options.get("class", []))
        if self.content:
            self.state.nested_parse(self.content, self.content_offset, col)
        return [col]


class SlideBoxDirective(SphinxDirective):
    """Themed card/callout block inside a slide."""

    required_arguments = 0
    optional_arguments = 1
    final_argument_whitespace = True
    has_content = True
    option_spec = {
        "tone": _tone_choice,
        "title": directives.unchanged,
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        box = prez_box_node()
        box["title"] = self.options.get("title") or (
            self.arguments[0].strip() if self.arguments else ""
        )
        box["tone"] = self.options.get("tone", "surface")
        box["classes"].extend(self.options.get("class", []))
        if self.content:
            self.state.nested_parse(self.content, self.content_offset, box)
        return [box]


class FragmentDirective(SphinxDirective):
    """Incremental reveal block (Reveal fragment in HTML, overlay in Beamer)."""

    required_arguments = 0
    optional_arguments = 0
    has_content = True
    option_spec = {
        "effect": lambda x: directives.choice(x, tuple(sorted(VALID_FRAGMENT_EFFECTS))),
        "index": _nonneg_int,
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        frag = prez_fragment_node()
        frag["effect"] = self.options.get("effect", "fade-in")
        frag["index"] = self.options.get("index")
        frag["classes"].extend(self.options.get("class", []))
        if self.content:
            self.state.nested_parse(self.content, self.content_offset, frag)
        return [frag]


class NotesDirective(SphinxDirective):
    """Speaker notes inside a slide."""

    required_arguments = 0
    optional_arguments = 0
    has_content = True
    option_spec = {"class": directives.class_option}

    def run(self) -> list[nodes.Node]:
        nnode = prez_notes_node()
        nnode["classes"].extend(self.options.get("class", []))
        if self.content:
            self.state.nested_parse(self.content, self.content_offset, nnode)
        return [nnode]


class SlideTextDirective(SphinxDirective):
    """Block styled typography & kinetic text effects inside a slide."""

    required_arguments = 0
    optional_arguments = 1
    final_argument_whitespace = True
    has_content = True
    option_spec = {
        "effects": directives.unchanged,
        "font": directives.unchanged,
        "size": directives.unchanged,
        "color": directives.unchanged,
        "bg": directives.unchanged,
        "align": lambda x: directives.choice(x, ("left", "center", "right")),
        "class": directives.class_option,
    }

    def run(self) -> list[nodes.Node]:
        tnode = prez_text_node()
        raw_fx = self.options.get("effects", "")
        effects, params = _parse_fx_spec(raw_fx)
        if "font" in self.options:
            params["font"] = self.options["font"].strip()
        if "size" in self.options:
            params["size"] = self.options["size"].strip().lower()
        if "color" in self.options:
            params["color"] = self.options["color"].strip()
        if "bg" in self.options:
            params["bg"] = self.options["bg"].strip()

        tnode["effects"] = effects
        tnode["params"] = params
        tnode["align"] = self.options.get("align", "")
        tnode["classes"].extend(self.options.get("class", []))

        if self.arguments and not self.content:
            para = nodes.paragraph("", self.arguments[0].strip())
            tnode += para
        elif self.content:
            self.state.nested_parse(self.content, self.content_offset, tnode)
        elif self.arguments:
            para = nodes.paragraph("", self.arguments[0].strip())
            tnode += para
        return [tnode]


def slide_fx_role(
    name: str,
    rawtext: str,
    text: str,
    lineno: int,
    inliner: Any,
    options: dict[str, Any] | None = None,
    content: list[str] | None = None,
) -> tuple[list[nodes.Node], list[nodes.system_message]]:
    """Inline ``:slide-fx:`effects|text``` role."""
    if "|" in text:
        spec_str, body = text.split("|", 1)
    else:
        spec_str, body = "", text
    effects, params = _parse_fx_spec(spec_str)
    node = prez_fx_inline_node(rawtext, body.strip())
    node["effects"] = effects
    node["params"] = params
    return [node], []


def prez_link_role(
    name: str,
    rawtext: str,
    text: str,
    lineno: int,
    inliner: Any,
    options: dict[str, Any] | None = None,
    content: list[str] | None = None,
) -> tuple[list[nodes.Node], list[nodes.system_message]]:
    """Role ``:prez-link:`Label <deck-id[/slide]>``` opening a deck in fullscreen mode."""
    match = _LINK_TARGET_RE.match(text.strip())
    if match:
        label = match.group(1).strip()
        target = match.group(2).strip()
    else:
        target = text.strip()
        label = ""

    slide_ref = ""
    deck_id = target
    if "/" in target:
        deck_id, slide_ref = target.split("/", 1)
    elif "#" in target:
        deck_id, slide_ref = target.split("#", 1)

    deck_id = nodes.make_id(deck_id.strip())
    if not label:
        label = deck_id

    node = prez_link_node(rawtext, label)
    node["deck_id"] = deck_id
    node["slide_ref"] = slide_ref.strip()
    node["explicit_label"] = bool(match)
    node["source_doc"] = inliner.document.settings.env.docname
    return [node], []


class PrezLinkResolverTransform(SphinxPostTransform):
    """Resolve ``prez_link_node`` target docnames and default labels after reading."""

    default_priority = 390
    formats: tuple[str, ...] = ()

    def run(self, **kwargs: Any) -> None:
        state = get_prez_env(self.env)
        for node in self.document.findall(prez_link_node):
            deck_id = str(node.get("deck_id", ""))
            record = state.decks.get(deck_id)
            if record is not None:
                node["target_docname"] = record.docname
                if not node.get("explicit_label") and record.title:
                    node.clear()
                    node += nodes.Text(record.title)
            else:
                node["target_docname"] = None
                logger.warning(
                    "Unknown presentation ID %r referenced by :prez-link: in %s.",
                    deck_id,
                    self.env.docname,
                    location=node,
                )
