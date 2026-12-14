"""LuaLaTeX Beamer deck compiler translating ``prez_deck_node`` doctrees to themed PDFs."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from docutils import nodes
from jinja2 import Environment, FileSystemLoader

from doxtr_prez.config import VALID_ASPECT_RATIOS
from doxtr_prez.diagrams.dispatcher import compile_slide_diagram
from doxtr_prez.diagrams.svg_crop import find_svg_target_bbox, parse_percent_rect, parse_svg_viewbox
from doxtr_prez.media import (
    build_youtube_watch_url,
    copy_media_asset,
    format_timestamp,
    is_remote_url,
    resolve_local_path,
)
from doxtr_prez.nodes import (
    flatten_slides,
    non_slide_children,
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
from doxtr_prez.theme_bridge import (
    PrezThemeContext,
    copy_extra_font_files,
    hex_to_rgb_str,
    resolve_prez_color,
)
from doxtr_prez.transitions import resolve_speed, resolve_transition, transition_to_beamer

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
_ASPECT_CODES = {"16:9": "169", "16:10": "1610", "4:3": "43"}
_PAGE_SCAN_RE = re.compile(rb"/Type\s*/Page\b(?!s)")

_TEX_ESCAPE = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "_": r"\_",
    "%": r"\%",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_TEX_ESCAPE_RE = re.compile("|".join(re.escape(k) for k in _TEX_ESCAPE))


def escape_tex(text: str) -> str:
    """Escape plain text safely for LuaLaTeX."""
    return _TEX_ESCAPE_RE.sub(lambda m: _TEX_ESCAPE[m.group(0)], text)


def count_pdf_pages(pdf_path: Path) -> int:
    """Return total PDF page count using ``pypdf`` with raw regex fallback."""
    try:
        from pypdf import PdfReader

        return len(PdfReader(str(pdf_path)).pages)
    except Exception:
        data = pdf_path.read_bytes()
        return max(len(_PAGE_SCAN_RE.findall(data)), 1)


@dataclass
class CompiledBeamerFrame:
    """Intermediate rendered frame payload passed to ``deck.tex.j2``."""

    title_tex: str
    subtitle_tex: str
    body_tex: str
    note_tex: str = ""
    transition_cmd: str = ""
    fragile: bool = False
    plain: bool = False
    bg_color_rgb: str = ""
    bg_image_tex: str = ""
    bg_scrim_opacity: str = "0.45"


@dataclass
class CompiledBeamerDeck:
    """Compiled Beamer presentation artifacts and extracted per-slide notes."""

    deck_id: str
    title: str
    tex_path: Path
    sty_path: Path
    pdf_path: Path | None
    page_count: int = 0
    slide_notes: list[str] = field(default_factory=list)
    slide_titles: list[str] = field(default_factory=list)
    compiled: bool = False
    error: str = ""


class _BeamerContext:
    """Walks docutils slide trees and produces clean Beamer LaTeX."""

    def __init__(
        self,
        *,
        work_dir: Path,
        builder: Any,
        config: Any,
        theme_ctx: PrezThemeContext,
    ) -> None:
        self.work_dir = work_dir
        self.assets_dir = work_dir / "assets"
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self.builder = builder
        self.config = config
        self.theme_ctx = theme_ctx
        self.srcdir = Path(getattr(builder, "srcdir", Path.cwd()))
        self.uses_fragile = False

    def copy_asset(self, path: Path) -> str:
        """Copy an asset into ``work_dir/assets`` and return its LaTeX relative path."""
        name = copy_media_asset(path, self.assets_dir)
        return f"assets/{name}"

    def render_children(self, node_list: list[nodes.Node]) -> str:
        parts = [self.render_node(child) for child in node_list]
        return "\n".join(p for p in parts if p.strip())

    def render_node(self, node: nodes.Node) -> str:
        if isinstance(node, nodes.Text):
            return escape_tex(node.astext())
        if isinstance(node, prez_notes_node):
            return ""
        if isinstance(node, prez_columns_node):
            cols = [c for c in node.children if isinstance(c, prez_column_node)]
            if not cols:
                return ""
            n = len(cols)
            widths = str(node.get("widths", "") or "").replace(",", " ").split()
            if len(widths) == n and all(w.isdigit() for w in widths):
                total = sum(int(w) for w in widths) or n
                fracs = [max(0.15, (int(w) / total) * 0.94) for w in widths]
            else:
                fracs = [round(0.94 / n, 3)] * n
            align = str(node.get("align", "top") or "top")
            align_opt = {"center": "c", "bottom": "b"}.get(align, "T")
            lines = [f"\\begin{{columns}}[{align_opt}]"]
            for col, frac in zip(cols, fracs, strict=False):
                lines.append(f"\\begin{{column}}{{{frac:.3f}\\textwidth}}")
                lines.append(self.render_children(list(col.children)))
                lines.append("\\end{column}")
            lines.append("\\end{columns}")
            return "\n".join(lines)
        if isinstance(node, prez_box_node):
            tone = str(node.get("tone", "surface") or "surface")
            color_map = {
                "surface": "doxtrPrezPrimary",
                "primary": "doxtrPrezPrimary",
                "secondary": "doxtrPrezSecondary",
                "info": "doxtrPrezInfo",
                "success": "doxtrPrezSuccess",
                "warning": "doxtrPrezWarning",
                "danger": "doxtrPrezDanger",
            }
            col_name = color_map.get(tone, "doxtrPrezPrimary")
            title_tex = escape_tex(str(node.get("title", "") or ""))
            body = self.render_children(list(node.children))
            return (
                f"\\begin{{doxtrprezbox}}[{col_name}]{{{title_tex}}}\n{body}\n\\end{{doxtrprezbox}}"
            )
        if isinstance(node, prez_fragment_node):
            body = self.render_children(list(node.children))
            return f"\\pause\n{body}"
        if isinstance(node, prez_text_node):
            return self._render_text_block(node)
        if isinstance(node, prez_fx_inline_node):
            return self._render_fx_inline(node)
        if isinstance(node, prez_link_node):
            return f"\\textbf{{{escape_tex(node.astext())}}}"
        if isinstance(node, prez_video_node):
            return self._render_media_card(
                kind="Video",
                title=str(node.get("caption") or node.get("alt") or node.get("source") or "Video"),
                url=str(node.get("source", "")),
                poster=node.get("poster"),
                docname=str(node.get("docname", "index")),
                start=node.get("start"),
                end=node.get("end"),
            )
        if isinstance(node, prez_audio_node):
            return self._render_media_card(
                kind="Audio",
                title=str(node.get("caption") or node.get("alt") or node.get("source") or "Audio"),
                url=str(node.get("source", "")),
                poster=None,
                docname=str(node.get("docname", "index")),
                start=node.get("start"),
                end=node.get("end"),
            )
        if isinstance(node, prez_youtube_node):
            watch_url = build_youtube_watch_url(str(node["video_id"]), start=node.get("start"))
            return self._render_media_card(
                kind="YouTube",
                title=str(node.get("title") or f"YouTube ({node['video_id']})"),
                url=watch_url,
                poster=node.get("poster"),
                docname=str(node.get("docname", "index")),
                start=node.get("start"),
                end=node.get("end"),
            )
        if isinstance(node, prez_diagram_node):
            return self._render_diagram_body(node, step=None)

        # Standard docutils nodes.
        if isinstance(node, nodes.paragraph):
            return self.render_children(list(node.children)) + "\n"
        if isinstance(node, nodes.title):
            return f"\\textbf{{{self.render_children(list(node.children))}}}\n"
        if isinstance(node, nodes.emphasis):
            return f"\\emph{{{self.render_children(list(node.children))}}}"
        if isinstance(node, nodes.strong):
            return f"\\textbf{{{self.render_children(list(node.children))}}}"
        if isinstance(node, nodes.literal):
            return f"\\texttt{{{escape_tex(node.astext())}}}"
        if isinstance(node, nodes.reference):
            uri = str(node.get("refuri", "") or "")
            label = self.render_children(list(node.children))
            if uri:
                return f"\\href{{{escape_tex(uri)}}}{{{label}}}"
            return label
        if isinstance(node, nodes.bullet_list):
            items = [
                f"  \\item {self.render_children(list(li.children)).strip()}"
                for li in node.children
                if isinstance(li, nodes.list_item)
            ]
            return "\\begin{itemize}\n" + "\n".join(items) + "\n\\end{itemize}"
        if isinstance(node, nodes.enumerated_list):
            items = [
                f"  \\item {self.render_children(list(li.children)).strip()}"
                for li in node.children
                if isinstance(li, nodes.list_item)
            ]
            return "\\begin{enumerate}\n" + "\n".join(items) + "\n\\end{enumerate}"
        if isinstance(node, nodes.literal_block):
            self.uses_fragile = True
            code_txt = node.astext()
            return (
                "\\begin{doxtrprezcode}\n"
                "\\begin{semiverbatim}\\small\n"
                f"{escape_tex(code_txt)}\n"
                "\\end{semiverbatim}\n"
                "\\end{doxtrprezcode}"
            )
        if isinstance(node, nodes.image):
            uri = str(node.get("uri", "") or "")
            if uri and not is_remote_url(uri):
                p = Path(uri)
                if not p.is_absolute():
                    p = (self.srcdir / uri).resolve()
                if p.is_file():
                    rel = self.copy_asset(p)
                    return (
                        "\\begin{center}"
                        f"\\includegraphics[width=0.92\\linewidth,height=0.62\\textheight,keepaspectratio]{{{rel}}}"
                        "\\end{center}"
                    )
            return ""
        if isinstance(node, nodes.table):
            return self._render_table(node)
        if isinstance(node, (nodes.math, nodes.math_block)):
            math_src = node.astext()
            if isinstance(node, nodes.math):
                return f"${math_src}$"
            return f"\\[{math_src}\\]"
        if isinstance(node, nodes.Admonition):
            title = escape_tex(type(node).__name__.title())
            body = self.render_children(list(node.children))
            return (
                f"\\begin{{doxtrprezbox}}[doxtrPrezInfo]{{{title}}}\n{body}\n\\end{{doxtrprezbox}}"
            )
        if isinstance(node, nodes.Element):
            return self.render_children(list(node.children))
        return ""

    def _render_fx_inline(self, node: prez_fx_inline_node) -> str:
        effects = [str(e) for e in node.get("effects", [])]
        params = dict(node.get("params", {}) or {})
        txt = escape_tex(node.astext())

        if "strike" in effects:
            txt = f"\\sout{{{txt}}}" if False else f"[{txt}]"
        if "gradient" in effects or "primary" in effects:
            txt = f"\\textbf{{\\textcolor{{doxtrPrezPrimary}}{{{txt}}}}}"
        elif "secondary" in effects:
            txt = f"\\textbf{{\\textcolor{{doxtrPrezSecondary}}{{{txt}}}}}"
        elif "success" in effects:
            txt = f"\\textbf{{\\textcolor{{doxtrPrezSuccess}}{{{txt}}}}}"
        elif "warning" in effects:
            txt = f"\\textbf{{\\textcolor{{doxtrPrezWarning}}{{{txt}}}}}"
        elif "danger" in effects:
            txt = f"\\textbf{{\\textcolor{{doxtrPrezDanger}}{{{txt}}}}}"
        elif "info" in effects:
            txt = f"\\textbf{{\\textcolor{{doxtrPrezInfo}}{{{txt}}}}}"

        if "badge" in effects:
            txt = (
                f"\\tcbox[on line,boxsep=2pt,left=4pt,right=4pt,top=1pt,bottom=1pt,"
                f"colback=doxtrPrezPrimary,colframe=doxtrPrezPrimary,coltext=doxtrPrezOnPrimary,"
                f"arc=6pt]{{\\small\\bfseries {escape_tex(node.astext())}}}"
            )
        elif "highlight" in effects:
            txt = f"\\colorbox{{doxtrPrezBgAlt}}{{{txt}}}"

        if "color" in params:
            resolved = resolve_prez_color(params["color"], self.theme_ctx)
            if resolved and resolved.startswith("#"):
                rgb = hex_to_rgb_str(resolved)
                cname = "fxcol" + hashlib.md5(rgb.encode(), usedforsecurity=False).hexdigest()[:6]
                txt = f"{{\\definecolor{{{cname}}}{{rgb}}{{{rgb}}}\\color{{{cname}}}{txt}}}"

        if "font" in params:
            fam = escape_tex(params["font"])
            txt = f"{{\\IfFontExistsTF{{{fam}}}{{\\fontspec{{{fam}}}}}{{}}{txt}}}"

        return txt

    def _render_text_block(self, node: prez_text_node) -> str:
        effects = [str(e) for e in node.get("effects", [])]
        params = dict(node.get("params", {}) or {})
        body = self.render_children(list(node.children))
        size_map = {
            "xs": r"\scriptsize",
            "sm": r"\small",
            "md": r"\normalsize",
            "lg": r"\large",
            "xl": r"\Large",
            "2xl": r"\LARGE",
            "3xl": r"\huge",
            "4xl": r"\Huge",
        }
        prefix = size_map.get(params.get("size", ""), "")
        if "gradient" in effects:
            prefix += r"\bfseries\color{doxtrPrezPrimary}"
        if "font" in params:
            fam = escape_tex(params["font"])
            prefix += f"\\IfFontExistsTF{{{fam}}}{{\\fontspec{{{fam}}}}}{{}}"
        if "color" in params:
            resolved = resolve_prez_color(params["color"], self.theme_ctx)
            if resolved and resolved.startswith("#"):
                rgb = hex_to_rgb_str(resolved)
                cname = "txtcol" + hashlib.md5(rgb.encode(), usedforsecurity=False).hexdigest()[:6]
                prefix += f"\\definecolor{{{cname}}}{{rgb}}{{{rgb}}}\\color{{{cname}}}"
        wrapped = f"{{{prefix} {body}}}" if prefix else body
        if node.get("align") == "center":
            return f"\\begin{{center}}{wrapped}\\end{{center}}"
        if node.get("align") == "right":
            return f"\\begin{{flushright}}{wrapped}\\end{{flushright}}"
        return wrapped

    def _render_table(self, table_node: nodes.table) -> str:
        tgroup = next((c for c in table_node.children if isinstance(c, nodes.tgroup)), None)
        if tgroup is None:
            return ""
        cols = int(tgroup.get("cols", 1) or 1)
        col_spec = " ".join(["l"] * max(cols, 1))
        rows_tex: list[str] = []

        for part in tgroup.children:
            if isinstance(part, nodes.thead):
                for row in part.children:
                    if isinstance(row, nodes.row):
                        cells = [
                            f"\\textbf{{{self.render_children(list(e.children)).strip()}}}"
                            for e in row.children
                            if isinstance(e, nodes.entry)
                        ]
                        rows_tex.append(" & ".join(cells) + r" \\ \midrule")
            elif isinstance(part, nodes.tbody):
                for row in part.children:
                    if isinstance(row, nodes.row):
                        cells = [
                            self.render_children(list(e.children)).strip()
                            for e in row.children
                            if isinstance(e, nodes.entry)
                        ]
                        rows_tex.append(" & ".join(cells) + r" \\")

        if not rows_tex:
            return ""
        return (
            "\\begin{center}\\small\n"
            f"\\begin{{tabular}}{{{col_spec}}}\n"
            "\\toprule\n" + "\n".join(rows_tex) + "\n\\bottomrule\n\\end{tabular}\n\\end{center}"
        )

    def _render_media_card(
        self,
        *,
        kind: str,
        title: str,
        url: str,
        poster: str | None,
        docname: str,
        start: int | None,
        end: int | None,
    ) -> str:
        timing = ""
        if start is not None or end is not None:
            s_lbl = format_timestamp(start or 0)
            e_lbl = format_timestamp(end) if end is not None else "end"
            timing = f" ({s_lbl} -- {e_lbl})"

        poster_tex = ""
        if poster and not is_remote_url(str(poster)):
            p = resolve_local_path(str(poster), docname, self.srcdir)
            if p.is_file():
                rel = self.copy_asset(p)
                poster_tex = f"\\includegraphics[width=\\linewidth,height=3.6cm,keepaspectratio]{{{rel}}}\\par\\vspace{{4pt}}"

        remote = is_remote_url(url)
        link_tex = (
            f"\\href{{{escape_tex(url)}}}{{\\textbf{{Open {escape_tex(kind)}}}}}"
            if remote
            else f"\\texttt{{{escape_tex(url)}}}"
        )
        qr_tex = f"\\qrcode[height=1.45cm]{{{escape_tex(url)}}}" if remote else ""

        if qr_tex:
            return (
                "\\begin{doxtrprezmediacard}\n"
                f"{poster_tex}"
                "\\begin{minipage}[c]{0.72\\linewidth}\n"
                f"\\textcolor{{doxtrPrezPrimary}}{{\\textbf{{{escape_tex(kind)}}}}}{escape_tex(timing)}\\\\[3pt]\n"
                f"{escape_tex(title)}\\\\[4pt]\n"
                f"{link_tex}\n"
                "\\end{minipage}\\hfill\n"
                "\\begin{minipage}[c]{0.22\\linewidth}\\raggedleft\n"
                f"{qr_tex}\n"
                "\\end{minipage}\n"
                "\\end{doxtrprezmediacard}"
            )
        return (
            "\\begin{doxtrprezmediacard}\n"
            f"{poster_tex}"
            f"\\textcolor{{doxtrPrezPrimary}}{{\\textbf{{{escape_tex(kind)}}}}}{escape_tex(timing)}: "
            f"{escape_tex(title)}\\\\[3pt]\n{link_tex}\n"
            "\\end{doxtrprezmediacard}"
        )

    def _render_diagram_body(
        self,
        dnode: prez_diagram_node,
        *,
        step: prez_zoom_step_node | None,
    ) -> str:
        bundle = compile_slide_diagram(
            dnode,
            builder=self.builder,
            config=self.config,
            theme_ctx=self.theme_ctx,
            target_format="pdf",
        )
        board_id = str(
            (step.get("board") if step is not None else "")
            or dnode.get("board")
            or bundle.default_board
        )
        board = bundle.get_board(board_id)
        if board is None:
            warn = "; ".join(bundle.warnings) or "Diagram could not be compiled."
            return f"\\begin{{doxtrprezbox}}[doxtrPrezWarning]{{Diagram}}\\textit{{{escape_tex(warn)}}}\\end{{doxtrprezbox}}"

        asset_src = board.pdf_path or board.asset_path
        if not asset_src or not Path(asset_src).is_file():
            return "\\textit{[Diagram unavailable]}"

        rel_asset = self.copy_asset(Path(asset_src))
        focus = str(
            (step.get("focus") if step is not None else "") or dnode.get("focus") or ""
        ).strip()
        trim_opt = ""
        if focus and board.svg_text:
            trim_opt = _compute_pdf_trim_option(board.svg_text, focus, Path(asset_src))
        elif focus:
            pct = parse_percent_rect(focus)
            if pct is not None:
                bw, bh = _asset_dimensions_bp(Path(asset_src), "")
                fx, fy, fw, fh = pct
                l_bp = max(0.0, min(0.85, fx)) * bw
                t_bp = max(0.0, min(0.85, fy)) * bh
                r_bp = max(0.0, min(0.85, 1.0 - (fx + fw))) * bw
                b_bp = max(0.0, min(0.85, 1.0 - (fy + fh))) * bh
                trim_opt = f"trim={l_bp:.1f}bp {b_bp:.1f}bp {r_bp:.1f}bp {t_bp:.1f}bp, clip"

        inc_opts = (
            f"{trim_opt},width=0.92\\linewidth,height=0.62\\textheight,keepaspectratio"
            if trim_opt
            else "width=0.92\\linewidth,height=0.62\\textheight,keepaspectratio"
        )
        caption = str(
            (step.get("caption") if step is not None else "") or dnode.get("caption") or ""
        ).strip()
        cap_tex = (
            f"\\\\[4pt]{{\\small\\textcolor{{doxtrPrezMuted}}{{{escape_tex(caption)}}}}}"
            if caption
            else ""
        )
        return f"\\begin{{center}}\n\\includegraphics[{inc_opts}]{{{rel_asset}}}{cap_tex}\n\\end{{center}}"


def _asset_dimensions_bp(asset_path: Path, svg_text: str) -> tuple[float, float]:
    """Return ``(width_bp, height_bp)`` of *asset_path* for LaTeX ``trim=`` points."""
    if asset_path.suffix.lower() == ".pdf":
        try:
            from pypdf import PdfReader

            page = PdfReader(str(asset_path)).pages[0]
            return (float(page.mediabox.width), float(page.mediabox.height))
        except Exception:
            pass
    elif asset_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        try:
            from PIL import Image

            with Image.open(asset_path) as im:
                dpi = im.info.get("dpi", (72, 72))
                dpi_x = float(dpi[0] or 72)
                dpi_y = float(dpi[1] or 72)
                return (im.width * 72.0 / dpi_x, im.height * 72.0 / dpi_y)
        except Exception:
            pass
    _vx, _vy, vw, vh = parse_svg_viewbox(svg_text)
    return (vw * 0.75, vh * 0.75)


def _compute_pdf_trim_option(svg_text: str, focus: str, asset_path: Path) -> str:
    """Compute LaTeX ``trim=Lbp Bbp Rpb Tbp, clip`` from SVG focus bbox."""
    vb_x, vb_y, vb_w, vb_h = parse_svg_viewbox(svg_text)
    pct = parse_percent_rect(focus)
    if pct is not None:
        fx, fy, fw, fh = pct
    else:
        found = find_svg_target_bbox(svg_text, focus)
        if found is None:
            return ""
        tx, ty, tw, th = found
        pad_x = tw * 0.12
        pad_y = th * 0.12
        fx = max(0.0, (tx - pad_x - vb_x) / vb_w)
        fy = max(0.0, (ty - pad_y - vb_y) / vb_h)
        fw = min(1.0 - fx, (tw + 2 * pad_x) / vb_w)
        fh = min(1.0 - fy, (th + 2 * pad_y) / vb_h)

    box_w, box_h = _asset_dimensions_bp(asset_path, svg_text)
    left_bp = max(0.0, min(0.85, fx)) * box_w
    top_bp = max(0.0, min(0.85, fy)) * box_h
    right_bp = max(0.0, min(0.85, 1.0 - (fx + fw))) * box_w
    bottom_bp = max(0.0, min(0.85, 1.0 - (fy + fh))) * box_h
    return f"trim={left_bp:.1f}bp {bottom_bp:.1f}bp {right_bp:.1f}bp {top_bp:.1f}bp, clip"


def _enclosing_slide(node: nodes.Node) -> prez_slide_node | None:
    cur = node.parent
    while cur is not None:
        if isinstance(cur, prez_slide_node):
            return cur
        cur = cur.parent
    return None


def _deck_cache_hash(deck: prez_deck_node, theme_ctx: PrezThemeContext, config: Any) -> str:
    slides_summary = [
        {
            "title": s.get("title", ""),
            "layout": s.get("layout", "default"),
            "trans": s.get("transition"),
            "speed": s.get("transition_speed"),
            "bg_col": s.get("background_color"),
            "bg_img": s.get("background_image"),
            "text": s.astext(),
        }
        for s in deck.findall(prez_slide_node)
    ]
    payload = {
        "deck_id": deck.get("deck_id", ""),
        "title": deck.get("title", ""),
        "aspect": deck.get("aspect_ratio", "16:9"),
        "trans": deck.get("transition"),
        "global_trans": getattr(config, "doxtr_prez_transition", "slide"),
        "pdf_trans": getattr(config, "doxtr_prez_pdf_transitions", True),
        "brand": theme_ctx.brand_name,
        "layout": theme_ctx.layout_family,
        "is_dark": theme_ctx.is_dark,
        "primary": theme_ctx.active_palette.get("primary"),
        "page": theme_ctx.active_palette.get("page"),
        "slides": slides_summary,
    }
    return hashlib.sha256(repr(payload).encode("utf-8")).hexdigest()[:20]


def compile_deck_to_beamer(
    deck: prez_deck_node,
    *,
    builder: Any,
    config: Any,
    theme_ctx: PrezThemeContext,
    compile_pdf: bool = True,
) -> CompiledBeamerDeck:
    """Render Beamer ``.sty`` + ``.tex`` and compile PDF via ``lualatex`` (cached)."""
    deck_id = str(deck.get("deck_id", "presentation"))
    title = str(deck.get("title", "") or "Presentation")
    doctreedir = Path(getattr(builder, "doctreedir", Path.cwd() / "_build" / ".doctrees"))
    cache_hash = _deck_cache_hash(deck, theme_ctx, config)
    work_dir = doctreedir / "doxtr-prez-beamer" / f"{deck_id}-{cache_hash}"
    work_dir.mkdir(parents=True, exist_ok=True)

    sty_path = work_dir / "beamerthemedoxtr.sty"
    tex_path = work_dir / f"{deck_id}.tex"
    pdf_path = work_dir / f"{deck_id}.pdf"

    # Copy bundled theme + extra font files into work_dir so LuaLaTeX Path=./ finds them.
    for font_file in theme_ctx.fonts.font_files:
        fp = Path(font_file)
        if fp.is_file() and not (work_dir / fp.name).exists():
            shutil.copyfile(fp, work_dir / fp.name)
    copy_extra_font_files(theme_ctx.fonts.extra_fonts, work_dir)

    pal = theme_ctx.active_palette
    sty_colors = {
        k: hex_to_rgb_str(pal.get(k, "#18181B"))
        for k in (
            "page",
            "surface",
            "surface_alt",
            "text",
            "text_muted",
            "primary",
            "on_primary",
            "secondary",
            "on_secondary",
            "accent",
            "info",
            "success",
            "warning",
            "danger",
            "border",
            "link",
            "code_bg",
            "code_fg",
        )
    }

    jinja_env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        block_start_string="<%",
        block_end_string="%>",
        variable_start_string="<<",
        variable_end_string=">>",
        comment_start_string="<#",
        comment_end_string="#>",
        autoescape=False,
    )
    sty_tpl = jinja_env.get_template("beamerthemedoxtr.sty.j2")
    sty_text = sty_tpl.render(
        brand_name=theme_ctx.brand_name,
        brand_label=theme_ctx.brand_name,
        layout_family=theme_ctx.layout_family,
        colors=sty_colors,
        fonts=theme_ctx.fonts,
        font_features_tex=theme_ctx.fonts.font_features_tex,
    )
    sty_path.write_text(sty_text, encoding="utf-8")

    ctx = _BeamerContext(work_dir=work_dir, builder=builder, config=config, theme_ctx=theme_ctx)
    use_pdf_trans = bool(getattr(config, "doxtr_prez_pdf_transitions", True))

    frames: list[CompiledBeamerFrame] = []
    slide_notes: list[str] = []
    slide_titles: list[str] = []

    for slide, _idx in flatten_slides(deck):
        ctx.uses_fragile = False
        s_title = str(slide.get("title", "") or "")
        s_layout = str(slide.get("layout", "default") or "default")
        plain = s_layout in {"title", "blank"}

        eff_trans = resolve_transition(
            getattr(config, "doxtr_prez_transition", "slide"),
            deck.get("transition"),
            slide.get("transition"),
        )
        eff_speed = resolve_speed(
            getattr(config, "doxtr_prez_transition_speed", "default"),
            deck.get("transition_speed"),
            slide.get("transition_speed"),
        )
        trans_cmd = transition_to_beamer(eff_trans, eff_speed) if use_pdf_trans else ""

        bg_rgb = ""
        if slide.get("background_color"):
            col_hex = resolve_prez_color(str(slide["background_color"]), theme_ctx)
            if col_hex and col_hex.startswith("#"):
                bg_rgb = hex_to_rgb_str(col_hex)

        bg_img_tex = ""
        if slide.get("background_image"):
            bg_p = resolve_local_path(
                str(slide["background_image"]),
                str(slide.get("docname", "index")),
                ctx.srcdir,
            )
            if bg_p.is_file():
                bg_img_tex = ctx.copy_asset(bg_p)

        notes_parts = [
            n.astext().strip() for n in non_slide_children(slide) if isinstance(n, prez_notes_node)
        ]
        note_plain = "\n\n".join(p for p in notes_parts if p)

        # Separate non-diagram content and zoomable diagram expansions (including nested columns/boxes).
        children = non_slide_children(slide)
        diagrams = [d for d in slide.findall(prez_diagram_node) if _enclosing_slide(d) is slide]
        zoom_steps: list[tuple[prez_diagram_node, prez_zoom_step_node]] = []
        for diag in diagrams:
            for child in diag.children:
                if isinstance(child, prez_zoom_step_node):
                    zoom_steps.append((diag, child))

        body_tex = ctx.render_children(children)
        if not body_tex.strip() and s_layout == "title":
            body_tex = f"\\vfill\\begin{{center}}{{\\Huge\\bfseries\\textcolor{{doxtrPrezPrimary}}{{{escape_tex(s_title or title)}}}}}\\end{{center}}\\vfill"
            s_title_display = ""
        else:
            s_title_display = "" if s_layout == "blank" else s_title

        frames.append(
            CompiledBeamerFrame(
                title_tex=escape_tex(s_title_display),
                subtitle_tex="",
                body_tex=body_tex,
                note_tex=escape_tex(note_plain),
                transition_cmd=trans_cmd,
                fragile=ctx.uses_fragile,
                plain=plain,
                bg_color_rgb=bg_rgb,
                bg_image_tex=bg_img_tex,
            )
        )
        slide_notes.append(note_plain)
        slide_titles.append(s_title)

        # Expand zoom-steps into crisp dedicated zoomed Beamer frames!
        for step_num, (diag, step) in enumerate(zoom_steps, start=1):
            step_body = ctx._render_diagram_body(diag, step=step)
            sub_lbl = str(step.get("board") or step.get("focus") or f"Zoom {step_num}")
            frames.append(
                CompiledBeamerFrame(
                    title_tex=escape_tex(s_title_display or title),
                    subtitle_tex=escape_tex(f"Zoom {step_num}: {sub_lbl}"),
                    body_tex=step_body,
                    note_tex=escape_tex(str(step.get("caption", "") or "")),
                    transition_cmd=transition_to_beamer("zoom", "fast") if use_pdf_trans else "",
                    fragile=False,
                    plain=plain,
                )
            )
            slide_notes.append(str(step.get("caption", "") or ""))
            slide_titles.append(f"{s_title} — {sub_lbl}".strip(" —"))

    if not frames:
        frames.append(
            CompiledBeamerFrame(
                title_tex=escape_tex(title),
                subtitle_tex="",
                body_tex="\\textit{(Empty presentation)}",
            )
        )
        slide_notes.append("")
        slide_titles.append(title)

    aspect = str(deck.get("aspect_ratio", "16:9") or "16:9")
    if aspect not in VALID_ASPECT_RATIOS:
        aspect = "16:9"
    aspect_code = _ASPECT_CODES[aspect]

    deck_tpl = jinja_env.get_template("deck.tex.j2")
    tex_content = deck_tpl.render(
        aspect_code=aspect_code,
        title_tex=escape_tex(title),
        subtitle_tex=escape_tex(str(deck.get("subtitle", "") or "")),
        author_tex=escape_tex(str(deck.get("author", "") or "")),
        frames=frames,
    )
    tex_path.write_text(tex_content, encoding="utf-8")

    result = CompiledBeamerDeck(
        deck_id=deck_id,
        title=title,
        tex_path=tex_path,
        sty_path=sty_path,
        pdf_path=pdf_path if pdf_path.exists() else None,
        slide_notes=slide_notes,
        slide_titles=slide_titles,
    )

    if not compile_pdf:
        return result

    lualatex_bin = str(getattr(config, "doxtr_prez_lualatex_binary", "lualatex") or "lualatex")
    if shutil.which(lualatex_bin) is None:
        result.error = f"LuaLaTeX binary {lualatex_bin!r} not found in PATH."
        return result

    if pdf_path.exists() and pdf_path.stat().st_mtime >= tex_path.stat().st_mtime:
        result.compiled = True
        result.pdf_path = pdf_path
        result.page_count = count_pdf_pages(pdf_path)
        return result

    env = os.environ.copy()
    for _pass in range(2):
        proc = subprocess.run(
            [lualatex_bin, "-interaction=nonstopmode", "-halt-on-error", tex_path.name],
            cwd=str(work_dir),
            env=env,
            capture_output=True,
            timeout=120,
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            log_file = work_dir / f"{deck_id}.log"
            tail = (
                log_file.read_text(encoding="utf-8", errors="replace")[-1200:]
                if log_file.is_file()
                else proc.stdout.decode("utf-8", errors="replace")[-800:]
            )
            result.error = f"LuaLaTeX failed (rc={proc.returncode}): {tail}"
            return result

    if pdf_path.is_file():
        result.compiled = True
        result.pdf_path = pdf_path
        result.page_count = count_pdf_pages(pdf_path)
    return result
