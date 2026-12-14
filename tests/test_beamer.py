"""Tests for LuaLaTeX Beamer compilation across Doxtr themes and light/dark modes."""

from __future__ import annotations

import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pypdf import PdfReader

from doxtr_prez.builders.beamer import CompiledBeamerDeck, compile_deck_to_beamer, escape_tex
from doxtr_prez.builders.latex import visit_deck_latex
from doxtr_prez.nodes import prez_deck_node
from doxtr_prez.theme_bridge import resolve_prez_theme
from tests.conftest import build_sphinx_project


def test_escape_tex() -> None:
    assert escape_tex(r"100% & $5 #1_a~b^c\d{e}") == (
        r"100\% \& \$5 \#1\_a\textasciitilde{}b\textasciicircum{}c\textbackslash{}d\{e\}"
    )


@pytest.mark.skipif(shutil.which("lualatex") is None, reason="lualatex not installed")
@pytest.mark.parametrize(
    ("theme_ext", "dark_mode"),
    [
        ("doxtr_theme_aubergine", False),
        ("doxtr_theme_aubergine", True),
        ("doxtr_theme_lcars", True),
        ("doxtr_theme_grid", False),
    ],
)
def test_beamer_compile_across_themes_and_modes(
    tmp_path: Path,
    sample_assets: dict[str, Path],
    theme_ext: str,
    dark_mode: bool,
) -> None:
    shutil.copyfile(sample_assets["d2"], tmp_path / "arch.d2")
    shutil.copyfile(sample_assets["png"], tmp_path / "hero.png")

    docs = {
        "arch.d2": sample_assets["d2"].read_text(encoding="utf-8"),
        "hero.png": sample_assets["png"].read_bytes(),
        "index.rst": """
Beamer Showcase
===============

.. presentation:: Platform Architecture
   :id: beamer-demo
   :subtitle: Live Beamer Verification
   :author: Meridian Engineering
   :transition: slide

   .. slide:: Hero Title
      :layout: title
      :background-color: dd:primary

      .. slide-text:: Meridian Core
         :effects: gradient,glow
         :size: 2xl

   .. slide:: D2 Zoom Tour & Columns
      :transition: zoom

      .. slide-columns::
         :widths: 1 1

         .. slide-column::

            .. slide-box:: Key Metric
               :tone: success

               Latency target: :slide-fx:`badge,success|< 12 ms`

         .. slide-column::

            .. slide-diagram:: arch.d2
               :mode: tour

               .. zoom-step::
                  :focus: api
                  :caption: Zoom into API Gateway

               .. zoom-step::
                  :layer: layers.api_detail
                  :caption: Drill into API Internals

      .. notes::

         Highlight the multi-layer D2 drill-down!

   .. slide:: Media & Code
      :transition: fade
      :transition-speed: fast

      .. slide-youtube:: dQw4w9WgXcQ
         :start: 0:15
         :title: Architecture Keynote

      .. code-block:: python

         def hello():
             return "doxtr-prez"
""",
    }
    conf_extra = f"""
doxtr_color_scheme = {'"dark"' if dark_mode else '"light"'}
doxtr_dark_mode = {dark_mode!r}
doxtr_prez_beamer_compile = False
"""
    app, _ = build_sphinx_project(
        tmp_path,
        docs=docs,
        buildername="text",
        extensions=[theme_ext, "doxtr_prez"],
        conf_extra=conf_extra,
    )

    doctree = app.env.get_doctree("index")
    deck_node = next(doctree.findall(prez_deck_node))
    theme_ctx = resolve_prez_theme(app.config, confdir=app.confdir)
    assert theme_ctx.is_dark is dark_mode

    compiled = compile_deck_to_beamer(
        deck_node,
        builder=app.builder,
        config=app.config,
        theme_ctx=theme_ctx,
        compile_pdf=True,
    )
    assert compiled.compiled is True, compiled.error
    assert compiled.pdf_path is not None and compiled.pdf_path.is_file()
    reader = PdfReader(str(compiled.pdf_path))
    # 3 base slides + 2 expanded zoom-step frames = 5 pages.
    assert len(reader.pages) >= 5

    tex_txt = compiled.tex_path.read_text(encoding="utf-8")
    assert r"\transboxout" in tex_txt
    assert r"\transfade[duration=0.3]" in tex_txt
    assert r"\qrcode" in tex_txt
    sty_txt = compiled.sty_path.read_text(encoding="utf-8")
    assert theme_ctx.brand_name in sty_txt


