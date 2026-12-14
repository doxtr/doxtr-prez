"""Unit tests for directives, roles, external deck files, and link resolution."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.conftest import build_sphinx_project

from doxtr_prez.media import build_youtube_embed_url, parse_timestamp, parse_youtube_id
from doxtr_prez.nodes import count_slides, flatten_slides, get_prez_env, prez_deck_node


def test_media_youtube_and_timestamp_helpers() -> None:
    assert parse_youtube_id("dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://youtu.be/dQw4w9WgXcQ?t=42") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://example.com/not-youtube") is None

    assert parse_timestamp("45") == 45
    assert parse_timestamp("45s") == 45
    assert parse_timestamp("1:30") == 90
    assert parse_timestamp("1:02:03") == 3723
    with pytest.raises(ValueError):
        parse_timestamp("1:75")

    embed = build_youtube_embed_url("dQw4w9WgXcQ", start=15, end=60, loop=True)
    assert "youtube-nocookie.com/embed/dQw4w9WgXcQ" in embed
    assert "enablejsapi=1" in embed
    assert "start=15" in embed
    assert "end=60" in embed
    assert "playlist=dQw4w9WgXcQ" in embed


def test_external_file_deck_and_vertical_slides(tmp_path: Path) -> None:
    ext_deck = """
.. slide:: Intro
   :layout: title

   Welcome to external deck.

.. slide:: Stack Parent

   Parent overview.

   .. slide:: Vertical Child 1

      Child detail A.

   .. slide:: Vertical Child 2

      Child detail B.
"""
    docs = {
        "decks/intro.rst": ext_deck.strip() + "\n",
        "index.rst": """
Main Doc
========

:prez-link:`Launch Intro <intro-deck/1.1>`

.. presentation:: External Deck
   :id: intro-deck
   :file: decks/intro.rst
   :transition: zoom
""",
    }
    app, outdir = build_sphinx_project(
        tmp_path, docs=docs, buildername="html", conf_extra="doxtr_prez_beamer_compile = False"
    )
    state = get_prez_env(app.env)
    assert "intro-deck" in state.decks
    rec = state.decks["intro-deck"]
    assert rec.slide_count == 4  # Intro + Stack Parent + 2 vertical children
    assert rec.transition == "zoom"

    doctree = app.env.get_doctree("index")
    deck_node = next(doctree.findall(prez_deck_node))
    assert count_slides(deck_node) == 4
    flattened = flatten_slides(deck_node)
    assert [idx for _, idx in flattened] == ["0", "1.0", "1.1", "1.2"]

    html_text = (outdir / "index.html").read_text(encoding="utf-8")
    assert 'data-prez-target="intro-deck"' in html_text
    assert 'data-prez-slide="1.1"' in html_text
    assert "?prez=intro-deck&slide=1.1" in html_text


def test_auto_wrap_deck_and_duplicate_id_disambiguation(tmp_path: Path) -> None:
    docs = {
        "index.rst": """
Decks
=====

.. deck:: Same Name

   Plain paragraph auto-wrapped as a slide.

.. prez:: Same Name

   .. slide:: Second Slide

      Explicit slide body.
""",
    }
    app, _ = build_sphinx_project(
        tmp_path, docs=docs, buildername="text", conf_extra="doxtr_prez_beamer_compile = False"
    )
    state = get_prez_env(app.env)
    assert "same-name" in state.decks
    assert "same-name-2" in state.decks
