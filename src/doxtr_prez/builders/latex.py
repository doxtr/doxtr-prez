"""Sphinx LaTeX/PDF builder integration embedding compiled Beamer slide decks."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from docutils import nodes
from sphinx.util import logging

from doxtr_prez.builders.beamer import compile_deck_to_beamer, escape_tex
from doxtr_prez.config import VALID_PDF_MODES
from doxtr_prez.nodes import (
    get_prez_env,
    prez_audio_node,
    prez_box_node,
    prez_column_node,
    prez_columns_node,
    prez_deck_node,
    prez_diagram_node,
    prez_fragment_node,
    prez_fx_inline_node,
    prez_link_node,
    prez_notes_node,
    prez_slide_node,
    prez_text_node,
    prez_video_node,
    prez_youtube_node,
    prez_zoom_step_node,
)
from doxtr_prez.theme_bridge import hex_to_rgb_str, mark_pdf_dark_ready, resolve_prez_theme

logger = logging.getLogger(__name__)

_PREAMBLE_SENTINEL = "% doxtr-prez preamble v1"


def inject_latex_preamble(app: Any, config: Any) -> None:
    """Inject ``pdfpages`` and themed slide framing macros at ``config-inited`` @920."""
    latex_elements = getattr(config, "latex_elements", None)
    if not isinstance(latex_elements, dict):
        latex_elements = {}
        config.latex_elements = latex_elements

    existing = str(latex_elements.get("preamble", "") or "")
    if _PREAMBLE_SENTINEL in existing:
        return

    theme_ctx = resolve_prez_theme(config, confdir=getattr(app, "confdir", None))
    pal = theme_ctx.active_palette
    border_rgb = hex_to_rgb_str(pal.get("border", "#CBD5E1"))
    cap_bg_rgb = hex_to_rgb_str(pal.get("surface_alt", "#EEF2F7"))
    cap_fg_rgb = hex_to_rgb_str(pal.get("text", "#18181B"))
    primary_rgb = hex_to_rgb_str(pal.get("primary", "#2A1F4D"))

    snippet = (
        f"\n{_PREAMBLE_SENTINEL}\n"
        "\\IfFileExists{pdfpages.sty}{\\usepackage{pdfpages}}{}\n"
        f"\\definecolor{{doxtrPrezManualBorder}}{{rgb}}{{{border_rgb}}}\n"
        f"\\definecolor{{doxtrPrezManualCapBg}}{{rgb}}{{{cap_bg_rgb}}}\n"
        f"\\definecolor{{doxtrPrezManualCapFg}}{{rgb}}{{{cap_fg_rgb}}}\n"
        f"\\definecolor{{doxtrPrezManualPrimary}}{{rgb}}{{{primary_rgb}}}\n"
        "\\newcommand{\\doxtrPrezSlideFrame}[2][0.96\\linewidth]{%\n"
        "  \\begin{center}\n"
        "  \\fcolorbox{doxtrPrezManualBorder}{doxtrPrezManualCapBg}{%\n"
        "    \\includegraphics[page=#2,width=#1,height=0.72\\textheight,keepaspectratio]{\\doxtrPrezCurrentPdf}%\n"
        "  }\n"
        "  \\end{center}\n"
        "}\n"
    )
    latex_elements["preamble"] = existing + snippet


def _should_compile_beamer(config: Any) -> bool:
    setting = getattr(config, "doxtr_prez_beamer_compile", "auto")
    if isinstance(setting, bool):
        return setting
    low = str(setting).strip().lower()
    if low in {"false", "0", "no", "off"}:
        return False
    if low in {"true", "1", "yes", "on"}:
        return True
    lualatex_bin = str(getattr(config, "doxtr_prez_lualatex_binary", "lualatex") or "lualatex")
    return shutil.which(lualatex_bin) is not None


def visit_deck_latex(self: Any, node: prez_deck_node) -> None:
    """Compile the deck to Beamer PDF and embed into the Sphinx LaTeX manual."""
    builder = self.builder
    config = builder.config
    app = getattr(builder, "_app", None) or getattr(builder, "app", None)
    theme_ctx = resolve_prez_theme(config, confdir=getattr(builder, "confdir", None))

    deck_id = str(node.get("deck_id", "presentation"))
    title = str(node.get("title", "") or "Presentation")
    pdf_mode = str(
        node.get("pdf_mode") or getattr(config, "doxtr_prez_pdf_embed_mode", "frames") or "frames"
    ).lower()
    if pdf_mode not in VALID_PDF_MODES:
        pdf_mode = "frames"

    cols = int(node.get("pdf_columns") or getattr(config, "doxtr_prez_pdf_columns", 1) or 1)
    if pdf_mode == "handout":
        cols = max(cols, 2)
    cols = max(1, min(cols, 3))

    show_notes = bool(
        node.get("show_notes")
        if node.get("show_notes") is not None
        else getattr(config, "doxtr_prez_show_notes", False)
    )
    if pdf_mode == "handout":
        show_notes = True

    compile_enabled = _should_compile_beamer(config)
    compiled = compile_deck_to_beamer(
        node,
        builder=builder,
        config=config,
        theme_ctx=theme_ctx,
        compile_pdf=compile_enabled,
    )

    if compiled.error:
        logger.warning("Beamer compilation warning for %r: %s", deck_id, compiled.error)

    if compiled.compiled and compiled.pdf_path is not None and compiled.pdf_path.is_file():
        pdf_basename = f"doxtr-prez-{deck_id}-{compiled.tex_path.parent.name.split('-')[-1]}.pdf"
        outdir = Path(builder.outdir)
        dest_pdf = outdir / pdf_basename
        shutil.copyfile(compiled.pdf_path, dest_pdf)
        mark_pdf_dark_ready(app, pdf_basename)

        if getattr(config, "doxtr_prez_export_beamer_pdf", True):
            export_dir = outdir / "doxtr-prez-pdf"
            export_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(compiled.pdf_path, export_dir / f"{deck_id}.pdf")
            state = get_prez_env(builder.env)
            if deck_id in state.decks:
                state.decks[deck_id].pdf_filename = f"{deck_id}.pdf"

        self.body.append(f"\n% Start doxtr-prez deck: {deck_id} ({pdf_mode})\n")
        self.body.append(f"\\def\\doxtrPrezCurrentPdf{{{pdf_basename}}}\n")
        self.body.append(
            f"\\par\\medskip\\noindent\\textbf{{\\textcolor{{doxtrPrezManualPrimary}}{{{escape_tex(title)}}}}}\\par\\smallskip\n"
        )

        if pdf_mode == "pages":
            self.body.append(f"\\includepdf[pages=-,fitpaper=true]{{{pdf_basename}}}\n")
        else:
            page_count = max(compiled.page_count, 1)
            if cols == 1:
                for pno in range(1, page_count + 1):
                    self.body.append(f"\\doxtrPrezSlideFrame[0.95\\linewidth]{{{pno}}}\n")
                    note_idx = pno - 1
                    if (
                        show_notes
                        and note_idx < len(compiled.slide_notes)
                        and compiled.slide_notes[note_idx]
                    ):
                        self.body.append(
                            f"\\begin{{quote}}\\small\\textit{{Notes:}} {escape_tex(compiled.slide_notes[note_idx])}\\end{{quote}}\n"
                        )
            else:
                width_frac = round(0.92 / cols, 2)
                for start in range(1, page_count + 1, cols):
                    self.body.append("\\noindent\n")
                    for offset in range(cols):
                        pno = start + offset
                        if pno > page_count:
                            break
                        self.body.append(
                            f"\\begin{{minipage}}[t]{{{width_frac}\\linewidth}}\\centering\n"
                            f"\\fcolorbox{{doxtrPrezManualBorder}}{{doxtrPrezManualCapBg}}{{"
                            f"\\includegraphics[page={pno},width=0.95\\linewidth,keepaspectratio]{{{pdf_basename}}}"
                            f"}}\n"
                        )
                        if (
                            show_notes
                            and (pno - 1) < len(compiled.slide_notes)
                            and compiled.slide_notes[pno - 1]
                        ):
                            self.body.append(
                                f"\\par\\smallskip\\raggedright\\scriptsize {escape_tex(compiled.slide_notes[pno - 1])}\n"
                            )
                        self.body.append("\\end{minipage}")
                        if offset < cols - 1 and pno < page_count:
                            self.body.append("\\hfill\n")
                    self.body.append("\\par\\medskip\n")

        self.body.append(f"% End doxtr-prez deck: {deck_id}\n")
        raise nodes.SkipNode

    # Fallback when lualatex compilation is disabled or unavailable.
    self.body.append(
        f"\\par\\medskip\\noindent\\textbf{{\\textcolor{{doxtrPrezManualPrimary}}{{{escape_tex(title)}}}}}\\par\\smallskip\n"
    )
    for idx, slide in enumerate(node.findall(prez_slide_node), start=1):
        stitle = str(slide.get("title", "") or f"Slide {idx}")
        self.body.append(
            f"\\begin{{tcolorbox}}[colback=doxtrPrezManualCapBg,colframe=doxtrPrezManualBorder,"
            f"title={{{escape_tex(f'Slide {idx}: {stitle}')}}}]\n"
        )
        self.body.append(escape_tex(slide.astext().strip() or "(Slide content)"))
        self.body.append("\n\\end{tcolorbox}\n")
    raise nodes.SkipNode


def visit_noop_latex(self: Any, node: Any) -> None:
    pass


def depart_noop_latex(self: Any, node: Any) -> None:
    pass


def visit_skip_latex(self: Any, node: Any) -> None:
    raise nodes.SkipNode


def visit_link_latex(self: Any, node: prez_link_node) -> None:
    self.body.append(f"\\textbf{{{escape_tex(node.astext())}}}")
    raise nodes.SkipNode


def visit_fx_inline_latex(self: Any, node: prez_fx_inline_node) -> None:
    self.body.append(f"\\textbf{{{escape_tex(node.astext())}}}")
    raise nodes.SkipNode


LATEX_NODE_VISITORS: dict[type[nodes.Node], tuple[Any, Any]] = {
    prez_deck_node: (visit_deck_latex, depart_noop_latex),
    prez_slide_node: (visit_skip_latex, None),
    prez_diagram_node: (visit_skip_latex, None),
    prez_zoom_step_node: (visit_skip_latex, None),
    prez_video_node: (visit_skip_latex, None),
    prez_audio_node: (visit_skip_latex, None),
    prez_youtube_node: (visit_skip_latex, None),
    prez_columns_node: (visit_skip_latex, None),
    prez_column_node: (visit_skip_latex, None),
    prez_box_node: (visit_skip_latex, None),
    prez_fragment_node: (visit_skip_latex, None),
    prez_notes_node: (visit_skip_latex, None),
    prez_text_node: (visit_skip_latex, None),
    prez_fx_inline_node: (visit_fx_inline_latex, None),
    prez_link_node: (visit_link_latex, None),
}
