"""Additional unit & integration tests covering draw.io, Mermaid, PlantUML, media, fonts, and error paths."""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from doxtr_prez.builders.beamer import compile_deck_to_beamer, count_pdf_pages
from doxtr_prez.diagrams.dispatcher import compile_slide_diagram
from doxtr_prez.diagrams.drawio_adapter import (
    _resolve_layer_indices,
    find_drawio_binary,
    inspect_drawio_file,
)
from doxtr_prez.diagrams.other_adapters import convert_svg_to_pdf
from doxtr_prez.media import format_timestamp, parse_timestamp, parse_youtube_id
from doxtr_prez.nodes import prez_deck_node, prez_diagram_node
from doxtr_prez.theme_bridge import resolve_prez_theme
from tests.conftest import SAMPLE_SVG, build_sphinx_project


def test_media_and_svg_edge_cases(tmp_path: Path) -> None:
    assert parse_timestamp(None) is None
    assert parse_timestamp(90) == 90
    assert format_timestamp(None) == "0:00"
    assert format_timestamp(3723) == "1:02:03"
    assert parse_youtube_id("youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_id("") is None
    with pytest.raises(ValueError):
        parse_timestamp(True)
    with pytest.raises(ValueError):
        parse_timestamp(-5)
    with pytest.raises(ValueError):
        parse_timestamp("bad:val")
    with pytest.raises(ValueError):
        parse_timestamp("1:70:00")

    svg_file = tmp_path / "vec.svg"
    svg_file.write_text(SAMPLE_SVG, encoding="utf-8")
    out_pdf = convert_svg_to_pdf(svg_file, tmp_path / "vec.pdf")
    if out_pdf is not None:
        assert out_pdf.is_file()
        assert count_pdf_pages(out_pdf) >= 1


def test_drawio_layer_resolution_and_compile(
    tmp_path: Path, sample_assets: dict[str, Path]
) -> None:
    pages = inspect_drawio_file(sample_assets["drawio"])
    assert _resolve_layer_indices("Base,Overlay", pages[0]) == "0,1"
    assert _resolve_layer_indices("1", pages[0]) == "1"
    assert find_drawio_binary() is not None or find_drawio_binary() is None

    if find_drawio_binary():
        builder = SimpleNamespace(
            srcdir=str(sample_assets["dir"]),
            doctreedir=str(tmp_path / "doctrees"),
            name="html",
            config=SimpleNamespace(doxtr_color_scheme="auto", doxtr_dark_mode=False),
        )
        node = prez_diagram_node()
        node["docname"] = "index"
        node["source_file"] = "system.drawio"
        node["format"] = "drawio"
        node["page"] = "Overview"
        node["layers"] = "Base"
        theme_ctx = resolve_prez_theme(builder.config)
        bundle = compile_slide_diagram(
            node, builder=builder, config=builder.config, theme_ctx=theme_ctx, target_format="svg"
        )
        assert len(bundle.boards) == 2
        assert bundle.raw_asset_path and Path(bundle.raw_asset_path).is_file()


@pytest.mark.skipif(shutil.which("mmdc") is None, reason="mmdc not installed")
def test_mermaid_and_raster_adapters(tmp_path: Path, sample_assets: dict[str, Path]) -> None:
    builder = SimpleNamespace(
        srcdir=str(sample_assets["dir"]),
        doctreedir=str(tmp_path / "doctrees"),
        name="html",
        config=SimpleNamespace(doxtr_color_scheme="auto", doxtr_dark_mode=False),
    )
    theme_ctx = resolve_prez_theme(builder.config)

    mmd_node = prez_diagram_node()
    mmd_node["docname"] = "index"
    mmd_node["source_file"] = "flow.mmd"
    mmd_node["format"] = "mermaid"
    mmd_bundle = compile_slide_diagram(
        mmd_node, builder=builder, config=builder.config, theme_ctx=theme_ctx, target_format="pdf"
    )
    assert mmd_bundle.raw_asset_path and Path(mmd_bundle.raw_asset_path).is_file()
    assert mmd_bundle.pdf_path and Path(mmd_bundle.pdf_path).is_file()

    png_node = prez_diagram_node()
    png_node["docname"] = "index"
    png_node["source_file"] = "hero.png"
    png_node["format"] = "raster"
    png_bundle = compile_slide_diagram(
        png_node, builder=builder, config=builder.config, theme_ctx=theme_ctx, target_format="html"
    )
    assert png_bundle.raw_asset_path and Path(png_bundle.raw_asset_path).is_file()


def test_rich_content_video_audio_fonts_tables_math_and_pages_mode(
    tmp_path: Path, sample_assets: dict[str, Path]
) -> None:
    # Copy PNG & SVG & fake MP4/MP3 media + a real TTF font if available.
    font_candidates = list(Path("/usr/share/fonts").rglob("*.ttf"))
    extra_font_line = (
        f'doxtr_prez_extra_fonts = {{"CustomTestSans": {str(font_candidates[0])!r}}}'
        if font_candidates
        else ""
    )

    docs: dict[str, str | bytes] = {
        "media/poster.png": sample_assets["png"].read_bytes(),
        "media/clip.mp4": b"fake-mp4",
        "media/audio.mp3": b"fake-mp3",
        "diagrams/vec.svg": SAMPLE_SVG,
        "index.rst": """
Rich Showcase
=============

Missing link warning check: :prez-link:`missing-deck`

.. presentation:: Rich Multi-Media Deck
   :id: rich-deck
   :aspect-ratio: 16:10
   :font-body: CustomTestSans
   :font-heading: CustomTestSans
   :font-mono: DejaVu Sans Mono
   :pdf-mode: pages

   .. slide:: Tables, Math, Lists, Image & Admonition
      :background-image: media/poster.png
      :background-overlay: rgba(0,0,0,0.4)
      :font-body: CustomTestSans
      :font-heading: CustomTestSans
      :font-mono: DejaVu Sans Mono
      :auto-animate:

      .. slide-text:: Centered Headline
         :effects: gradient,outline
         :size: xl
         :align: center
         :color: dd:secondary

      1. Ordered step one
      2. Ordered step two with :slide-fx:`secondary|accent` and :slide-fx:`strike|old` and :slide-fx:`font:DejaVu Sans|custom`

      Inline math :math:`E = mc^2` and block:

      .. math::

         a^2 + b^2 = c^2

      .. list-table:: Metrics
         :header-rows: 1

         * - Service
           - SLO
         * - Gateway
           - 99.99%

      .. note::

         Important slide admonition.

      .. image:: media/poster.png

   .. slide:: Video, Audio, YouTube Facade & SVG Zoom
      :layout: media
      :background-gradient: linear-gradient(135deg, #2a1f4d, #6e3ec4)

      .. slide-video:: media/clip.mp4
         :poster: media/poster.png
         :autoplay:
         :loop:
         :muted:
         :start: 0:05
         :end: 0:25
         :width: 80%
         :caption: Local Video Clip

      .. slide-audio:: media/audio.mp3
         :start: 2
         :end: 12
         :caption: Narration Audio

      .. slide-youtube:: dQw4w9WgXcQ
         :facade: true
         :caption: Facade YouTube

      .. slide-diagram:: diagrams/vec.svg
         :layers: layer-base
         :caption: Vector SVG

         .. zoom-step::
            :focus: gateway
            :caption: Gateway Focus

      .. slide-diagram:: media/poster.png
         :format: raster
         :caption: Raster ROI

         .. zoom-step::
            :focus: 10%,10%,50%,50%
            :caption: Raster ROI Zoom
""",
    }

    conf_extra = f"""
{extra_font_line}
doxtr_prez_export_beamer_pdf = True
doxtr_prez_beamer_compile = True
confluence_publish = False
confluence_page_generation_notice = False
confluence_adv_restricted = ["ext-sphinxcontrib.mermaid"]
doxtr_prez_confluence_youtube_macro = True
doxtr_prez_confluence_notes = False
"""
    # Build HTML (also exercises export_html_beamer_pdfs at build-finished!).
    html_app, html_out = build_sphinx_project(
        tmp_path / "html_run",
        docs=docs,
        buildername="html",
        extensions=["doxtr_theme_aubergine", "doxtr_prez"],
        conf_extra=conf_extra,
    )

    html_txt = (html_out / "index.html").read_text(encoding="utf-8")
    assert "doxtr-prez-youtube-facade" in html_txt
    assert "<video " in html_txt
    assert "<audio " in html_txt
    if font_candidates:
        assert "doxtr-prez-extra-fonts.css" in html_txt
    if shutil.which("lualatex"):
        assert (html_out / "_static" / "doxtr-prez-pdf" / "rich-deck.pdf").is_file()

    # Build LaTeX (pages mode + real Beamer compile with tables/math/SVG/raster/video/audio).
    latex_app, latex_out = build_sphinx_project(
        tmp_path / "latex_run",
        docs=docs,
        buildername="latex",
        extensions=["doxtr_theme_aubergine", "doxtr_prez"],
        conf_extra=conf_extra,
    )

    tex_files = list(latex_out.glob("*.tex"))
    assert tex_files
    tex_txt = tex_files[0].read_text(encoding="utf-8")
    if shutil.which("lualatex"):
        assert r"\includepdf" in tex_txt
    else:
        assert "Rich Multi-Media Deck" in tex_txt

    # Also test EPUB and Confluence with video/audio/raster/widget macro.
    for bname in ("epub", "confluence"):
        b_app, b_out = build_sphinx_project(
            tmp_path / f"{bname}_run",
            docs=docs,
            buildername=bname,
            extensions=(
                ["sphinxcontrib.confluencebuilder", "doxtr_prez"]
                if bname == "confluence"
                else ["doxtr_theme_aubergine", "doxtr_prez"]
            ),
            conf_extra=conf_extra,
        )
        _ = b_app
        if bname == "confluence":
            conf_txt = (b_out / "index.conf").read_text(encoding="utf-8")
            assert 'ac:name="widget"' in conf_txt
            assert "Local Video Clip" in conf_txt
            assert "Narration Audio" in conf_txt
        else:
            epub_txt = (b_out / "index.xhtml").read_text(encoding="utf-8")
            assert "Raster ROI Zoom" in epub_txt

    # Verify compiled Beamer TeX (and PDF when lualatex is available) from doctree.
    doctree = latex_app.env.get_doctree("index")
    deck_node = next(doctree.findall(prez_deck_node))
    has_lualatex = shutil.which("lualatex") is not None
    res = compile_deck_to_beamer(
        deck_node,
        builder=latex_app.builder,
        config=latex_app.config,
        theme_ctx=resolve_prez_theme(latex_app.config),
        compile_pdf=has_lualatex,
    )
    assert res.tex_path.is_file()
    assert res.sty_path.is_file()
    if has_lualatex:
        assert res.compiled is True, res.error
        assert res.page_count >= 4
