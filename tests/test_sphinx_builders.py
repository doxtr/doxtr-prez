"""End-to-end Sphinx builder integration tests across HTML, PDF, EPUB3, Confluence, and Text."""

from __future__ import annotations

import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from tests.conftest import SAMPLE_D2_MULTIBOARD, build_sphinx_project

_SHARED_DOCS_TEMPLATE = """
Architecture Guide
==================

Open directly in fullscreen: :prez-link:`Launch Platform Deck <platform-deck>` or jump to slide 2: :prez-link:`Diagram Tour <platform-deck/1>`.

.. presentation:: Platform Overview
   :id: platform-deck
   :subtitle: Doxtr Architecture
   :author: Meridian
   :transition: convex

   .. slide:: Welcome
      :layout: title
      :background-color: dd:primary

      .. slide-text:: Meridian Platform
         :effects: gradient,glow
         :size: 2xl

      .. notes::

         Introduce the three-tier architecture.

   .. slide:: Interactive D2 Zoom Tour
      :transition: zoom

      .. slide-diagram:: diagrams/arch.d2
         :diagram-id: arch-main
         :mode: tour
         :caption: System Architecture

         .. zoom-step::
            :focus: api
            :caption: Zoom into API Gateway

         .. zoom-step::
            :layer: layers.api_detail
            :caption: Drill into API Gateway internals

         .. zoom-step::
            :scenario: scenarios.outage
            :caption: Inspect outage scenario overlay

         .. zoom-step::
            :step: steps.1
            :caption: Step 1 TLS Request

   .. slide:: Media & Effects
      :transition: none

      .. slide-columns::
         :widths: 1 1

         .. slide-column::

            .. slide-box:: Key Highlights
               :tone: info

               Status: :slide-fx:`badge,success|LIVE`
               Watch :slide-fx:`highlight,color:dd:warning|zero-downtime` upgrades.

         .. slide-column::

            .. slide-youtube:: https://youtu.be/dQw4w9WgXcQ?t=30
               :start: 30
               :end: 90
               :title: Walkthrough Video

.. presentation:: Secondary Deck
   :id: ops-deck
   :transition: fade

   .. slide:: Operations
      :layout: section

      .. fragment::
         :effect: fade-up

         Zero-downtime rollouts enabled.
"""


def _write_shared_docs(base_assets: dict[str, Path]) -> dict[str, str]:
    return {
        "diagrams/arch.d2": SAMPLE_D2_MULTIBOARD,
        "index.rst": _SHARED_DOCS_TEMPLATE.strip() + "\n",
    }


@pytest.mark.parametrize("buildername", ["html", "dirhtml", "singlehtml"])
def test_html_family_builders_and_fullscreen_deeplinks(
    tmp_path: Path,
    sample_assets: dict[str, Path],
    buildername: str,
) -> None:
    app, outdir = build_sphinx_project(
        tmp_path,
        docs=_write_shared_docs(sample_assets),
        buildername=buildername,
        extensions=["doxtr_theme_aubergine", "doxtr_prez"],
        conf_extra="doxtr_prez_beamer_compile = False\ndoxtr_prez_transition = 'slide'",
    )
    _ = app
    html_file = outdir / "index.html"
    assert html_file.is_file()
    html_txt = html_file.read_text(encoding="utf-8")

    # Multiple decks isolated on the same page with embedded config & fullscreen controls.
    assert 'data-prez-id="platform-deck"' in html_txt
    assert 'data-prez-id="ops-deck"' in html_txt
    assert 'data-prez-action="fullscreen"' in html_txt
    assert 'data-prez-action="copy-link"' in html_txt
    assert "doxtr-prez-player.js" in html_txt
    assert "doxtr-prez-zoom.js" in html_txt
    assert "vendor/reveal/reveal.js" in html_txt

    # Deep links (?prez=...).
    assert "?prez=platform-deck" in html_txt
    assert "?prez=platform-deck&slide=1" in html_txt

    # 3-level transition cascade: global=slide, deck=convex, slide 2=zoom, slide 3=none.
    assert 'data-transition="convex"' in html_txt
    assert 'data-transition="zoom"' in html_txt
    assert 'data-transition="none"' in html_txt

    # Interactive D2 diagram manifest with drill-down layers & zoom steps.
    assert "doxtr-prez-diagram-manifest" in html_txt
    assert "api_detail" in html_txt
    assert "doxtr-prez-zoom-marker" in html_txt

    assert 'data-no-lightbox="true"' in html_txt
    assert "scenarios/outage" in html_txt
    assert "steps/1" in html_txt

    # Media & effects.
    assert "youtube-nocookie.com/embed/dQw4w9WgXcQ" in html_txt
    assert "doxtr-prez-fx--gradient" in html_txt
    assert "doxtr-prez-fx--badge" in html_txt


