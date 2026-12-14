"""Tests for the ``doxtr-prez`` CLI (``list`` and ``export-pdf``)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner
from pypdf import PdfReader

from doxtr_prez.cli import main


def test_cli_list_and_export_tex_only(tmp_path: Path) -> None:
    rst = tmp_path / "talk.rst"
    rst.write_text(
        """
CLI Deck
========

.. presentation:: CLI Talk
   :id: cli-talk
   :transition: fade

   .. slide:: Slide One

      Hello from CLI.

   .. slide:: Slide Two
      :transition: zoom

      Second slide.
""".strip()
        + "\n",
        encoding="utf-8",
    )

    runner = CliRunner()
    res_list = runner.invoke(main, ["list", str(rst)])
    assert res_list.exit_code == 0, res_list.output
    assert "cli-talk" in res_list.output

    out_dir = tmp_path / "out_tex"
    res_tex = runner.invoke(
        main,
        ["export-pdf", str(rst), "-o", str(out_dir), "--tex-only", "--no-transitions"],
    )
    assert res_tex.exit_code == 0, res_tex.output
    assert (out_dir / "cli-talk" / "cli-talk.tex").is_file()
    assert (out_dir / "cli-talk" / "beamerthemedoxtr.sty").is_file()
    tex_txt = (out_dir / "cli-talk" / "cli-talk.tex").read_text(encoding="utf-8")
    assert r"\transfade" not in tex_txt


@pytest.mark.skipif(shutil.which("lualatex") is None, reason="lualatex not installed")
def test_cli_export_real_pdf_with_theme(tmp_path: Path) -> None:
    rst = tmp_path / "deck.rst"
    rst.write_text(
        """
Sample
======

.. presentation:: Launch Briefing
   :id: briefing

   .. slide:: Overview
      :layout: title

      Welcome to Meridian.

   .. slide:: Metrics

      - Latency: :slide-fx:`badge,success|10ms`
      - Uptime: 99.99%
""".strip()
        + "\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_pdf"
    runner = CliRunner()
    res = runner.invoke(
        main,
        ["export-pdf", str(rst), "-o", str(out_dir), "--theme", "aubergine", "--dark"],
    )
    assert res.exit_code == 0, res.output
    pdf_file = out_dir / "briefing.pdf"
    assert pdf_file.is_file()
    assert len(PdfReader(str(pdf_file)).pages) == 2
