"""HTML5 Reveal.js embedded presentation visitors for ``html``, ``dirhtml``, and ``singlehtml``."""

from __future__ import annotations

import html
import json
import os
from pathlib import Path
from typing import Any

from docutils import nodes

from doxtr_prez.diagrams.dispatcher import compile_slide_diagram
from doxtr_prez.media import (
    build_youtube_embed_url,
    build_youtube_watch_url,
    copy_media_asset,
    is_remote_url,
    resolve_local_path,
)
from doxtr_prez.nodes import (
    flatten_slides,
    get_prez_env,
    iter_vertical_slides,
    non_slide_children,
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
from doxtr_prez.theme_bridge import (
    PrezThemeContext,
    copy_extra_font_files,
    resolve_prez_color,
    resolve_prez_theme,
)
from doxtr_prez.transitions import resolve_speed, resolve_transition


def _bool_attr(val: Any) -> str:
    return "true" if bool(val) else "false"


def _static_prefix(builder: Any) -> str:
    rel = (
        builder.get_relative_uri(builder.current_docname, "index")
        if getattr(builder, "current_docname", None)
        else "index.html"
    )
    depth = rel.count("/")
    return ("../" * depth) + "_static"


def _resolve_asset_url(
    source: str,
    docname: str,
    builder: Any,
) -> str:
    if is_remote_url(source):
        return source
    srcdir = Path(builder.srcdir)
    local_path = resolve_local_path(source, docname, srcdir)
    if not local_path.is_file():
        return source
    media_dir = Path(builder.outdir) / "_static" / "doxtr-prez-media"
    basename = copy_media_asset(local_path, media_dir)
    return f"{_static_prefix(builder)}/doxtr-prez-media/{basename}"


def _copy_diagram_asset_to_static(
    asset_path: str | None,
    builder: Any,
) -> str:
    if not asset_path:
        return ""
    path = Path(asset_path)
    if not path.is_file():
        return ""
    media_dir = Path(builder.outdir) / "_static" / "doxtr-prez-media"
    basename = copy_media_asset(path, media_dir)
    return f"{_static_prefix(builder)}/doxtr-prez-media/{basename}"


def ensure_extra_fonts_css(app: Any, theme_ctx: PrezThemeContext) -> str | None:
    """Copy configured ``doxtr_prez_extra_fonts`` files and emit CSS ``@font-face`` stylesheet."""
    extra = theme_ctx.fonts.extra_fonts
    if not extra:
        return None
    fonts_dir = Path(app.outdir) / "_static" / "fonts"
    copied = copy_extra_font_files(extra, fonts_dir)
    if not copied:
        return None
    rules: list[str] = []
    for family, fname in copied:
        fmt = "opentype" if fname.lower().endswith(".otf") else "truetype"
        rules.append(
            f"@font-face {{\n"
            f'  font-family: "{family}";\n'
            f'  src: url("fonts/{fname}") format("{fmt}");\n'
            f"  font-display: swap;\n"
            f"}}"
        )
    css_path = Path(app.outdir) / "_static" / "doxtr-prez-extra-fonts.css"
    css_path.parent.mkdir(parents=True, exist_ok=True)
    css_path.write_text("\n".join(rules), encoding="utf-8")
    return "doxtr-prez-extra-fonts.css"


def visit_deck_html(self: Any, node: prez_deck_node) -> None:
    """Open embedded ``.doxtr-prez-shell`` and inner Reveal.js container."""
    builder = self.builder
    config = builder.config
    theme_ctx = resolve_prez_theme(config, confdir=getattr(builder, "confdir", None))

    deck_id = html.escape(str(node.get("deck_id", "presentation")))
    title = str(node.get("title", "") or "Presentation")
    aspect_str = str(node.get("aspect_ratio", "16:9") or "16:9")
    aspect_css = aspect_str.replace(":", " / ")

    deck_trans = resolve_transition(
        getattr(config, "doxtr_prez_transition", "slide"),
        node.get("transition"),
        None,
    )
    deck_speed = resolve_speed(
        getattr(config, "doxtr_prez_transition_speed", "default"),
        node.get("transition_speed"),
        None,
    )
    bg_trans = resolve_transition(
        getattr(config, "doxtr_prez_background_transition", "fade"),
        node.get("background_transition"),
        None,
        default="fade",
    )

    controls = (
        node.get("controls")
        if node.get("controls") is not None
        else getattr(config, "doxtr_prez_controls", True)
    )
    progress = (
        node.get("progress")
        if node.get("progress") is not None
        else getattr(config, "doxtr_prez_progress", True)
    )
    slide_num = (
        node.get("slide_number")
        if node.get("slide_number") is not None
        else getattr(config, "doxtr_prez_slide_number", True)
    )

    scheme = str(node.get("color_scheme", "inherit") or "inherit")
    style_parts = [f"--prez-aspect: {aspect_css}"]
    if node.get("height"):
        style_parts.append(f"--prez-custom-height: {html.escape(str(node['height']))}")
    if node.get("font_body"):
        style_parts.append(f"--prez-font-body: {html.escape(str(node['font_body']))}")
    if node.get("font_heading"):
        style_parts.append(f"--prez-font-heading: {html.escape(str(node['font_heading']))}")
    if node.get("font_mono"):
        style_parts.append(f"--prez-font-mono: {html.escape(str(node['font_mono']))}")

    node["_prez_deck_transition"] = deck_trans
    node["_prez_deck_speed"] = deck_speed
    node["_prez_deck_bg_transition"] = bg_trans
    node["_prez_theme_ctx"] = theme_ctx

    pdf_attr = ""
    if getattr(config, "doxtr_prez_export_beamer_pdf", True):
        state = get_prez_env(builder.env)
        rec = state.decks.get(str(node.get("deck_id", "")))
        pdf_name = rec.pdf_filename if rec and rec.pdf_filename else f"{deck_id}.pdf"
        pdf_url = f"{_static_prefix(builder)}/doxtr-prez-pdf/{html.escape(pdf_name)}"
        pdf_attr = f' data-prez-pdf="{pdf_url}"'

    extra_classes = " ".join(html.escape(c) for c in node.get("classes", []))
    cls_str = f"doxtr-prez-shell {extra_classes}".strip()
    self.body.append(
        f'<div id="prez-{deck_id}" class="{cls_str}" tabindex="0" '
        f'role="region" aria-label="{html.escape(title)}" '
        f'data-no-lightbox="true" '
        f'data-prez-id="{deck_id}" '
        f'data-prez-layout="{html.escape(theme_ctx.layout_family)}" '
        f'data-prez-scheme="{html.escape(scheme)}" '
        f'data-prez-transition="{html.escape(deck_trans)}" '
        f'data-prez-speed="{html.escape(deck_speed)}" '
        f'data-prez-bg-transition="{html.escape(bg_trans)}" '
        f'data-prez-controls="{_bool_attr(controls)}" '
        f'data-prez-progress="{_bool_attr(progress)}" '
        f'data-prez-slide-number="{_bool_attr(slide_num)}"'
        f"{pdf_attr} "
        f'style="{"; ".join(style_parts)}">'
    )
    self.body.append('<div class="doxtr-prez-cinema-toast" aria-live="polite"></div>')
    self.body.append('<div class="doxtr-prez-viewport">')
    self.body.append('<div class="reveal doxtr-prez-deck">')
    self.body.append('<div class="slides">')


def depart_deck_html(self: Any, node: prez_deck_node) -> None:
    """Close Reveal containers and render toolbar + notes drawer."""
    deck_id = html.escape(str(node.get("deck_id", "presentation")))
    title = html.escape(str(node.get("title", "") or "Presentation"))
    total = len(flatten_slides(node))
    export_pdf = getattr(self.builder.config, "doxtr_prez_export_beamer_pdf", True)

    self.body.append("</div></div></div>")  # .slides, .reveal, .doxtr-prez-viewport
    self.body.append('<div class="doxtr-prez-notes-drawer" aria-live="polite"></div>')
    self.body.append('<div class="doxtr-prez-toolbar">')
    self.body.append(
        f'<div class="doxtr-prez-toolbar-group">'
        f'<span class="doxtr-prez-toolbar-title">{title}</span>'
        f'<button type="button" class="doxtr-prez-toolbar-btn" data-prez-action="prev" title="Previous slide">‹ Prev</button>'
        f'<span class="doxtr-prez-counter">1 / {max(total, 1)}</span>'
        f'<button type="button" class="doxtr-prez-toolbar-btn" data-prez-action="next" title="Next slide">Next ›</button>'
        f"</div>"
    )
    self.body.append('<div class="doxtr-prez-toolbar-group">')
    self.body.append(
        '<button type="button" class="doxtr-prez-toolbar-btn" data-prez-action="overview" title="Slide overview (O)">Overview</button>'
    )
    self.body.append(
        '<button type="button" class="doxtr-prez-toolbar-btn" data-prez-action="notes" aria-expanded="false" title="Speaker notes (S)">Notes</button>'
    )
    self.body.append(
        '<button type="button" class="doxtr-prez-toolbar-btn" data-prez-action="copy-link" title="Copy direct fullscreen link">Share Link</button>'
    )
    if export_pdf:
        pdf_url = f"{_static_prefix(self.builder)}/doxtr-prez-pdf/{deck_id}.pdf"
        self.body.append(
            f'<a class="doxtr-prez-toolbar-btn" href="{pdf_url}" target="_blank" rel="noopener" title="Download Beamer PDF">Beamer PDF</a>'
        )
    self.body.append(
        '<button type="button" class="doxtr-prez-toolbar-btn doxtr-prez-toolbar-btn--primary" '
        'data-prez-action="fullscreen" aria-pressed="false" title="Toggle fullscreen (F)">Fullscreen</button>'
    )
    self.body.append("</div></div></div>")


def visit_slide_html(self: Any, node: prez_slide_node) -> None:
    """Emit Reveal ``<section>`` with resolved transitions, backgrounds, and fonts."""
    builder = self.builder
    config = builder.config
    parent = node.parent
    deck = parent if isinstance(parent, prez_deck_node) else None
    theme_ctx = deck.get("_prez_theme_ctx") if deck is not None else resolve_prez_theme(config)
    if not isinstance(theme_ctx, PrezThemeContext):
        theme_ctx = resolve_prez_theme(config)

    deck_trans = deck.get("transition") if deck is not None else None
    deck_speed = deck.get("transition_speed") if deck is not None else None
    deck_bg_trans = deck.get("background_transition") if deck is not None else None

    eff_trans = resolve_transition(
        getattr(config, "doxtr_prez_transition", "slide"),
        deck_trans,
        node.get("transition"),
    )
    eff_speed = resolve_speed(
        getattr(config, "doxtr_prez_transition_speed", "default"),
        deck_speed,
        node.get("transition_speed"),
    )
    eff_bg_trans = resolve_transition(
        getattr(config, "doxtr_prez_background_transition", "fade"),
        deck_bg_trans,
        node.get("background_transition"),
        default="fade",
    )

    attrs: list[str] = [
        f'data-transition="{html.escape(eff_trans)}"',
        f'data-transition-speed="{html.escape(eff_speed)}"',
        f'data-background-transition="{html.escape(eff_bg_trans)}"',
    ]

    layout = str(node.get("layout", "default") or "default")
    classes = [f"doxtr-prez-layout-{layout}"] + [str(c) for c in node.get("classes", [])]

    if node.get("auto_animate"):
        attrs.append("data-auto-animate")

    docname = str(node.get("docname", "index"))
    has_bg = False
    if node.get("background_color"):
        resolved_bg = resolve_prez_color(str(node["background_color"]), theme_ctx)
        if resolved_bg:
            attrs.append(f'data-background-color="{html.escape(resolved_bg)}"')
            has_bg = True
    if node.get("background_gradient"):
        attrs.append(f'data-background-gradient="{html.escape(str(node["background_gradient"]))}"')
        has_bg = True
    if node.get("background_image"):
        bg_url = _resolve_asset_url(str(node["background_image"]), docname, builder)
        attrs.append(f'data-background-image="{html.escape(bg_url)}"')
        attrs.append(
            f'data-background-size="{html.escape(str(node.get("background_size", "cover")))}"'
        )
        attrs.append(
            f'data-background-position="{html.escape(str(node.get("background_position", "center")))}"'
        )
        if node.get("background_opacity") is not None:
            attrs.append(
                f'data-background-opacity="{html.escape(str(node["background_opacity"]))}"'
            )
        has_bg = True
    if node.get("background_video"):
        vid_url = _resolve_asset_url(str(node["background_video"]), docname, builder)
        attrs.append(f'data-background-video="{html.escape(vid_url)}"')
        attrs.append("data-background-video-loop")
        attrs.append("data-background-video-muted")
        has_bg = True

    if has_bg:
        attrs.append('data-prez-has-bg="true"')

    styles: list[str] = []
    if node.get("font_body"):
        styles.append(f"--prez-slide-font-body: {html.escape(str(node['font_body']))}")
    if node.get("font_heading"):
        styles.append(f"--prez-slide-font-heading: {html.escape(str(node['font_heading']))}")
    if node.get("font_mono"):
        styles.append(f"--prez-slide-font-mono: {html.escape(str(node['font_mono']))}")
    if styles:
        attrs.append(f'style="{"; ".join(styles)}"')

    if node.get("slide_id"):
        attrs.append(f'id="slide-{html.escape(str(node["slide_id"]))}"')

    has_vertical_children = bool(iter_vertical_slides(node))
    has_own_body = bool(non_slide_children(node)) or bool(str(node.get("title", "") or "").strip())
    node["_prez_vertical_parent"] = has_vertical_children
    node["_prez_inner_closed"] = False

    if has_vertical_children:
        self.body.append("<section>")
        if has_own_body:
            self.body.append(f'<section class="{" ".join(classes)}" {" ".join(attrs)}>')
    else:
        self.body.append(f'<section class="{" ".join(classes)}" {" ".join(attrs)}>')

    if node.get("background_overlay"):
        self.body.append(
            f'<div class="doxtr-prez-slide-scrim" style="background: {html.escape(str(node["background_overlay"]))};"></div>'
        )

    title = str(node.get("title", "") or "").strip()
    if title and layout != "blank":
        self.body.append(f'<h2 class="doxtr-prez-slide-title">{html.escape(title)}</h2>')

    if has_vertical_children and has_own_body:
        # Render non-slide children inside the first inner vertical <section>, then close it
        # before the child <section> elements are visited.
        for child in non_slide_children(node):
            child.walkabout(self)
        self.body.append("</section>")
        node["_prez_inner_closed"] = True
        for child in iter_vertical_slides(node):
            child.walkabout(self)
        self.body.append("</section>")
        raise nodes.SkipNode


def depart_slide_html(self: Any, node: prez_slide_node) -> None:
    self.body.append("</section>")


def visit_diagram_html(self: Any, node: prez_diagram_node) -> None:
    """Compile diagram into interactive stage with board manifest and zoom steps."""
    builder = self.builder
    config = builder.config
    theme_ctx = resolve_prez_theme(config, confdir=getattr(builder, "confdir", None))
    bundle = compile_slide_diagram(
        node,
        builder=builder,
        config=config,
        theme_ctx=theme_ctx,
        target_format="html",
    )

    boards_json: list[dict[str, Any]] = []
    for b in bundle.boards:
        boards_json.append(
            {
                "boardId": b.board_id,
                "label": b.label,
                "kind": b.kind,
                "parentId": b.parent_id,
                "svgHtml": b.svg_text if b.svg_text else "",
                "imgSrc": ""
                if b.svg_text
                else _copy_diagram_asset_to_static(b.asset_path, builder),
                "darkImgSrc": _copy_diagram_asset_to_static(b.dark_asset_path, builder),
            }
        )

    initial_board = str(node.get("board") or bundle.default_board or "root")
    if initial_board not in {b["boardId"] for b in boards_json} and boards_json:
        # Match suffix or label if author passed short layer name.
        matched = bundle.get_board(initial_board)
        if matched is not None:
            initial_board = matched.board_id

    steps = [c for c in node.children if isinstance(c, prez_zoom_step_node)]
    manifest = {
        "diagramId": node.get("diagram_id", ""),
        "format": bundle.source_format,
        "initialBoard": initial_board,
        "initialFocus": node.get("focus", ""),
        "fromFocus": node.get("from_focus", ""),
        "padding": int(node.get("padding", 8) or 8),
        "layers": node.get("layers", ""),
        "baseCaption": node.get("caption", ""),
        "boards": boards_json,
    }

    cls_list = " ".join(
        c
        for c in (
            "doxtr-prez-diagram-stage",
            "doxtr-d2-stage",
            *(html.escape(x) for x in node.get("classes", [])),
        )
        if c
    )
    self.body.append(
        f'<div class="{cls_list}" '
        f'data-diagram-id="{html.escape(str(node.get("diagram_id", "")))}" '
        f'data-diagram-format="{html.escape(bundle.source_format)}">'
    )
    manifest_json = json.dumps(manifest).replace("</", r"<\/")
    self.body.append(
        '<script type="application/json" class="doxtr-prez-diagram-manifest">'
        f"{manifest_json}</script>"
    )
    self.body.append('<div class="doxtr-prez-diagram-hud"></div>')
    self.body.append('<div class="doxtr-prez-diagram-canvas-wrap">')
    self.body.append('<div class="doxtr-prez-diagram-canvas">')
    active_b = bundle.get_board(initial_board)
    if active_b is not None and active_b.svg_text:
        self.body.append(active_b.svg_text)
    elif active_b is not None and active_b.asset_path:
        src = _copy_diagram_asset_to_static(active_b.asset_path, builder)
        self.body.append(
            f'<img src="{html.escape(src)}" alt="{html.escape(str(node.get("alt", "Diagram")))}" />'
        )
    elif bundle.warnings:
        self.body.append(
            f'<p class="doxtr-prez-diagram-warning">{html.escape("; ".join(bundle.warnings))}</p>'
        )
    self.body.append("</div></div>")

    for idx, step in enumerate(steps):
        target_board = str(step.get("board") or "")
        if target_board:
            matched_b = bundle.get_board(target_board)
            if matched_b is not None:
                target_board = matched_b.board_id
        payload = {
            "board": target_board,
            "focus": step.get("focus", ""),
            "fromFocus": step.get("from_focus", ""),
            "padding": int(step.get("padding", 8) or 8),
            "layers": step.get("layers", ""),
            "caption": step.get("caption", ""),
        }
        frag_idx = step.get("index")
        idx_attr = f' data-fragment-index="{int(frag_idx)}"' if frag_idx is not None else ""
        self.body.append(
            f'<span class="fragment doxtr-prez-zoom-marker"{idx_attr} '
            f'data-prez-step="{html.escape(json.dumps(payload))}" aria-hidden="true" hidden></span>'
        )
        _ = idx

    caption = str(node.get("caption", "") or "")
    self.body.append(f'<div class="doxtr-prez-zoom-caption">{html.escape(caption)}</div>')
    self.body.append("</div>")
    raise nodes.SkipNode


def visit_zoom_step_html(self: Any, node: prez_zoom_step_node) -> None:
    raise nodes.SkipNode


def visit_video_html(self: Any, node: prez_video_node) -> None:
    builder = self.builder
    docname = str(node.get("docname", "index"))
    src_url = _resolve_asset_url(str(node.get("source", "")), docname, builder)
    poster_url = (
        _resolve_asset_url(str(node["poster"]), docname, builder) if node.get("poster") else ""
    )

    attrs: list[str] = [f'src="{html.escape(src_url)}"', 'preload="metadata"']
    if node.get("controls", True):
        attrs.append("controls")
    if node.get("loop"):
        attrs.append("loop")
    if node.get("muted"):
        attrs.append("muted")
    if node.get("autoplay"):
        attrs.append('data-autoplay="true"')
    if poster_url:
        attrs.append(f'poster="{html.escape(poster_url)}"')
    if node.get("start") is not None:
        attrs.append(f'data-start="{int(node["start"])}"')
    if node.get("end") is not None:
        attrs.append(f'data-end="{int(node["end"])}"')
    if node.get("width"):
        attrs.append(f'style="width: {html.escape(str(node["width"]))}"')

    self.body.append('<div class="doxtr-prez-media doxtr-prez-media--video">')
    self.body.append(f"<video {' '.join(attrs)} playsinline></video>")
    if node.get("caption"):
        self.body.append(
            f'<div class="doxtr-prez-media-caption">{html.escape(str(node["caption"]))}</div>'
        )
    self.body.append("</div>")
    raise nodes.SkipNode


def visit_audio_html(self: Any, node: prez_audio_node) -> None:
    builder = self.builder
    docname = str(node.get("docname", "index"))
    src_url = _resolve_asset_url(str(node.get("source", "")), docname, builder)
    attrs: list[str] = [f'src="{html.escape(src_url)}"', 'preload="metadata"']
    if node.get("controls", True):
        attrs.append("controls")
    if node.get("loop"):
        attrs.append("loop")
    if node.get("muted"):
        attrs.append("muted")
    if node.get("autoplay"):
        attrs.append('data-autoplay="true"')
    if node.get("start") is not None:
        attrs.append(f'data-start="{int(node["start"])}"')
    if node.get("end") is not None:
        attrs.append(f'data-end="{int(node["end"])}"')

    self.body.append('<div class="doxtr-prez-media doxtr-prez-media--audio">')
    self.body.append(f"<audio {' '.join(attrs)}></audio>")
    if node.get("caption"):
        self.body.append(
            f'<div class="doxtr-prez-media-caption">{html.escape(str(node["caption"]))}</div>'
        )
    self.body.append("</div>")
    raise nodes.SkipNode


def visit_youtube_html(self: Any, node: prez_youtube_node) -> None:
    config = self.builder.config
    privacy = bool(getattr(config, "doxtr_prez_youtube_privacy_enhanced", True))
    use_facade = (
        node.get("facade")
        if node.get("facade") is not None
        else bool(getattr(config, "doxtr_prez_youtube_facade", False))
    )
    vid = str(node["video_id"])
    embed_url = build_youtube_embed_url(
        vid,
        privacy_enhanced=privacy,
        start=node.get("start"),
        end=node.get("end"),
        autoplay=bool(node.get("autoplay", False)),
        muted=bool(node.get("muted", False)),
        loop=bool(node.get("loop", False)),
        controls=bool(node.get("controls", True)),
    )
    watch_url = build_youtube_watch_url(vid, start=node.get("start"))
    title = html.escape(str(node.get("title", "YouTube Video")))
    aspect_css = str(node.get("aspect", "16:9")).replace(":", " / ")

    self.body.append('<div class="doxtr-prez-media doxtr-prez-media--youtube">')
    self.body.append(f'<div class="doxtr-prez-youtube-frame" style="aspect-ratio: {aspect_css};">')
    if use_facade:
        self.body.append(
            f'<button type="button" class="doxtr-prez-youtube-facade" '
            f'data-embed-src="{html.escape(embed_url)}" data-title="{title}">'
            f'<span class="doxtr-prez-youtube-play" aria-hidden="true">▶</span>'
            f"<span>Play {title}</span>"
            f"</button>"
        )
    else:
        auto_attr = ' data-autoplay="1"' if node.get("autoplay") else ""
        self.body.append(
            f'<iframe src="{html.escape(embed_url)}" title="{title}" data-prez-youtube="1"{auto_attr} '
            f'allow="autoplay; encrypted-media; picture-in-picture" allowfullscreen loading="lazy"></iframe>'
        )
    self.body.append("</div>")
    caption = node.get("caption") or ""
    self.body.append(
        f'<div class="doxtr-prez-media-caption">'
        f"{html.escape(str(caption)) + ' · ' if caption else ''}"
        f'<a href="{html.escape(watch_url)}" target="_blank" rel="noopener">Open on YouTube</a>'
        f"</div>"
    )
    self.body.append("</div>")
    raise nodes.SkipNode


def visit_columns_html(self: Any, node: prez_columns_node) -> None:
    align = html.escape(str(node.get("align", "top")))
    widths = str(node.get("widths", "") or "").strip()
    style = ""
    if widths:
        cols = [w.strip() for w in widths.replace(",", " ").split() if w.strip()]
        if cols:
            tracks = " ".join(f"{c}fr" if c.isdigit() else c for c in cols)
            style = f' style="grid-template-columns: {html.escape(tracks)}; grid-auto-flow: row;"'
    self.body.append(f'<div class="doxtr-prez-columns" data-align="{align}"{style}>')


def depart_columns_html(self: Any, node: prez_columns_node) -> None:
    self.body.append("</div>")


def visit_column_html(self: Any, node: prez_column_node) -> None:
    self.body.append('<div class="doxtr-prez-column">')


def depart_column_html(self: Any, node: prez_column_node) -> None:
    self.body.append("</div>")


def visit_box_html(self: Any, node: prez_box_node) -> None:
    tone = html.escape(str(node.get("tone", "surface")))
    self.body.append(f'<div class="doxtr-prez-box doxtr-prez-box--{tone}">')
    if node.get("title"):
        self.body.append(
            f'<div class="doxtr-prez-box-title">{html.escape(str(node["title"]))}</div>'
        )


def depart_box_html(self: Any, node: prez_box_node) -> None:
    self.body.append("</div>")


def visit_fragment_html(self: Any, node: prez_fragment_node) -> None:
    effect = str(node.get("effect", "fade-in") or "fade-in")
    cls = ["fragment"]
    if effect != "fade-in":
        cls.append(effect)
    idx_attr = (
        f' data-fragment-index="{int(node["index"])}"' if node.get("index") is not None else ""
    )
    self.body.append(f'<div class="{" ".join(cls)}"{idx_attr}>')


def depart_fragment_html(self: Any, node: prez_fragment_node) -> None:
    self.body.append("</div>")


def visit_notes_html(self: Any, node: prez_notes_node) -> None:
    self.body.append('<aside class="notes">')


def depart_notes_html(self: Any, node: prez_notes_node) -> None:
    self.body.append("</aside>")


def _build_fx_classes_and_style(
    effects: list[str],
    params: dict[str, str],
    theme_ctx: PrezThemeContext,
    *,
    base_class: str,
) -> tuple[str, str]:
    classes = [base_class]
    styles: list[str] = []
    for fx in effects:
        if fx in {"primary", "secondary", "info", "success", "warning", "danger"}:
            col = theme_ctx.active_palette.get(fx)
            if col and "badge" in effects:
                styles.append(
                    f"background-color: {col}; color: {theme_ctx.active_palette.get('on_' + fx, '#ffffff')}"
                )
            elif col:
                styles.append(f"color: {col}")
        else:
            classes.append(f"doxtr-prez-fx--{fx}")
    if "size" in params:
        classes.append(f"doxtr-prez-size-{params['size']}")
    if "color" in params:
        resolved = resolve_prez_color(params["color"], theme_ctx)
        if resolved:
            styles.append(f"color: {resolved}")
    if "bg" in params:
        resolved_bg = resolve_prez_color(params["bg"], theme_ctx)
        if resolved_bg:
            styles.append(f"background-color: {resolved_bg}")
    if "font" in params:
        styles.append(f"font-family: '{params['font']}', sans-serif")
    return " ".join(classes), "; ".join(styles)


def visit_text_html(self: Any, node: prez_text_node) -> None:
    theme_ctx = resolve_prez_theme(self.builder.config)
    effects = [str(e) for e in node.get("effects", [])]
    params = dict(node.get("params", {}) or {})
    cls, style = _build_fx_classes_and_style(
        effects, params, theme_ctx, base_class="doxtr-prez-text"
    )
    if node.get("align"):
        style = f"{style}; text-align: {html.escape(str(node['align']))}".strip("; ")
    style_attr = f' style="{html.escape(style)}"' if style else ""
    self.body.append(f'<div class="{html.escape(cls)}"{style_attr}>')


def depart_text_html(self: Any, node: prez_text_node) -> None:
    self.body.append("</div>")


def visit_fx_inline_html(self: Any, node: prez_fx_inline_node) -> None:
    theme_ctx = resolve_prez_theme(self.builder.config)
    effects = [str(e) for e in node.get("effects", [])]
    params = dict(node.get("params", {}) or {})
    cls, style = _build_fx_classes_and_style(effects, params, theme_ctx, base_class="doxtr-prez-fx")
    extra = ""
    if "typewriter" in effects:
        extra = f' data-full-text="{html.escape(node.astext())}"'
    style_attr = f' style="{html.escape(style)}"' if style else ""
    self.body.append(f'<span class="{html.escape(cls)}"{style_attr}{extra}>')


def depart_fx_inline_html(self: Any, node: prez_fx_inline_node) -> None:
    self.body.append("</span>")


def visit_link_html(self: Any, node: prez_link_node) -> None:
    deck_id = str(node.get("deck_id", ""))
    slide_ref = str(node.get("slide_ref", "") or "")
    target_doc = node.get("target_docname")
    cur_doc = getattr(self.builder, "current_docname", None) or node.get("source_doc") or "index"

    if target_doc:
        base_uri = self.builder.get_relative_uri(cur_doc, target_doc)
    else:
        base_uri = ""
    sep = "&" if "?" in base_uri else "?"
    href = f"{base_uri}{sep}prez={html.escape(deck_id)}"
    if slide_ref:
        href += f"&slide={html.escape(slide_ref)}"

    slide_attr = f' data-prez-slide="{html.escape(slide_ref)}"' if slide_ref else ""
    self.body.append(
        f'<a class="doxtr-prez-link" href="{href}" '
        f'data-prez-target="{html.escape(deck_id)}"{slide_attr}>'
    )


def depart_link_html(self: Any, node: prez_link_node) -> None:
    self.body.append("</a>")


def register_html_assets(app: Any) -> None:
    """Register CSS & JS assets strictly for web HTML builders (never EPUB)."""
    static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
    if static_dir not in app.config.html_static_path:
        app.config.html_static_path.append(static_dir)

    app.add_css_file("vendor/reveal/reveal.css", priority=400)
    app.add_css_file("doxtr-prez.css", priority=550)

    theme_ctx = resolve_prez_theme(app.config, confdir=getattr(app, "confdir", None))
    extra_css = ensure_extra_fonts_css(app, theme_ctx)
    if extra_css:
        app.add_css_file(extra_css, priority=560)

    app.add_js_file("vendor/reveal/reveal.js", priority=400)
    app.add_js_file("vendor/reveal/notes.js", priority=410)
    app.add_js_file("doxtr-prez-zoom.js", priority=550)
    app.add_js_file("doxtr-prez-player.js", priority=560)
