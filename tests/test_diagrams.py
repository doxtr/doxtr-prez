"""Tests for SVG cropping, D2 shape bounding boxes, draw.io XML parsing, and diagram adapters."""

from __future__ import annotations

import base64
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from doxtr_prez.diagrams.dispatcher import compile_slide_diagram
from doxtr_prez.diagrams.drawio_adapter import (
    _has_live_display,
    compile_drawio_diagram,
    inspect_drawio_file,
)
from doxtr_prez.diagrams.models import DiagramBoard, DiagramBundle
from doxtr_prez.diagrams.other_adapters import (
    compile_graphviz_diagram,
    compile_mermaid_diagram,
    compile_plantuml_diagram,
    convert_svg_to_pdf,
)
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


def test_svg_primitives_models_and_mocked_diagram_adapters(
    tmp_path: Path, sample_assets: dict[str, Path]
) -> None:
    """Exercise draw.io, Mermaid, PlantUML, SVG crop shapes, and DiagramBundle lookup portably."""
    # SVG geometry & fallback paths
    assert parse_svg_viewbox("<not-xml") == (0.0, 0.0, 800.0, 600.0)
    assert parse_percent_rect("bad") is None
    assert parse_percent_rect("-1,0,50,50") is None
    assert parse_percent_rect("10,10,20,30") == (0.1, 0.1, 0.2, 0.3)

    shapes_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400">'
        '<g id="circle-grp"><circle cx="100" cy="100" r="30"/></g>'
        '<g id="poly-grp"><polygon points="200,50 280,50 240,120"/></g>'
        '<g id="path-grp"><path d="M 300 100 L 420 180 Z"/></g>'
        '<g id="txt-grp"><rect x="20" y="220" width="90" height="40"/><text>QueueWorker</text></g>'
        "</svg>"
    )
    assert find_svg_target_bbox(shapes_svg, "circle-grp") == (70.0, 70.0, 60.0, 60.0)
    assert find_svg_target_bbox(shapes_svg, "poly-grp") == (200.0, 50.0, 80.0, 70.0)
    assert find_svg_target_bbox(shapes_svg, "path-grp") == (300.0, 100.0, 120.0, 80.0)
    assert find_svg_target_bbox(shapes_svg, "QueueWorker") == (20.0, 220.0, 90.0, 40.0)
    cropped_pct = crop_svg_to_focus(shapes_svg, "10%,10%,50%,50%")
    assert "viewBox=" in cropped_pct

    # DiagramBundle lookup cascade
    b_root = DiagramBoard(board_id="root", label="Root", kind="root")
    b_layer = DiagramBoard(board_id="pipeline/index", label="Pipeline", kind="layer")
    bundle = DiagramBundle(
        diagram_key="k1",
        source_format="d2",
        boards=[b_root, b_layer],
        board_map={"root": b_root, "pipeline/index": b_layer},
    )
    assert bundle.get_board("layers.pipeline") is b_layer
    assert bundle.get_board("nonexistent") is b_root

    # Mocked draw.io compilation (SVG dual-theme + PDF) without requiring Electron binary
    assert _has_live_display(None) is False
    assert _has_live_display(":999") is False
    builder = SimpleNamespace(
        srcdir=str(sample_assets["dir"]),
        doctreedir=str(tmp_path / "doctrees"),
        name="html",
        config=SimpleNamespace(doxtr_color_scheme="auto", doxtr_dark_mode=False),
    )
    theme_ctx = resolve_prez_theme(builder.config)

    def _fake_drawio_run(args, **kwargs):
        out_idx = args.index("--output") + 1
        out_path = Path(args[out_idx])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if out_path.suffix == ".pdf":
            out_path.write_bytes(b"%PDF-1.4\n%%EOF\n")
        else:
            out_path.write_text(SAMPLE_SVG, encoding="utf-8")
        return SimpleNamespace(returncode=0, stderr=b"", stdout=b"")

    with (
        patch("doxtr_prez.diagrams.drawio_adapter.find_drawio_binary", return_value="/fake/drawio"),
        patch("doxtr_prez.diagrams.drawio_adapter.shutil.which", return_value=None),
        patch("doxtr_prez.diagrams.drawio_adapter.subprocess.run", side_effect=_fake_drawio_run),
    ):
        dio_html = compile_drawio_diagram(
            diagram_key="diokey1234567890",
            source_path=sample_assets["drawio"],
            node_attrs={"page": "Overview", "layers": "Base,Overlay"},
            builder=builder,
            config=builder.config,
            theme_ctx=theme_ctx,
            cache_dir=tmp_path / "cache",
            target_format="html",
        )
        assert len(dio_html.boards) == 2
        assert dio_html.dark_asset_path and Path(dio_html.dark_asset_path).is_file()

        dio_pdf = compile_drawio_diagram(
            diagram_key="diopdf1234567890",
            source_path=sample_assets["drawio"],
            node_attrs={"page": "Detail"},
            builder=builder,
            config=builder.config,
            theme_ctx=theme_ctx,
            cache_dir=tmp_path / "cache",
            target_format="pdf",
        )
        assert dio_pdf.pdf_path and Path(dio_pdf.pdf_path).is_file()

    # Mocked Mermaid, PlantUML, Graphviz & convert_svg_to_pdf without requiring binaries
    def _fake_which(cmd: str) -> str | None:
        if cmd in {"mmdc", "plantuml", "dot", "rsvg-convert"}:
            return f"/fake/{cmd}"
        return None

    def _fake_other_run(args, **kwargs):
        exe = Path(args[0]).name
        if exe == "mmdc":
            out_path = Path(args[args.index("-o") + 1])
            out_path.write_bytes(
                b"%PDF-1.4\n%%EOF\n" if out_path.suffix == ".pdf" else SAMPLE_SVG.encode()
            )
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        if exe == "dot":
            out_path = Path(args[args.index("-o") + 1])
            out_path.write_bytes(
                b"%PDF-1.4\n%%EOF\n" if out_path.suffix == ".pdf" else SAMPLE_SVG.encode()
            )
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        if exe == "rsvg-convert":
            out_path = Path(args[args.index("-o") + 1])
            out_path.write_bytes(b"%PDF-1.4\n%%EOF\n")
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        # plantuml or java -jar ...
        out = b"%PDF-1.4\n%%EOF\n" if "-tpng" in args else SAMPLE_SVG.encode("utf-8")
        return SimpleNamespace(returncode=0, stdout=out, stderr=b"")

    with (
        patch("doxtr_prez.diagrams.other_adapters.shutil.which", side_effect=_fake_which),
        patch("doxtr_prez.diagrams.other_adapters.subprocess.run", side_effect=_fake_other_run),
    ):
        mmd_b = compile_mermaid_diagram(
            diagram_key="mmd1234567890abcdef",
            source_path=sample_assets["mmd"],
            inline_code="",
            builder=builder,
            config=builder.config,
            theme_ctx=theme_ctx,
            cache_dir=tmp_path / "cache",
            target_format="pdf",
        )
        assert mmd_b.pdf_path and Path(mmd_b.pdf_path).is_file()

        puml_b = compile_plantuml_diagram(
            diagram_key="puml1234567890abcdef",
            source_path=sample_assets["puml"],
            inline_code="",
            builder=builder,
            config=builder.config,
            theme_ctx=theme_ctx,
            cache_dir=tmp_path / "cache",
            target_format="pdf",
        )
        assert puml_b.pdf_path and Path(puml_b.pdf_path).is_file()

        dot_b = compile_graphviz_diagram(
            diagram_key="dot1234567890abcdef",
            source_path=sample_assets["dot"],
            inline_code="",
            builder=builder,
            config=builder.config,
            theme_ctx=theme_ctx,
            cache_dir=tmp_path / "cache",
            target_format="html",
        )
        assert dot_b.dark_asset_path and Path(dot_b.dark_asset_path).is_file()

        svg_src = tmp_path / "mock_in.svg"
        svg_src.write_text(SAMPLE_SVG, encoding="utf-8")
        mock_pdf = convert_svg_to_pdf(svg_src, tmp_path / "mock_out.pdf")
        assert mock_pdf is not None and mock_pdf.is_file()
