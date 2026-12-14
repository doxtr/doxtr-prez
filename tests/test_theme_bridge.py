"""Tests for ``theme_bridge`` integration across Doxtr themes and standalone mode."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from doxtr_prez.theme_bridge import (
    hex_to_rgb_floats,
    hex_to_rgb_str,
    infer_layout_family,
    resolve_prez_color,
    resolve_prez_theme,
)
from tests.conftest import build_sphinx_project


def test_standalone_theme_bridge_and_colors() -> None:
    cfg = SimpleNamespace(doxtr_color_scheme="light", doxtr_dark_mode=False)
    ctx = resolve_prez_theme(cfg)
    assert ctx.brand_name == "core"
    assert ctx.is_dark is False
    assert resolve_prez_color("dd:primary", ctx) == ctx.active_palette["primary"]
    assert resolve_prez_color("#123456", ctx) == "#123456"
    resolved_hex = resolve_prez_color("dd:#abc", ctx)
    assert resolved_hex is not None and resolved_hex.upper() == "#AABBCC"

    cfg_dark = SimpleNamespace(
        doxtr_color_scheme="dark", doxtr_dark_mode=True, html_theme="doxtr_lcars"
    )
    ctx_dark = resolve_prez_theme(cfg_dark)
    assert ctx_dark.is_dark is True
    assert infer_layout_family(cfg_dark) == "lcars"
    assert hex_to_rgb_floats("#FFFFFF") == (1.0, 1.0, 1.0)
    assert hex_to_rgb_str("#000000") == "0.0000, 0.0000, 0.0000"


@pytest.mark.parametrize(
    ("theme_ext", "expected_brand", "expected_layout"),
    [
        ("doxtr_theme_aubergine", "aubergine", "atlas"),
        ("doxtr_theme_solarized", "solarized", "atlas"),
        ("doxtr_theme_grid", "grid", "grid"),
        ("doxtr_theme_lcars", "lcars", "lcars"),
        ("doxtr_theme_core", "core", "core"),
    ],
)
def test_theme_bridge_with_installed_doxtr_themes(
    tmp_path: Path,
    theme_ext: str,
    expected_brand: str,
    expected_layout: str,
) -> None:
    pytest.importorskip(theme_ext)
    docs = {
        "index.rst": """
Theme Check
===========

.. presentation:: Brand Deck
   :id: brand-deck

   .. slide:: Branded Slide
      :background-color: dd:primary

      Content styled with Doxtr theme tokens.
"""
    }
    app, outdir = build_sphinx_project(
        tmp_path,
        docs=docs,
        buildername="html",
        extensions=[theme_ext, "doxtr_prez"],
        conf_extra="doxtr_prez_beamer_compile = False",
    )
    ctx = resolve_prez_theme(app.config, confdir=app.confdir)
    assert ctx.brand_name == expected_brand
    assert ctx.layout_family == expected_layout
    html_text = (outdir / "index.html").read_text(encoding="utf-8")
    assert f'data-prez-layout="{expected_layout}"' in html_text
    assert ctx.active_palette["primary"].lower() in html_text.lower() or "var(--dd-" in html_text
