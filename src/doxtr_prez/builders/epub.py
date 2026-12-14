"""EPUB3 presentation visitors emitting strictly valid XHTML5 without JS."""

from __future__ import annotations

import hashlib
import html
import os
from pathlib import Path
from typing import Any

from docutils import nodes

from doxtr_prez.diagrams.dispatcher import compile_slide_diagram
from doxtr_prez.diagrams.svg_crop import crop_svg_to_focus, raster_crop_image
from doxtr_prez.media import (
    build_youtube_watch_url,
    copy_media_asset,
    is_remote_url,
    resolve_local_path,
)
from doxtr_prez.nodes import (
    flatten_slides,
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
from doxtr_prez.theme_bridge import is_dual_theme_html, resolve_prez_theme


def _epub_static_prefix(builder: Any) -> str:
    doc = getattr(builder, "current_docname", None) or "index"
    rel = (
        builder.get_relative_uri(doc, "index")
        if hasattr(builder, "get_relative_uri")
        else "index.xhtml"
    )
    depth = rel.count("/")
    return ("../" * depth) + "_static"


def _copy_epub_asset(src_path: Path, builder: Any) -> str:
    dest_dir = Path(builder.outdir) / "_static" / "doxtr-prez-media"
    basename = copy_media_asset(src_path, dest_dir)
    return f"{_epub_static_prefix(builder)}/doxtr-prez-media/{basename}"


def _write_epub_svg(svg_text: str, prefix: str, builder: Any) -> str:
    dest_dir = Path(builder.outdir) / "_static" / "doxtr-prez-media"
    dest_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(svg_text.encode("utf-8")).hexdigest()[:10]
    fname = f"{prefix}-{digest}.svg"
    target = dest_dir / fname
    if not target.exists():
        target.write_text(svg_text, encoding="utf-8")
    return f"{_epub_static_prefix(builder)}/doxtr-prez-media/{fname}"


def visit_deck_epub(self: Any, node: prez_deck_node) -> None:
    title = html.escape(str(node.get("title", "") or "Presentation"))
    subtitle = html.escape(str(node.get("subtitle", "") or ""))
    author = html.escape(str(node.get("author", "") or ""))
    total = len(flatten_slides(node))

    self.body.append('<div class="doxtr-prez-epub-deck">')
    self.body.append('<div class="doxtr-prez-epub-header">')
    self.body.append(f'<p class="doxtr-prez-epub-title">{title}</p>')
    meta_parts = [f"{total} slide{'s' if total != 1 else ''}"]
    if subtitle:
        meta_parts.insert(0, subtitle)
    if author:
        meta_parts.append(author)
    self.body.append(f'<p class="doxtr-prez-epub-meta">{" · ".join(meta_parts)}</p>')
    self.body.append("</div>")

    node["_prez_epub_total"] = total
    node["_prez_epub_seq"] = 0


def depart_deck_epub(self: Any, node: prez_deck_node) -> None:
    self.body.append("</div>")


def _find_parent_deck(node: nodes.Node) -> prez_deck_node | None:
    cur = node.parent
    while cur is not None:
        if isinstance(cur, prez_deck_node):
            return cur
        cur = cur.parent
    return None


def visit_slide_epub(self: Any, node: prez_slide_node) -> None:
    deck = _find_parent_deck(node)
    total = 1
    seq = 1
    if deck is not None:
        seq = int(deck.get("_prez_epub_seq", 0)) + 1
        deck["_prez_epub_seq"] = seq
        total = max(int(deck.get("_prez_epub_total", 1)), seq)

    title = html.escape(str(node.get("title", "") or f"Slide {seq}"))
    self.body.append('<div class="doxtr-prez-epub-slide">')
    self.body.append('<div class="doxtr-prez-epub-slide-head">')
    self.body.append(f'<div class="doxtr-prez-epub-slide-num">Slide {seq} / {total}</div>')
    self.body.append(f'<div class="doxtr-prez-epub-slide-title">{title}</div>')
    self.body.append("</div>")

    # Render non-slide children inside this card, then close card before nested vertical slides.
    for child in non_slide_children(node):
        child.walkabout(self)
    self.body.append("</div>")

    for child in node.children:
        if isinstance(child, prez_slide_node):
            child.walkabout(self)
    raise nodes.SkipNode


def depart_slide_epub(self: Any, node: prez_slide_node) -> None:
    self.body.append("</div>")


def _emit_epub_diagram_img(
    self: Any,
    *,
    light_svg: str,
    dark_svg: str,
    light_path: str | None,
    dark_path: str | None,
    focus: str,
    padding: int,
    alt: str,
    caption: str,
    dual: bool,
) -> None:
    builder = self.builder
    self.body.append('<div class="doxtr-prez-epub-diagram">')

    if light_svg:
        cropped_l = (
            crop_svg_to_focus(light_svg, focus, padding_pct=float(padding)) if focus else light_svg
        )
        l_uri = _write_epub_svg(cropped_l, "prez-epub-l", builder)
        if dual and dark_svg:
            cropped_d = (
                crop_svg_to_focus(dark_svg, focus, padding_pct=float(padding))
                if focus
                else dark_svg
            )
            d_uri = _write_epub_svg(cropped_d, "prez-epub-d", builder)
            self.body.append(
                f'<img src="{html.escape(l_uri)}" alt="{html.escape(alt)}" class="doxtr-img-light" />'
            )
            self.body.append(
                f'<img src="{html.escape(d_uri)}" alt="{html.escape(alt)}" class="doxtr-img-dark" />'
            )
        else:
            self.body.append(f'<img src="{html.escape(l_uri)}" alt="{html.escape(alt)}" />')
    elif light_path and Path(light_path).is_file():
        src_p = Path(light_path)
        if focus:
            tmp_crop = (
                Path(builder.outdir)
                / "_static"
                / "doxtr-prez-media"
                / f"crop-{hashlib.sha1((str(src_p) + focus).encode()).hexdigest()[:10]}{src_p.suffix}"
            )
            src_p = raster_crop_image(src_p, tmp_crop, focus)
        uri = _copy_epub_asset(src_p, builder)
        self.body.append(f'<img src="{html.escape(uri)}" alt="{html.escape(alt)}" />')

    if caption:
        self.body.append(f'<p class="doxtr-prez-epub-caption">{html.escape(caption)}</p>')
    self.body.append("</div>")


def visit_diagram_epub(self: Any, node: prez_diagram_node) -> None:
    builder = self.builder
    config = builder.config
    theme_ctx = resolve_prez_theme(config, confdir=getattr(builder, "confdir", None))
    bundle = compile_slide_diagram(
        node,
        builder=builder,
        config=config,
        theme_ctx=theme_ctx,
        target_format="svg",
    )
    dual = is_dual_theme_html(builder, config, theme_ctx)
    alt = str(node.get("alt", "Presentation diagram") or "Presentation diagram")
    base_pad = int(node.get("padding", 8) or 8)

    steps = [c for c in node.children if isinstance(c, prez_zoom_step_node)]
    initial_board = bundle.get_board(str(node.get("board") or bundle.default_board))
    if initial_board is not None:
        dark_svg = (
            Path(initial_board.dark_asset_path).read_text(encoding="utf-8")
            if initial_board.dark_asset_path and Path(initial_board.dark_asset_path).is_file()
            else ""
        )
        _emit_epub_diagram_img(
            self,
            light_svg=initial_board.svg_text,
            dark_svg=dark_svg,
            light_path=initial_board.asset_path,
            dark_path=initial_board.dark_asset_path,
            focus=str(node.get("focus", "") or ""),
            padding=base_pad,
            alt=alt,
            caption=str(node.get("caption", "") or ""),
            dual=dual,
        )

    for idx, step in enumerate(steps, start=1):
        step_board = bundle.get_board(
            str(step.get("board") or (initial_board.board_id if initial_board else ""))
        )
        if step_board is None:
            continue
        dark_svg = (
            Path(step_board.dark_asset_path).read_text(encoding="utf-8")
            if step_board.dark_asset_path and Path(step_board.dark_asset_path).is_file()
            else ""
        )
        cap = str(step.get("caption") or f"Detail {idx}: {step_board.label}")
        _emit_epub_diagram_img(
            self,
            light_svg=step_board.svg_text,
            dark_svg=dark_svg,
            light_path=step_board.asset_path,
            dark_path=step_board.dark_asset_path,
            focus=str(step.get("focus", "") or ""),
            padding=int(step.get("padding", base_pad) or base_pad),
            alt=f"{alt} ({cap})",
            caption=cap,
            dual=dual,
        )

    raise nodes.SkipNode


def visit_zoom_step_epub(self: Any, node: prez_zoom_step_node) -> None:
    raise nodes.SkipNode


def _emit_epub_media_card(
    self: Any,
    *,
    kind: str,
    title: str,
    url: str,
    poster: str | None,
    docname: str,
) -> None:
    self.body.append('<div class="doxtr-prez-epub-media">')
    if poster and not is_remote_url(str(poster)):
        p = resolve_local_path(str(poster), docname, Path(self.builder.srcdir))
        if p.is_file():
            uri = _copy_epub_asset(p, self.builder)
            self.body.append(f'<p><img src="{html.escape(uri)}" alt="{html.escape(title)}" /></p>')
    self.body.append(
        f"<p><strong>{html.escape(kind)}:</strong> {html.escape(title)} — "
        f'<a href="{html.escape(url)}">{html.escape(url)}</a></p>'
    )
    self.body.append("</div>")


def visit_video_epub(self: Any, node: prez_video_node) -> None:
    src = str(node.get("source", ""))
    url = (
        src
        if is_remote_url(src)
        else _copy_epub_asset(
            resolve_local_path(src, str(node.get("docname", "index")), Path(self.builder.srcdir)),
            self.builder,
        )
        if resolve_local_path(
            src, str(node.get("docname", "index")), Path(self.builder.srcdir)
        ).is_file()
        else src
    )
    _emit_epub_media_card(
        self,
        kind="Video",
        title=str(node.get("caption") or node.get("alt") or src),
        url=url,
        poster=node.get("poster"),
        docname=str(node.get("docname", "index")),
    )
    raise nodes.SkipNode


def visit_audio_epub(self: Any, node: prez_audio_node) -> None:
    src = str(node.get("source", ""))
    _emit_epub_media_card(
        self,
        kind="Audio",
        title=str(node.get("caption") or node.get("alt") or src),
        url=src,
        poster=None,
        docname=str(node.get("docname", "index")),
    )
    raise nodes.SkipNode


def visit_youtube_epub(self: Any, node: prez_youtube_node) -> None:
    url = build_youtube_watch_url(str(node["video_id"]), start=node.get("start"))
    _emit_epub_media_card(
        self,
        kind="YouTube",
        title=str(node.get("title") or node.get("caption") or f"YouTube ({node['video_id']})"),
        url=url,
        poster=node.get("poster"),
        docname=str(node.get("docname", "index")),
    )
    raise nodes.SkipNode


def visit_columns_epub(self: Any, node: prez_columns_node) -> None:
    self.body.append('<div class="doxtr-prez-epub-cols">')


def depart_columns_epub(self: Any, node: prez_columns_node) -> None:
    self.body.append("</div>")


def visit_column_epub(self: Any, node: prez_column_node) -> None:
    self.body.append('<div class="doxtr-prez-epub-col">')


def depart_column_epub(self: Any, node: prez_column_node) -> None:
    self.body.append("</div>")


def visit_box_epub(self: Any, node: prez_box_node) -> None:
    self.body.append('<div class="doxtr-prez-epub-box">')
    if node.get("title"):
        self.body.append(f"<p><strong>{html.escape(str(node['title']))}</strong></p>")


def depart_box_epub(self: Any, node: prez_box_node) -> None:
    self.body.append("</div>")


def visit_fragment_epub(self: Any, node: prez_fragment_node) -> None:
    self.body.append('<div class="doxtr-prez-epub-fragment">')


def depart_fragment_epub(self: Any, node: prez_fragment_node) -> None:
    self.body.append("</div>")


def visit_notes_epub(self: Any, node: prez_notes_node) -> None:
    self.body.append('<div class="doxtr-prez-epub-notes"><p><strong>Speaker Notes:</strong></p>')


def depart_notes_epub(self: Any, node: prez_notes_node) -> None:
    self.body.append("</div>")


def visit_text_epub(self: Any, node: prez_text_node) -> None:
    self.body.append('<div class="doxtr-prez-epub-text">')


def depart_text_epub(self: Any, node: prez_text_node) -> None:
    self.body.append("</div>")


def visit_fx_inline_epub(self: Any, node: prez_fx_inline_node) -> None:
    effects = [str(e) for e in node.get("effects", [])]
    cls = ["doxtr-prez-fx"]
    if "badge" in effects:
        cls.append("doxtr-prez-fx-badge")
    elif "highlight" in effects:
        cls.append("doxtr-prez-fx-highlight")
    if "strike" in effects:
        cls.append("doxtr-prez-fx-strike")
    self.body.append(f'<span class="{" ".join(cls)}">')


def depart_fx_inline_epub(self: Any, node: prez_fx_inline_node) -> None:
    self.body.append("</span>")


def visit_link_epub(self: Any, node: prez_link_node) -> None:
    target_doc = node.get("target_docname")
    deck_id = html.escape(str(node.get("deck_id", "")))
    cur_doc = getattr(self.builder, "current_docname", None) or node.get("source_doc") or "index"
    if target_doc:
        base_uri = self.builder.get_relative_uri(cur_doc, target_doc)
        href = f"{base_uri}#prez-{deck_id}"
    else:
        href = f"#prez-{deck_id}"
    self.body.append(f'<a href="{html.escape(href)}">')


def depart_link_epub(self: Any, node: prez_link_node) -> None:
    self.body.append("</a>")


def register_epub_assets(app: Any) -> None:
    """Register strictly EPUB3-safe CSS (zero JS) for ``epub`` / ``epub3`` builders."""
    static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
    if static_dir not in app.config.html_static_path:
        app.config.html_static_path.append(static_dir)
    app.add_css_file("doxtr-prez-epub.css", priority=550)
