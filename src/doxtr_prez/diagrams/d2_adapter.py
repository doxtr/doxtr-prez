"""D2 multi-board diagram compiler integrating with ``doxtr-d2`` and ``d2`` CLI."""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from doxtr_prez.diagrams.models import DiagramBoard, DiagramBundle
from doxtr_prez.theme_bridge import PrezThemeContext, is_dual_theme_html


def _d2_vars_block(palette: dict[str, str], theme_id: int) -> str:
    """Build a standalone ``vars.d2-config`` prefix when ``doxtr_d2`` is absent."""
    b1 = palette.get("primary", "#2A1F4D")
    b2 = palette.get("accent", "#6E3EC4")
    b6 = palette.get("surface", "#F8FAFC")
    n1 = palette.get("text", "#18181B")
    n2 = palette.get("text_muted", "#52525B")
    aa2 = palette.get("secondary", "#E07A35")
    aa5 = palette.get("surface_alt", "#EEF2F7")
    return (
        "vars: {\n"
        "  d2-config: {\n"
        f"    theme-id: {theme_id}\n"
        "    theme-overrides: {\n"
        f'      N1: "{n1}"\n'
        f'      N2: "{n2}"\n'
        '      N7: "transparent"\n'
        f'      B1: "{b1}"\n'
        f'      B2: "{b2}"\n'
        f'      B6: "{b6}"\n'
        f'      AA2: "{aa2}"\n'
        f'      AA5: "{aa5}"\n'
        "    }\n"
        "  }\n"
        "}\n"
    )


def _adapt_d2_svg_for_prez(svg_text: str) -> str:
    """Ensure D2 interactive dark-mode selectors also target ``.doxtr-prez-diagram-stage``."""
    if ".doxtr-d2-stage" in svg_text:
        svg_text = re.sub(
            r'html\[data-color-scheme="dark"\]\s+\.doxtr-d2-stage\b',
            'html[data-color-scheme="dark"] .doxtr-d2-stage, [data-prez-scheme="dark"] .doxtr-d2-stage',
            svg_text,
        )
    svg_text = svg_text.replace("data-d2-board=", "data-prez-board=")
    return svg_text


def _run_d2_cli(
    script_bytes: bytes,
    out_path: Path,
    *,
    binary: str = "d2",
    layout: str | None = None,
    theme_id: int | None = None,
    sketch: bool = False,
    target: str | None = None,
    salt: str | None = None,
    no_xml_tag: bool = True,
    cwd: str | None = None,
    timeout: int = 120,
) -> Path:
    cmd: list[str] = [binary]
    if layout:
        cmd.extend(["--layout", layout])
    if theme_id is not None:
        cmd.extend(["--theme", str(theme_id)])
    if sketch:
        cmd.append("--sketch")
    if target is not None:
        cmd.extend(["--target", target])
    if salt:
        cmd.extend(["--salt", salt])
    if no_xml_tag and out_path.suffix.lower() == ".svg":
        cmd.append("--no-xml-tag")
    cmd.extend(["-", str(out_path)])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        cmd,
        input=script_bytes,
        cwd=cwd or None,
        capture_output=True,
        timeout=timeout + 10,
        shell=False,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"d2 exited with {proc.returncode}: {err}")
    return out_path


def _read_d2_source(
    source_path: Path | None,
    inline_code: str,
) -> tuple[str, str | None]:
    if source_path is not None:
        return source_path.read_text(encoding="utf-8"), str(source_path.parent)
    return inline_code, None