def test_beamer_tex_generation_and_fallbacks_without_lualatex(
    tmp_path: Path,
    sample_assets: dict[str, Path],
) -> None:
    """Exercise Beamer TeX generation, LaTeX fallback, and prez-beamer without lualatex."""
    docs = {
        "arch.d2": sample_assets["d2"].read_text(encoding="utf-8"),
        "hero.png": sample_assets["png"].read_bytes(),
        "clip.mp4": b"fake-mp4",
        "voice.mp3": b"fake-mp3",
        "index.rst": """
Fallback Coverage Deck
======================

See :prez-link:`Fallback Deck <fallback-deck>`.

.. presentation:: Fallback & TeX Deck
   :id: fallback-deck
   :subtitle: Sans LuaLaTeX Coverage
   :author: Meridian
   :transition: slide

   .. slide:: Title Canvas
      :layout: title
      :background-image: hero.png

      .. slide-text:: Meridian Headline
         :effects: gradient,glow
         :size: 2xl
         :align: center

   .. slide:: Zoom, Columns, Table & Math
      :transition: zoom

      .. slide-columns::
         :widths: 1 1

         .. slide-column::

            .. slide-box:: Note Box
               :tone: warning

               Metric: :slide-fx:`badge,success|< 10 ms`

            .. list-table:: SLA
               :header-rows: 1

               * - Tier
                 - Target
               * - Gold
                 - 99.99%

         .. slide-column::

            .. slide-diagram:: arch.d2
               :mode: tour

               .. zoom-step::
                  :focus: api
                  :caption: Zoom into API

               .. zoom-step::
                  :layer: layers.api_detail
                  :caption: Drill into API Detail

   .. slide:: Media & Notes
      :transition: fade
      :transition-speed: fast

      .. slide-youtube:: dQw4w9WgXcQ
         :start: 0:15
         :title: Keynote

      .. slide-video:: clip.mp4
         :poster: hero.png
         :caption: Demo Video

      .. slide-audio:: voice.mp3
         :caption: Demo Audio

      .. code-block:: python

         def hello():
             return "doxtr-prez"

      .. notes::

         Presenter reminder without LuaLaTeX.
""",
    }

    latex_app, latex_out = build_sphinx_project(
        tmp_path / "latex_fallback",
        docs=docs,
        buildername="latex",
        extensions=["doxtr_theme_aubergine", "doxtr_prez"],
        conf_extra="doxtr_prez_beamer_compile = False\ndoxtr_prez_show_notes = True",
    )
    tex_files = list(latex_out.glob("*.tex"))
    assert tex_files
    latex_txt = tex_files[0].read_text(encoding="utf-8")
    assert "Fallback" in latex_txt
    assert r"\begin{tcolorbox}" in latex_txt

    doctree = latex_app.env.get_doctree("index")
    deck_node = next(doctree.findall(prez_deck_node))
    theme_ctx = resolve_prez_theme(latex_app.config, confdir=latex_app.confdir)
    tex_res = compile_deck_to_beamer(
        deck_node,
        builder=latex_app.builder,
        config=latex_app.config,
        theme_ctx=theme_ctx,
        compile_pdf=False,
    )
    assert tex_res.compiled is False
    assert tex_res.tex_path.is_file()
    assert tex_res.sty_path.is_file()
    tex_src = tex_res.tex_path.read_text(encoding="utf-8")
    assert r"\begin{frame}" in tex_src
    assert r"\transboxout" in tex_src
    assert r"\transfade[duration=0.3]" in tex_src
    assert r"\qrcode" in tex_src
    assert "Demo Video" in tex_src
    assert "Demo Audio" in tex_src
    assert theme_ctx.brand_name in tex_res.sty_path.read_text(encoding="utf-8")

    _, beamer_out = build_sphinx_project(
        tmp_path / "prez_beamer_tex",
        docs=docs,
        buildername="prez-beamer",
        extensions=["doxtr_theme_lcars", "doxtr_prez"],
        conf_extra="doxtr_prez_beamer_compile = False",
    )
    assert (beamer_out / "fallback-deck" / "fallback-deck.tex").is_file()
    assert (beamer_out / "fallback-deck" / "beamerthemedoxtr.sty").is_file()
    assert (beamer_out / "prez-manifest.json").is_file()

    # Exercise visit_deck_latex frames / handout / pages embedding without needing lualatex
    from docutils import nodes as docutils_nodes

    fake_work = tmp_path / "fake_beamer"
    fake_work.mkdir()
    fake_pdf = fake_work / "fallback-deck.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
    fake_res = CompiledBeamerDeck(
        deck_id="fallback-deck",
        title="Fallback & TeX Deck",
        tex_path=tex_res.tex_path,
        sty_path=tex_res.sty_path,
        pdf_path=fake_pdf,
        page_count=3,
        slide_notes=["Note one", "Note two", ""],
        slide_titles=["S1", "S2", "S3"],
        compiled=True,
    )
    for embed_mode, cols, expected_tok in (
        ("frames", 1, r"\doxtrPrezSlideFrame"),
        ("handout", 2, r"\includegraphics[page=2"),
        ("pages", 1, r"\includepdf"),
    ):
        mode_out = tmp_path / f"latex_emb_{embed_mode}"
        mode_out.mkdir()
        deck_node["pdf_mode"] = embed_mode
        deck_node["pdf_columns"] = cols
        dummy_builder = SimpleNamespace(
            outdir=str(mode_out),
            confdir=latex_app.confdir,
            doctreedir=latex_app.doctreedir,
            srcdir=latex_app.srcdir,
            env=latex_app.env,
            _app=latex_app,
            config=SimpleNamespace(
                doxtr_prez_pdf_embed_mode=embed_mode,
                doxtr_prez_pdf_columns=cols,
                doxtr_prez_show_notes=True,
                doxtr_prez_export_beamer_pdf=True,
                doxtr_prez_beamer_compile=True,
                doxtr_color_scheme="light",
                doxtr_dark_mode=False,
            ),
        )
        translator = SimpleNamespace(builder=dummy_builder, body=[])
        with (
            patch("doxtr_prez.builders.latex._should_compile_beamer", return_value=True),
            patch("doxtr_prez.builders.latex.compile_deck_to_beamer", return_value=fake_res),
            pytest.raises(docutils_nodes.SkipNode),
        ):
            visit_deck_latex(translator, deck_node)
        rendered = "".join(translator.body)
        assert expected_tok in rendered
        assert (mode_out / "doxtr-prez-pdf" / "fallback-deck.pdf").is_file()