@pytest.mark.skipif(shutil.which("lualatex") is None, reason="lualatex not installed")
@pytest.mark.parametrize(
    ("theme_ext", "dark_mode", "pdf_mode"),
    [
        ("doxtr_theme_aubergine", False, "frames"),
        ("doxtr_theme_aubergine", True, "frames"),
        ("doxtr_theme_lcars", True, "handout"),
    ],
)
def test_latex_pdf_builder_embeds_beamer_slides(
    tmp_path: Path,
    sample_assets: dict[str, Path],
    theme_ext: str,
    dark_mode: bool,
    pdf_mode: str,
) -> None:
    conf_extra = f"""
doxtr_color_scheme = {'"dark"' if dark_mode else '"light"'}
doxtr_dark_mode = {dark_mode!r}
doxtr_prez_pdf_embed_mode = {pdf_mode!r}
doxtr_prez_show_notes = True
"""
    app, outdir = build_sphinx_project(
        tmp_path,
        docs=_write_shared_docs(sample_assets),
        buildername="latex",
        extensions=[theme_ext, "doxtr_prez"],
        conf_extra=conf_extra,
    )
    tex_files = list(outdir.glob("*.tex"))
    assert tex_files
    main_tex = tex_files[0]
    tex_txt = main_tex.read_text(encoding="utf-8")
    assert r"\doxtrPrezCurrentPdf" in tex_txt
    assert "doxtr-prez-platform-deck-" in tex_txt

    # Standalone PDF artifacts also exported.
    assert (outdir / "doxtr-prez-pdf" / "platform-deck.pdf").is_file()
    assert (outdir / "doxtr-prez-pdf" / "ops-deck.pdf").is_file()

    # Dark Beamer PDFs marked dark-ready so pdf-layout-core does not double-invert.
    ready_set = getattr(app.env, "_doxtr_dark_substituted", set())
    native_set = getattr(app.env, "_doxtr_native_image_files", set())
    assert any("doxtr-prez-platform-deck-" in str(x) for x in ready_set)
    assert any("doxtr-prez-platform-deck-" in str(x) for x in native_set)

    # Compile main Sphinx manual with LuaLaTeX!
    proc = subprocess.run(
        ["lualatex", "-interaction=nonstopmode", main_tex.name],
        cwd=str(outdir),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout[-1200:]
    assert main_tex.with_suffix(".pdf").is_file()


@pytest.mark.skipif(shutil.which("lualatex") is None, reason="lualatex not installed")
def test_standalone_prez_beamer_builder(tmp_path: Path, sample_assets: dict[str, Path]) -> None:
    pytest.importorskip("doxtr_theme_solarized")
    _, outdir = build_sphinx_project(
        tmp_path,
        docs=_write_shared_docs(sample_assets),
        buildername="prez-beamer",
        extensions=["doxtr_theme_solarized", "doxtr_prez"],
    )
    assert (outdir / "platform-deck.pdf").is_file()
    assert (outdir / "ops-deck.pdf").is_file()
    assert (outdir / "prez-manifest.json").is_file()


@pytest.mark.parametrize("color_scheme", ["auto", "light", "dark"])
def test_epub_builder_valid_xml_no_js_and_safe_css(
    tmp_path: Path,
    sample_assets: dict[str, Path],
    color_scheme: str,
) -> None:
    _, outdir = build_sphinx_project(
        tmp_path,
        docs=_write_shared_docs(sample_assets),
        buildername="epub",
        extensions=["doxtr_theme_aubergine", "doxtr_prez"],
        conf_extra=f"doxtr_color_scheme = {color_scheme!r}\ndoxtr_prez_beamer_compile = False",
    )
    xhtml_files = list(outdir.rglob("*.xhtml"))
    assert xhtml_files, "Expected generated EPUB XHTML files"

    for xhtml in xhtml_files:
        raw = xhtml.read_text(encoding="utf-8")
        # Strict XML well-formedness check.
        ET.fromstring(raw)
        assert "<script" not in raw.lower()
        assert "<iframe" not in raw.lower()
        assert "<object" not in raw.lower()

    index_xhtml = (outdir / "index.xhtml").read_text(encoding="utf-8")
    assert "doxtr-prez-epub-slide" in index_xhtml
    assert "Zoom into API Gateway" in index_xhtml
    assert "youtu.be/dQw4w9WgXcQ" in index_xhtml
    if color_scheme == "auto":
        assert "doxtr-img-light" in index_xhtml
        assert "doxtr-img-dark" in index_xhtml

    epub_css = (outdir / "_static" / "doxtr-prez-epub.css").read_text(encoding="utf-8")
    for forbidden in ("light-dark(", "color-mix(", ":has(", "@layer"):
        assert forbidden not in epub_css


@pytest.mark.parametrize("conf_style", ["article", "panels"])
def test_confluence_builder_flattens_presentation(
    tmp_path: Path,
    sample_assets: dict[str, Path],
    conf_style: str,
) -> None:
    conf_extra = f"""
confluence_publish = False
confluence_page_generation_notice = False
confluence_adv_restricted = ["ext-sphinxcontrib.mermaid"]
doxtr_prez_confluence_style = {conf_style!r}
doxtr_prez_beamer_compile = False
"""
    _, outdir = build_sphinx_project(
        tmp_path,
        docs=_write_shared_docs(sample_assets),
        buildername="confluence",
        extensions=["sphinxcontrib.confluencebuilder", "doxtr_prez"],
        conf_extra=conf_extra,
    )
    conf_file = outdir / "index.conf"
    assert conf_file.is_file()
    storage = conf_file.read_text(encoding="utf-8")

    assert 'ac:name="panel"' in storage
    assert 'ac:name="expand"' in storage
    assert "Speaker Notes" in storage
    assert "Interactive D2 Zoom Tour" in storage
    assert "youtu.be/dQw4w9WgXcQ" in storage
    assert ".svg" in storage
    assert "<script" not in storage.lower()


def test_text_builder_fallback(tmp_path: Path, sample_assets: dict[str, Path]) -> None:
    _, outdir = build_sphinx_project(
        tmp_path,
        docs=_write_shared_docs(sample_assets),
        buildername="text",
        conf_extra="doxtr_prez_beamer_compile = False",
    )
    txt = (outdir / "index.txt").read_text(encoding="utf-8")
    assert "[Presentation: Platform Overview]" in txt
    assert "[YouTube:" in txt