def compile_d2_diagram(
    *,
    diagram_key: str,
    source_path: Path | None,
    inline_code: str,
    node_attrs: dict[str, Any],
    builder: Any,
    config: Any,
    theme_ctx: PrezThemeContext,
    cache_dir: Path,
    target_format: str,
) -> DiagramBundle:
    """Compile a D2 diagram (single or multi-board) into HTML/EPUB SVGs or Beamer PDFs."""
    bundle = DiagramBundle(diagram_key=diagram_key, source_format="d2")
    raw_script, cwd = _read_d2_source(source_path, inline_code)
    if not cwd:
        cwd = str(getattr(builder, "srcdir", Path.cwd()))

    binary = str(getattr(config, "d2_binary", "d2") or "d2")
    if shutil.which(binary) is None:
        bundle.warnings.append(f"D2 binary {binary!r} not found in PATH.")
        return bundle

    layout_opt = node_attrs.get("d2_layout") or getattr(config, "d2_layout", "dagre")
    sketch_opt = bool(node_attrs.get("d2_sketch", getattr(config, "d2_sketch", False)))
    theme_opt = node_attrs.get("d2_theme")
    dark_theme_opt = node_attrs.get("d2_dark_theme")
    salt = f"prez{diagram_key[:10]}"

    d2_opts: dict[str, Any] = {
        "layout": layout_opt,
        "sketch": sketch_opt,
        "pad": getattr(config, "d2_pad", 100),
    }
    if theme_opt is not None:
        d2_opts["theme"] = theme_opt
    if dark_theme_opt is not None:
        d2_opts["dark_theme"] = dark_theme_opt

    # Resolve board tree using doxtr_d2 if installed; otherwise single root board.
    ordered_boards_raw: list[Any] = []
    board_tree: Any = None
    try:
        from doxtr_d2 import boards as d2_boards
        from doxtr_d2 import darkmode as d2_darkmode
        from doxtr_d2 import interactive as d2_interactive
        from doxtr_d2 import render as d2_render

        has_doxtr_d2 = True
    except ImportError:
        d2_boards = None
        d2_darkmode = None
        d2_interactive = None
        d2_render = None
        has_doxtr_d2 = False

    if has_doxtr_d2:
        board_tree = d2_boards.parse_board_tree(raw_script, cwd=cwd)
        bfs_list = d2_boards.bfs_boards(board_tree)
        is_multiboard = len(bfs_list) > 1
    else:
        bfs_list = []
        is_multiboard = False

    diagram_cache = cache_dir / f"d2-{diagram_key[:16]}"
    diagram_cache.mkdir(parents=True, exist_ok=True)

    if target_format == "pdf":
        return _compile_d2_pdfs(
            bundle=bundle,
            raw_script=raw_script,
            cwd=cwd,
            binary=binary,
            d2_opts=d2_opts,
            theme_ctx=theme_ctx,
            config=config,
            builder=builder,
            node_attrs=node_attrs,
            diagram_cache=diagram_cache,
            has_doxtr_d2=has_doxtr_d2,
            d2_darkmode=d2_darkmode,
            d2_boards=d2_boards,
            d2_render=d2_render,
            board_tree=board_tree,
            bfs_list=bfs_list,
            salt=salt,
        )

    # SVG output (for HTML interactive viewer, EPUB, Confluence).
    if has_doxtr_d2 and is_multiboard:
        if target_format == "html":
            prefix, base_theme = d2_darkmode.build_interactive_html_injection(
                builder, config, d2_opts, transparent=True
            )
            d2_opts["theme"] = base_theme
            d2_opts["salt"] = salt
            final_script = (prefix + raw_script) if prefix else raw_script
            _ckey, rendered = d2_render.render_multiboard_backend(
                final_script.encode("utf-8"),
                "svg",
                d2_opts,
                str(diagram_cache),
                binary=binary,
                fonts=getattr(config, "d2_fonts", {}) or {},
                timeout=int(getattr(config, "d2_timeout", 120)),
                cwd=cwd,
            )
            ordered_boards_raw, board_files, initial_id = d2_boards.reconcile_rendered_dir(
                board_tree, rendered, "svg"
            )
            rel_to_id = {b.rel_path: b.board_id for b in ordered_boards_raw}
            labels = {b.board_id: b.label for b in ordered_boards_raw}
            bundle.default_board = initial_id

            for b in ordered_boards_raw:
                svg_txt = Path(board_files[b.board_id]).read_text(encoding="utf-8")
                svg_txt = d2_interactive.adapt_svg_dark_media(svg_txt)
                svg_txt = d2_interactive.rewrite_board_svg_links(
                    svg_txt, b.rel_path, rel_to_id, labels, redirect_external_blank=True
                )
                svg_txt = _adapt_d2_svg_for_prez(svg_txt)
                links_map: dict[str, str] = {}
                for child in getattr(b, "children", []):
                    links_map[child.board_id] = child.label
                board = DiagramBoard(
                    board_id=b.board_id,
                    label=b.label,
                    kind=b.kind,
                    parent_id=b.parent_id,
                    svg_text=svg_txt,
                    asset_path=board_files[b.board_id],
                    links=links_map,
                )
                bundle.boards.append(board)
                bundle.board_map[board.board_id] = board
                if getattr(b, "target", ""):
                    bundle.board_map[str(b.target)] = board
            if bundle.boards:
                bundle.raw_asset_path = bundle.boards[0].asset_path
            return bundle

        # Static multi-board SVG (EPUB / Confluence): emit concrete light and optional dark SVGs.
        dual = is_dual_theme_html(builder, config, theme_ctx)
        light_prefix, light_tid = d2_darkmode.build_injection(
            builder, config, d2_opts, force_dark=False, transparent=True
        )
        light_opts = {**d2_opts, "theme": light_tid, "salt": f"{salt}l"}
        _ckey_l, rendered_l = d2_render.render_multiboard_backend(
            ((light_prefix + raw_script) if light_prefix else raw_script).encode("utf-8"),
            "svg",
            light_opts,
            str(diagram_cache / "light"),
            binary=binary,
            fonts=getattr(config, "d2_fonts", {}) or {},
            timeout=int(getattr(config, "d2_timeout", 120)),
            cwd=cwd,
        )
        ordered_boards_raw, files_l, initial_id = d2_boards.reconcile_rendered_dir(
            board_tree, rendered_l, "svg"
        )
        files_d: dict[str, str] = {}
        if dual:
            dark_prefix, dark_tid = d2_darkmode.build_injection(
                builder, config, d2_opts, force_dark=True, transparent=True
            )
            dark_opts = {**d2_opts, "theme": dark_tid, "salt": f"{salt}d"}
            _ckey_d, rendered_d = d2_render.render_multiboard_backend(
                ((dark_prefix + raw_script) if dark_prefix else raw_script).encode("utf-8"),
                "svg",
                dark_opts,
                str(diagram_cache / "dark"),
                binary=binary,
                fonts=getattr(config, "d2_fonts", {}) or {},
                timeout=int(getattr(config, "d2_timeout", 120)),
                cwd=cwd,
            )
            _, files_d, _ = d2_boards.reconcile_rendered_dir(board_tree, rendered_d, "svg")

        bundle.default_board = initial_id
        for b in ordered_boards_raw:
            l_path = files_l.get(b.board_id)
            d_path = files_d.get(b.board_id)
            svg_txt = Path(l_path).read_text(encoding="utf-8") if l_path else ""
            board = DiagramBoard(
                board_id=b.board_id,
                label=b.label,
                kind=b.kind,
                parent_id=b.parent_id,
                svg_text=svg_txt,
                asset_path=l_path,
                dark_asset_path=d_path,
            )
            bundle.boards.append(board)
            bundle.board_map[board.board_id] = board
            if getattr(b, "target", ""):
                bundle.board_map[str(b.target)] = board
        if bundle.boards:
            bundle.raw_asset_path = bundle.boards[0].asset_path
            bundle.dark_asset_path = bundle.boards[0].dark_asset_path
        return bundle

    # Single-board D2 diagram (with or without doxtr_d2).
    if has_doxtr_d2:
        if target_format == "html":
            prefix, tid = d2_darkmode.build_interactive_html_injection(
                builder, config, d2_opts, transparent=True
            )
        else:
            prefix, tid = d2_darkmode.build_injection(
                builder, config, d2_opts, force_dark=theme_ctx.is_dark, transparent=True
            )
        final_script = (prefix + raw_script) if prefix else raw_script
    else:
        tid = int(theme_opt if theme_opt is not None else (200 if theme_ctx.is_dark else 0))
        final_script = _d2_vars_block(theme_ctx.active_palette, tid) + raw_script

    out_svg = diagram_cache / f"root-{theme_ctx.is_dark}.svg"
    if not out_svg.exists():
        _run_d2_cli(
            final_script.encode("utf-8"),
            out_svg,
            binary=binary,
            layout=layout_opt,
            theme_id=tid,
            sketch=sketch_opt,
            target="",
            salt=salt,
            cwd=cwd,
        )
    svg_txt = out_svg.read_text(encoding="utf-8")
    if has_doxtr_d2 and target_format == "html":
        svg_txt = _adapt_d2_svg_for_prez(d2_interactive.adapt_svg_dark_media(svg_txt))

    dark_svg_path: str | None = None
    if target_format != "html" and is_dual_theme_html(builder, config, theme_ctx):
        dark_out = diagram_cache / "root-dark.svg"
        if not dark_out.exists():
            if has_doxtr_d2:
                dp, dtid = d2_darkmode.build_injection(
                    builder, config, d2_opts, force_dark=True, transparent=True
                )
                dscript = (dp + raw_script) if dp else raw_script
            else:
                dtid = int(dark_theme_opt if dark_theme_opt is not None else 200)
                dscript = _d2_vars_block(theme_ctx.dark_palette, dtid) + raw_script
            _run_d2_cli(
                dscript.encode("utf-8"),
                dark_out,
                binary=binary,
                layout=layout_opt,
                theme_id=dtid,
                sketch=sketch_opt,
                target="",
                salt=f"{salt}d",
                cwd=cwd,
            )
        dark_svg_path = str(dark_out)

    board = DiagramBoard(
        board_id="root",
        label="Overview",
        kind="root",
        svg_text=svg_txt,
        asset_path=str(out_svg),
        dark_asset_path=dark_svg_path,
    )
    bundle.default_board = "root"
    bundle.boards.append(board)
    bundle.board_map["root"] = board
    bundle.raw_asset_path = str(out_svg)
    bundle.dark_asset_path = dark_svg_path
    return bundle


