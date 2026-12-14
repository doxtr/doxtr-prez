"""Standalone ``prez-beamer`` Sphinx builder exporting every deck to Beamer PDF/TeX."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterable
from collections.abc import Set as AbstractSet
from pathlib import Path
from typing import Any

from sphinx.builders import Builder
from sphinx.util import logging

from doxtr_prez.builders.beamer import compile_deck_to_beamer
from doxtr_prez.builders.latex import _should_compile_beamer
from doxtr_prez.nodes import prez_deck_node
from doxtr_prez.theme_bridge import resolve_prez_theme

logger = logging.getLogger(__name__)


class PrezBeamerBuilder(Builder):
    """Sphinx builder compiling all ``.. presentation::`` directives into standalone Beamer PDFs."""

    name = "prez-beamer"
    format = "latex"
    epilog = "The Beamer presentation PDFs are in %(outdir)s."
    allow_parallel = True

    def init(self) -> None:
        self._collected_decks: list[dict[str, Any]] = []

    def get_outdated_docs(self) -> Iterable[str]:
        return "all documents"

    def get_target_uri(self, docname: str, typ: str | None = None) -> str:
        return f"{docname}.pdf"

    def prepare_writing(self, docnames: AbstractSet[str]) -> None:
        pass

    def write_doc(self, docname: str, doctree: Any) -> None:
        theme_ctx = resolve_prez_theme(self.config, confdir=getattr(self, "confdir", None))
        tex_only = bool(getattr(self.config, "_doxtr_prez_tex_only", False))
        compile_enabled = not tex_only and _should_compile_beamer(self.config)
        filter_id = getattr(self.config, "_doxtr_prez_filter_deck_id", None)
        outdir = Path(self.outdir)
        outdir.mkdir(parents=True, exist_ok=True)

        for deck in doctree.findall(prez_deck_node):
            deck_id = str(deck.get("deck_id", "presentation"))
            if filter_id and deck_id != filter_id:
                continue

            compiled = compile_deck_to_beamer(
                deck,
                builder=self,
                config=self.config,
                theme_ctx=theme_ctx,
                compile_pdf=compile_enabled,
            )
            deck_dir = outdir / deck_id
            deck_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(compiled.tex_path, deck_dir / f"{deck_id}.tex")
            shutil.copyfile(compiled.sty_path, deck_dir / "beamerthemedoxtr.sty")
            assets_src = compiled.tex_path.parent / "assets"
            if assets_src.is_dir():
                shutil.copytree(assets_src, deck_dir / "assets", dirs_exist_ok=True)

            out_pdf: Path | None = None
            if compiled.compiled and compiled.pdf_path is not None and compiled.pdf_path.is_file():
                out_pdf = outdir / f"{deck_id}.pdf"
                shutil.copyfile(compiled.pdf_path, out_pdf)

            if compiled.error:
                logger.warning("Beamer compile error for %r: %s", deck_id, compiled.error)

            self._collected_decks.append(
                {
                    "deck_id": deck_id,
                    "title": compiled.title,
                    "docname": docname,
                    "tex": str(deck_dir / f"{deck_id}.tex"),
                    "pdf": str(out_pdf) if out_pdf else None,
                    "page_count": compiled.page_count,
                    "error": compiled.error,
                }
            )

    def finish(self) -> None:
        manifest = Path(self.outdir) / "prez-manifest.json"
        manifest.write_text(json.dumps(self._collected_decks, indent=2), encoding="utf-8")


def export_html_beamer_pdfs(app: Any, exception: Exception | None) -> None:
    """When building HTML with ``doxtr_prez_export_beamer_pdf``, export downloadable PDFs."""
    if exception is not None:
        return
    if app.builder.name not in {"html", "dirhtml", "singlehtml", "readthedocs"}:
        return
    if not getattr(app.config, "doxtr_prez_export_beamer_pdf", True):
        return
    compile_setting = getattr(app.config, "doxtr_prez_beamer_compile", "auto")
    if compile_setting is False or str(compile_setting).strip().lower() in {
        "false",
        "0",
        "no",
        "off",
    }:
        return
    lualatex_bin = str(getattr(app.config, "doxtr_prez_lualatex_binary", "lualatex") or "lualatex")
    if shutil.which(lualatex_bin) is None:
        return

    from doxtr_prez.nodes import get_prez_env

    state = get_prez_env(app.env)
    if not state.decks:
        return

    theme_ctx = resolve_prez_theme(app.config, confdir=getattr(app, "confdir", None))
    pdf_out_dir = Path(app.outdir) / "_static" / "doxtr-prez-pdf"
    pdf_out_dir.mkdir(parents=True, exist_ok=True)

    for docname in sorted({rec.docname for rec in state.decks.values()}):
        try:
            doctree = app.env.get_doctree(docname)
        except Exception:
            continue
        for deck in doctree.findall(prez_deck_node):
            deck_id = str(deck.get("deck_id", "presentation"))
            compiled = compile_deck_to_beamer(
                deck,
                builder=app.builder,
                config=app.config,
                theme_ctx=theme_ctx,
                compile_pdf=True,
            )
            if compiled.compiled and compiled.pdf_path is not None and compiled.pdf_path.is_file():
                shutil.copyfile(compiled.pdf_path, pdf_out_dir / f"{deck_id}.pdf")
                if deck_id in state.decks:
                    state.decks[deck_id].pdf_filename = f"{deck_id}.pdf"
