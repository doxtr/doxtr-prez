"""Confluence builder post-transform flattening presentations into readable articles."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from docutils import nodes
from sphinx.transforms.post_transforms import SphinxPostTransform

from doxtr_prez.config import VALID_CONFLUENCE_STYLES
from doxtr_prez.diagrams.dispatcher import compile_slide_diagram
from doxtr_prez.diagrams.svg_crop import crop_svg_to_focus, parse_svg_viewbox, raster_crop_image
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
    prez_text_node,
    prez_video_node,
    prez_youtube_node,
    prez_zoom_step_node,
)
from doxtr_prez.theme_bridge import resolve_prez_theme

_VAR_FALLBACK_RE = re.compile(r"var\([^,]+,\s*([^)]+)\)")


def _confluence_nodes() -> tuple[Any, Any, Any]:
    from sphinxcontrib.confluencebuilder.nodes import (
        confluence_expand,
        confluence_panel,
        confluence_status_inline,
    )

    return confluence_panel, confluence_expand, confluence_status_inline


def _write_confluence_svg(
    app: Any,
    svg_markup: str,
    *,
    stem_prefix: str,
    background: str | None = None,
) -> str:
    outdir = Path(str(getattr(getattr(app, "builder", None), "outdir", ".")))
    try:
        from doxtr_theme_core.confluence import write_confluence_svg_asset

        return str(
            write_confluence_svg_asset(
                outdir,
                "_prez_svg",
                svg_markup,
                stem_prefix=stem_prefix,
                background=background,
            )
        )
    except ImportError:
        cleaned = _VAR_FALLBACK_RE.sub(r"\1", svg_markup.strip())
        _vx, _vy, vw, vh = parse_svg_viewbox(cleaned)
        if "xmlns=" not in cleaned.split(">", 1)[0]:
            cleaned = cleaned.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
        if not cleaned.lstrip().startswith("<?xml"):
            cleaned = '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n' + cleaned
        _ = vw, vh
        digest = hashlib.sha1(cleaned.encode("utf-8"), usedforsecurity=False).hexdigest()[:12]
        target_dir = outdir / "_prez_svg"
        target_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{stem_prefix}-{digest}.svg"
        (target_dir / fname).write_text(cleaned, encoding="utf-8")
        return f"_prez_svg/{fname}"


class PrezConfluencePostTransform(SphinxPostTransform):
    """Flatten ``doxtr-prez`` presentations into native Confluence article content."""

    default_priority = 410
    builders = ("confluence", "singleconfluence")

    def run(self, **kwargs: Any) -> None:
        app = getattr(self.env, "_app", None) or self.app
        builder = app.builder
        config = app.config
        theme_ctx = resolve_prez_theme(config, confdir=getattr(builder, "confdir", None))

        # Transform links anywhere on the page (inside or outside decks).
        for lnode in list(self.document.findall(prez_link_node)):
            lnode.replace_self(self._convert_link(lnode, builder))

        for deck in list(self.document.findall(prez_deck_node)):
            deck.replace_self(
                self._flatten_deck(
                    deck, app=app, builder=builder, config=config, theme_ctx=theme_ctx
                )
            )

    def _convert_link(self, node: prez_link_node, builder: Any) -> nodes.Node:
        deck_id = str(node.get("deck_id", ""))
        target_doc = node.get("target_docname")
        cur_doc = str(self.env.docname or "index")
        label = node.astext()
        if target_doc and hasattr(builder, "get_relative_uri"):
            try:
                rel = builder.get_relative_uri(cur_doc, target_doc)
                return nodes.reference(label, label, internal=True, refuri=f"{rel}#prez-{deck_id}")
            except Exception:
                pass
        return nodes.reference(label, label, internal=True, refuri=f"#prez-{deck_id}")

    def _flatten_deck(
        self,
        deck: prez_deck_node,
        *,
        app: Any,
        builder: Any,
        config: Any,
        theme_ctx: Any,
    ) -> list[nodes.Node]:
        confluence_panel, _expand, confluence_status = _confluence_nodes()

        style = str(
            deck.get("confluence_style")
            or getattr(config, "doxtr_prez_confluence_style", "article")
            or "article"
        ).lower()
        if style not in VALID_CONFLUENCE_STYLES:
            style = "article"

        deck_id = str(deck.get("deck_id", "presentation"))
        title = str(deck.get("title", "") or "Presentation")
        slides = flatten_slides(deck)

        lead = confluence_panel("", ids=[f"prez-{deck_id}"])
        lead.params["title"] = title
        meta_p = nodes.paragraph()
        badge = confluence_status(rawsource="PRESENTATION", text="PRESENTATION")
        badge.params["title"] = "PRESENTATION"
        badge.params["color"] = "Blue"
        meta_p += badge
        meta_parts = [f"  {len(slides)} slides"]
        if deck.get("subtitle"):
            meta_parts.append(str(deck["subtitle"]))
        if deck.get("author"):
            meta_parts.append(f"By {deck['author']}")
        meta_p += nodes.Text(" · ".join(meta_parts))
        lead += meta_p

        out: list[nodes.Node] = [lead]
        include_notes = bool(getattr(config, "doxtr_prez_confluence_notes", True))

        for seq, (slide, _idx) in enumerate(slides, start=1):
            slide_title = str(slide.get("title", "") or f"Slide {seq}")
            self._transform_inner_nodes(
                slide,
                app=app,
                builder=builder,
                config=config,
                theme_ctx=theme_ctx,
                include_notes=include_notes,
            )
            children = non_slide_children(slide)

            if style == "panels":
                panel = confluence_panel("", ids=[f"prez-{deck_id}-s{seq}"])
                panel.params["title"] = f"{seq}. {slide_title}"
                for child in children:
                    panel += child
                out.append(panel)
            else:
                sec = nodes.section(ids=[f"prez-{deck_id}-s{seq}"])
                sec += nodes.title("", slide_title)
                for child in children:
                    sec += child
                out.append(sec)

        return out

    def _transform_inner_nodes(
        self,
        root: nodes.Element,
        *,
        app: Any,
        builder: Any,
        config: Any,
        theme_ctx: Any,
        include_notes: bool,
    ) -> None:
        confluence_panel, confluence_expand, _ = _confluence_nodes()

        for n in list(root.findall(prez_notes_node)):
            if not include_notes:
                n.replace_self([])
            else:
                exp = confluence_expand(title="Speaker Notes")
                for c in list(n.children):
                    exp += c
                n.replace_self(exp)

        for box in list(root.findall(prez_box_node)):
            panel = confluence_panel("")
            if box.get("title"):
                panel.params["title"] = str(box["title"])
            for c in list(box.children):
                panel += c
            box.replace_self(panel)

        for cols in list(root.findall(prez_columns_node)):
            col_nodes = [c for c in cols.children if isinstance(c, prez_column_node)]
            if not col_nodes:
                cols.replace_self([])
                continue
            table = nodes.table()
            tgroup = nodes.tgroup(cols=len(col_nodes))
            table += tgroup
            colw = max(1, 100 // len(col_nodes))
            for _ in col_nodes:
                tgroup += nodes.colspec(colwidth=colw)
            tbody = nodes.tbody()
            tgroup += tbody
            row = nodes.row()
            tbody += row
            for col in col_nodes:
                entry = nodes.entry()
                for c in list(col.children):
                    entry += c
                row += entry
            cols.replace_self(table)

        for frag in list(root.findall(prez_fragment_node)):
            frag.replace_self(list(frag.children))

        for tnode in list(root.findall(prez_text_node)):
            tnode.replace_self(list(tnode.children))

        for fx in list(root.findall(prez_fx_inline_node)):
            effects = [str(e) for e in fx.get("effects", [])]
            txt = fx.astext()
            if "badge" in effects or "gradient" in effects:
                fx.replace_self(nodes.strong(txt, txt))
            else:
                fx.replace_self(nodes.Text(txt))

        for dnode in list(root.findall(prez_diagram_node)):
            dnode.replace_self(
                self._flatten_diagram(
                    dnode, app=app, builder=builder, config=config, theme_ctx=theme_ctx
                )
            )

        for vnode in list(root.findall(prez_video_node)):
            vnode.replace_self(self._flatten_media("Video", vnode, builder))

        for anode in list(root.findall(prez_audio_node)):
            anode.replace_self(self._flatten_media("Audio", anode, builder))

        for ynode in list(root.findall(prez_youtube_node)):
            ynode.replace_self(self._flatten_youtube(ynode, builder, config))

    def _flatten_diagram(
        self,
        dnode: prez_diagram_node,
        *,
        app: Any,
        builder: Any,
        config: Any,
        theme_ctx: Any,
    ) -> list[nodes.Node]:
        bundle = compile_slide_diagram(
            dnode,
            builder=builder,
            config=config,
            theme_ctx=theme_ctx,
            target_format="svg",
        )
        alt = str(dnode.get("alt", "Diagram") or "Diagram")
        base_pad = int(dnode.get("padding", 8) or 8)
        card_bg = theme_ctx.light_palette.get("surface", "#FFFFFF")
        outdir = Path(str(getattr(builder, "outdir", ".")))

        results: list[nodes.Node] = []
        steps = [c for c in dnode.children if isinstance(c, prez_zoom_step_node)]

        def _emit_fig(board: Any, focus: str, pad: int, caption: str) -> None:
            if board is None:
                return
            img_node: nodes.image | None = None
            if board.svg_text:
                svg_txt = (
                    crop_svg_to_focus(board.svg_text, focus, padding_pct=float(pad))
                    if focus
                    else board.svg_text
                )
                uri = _write_confluence_svg(
                    app, svg_txt, stem_prefix="prez-diag", background=card_bg
                )
                img_node = nodes.image(uri=uri, alt=caption or alt)
            elif board.asset_path and Path(board.asset_path).is_file():
                src_p = Path(board.asset_path)
                if focus:
                    crop_target = (
                        outdir
                        / "_prez_svg"
                        / f"crop-{hashlib.sha1((str(src_p) + focus).encode()).hexdigest()[:10]}{src_p.suffix}"
                    )
                    src_p = raster_crop_image(src_p, crop_target, focus)
                rel = f"_prez_svg/{copy_media_asset(src_p, outdir / '_prez_svg')}"
                img_node = nodes.image(uri=rel, alt=caption or alt)

            if img_node is None:
                return
            fig = nodes.figure()
            fig += img_node
            if caption:
                fig += nodes.caption("", caption)
            results.append(fig)

        base_board = bundle.get_board(str(dnode.get("board") or bundle.default_board))
        _emit_fig(
            base_board,
            str(dnode.get("focus", "") or ""),
            base_pad,
            str(dnode.get("caption", "") or ""),
        )

        for idx, step in enumerate(steps, start=1):
            sb = bundle.get_board(
                str(step.get("board") or (base_board.board_id if base_board else ""))
            )
            cap = str(step.get("caption") or f"Zoom {idx}: {sb.label if sb else ''}".strip())
            _emit_fig(
                sb,
                str(step.get("focus", "") or ""),
                int(step.get("padding", base_pad) or base_pad),
                cap,
            )

        if not results and bundle.warnings:
            results.append(nodes.paragraph("", f"[Diagram warning: {'; '.join(bundle.warnings)}]"))
        return results

    def _flatten_media(self, kind: str, node: nodes.Element, builder: Any) -> list[nodes.Node]:
        src = str(node.get("source", ""))
        title = str(node.get("caption") or node.get("alt") or src)
        out: list[nodes.Node] = []
        poster = node.get("poster")
        if poster and not is_remote_url(str(poster)):
            p = resolve_local_path(
                str(poster), str(node.get("docname", "index")), Path(builder.srcdir)
            )
            if p.is_file():
                outdir = Path(str(getattr(builder, "outdir", ".")))
                rel = f"_prez_svg/{copy_media_asset(p, outdir / '_prez_svg')}"
                out.append(nodes.image(uri=rel, alt=title))
        pnode = nodes.paragraph()
        pnode += nodes.strong("", f"{kind}: ")
        if is_remote_url(src):
            pnode += nodes.reference(title, title, refuri=src)
        else:
            pnode += nodes.Text(f"{title} ({src})")
        out.append(pnode)
        return out

    def _flatten_youtube(
        self,
        node: prez_youtube_node,
        builder: Any,
        config: Any,
    ) -> list[nodes.Node]:
        watch_url = build_youtube_watch_url(str(node["video_id"]), start=node.get("start"))
        title = str(node.get("title") or node.get("caption") or f"YouTube ({node['video_id']})")
        if getattr(config, "doxtr_prez_confluence_youtube_macro", False):
            macro = (
                '<ac:structured-macro ac:name="widget">'
                '<ac:parameter ac:name="url">'
                f'<ri:url ri:value="{watch_url}" />'
                "</ac:parameter>"
                "</ac:structured-macro>"
            )
            return [nodes.raw("", macro, format="confluence_storage")]

        out: list[nodes.Node] = []
        poster = node.get("poster")
        if poster and not is_remote_url(str(poster)):
            p = resolve_local_path(
                str(poster), str(node.get("docname", "index")), Path(builder.srcdir)
            )
            if p.is_file():
                outdir = Path(str(getattr(builder, "outdir", ".")))
                rel = f"_prez_svg/{copy_media_asset(p, outdir / '_prez_svg')}"
                out.append(nodes.image(uri=rel, alt=title))
        pnode = nodes.paragraph()
        pnode += nodes.strong("", "YouTube Video: ")
        pnode += nodes.reference(title, f"{title} ({watch_url})", refuri=watch_url)
        out.append(pnode)
        return out