def _compile_d2_pdfs(
    *,
    bundle: DiagramBundle,
    raw_script: str,
    cwd: str,
    binary: str,
    d2_opts: dict[str, Any],
    theme_ctx: PrezThemeContext,
    config: Any,
    builder: Any,
    node_attrs: dict[str, Any],
    diagram_cache: Path,
    has_doxtr_d2: bool,
    d2_darkmode: Any,
    d2_boards: Any,
    d2_render: Any,
    board_tree: Any,
    bfs_list: list[Any],
    salt: str,
) -> DiagramBundle:
    """Compile D2 boards directly to vector PDF (plus SVG metadata for focus bbox cropping)."""
    if has_doxtr_d2:
        prefix, tid = d2_darkmode.build_injection(
            builder, config, d2_opts, force_dark=theme_ctx.is_dark, transparent=True
        )
        final_script = (prefix + raw_script) if prefix else raw_script
    else:
        tid = int(node_attrs.get("d2_theme") or (200 if theme_ctx.is_dark else 0))
        final_script = _d2_vars_block(theme_ctx.active_palette, tid) + raw_script

    layout_opt = d2_opts.get("layout")
    sketch_opt = bool(d2_opts.get("sketch", False))
    mode_tag = "dark" if theme_ctx.is_dark else "light"

    if len(bfs_list) <= 1:
        pdf_path = diagram_cache / f"root-{mode_tag}.pdf"
        svg_path = diagram_cache / f"root-{mode_tag}.svg"
        if not pdf_path.exists():
            _run_d2_cli(
                final_script.encode("utf-8"),
                pdf_path,
                binary=binary,
                layout=layout_opt,
                theme_id=tid,
                sketch=sketch_opt,
                target="",
                salt=salt,
                cwd=cwd,
            )
        if not svg_path.exists():
            _run_d2_cli(
                final_script.encode("utf-8"),
                svg_path,
                binary=binary,
                layout=layout_opt,
                theme_id=tid,
                sketch=sketch_opt,
                target="",
                salt=salt,
                cwd=cwd,
            )
        board = DiagramBoard(
            board_id="root",
            label="Overview",
            kind="root",
            svg_text=svg_path.read_text(encoding="utf-8"),
            asset_path=str(svg_path),
            pdf_path=str(pdf_path),
        )
        bundle.default_board = "root"
        bundle.boards = [board]
        bundle.board_map = {"root": board}
        bundle.pdf_path = str(pdf_path)
        return bundle

    # Multi-board PDF: compile ONE multipage PDF (--target=*) so internal links resolve cleanly,
    # map DFS pages -> BFS boards, and split into individual per-board PDFs with pypdf.
    multipage_pdf = diagram_cache / f"multipage-{mode_tag}.pdf"
    if not multipage_pdf.exists():
        _run_d2_cli(
            final_script.encode("utf-8"),
            multipage_pdf,
            binary=binary,
            layout=layout_opt,
            theme_id=tid,
            sketch=sketch_opt,
            target="*",
            salt=salt,
            cwd=cwd,
        )

    svg_opts = {**d2_opts, "theme": tid, "salt": f"{salt}p"}
    _ckey, rendered_svgs = d2_render.render_multiboard_backend(
        final_script.encode("utf-8"),
        "svg",
        svg_opts,
        str(diagram_cache / f"svg-{mode_tag}"),
        binary=binary,
        fonts=getattr(config, "d2_fonts", {}) or {},
        timeout=int(getattr(config, "d2_timeout", 120)),
        cwd=cwd,
    )
    _ordered, svg_files, initial_id = d2_boards.reconcile_rendered_dir(
        board_tree, rendered_svgs, "svg"
    )
    page_pairs = d2_boards.map_pdf_pages_bfs(board_tree, str(multipage_pdf))

    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(str(multipage_pdf))
    bundle.default_board = initial_id

    for b, page_num in page_pairs:
        safe_id = hashlib.md5(b.board_id.encode("utf-8"), usedforsecurity=False).hexdigest()[:10]
        board_pdf = diagram_cache / f"board-{safe_id}-{mode_tag}.pdf"
        if not board_pdf.exists() and 1 <= page_num <= len(reader.pages):
            writer = PdfWriter()
            writer.add_page(reader.pages[page_num - 1])
            with board_pdf.open("wb") as fh:
                writer.write(fh)

        svg_file = svg_files.get(b.board_id)
        svg_txt = Path(svg_file).read_text(encoding="utf-8") if svg_file else ""
        board = DiagramBoard(
            board_id=b.board_id,
            label=b.label,
            kind=b.kind,
            parent_id=b.parent_id,
            svg_text=svg_txt,
            asset_path=svg_file,
            pdf_path=str(board_pdf) if board_pdf.exists() else str(multipage_pdf),
        )
        bundle.boards.append(board)
        bundle.board_map[board.board_id] = board
        if getattr(b, "target", ""):
            bundle.board_map[str(b.target)] = board

    if bundle.boards:
        bundle.pdf_path = bundle.boards[0].pdf_path
    return bundle
