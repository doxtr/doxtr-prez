"""Unified diagram compilation dispatcher across all supported formats."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from doxtr_prez.diagrams.d2_adapter import compile_d2_diagram
from doxtr_prez.diagrams.drawio_adapter import compile_drawio_diagram
from doxtr_prez.diagrams.models import DiagramBundle
from doxtr_prez.diagrams.other_adapters import (
    compile_graphviz_diagram,
    compile_mermaid_diagram,
    compile_plantuml_diagram,
    compile_raster_diagram,
    compile_svg_diagram,
)
from doxtr_prez.media import resolve_local_path
from doxtr_prez.theme_bridge import PrezThemeContext


def _compute_diagram_key(
    source_path: Path | None,
    inline_code: str,
    node_attrs: dict[str, Any],
    theme_ctx: PrezThemeContext,
    target_format: str,
) -> str:
    payload = {
        "fmt": node_attrs.get("format", "d2"),
        "target_format": target_format,
        "source": source_path.read_bytes().hex() if source_path and source_path.is_file() else "",
        "inline": inline_code,
        "board": node_attrs.get("board", ""),
        "page": node_attrs.get("page", ""),
        "layers": node_attrs.get("layers", ""),
        "layout": node_attrs.get("d2_layout", ""),
        "theme": node_attrs.get("d2_theme"),
        "dark_theme": node_attrs.get("d2_dark_theme"),
        "sketch": bool(node_attrs.get("d2_sketch", False)),
        "scheme": theme_ctx.scheme,
        "is_dark": theme_ctx.is_dark,
        "primary": theme_ctx.active_palette.get("primary"),
        "page_bg": theme_ctx.active_palette.get("page"),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:24]


def compile_slide_diagram(
    node: Any,
    *,
    builder: Any,
    config: Any,
    theme_ctx: PrezThemeContext,
    target_format: str = "svg",
) -> DiagramBundle:
    """Compile a ``prez_diagram_node`` for *target_format* (``html``, ``svg``, or ``pdf``)."""
    srcdir = Path(getattr(builder, "srcdir", Path.cwd()))
    doctreedir = Path(getattr(builder, "doctreedir", srcdir / "_build" / ".doctrees"))
    cache_dir = doctreedir / "doxtr-prez-diagrams"

    source_rel = node.get("source_file")
    docname = str(node.get("docname", "index"))
    source_path = resolve_local_path(str(source_rel), docname, srcdir) if source_rel else None
    inline_code = str(node.get("inline_code", "") or "")
    fmt = str(node.get("format", "d2") or "d2").strip().lower()

    node_attrs = {k: node.get(k) for k in node.attributes}
    diagram_key = _compute_diagram_key(
        source_path, inline_code, node_attrs, theme_ctx, target_format
    )

    if fmt == "d2":
        return compile_d2_diagram(
            diagram_key=diagram_key,
            source_path=source_path,
            inline_code=inline_code,
            node_attrs=node_attrs,
            builder=builder,
            config=config,
            theme_ctx=theme_ctx,
            cache_dir=cache_dir,
            target_format=target_format,
        )
    if fmt == "drawio":
        return compile_drawio_diagram(
            diagram_key=diagram_key,
            source_path=source_path,
            node_attrs=node_attrs,
            builder=builder,
            config=config,
            theme_ctx=theme_ctx,
            cache_dir=cache_dir,
            target_format=target_format,
        )
    if fmt == "mermaid":
        return compile_mermaid_diagram(
            diagram_key=diagram_key,
            source_path=source_path,
            inline_code=inline_code,
            builder=builder,
            config=config,
            theme_ctx=theme_ctx,
            cache_dir=cache_dir,
            target_format=target_format,
        )
    if fmt == "graphviz":
        return compile_graphviz_diagram(
            diagram_key=diagram_key,
            source_path=source_path,
            inline_code=inline_code,
            builder=builder,
            config=config,
            theme_ctx=theme_ctx,
            cache_dir=cache_dir,
            target_format=target_format,
        )
    if fmt == "plantuml":
        return compile_plantuml_diagram(
            diagram_key=diagram_key,
            source_path=source_path,
            inline_code=inline_code,
            builder=builder,
            config=config,
            theme_ctx=theme_ctx,
            cache_dir=cache_dir,
            target_format=target_format,
        )
    if fmt == "svg":
        return compile_svg_diagram(
            diagram_key=diagram_key,
            source_path=source_path,
            inline_code=inline_code,
            node_attrs=node_attrs,
            cache_dir=cache_dir,
            target_format=target_format,
        )
    if fmt == "raster":
        return compile_raster_diagram(
            diagram_key=diagram_key,
            source_path=source_path,
            cache_dir=cache_dir,
        )

    bundle = DiagramBundle(diagram_key=diagram_key, source_format=fmt)
    bundle.warnings.append(f"Unsupported diagram format: {fmt!r}")
    return bundle
