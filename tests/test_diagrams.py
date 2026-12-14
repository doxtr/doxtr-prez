"""Tests for SVG cropping, D2 shape bounding boxes, draw.io XML parsing, and diagram adapters."""

from __future__ import annotations

import base64
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from doxtr_prez.diagrams.dispatcher import compile_slide_diagram
from doxtr_prez.diagrams.drawio_adapter import inspect_drawio_file
from doxtr_prez.diagrams.svg_crop import (
    apply_svg_layer_visibility,
    crop_svg_to_focus,
    find_svg_target_bbox,
    parse_percent_rect,
    parse_svg_viewbox,
    raster_crop_image,
)
from doxtr_prez.nodes import prez_diagram_node
from doxtr_prez.theme_bridge import resolve_prez_theme
from tests.conftest import SAMPLE_SVG


def test_svg_crop_and_d2_base64_bbox(tmp_path: Path, sample_assets: dict[str, Path]) -> None:
    assert parse_svg_viewbox(SAMPLE_SVG) == (0.0, 0.0, 400.0, 200.0)
    assert parse_percent_rect("20%, 10%, 50%, 40%") == (0.2, 0.1, 0.5, 0.4)
    assert parse_percent_rect("invalid") is None

    bbox = find_svg_target_bbox(SAMPLE_SVG, "gateway")
    assert bbox == (20.0, 20.0, 120.0, 60.0)

    b64_cls = base64.b64encode(b"api").decode("ascii")
    d2_like_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 500 500">'
        f'<g class="{b64_cls}"><rect x="150" y="100" width="100" height="80"/></g></svg>'
    )
    assert find_svg_target_bbox(d2_like_svg, "api") == (150.0, 100.0, 100.0, 80.0)

    cropped = crop_svg_to_focus(SAMPLE_SVG, "gateway", padding_pct=10.0)
    vx, vy, vw, vh = parse_svg_viewbox(cropped)
    assert vw < 400.0 and vh < 200.0
    assert vx < 20.0 and vy < 20.0

    filtered = apply_svg_layer_visibility(SAMPLE_SVG, ["layer-base"])
    assert "display:none" in filtered

    out_png = raster_crop_image(sample_assets["png"], tmp_path / "cropped.png", "10%,10%,50%,50%")
    assert out_png.is_file()


def test_drawio_xml_inspection(sample_assets: dict[str, Path]) -> None:
    pages = inspect_drawio_file(sample_assets["drawio"])
    assert len(pages) == 2
    assert pages[0].name == "Overview"
    assert pages[0].layers == [(0, "Base"), (1, "Overlay")]
    assert pages[1].name == "Detail"


@pytest.mark.skipif(shutil.which("d2") is None, reason="d2 CLI not installed")
def test_d2_multiboard_html_and_pdf_compilation(
    tmp_path: Path, sample_assets: dict[str, Path]
) -> None:
    builder = SimpleNamespace(
        srcdir=str(sample_assets["dir"]),
        doctreedir=str(tmp_path / "doctrees"),
        name="html",
        config=SimpleNamespace(doxtr_color_scheme="auto", doxtr_dark_mode=False),
    )
    node = prez_diagram_node()
    node["docname"] = "index"
    node["source_file"] = "arch.d2"
    node["format"] = "d2"
    node["diagram_id"] = "arch"

    theme_ctx = resolve_prez_theme(builder.config)
    bundle_html = compile_slide_diagram(
        node, builder=builder, config=builder.config, theme_ctx=theme_ctx, target_format="html"
    )
    assert len(bundle_html.boards) >= 4
    board_ids = [b.board_id for b in bundle_html.boards]
    assert "index" in board_ids or "root" in board_ids
    assert any("api_detail" in bid for bid in board_ids)
    assert any("data-prez-board=" in b.svg_text for b in bundle_html.boards)

    bundle_pdf = compile_slide_diagram(
        node, builder=builder, config=builder.config, theme_ctx=theme_ctx, target_format="pdf"
    )
    assert bundle_pdf.pdf_path is not None
    assert Path(bundle_pdf.pdf_path).is_file()

    # Single-kind D2 (layers only, where d2 omits 'layers/' path prefix) must still resolve dotted targets.
    layers_only_d2 = tmp_path / "layers_only.d2"
    layers_only_d2.write_text(
        "a -> b\nlayers: {\n  pipeline: {\n    x -> y\n    layers: {\n      zoom_engine: {\n        m -> n\n      }\n    }\n  }\n}\n",
        encoding="utf-8",
    )
    node_lo = prez_diagram_node()
    node_lo["docname"] = "index"
    node_lo["source_file"] = "layers_only.d2"
    node_lo["format"] = "d2"
    lo_bundle = compile_slide_diagram(
        node_lo,
        builder=SimpleNamespace(
            srcdir=str(tmp_path),
            doctreedir=str(tmp_path / "doctrees"),
            name="html",
            config=builder.config,
        ),
        config=builder.config,
        theme_ctx=theme_ctx,
        target_format="html",
    )
    b_pipe = lo_bundle.get_board("layers.pipeline")
    b_zoom = lo_bundle.get_board("layers.pipeline.layers.zoom_engine")
    assert b_pipe is not None and "pipeline" in b_pipe.board_id
    assert b_zoom is not None and "zoom_engine" in b_zoom.board_id


@pytest.mark.skipif(shutil.which("dot") is None, reason="dot binary not installed")
def test_graphviz_and_svg_compilation(tmp_path: Path, sample_assets: dict[str, Path]) -> None:
    builder = SimpleNamespace(
        srcdir=str(sample_assets["dir"]),
        doctreedir=str(tmp_path / "doctrees"),
        name="html",
        config=SimpleNamespace(doxtr_color_scheme="light", doxtr_dark_mode=False),
    )
    theme_ctx = resolve_prez_theme(builder.config)

    dot_node = prez_diagram_node()
    dot_node["docname"] = "index"
    dot_node["source_file"] = "graph.dot"
    dot_node["format"] = "graphviz"
    dot_bundle = compile_slide_diagram(
        dot_node, builder=builder, config=builder.config, theme_ctx=theme_ctx, target_format="pdf"
    )
    assert dot_bundle.raw_asset_path and Path(dot_bundle.raw_asset_path).is_file()
    assert dot_bundle.pdf_path and Path(dot_bundle.pdf_path).is_file()

    svg_node = prez_diagram_node()
    svg_node["docname"] = "index"
    svg_node["source_file"] = "diagram.svg"
    svg_node["format"] = "svg"
    svg_node["layers"] = "layer-base"
    svg_bundle = compile_slide_diagram(
        svg_node, builder=builder, config=builder.config, theme_ctx=theme_ctx, target_format="html"
    )
    assert svg_bundle.boards and "display:none" in svg_bundle.boards[0].svg_text
