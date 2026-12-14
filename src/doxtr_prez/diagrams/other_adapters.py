"""Adapters for Mermaid, PlantUML, Graphviz, raw SVG, and raster diagram zoom."""

from __future__ import annotations

import glob
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from doxtr_prez.diagrams.models import DiagramBoard, DiagramBundle
from doxtr_prez.diagrams.svg_crop import apply_svg_layer_visibility, parse_svg_viewbox
from doxtr_prez.theme_bridge import PrezThemeContext, is_dual_theme_html


def _find_chromium_binary() -> str | None:
    for name in ("chromium", "chromium-browser", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    for pattern in ("/root/.cache/puppeteer/chrome/**/chrome", "/usr/bin/*chrom*"):
        matches = glob.glob(pattern, recursive=True)
        for cand in matches:
            if Path(cand).is_file():
                return cand
    return None


def convert_svg_to_pdf(svg_path: Path, pdf_path: Path) -> Path | None:
    """Convert a standalone SVG file into a vector PDF using available container tools."""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path.exists():
        return pdf_path

    if rsvg := shutil.which("rsvg-convert"):
        proc = subprocess.run(
            [rsvg, "-f", "pdf", "-o", str(pdf_path), str(svg_path)],
            capture_output=True,
            timeout=60,
            shell=False,
            check=False,
        )
        if proc.returncode == 0 and pdf_path.exists():
            return pdf_path

    if inkscape := shutil.which("inkscape"):
        proc = subprocess.run(
            [inkscape, str(svg_path), "--export-type=pdf", f"--export-filename={pdf_path}"],
            capture_output=True,
            timeout=60,
            shell=False,
            check=False,
        )
        if proc.returncode == 0 and pdf_path.exists():
            return pdf_path

    try:
        import cairosvg  # type: ignore[import-not-found]

        cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
        if pdf_path.exists():
            return pdf_path
    except ImportError:
        pass

    if chrome := _find_chromium_binary():
        svg_txt = svg_path.read_text(encoding="utf-8", errors="replace")
        _vx, _vy, vw, vh = parse_svg_viewbox(svg_txt)
        html_tmp = pdf_path.with_suffix(".html")
        html_tmp.write_text(
            f"""<!doctype html><html><head><style>
@page {{ size: {max(int(vw), 200)}px {max(int(vh), 150)}px; margin: 0; }}
html, body {{ margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; }}
svg {{ width: 100%; height: 100%; display: block; }}
</style></head><body>{svg_txt}</body></html>""",
            encoding="utf-8",
        )
        proc = subprocess.run(
            [
                chrome,
                "--headless",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-dev-shm-usage",
                "--print-to-pdf-no-header",
                f"--print-to-pdf={pdf_path}",
                html_tmp.as_uri(),
            ],
            capture_output=True,
            timeout=60,
            shell=False,
            check=False,
        )
        if proc.returncode == 0 and pdf_path.exists():
            return pdf_path

    return None


def _mermaid_theme_json(palette: dict[str, str], is_dark: bool) -> dict[str, Any]:
    return {
        "theme": "base",
        "themeVariables": {
            "darkMode": is_dark,
            "background": "transparent",
            "primaryColor": palette.get("surface_alt", "#EEF2F7"),
            "primaryTextColor": palette.get("text", "#18181B"),
            "primaryBorderColor": palette.get("primary", "#2A1F4D"),
            "lineColor": palette.get("primary", "#2A1F4D"),
            "secondaryColor": palette.get("surface", "#F8FAFC"),
            "tertiaryColor": palette.get("tint_info", "#EFF6FF"),
            "fontFamily": "sans-serif",
        },
    }


def compile_mermaid_diagram(
    *,
    diagram_key: str,
    source_path: Path | None,
    inline_code: str,
    builder: Any,
    config: Any,
    theme_ctx: PrezThemeContext,
    cache_dir: Path,
    target_format: str,
) -> DiagramBundle:
    """Compile a Mermaid diagram via ``mmdc`` into SVG and/or PDF."""
    bundle = DiagramBundle(diagram_key=diagram_key, source_format="mermaid")
    mmdc = shutil.which("mmdc")
    if not mmdc:
        bundle.warnings.append("Mermaid CLI (mmdc) not found in PATH.")
        return bundle

    src_text = source_path.read_text(encoding="utf-8") if source_path else inline_code
    diag_cache = cache_dir / f"mermaid-{diagram_key[:16]}"
    diag_cache.mkdir(parents=True, exist_ok=True)
    mmd_file = diag_cache / "diagram.mmd"
    mmd_file.write_text(src_text, encoding="utf-8")

    pup_cfg = diag_cache / "puppeteer.json"
    pup_cfg.write_text(json.dumps({"args": ["--no-sandbox", "--disable-setuid-sandbox"]}))

    def _run_mmdc(out_file: Path, palette: dict[str, str], is_dark: bool) -> None:
        if out_file.exists():
            return
        theme_cfg = diag_cache / f"theme-{'dark' if is_dark else 'light'}.json"
        theme_cfg.write_text(json.dumps(_mermaid_theme_json(palette, is_dark)), encoding="utf-8")
        proc = subprocess.run(
            [
                mmdc,
                "-i",
                str(mmd_file),
                "-o",
                str(out_file),
                "-b",
                "transparent",
                "-c",
                str(theme_cfg),
                "-p",
                str(pup_cfg),
            ],
            capture_output=True,
            timeout=60,
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip())

    mode_tag = "dark" if theme_ctx.is_dark else "light"
    svg_out = diag_cache / f"diagram-{mode_tag}.svg"
    _run_mmdc(svg_out, theme_ctx.active_palette, theme_ctx.is_dark)

    pdf_out: Path | None = None
    if target_format == "pdf":
        pdf_out = diag_cache / f"diagram-{mode_tag}.pdf"
        _run_mmdc(pdf_out, theme_ctx.active_palette, theme_ctx.is_dark)

    dark_svg: Path | None = None
    if target_format != "pdf" and is_dual_theme_html(builder, config, theme_ctx):
        dark_svg = diag_cache / "diagram-dark.svg"
        _run_mmdc(dark_svg, theme_ctx.dark_palette, True)

    board = DiagramBoard(
        board_id="root",
        label="Diagram",
        kind="root",
        svg_text=svg_out.read_text(encoding="utf-8"),
        asset_path=str(svg_out),
        dark_asset_path=str(dark_svg) if dark_svg else None,
        pdf_path=str(pdf_out) if pdf_out else None,
    )
    bundle.boards = [board]
    bundle.board_map = {"root": board}
    bundle.raw_asset_path = board.asset_path
    bundle.dark_asset_path = board.dark_asset_path
    bundle.pdf_path = board.pdf_path
    return bundle


def compile_graphviz_diagram(
    *,
    diagram_key: str,
    source_path: Path | None,
    inline_code: str,
    builder: Any,
    config: Any,
    theme_ctx: PrezThemeContext,
    cache_dir: Path,
    target_format: str,
) -> DiagramBundle:
    """Compile a Graphviz DOT diagram via ``dot`` into SVG and/or PDF."""
    bundle = DiagramBundle(diagram_key=diagram_key, source_format="graphviz")
    dot_bin = shutil.which("dot")
    if not dot_bin:
        bundle.warnings.append("Graphviz 'dot' binary not found in PATH.")
        return bundle

    raw_dot = source_path.read_text(encoding="utf-8") if source_path else inline_code
    diag_cache = cache_dir / f"dot-{diagram_key[:16]}"
    diag_cache.mkdir(parents=True, exist_ok=True)

    def _themed_dot(palette: dict[str, str]) -> bytes:
        fg = palette.get("text", "#18181B")
        border = palette.get("primary", "#2A1F4D")
        fill = palette.get("surface", "#F8FAFC")
        # Append safe default graph attributes only if user did not close cleanly?
        # Inject defaults right after opening '{'.
        idx = raw_dot.find("{")
        if idx != -1:
            inject = (
                f'\n  bgcolor="transparent";\n'
                f'  node [color="{border}", fontcolor="{fg}", fillcolor="{fill}", style="filled"];\n'
                f'  edge [color="{border}", fontcolor="{fg}"];\n'
            )
            return (raw_dot[: idx + 1] + inject + raw_dot[idx + 1 :]).encode("utf-8")
        return raw_dot.encode("utf-8")

    def _run_dot(fmt: str, out_path: Path, palette: dict[str, str]) -> None:
        if out_path.exists():
            return
        proc = subprocess.run(
            [dot_bin, f"-T{fmt}", "-o", str(out_path)],
            input=_themed_dot(palette),
            capture_output=True,
            timeout=60,
            shell=False,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip())

    mode_tag = "dark" if theme_ctx.is_dark else "light"
    svg_out = diag_cache / f"diagram-{mode_tag}.svg"
    _run_dot("svg", svg_out, theme_ctx.active_palette)

    pdf_out: Path | None = None
    if target_format == "pdf":
        pdf_out = diag_cache / f"diagram-{mode_tag}.pdf"
        _run_dot("pdf", pdf_out, theme_ctx.active_palette)

    dark_svg: Path | None = None
    if target_format != "pdf" and is_dual_theme_html(builder, config, theme_ctx):
        dark_svg = diag_cache / "diagram-dark.svg"
        _run_dot("svg", dark_svg, theme_ctx.dark_palette)

    board = DiagramBoard(
        board_id="root",
        label="Diagram",
        kind="root",
        svg_text=svg_out.read_text(encoding="utf-8"),
        asset_path=str(svg_out),
        dark_asset_path=str(dark_svg) if dark_svg else None,
        pdf_path=str(pdf_out) if pdf_out else None,
    )
    bundle.boards = [board]
    bundle.board_map = {"root": board}
    bundle.raw_asset_path = board.asset_path
    bundle.dark_asset_path = board.dark_asset_path
    bundle.pdf_path = board.pdf_path
    return bundle


def compile_plantuml_diagram(
    *,
    diagram_key: str,
    source_path: Path | None,
    inline_code: str,
    builder: Any,
    config: Any,
    theme_ctx: PrezThemeContext,
    cache_dir: Path,
    target_format: str,
) -> DiagramBundle:
    """Compile a PlantUML diagram into SVG (and SVG->PDF or PNG for Beamer)."""
    bundle = DiagramBundle(diagram_key=diagram_key, source_format="plantuml")
    jar = Path("/usr/share/plantuml/plantuml.jar")
    puml_bin = shutil.which("plantuml")
    if not jar.is_file() and not puml_bin:
        bundle.warnings.append("PlantUML binary/jar not found.")
        return bundle

    raw_src = source_path.read_text(encoding="utf-8") if source_path else inline_code
    diag_cache = cache_dir / f"puml-{diagram_key[:16]}"
    diag_cache.mkdir(parents=True, exist_ok=True)
    mode_tag = "dark" if theme_ctx.is_dark else "light"

    def _run_puml(fmt: str, palette: dict[str, str], tag: str) -> Path:
        out_path = diag_cache / f"diagram-{tag}.{fmt}"
        if out_path.exists():
            return out_path
        src_body = raw_src
        if "@startuml" in src_body:
            bg = "transparent"
            fg = palette.get("text", "#18181B")
            border = palette.get("primary", "#2A1F4D")
            fill = palette.get("surface", "#F8FAFC")
            skin = (
                f"\nskinparam backgroundColor {bg}\n"
                f"skinparam defaultFontColor {fg}\n"
                f"skinparam classBorderColor {border}\n"
                f"skinparam componentBorderColor {border}\n"
                f"skinparam componentBackgroundColor {fill}\n"
                f"skinparam noteBackgroundColor {fill}\n"
                f"skinparam arrowColor {border}\n"
            )
            src_body = src_body.replace("@startuml", f"@startuml{skin}", 1)
        cmd = (
            ["java", "-Djava.awt.headless=true", "-jar", str(jar)]
            if jar.is_file()
            else [str(puml_bin)]
        )
        cmd.extend([f"-t{fmt}", "-pipe"])
        proc = subprocess.run(
            cmd,
            input=src_body.encode("utf-8"),
            capture_output=True,
            timeout=60,
            shell=False,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip())
        out_path.write_bytes(proc.stdout)
        return out_path

    svg_out = _run_puml("svg", theme_ctx.active_palette, mode_tag)
    pdf_out: Path | None = None
    if target_format == "pdf":
        pdf_out = convert_svg_to_pdf(svg_out, diag_cache / f"diagram-{mode_tag}.pdf")
        if pdf_out is None:
            pdf_out = _run_puml("png", theme_ctx.active_palette, mode_tag)

    dark_svg: Path | None = None
    if target_format != "pdf" and is_dual_theme_html(builder, config, theme_ctx):
        dark_svg = _run_puml("svg", theme_ctx.dark_palette, "dark")

    board = DiagramBoard(
        board_id="root",
        label="Diagram",
        kind="root",
        svg_text=svg_out.read_text(encoding="utf-8"),
        asset_path=str(svg_out),
        dark_asset_path=str(dark_svg) if dark_svg else None,
        pdf_path=str(pdf_out) if pdf_out else None,
    )
    bundle.boards = [board]
    bundle.board_map = {"root": board}
    bundle.raw_asset_path = board.asset_path
    bundle.dark_asset_path = board.dark_asset_path
    bundle.pdf_path = board.pdf_path
    return bundle


def compile_svg_diagram(
    *,
    diagram_key: str,
    source_path: Path | None,
    inline_code: str,
    node_attrs: dict[str, Any],
    cache_dir: Path,
    target_format: str,
) -> DiagramBundle:
    """Process a raw SVG diagram (optional layer filtering + SVG-to-PDF conversion)."""
    bundle = DiagramBundle(diagram_key=diagram_key, source_format="svg")
    raw_svg = source_path.read_text(encoding="utf-8") if source_path else inline_code
    layers_opt = str(node_attrs.get("layers", "") or "").strip()
    if layers_opt:
        raw_svg = apply_svg_layer_visibility(raw_svg, layers_opt.split(","))

    diag_cache = cache_dir / f"svg-{diagram_key[:16]}"
    diag_cache.mkdir(parents=True, exist_ok=True)
    svg_out = diag_cache / "diagram.svg"
    svg_out.write_text(raw_svg, encoding="utf-8")

    pdf_out: Path | None = None
    if target_format == "pdf":
        pdf_out = convert_svg_to_pdf(svg_out, diag_cache / "diagram.pdf")

    board = DiagramBoard(
        board_id="root",
        label="SVG",
        kind="root",
        svg_text=raw_svg,
        asset_path=str(svg_out),
        pdf_path=str(pdf_out) if pdf_out else None,
    )
    bundle.boards = [board]
    bundle.board_map = {"root": board}
    bundle.raw_asset_path = str(svg_out)
    bundle.pdf_path = str(pdf_out) if pdf_out else None
    return bundle


def compile_raster_diagram(
    *,
    diagram_key: str,
    source_path: Path | None,
    cache_dir: Path,
) -> DiagramBundle:
    """Prepare a raster image for interactive camera ROI zoom."""
    bundle = DiagramBundle(diagram_key=diagram_key, source_format="raster")
    if source_path is None or not source_path.is_file():
        bundle.warnings.append("Raster diagram requires an existing image file.")
        return bundle

    board = DiagramBoard(
        board_id="root",
        label=source_path.stem,
        kind="root",
        asset_path=str(source_path),
        pdf_path=str(source_path),
    )
    bundle.boards = [board]
    bundle.board_map = {"root": board}
    bundle.raw_asset_path = str(source_path)
    bundle.pdf_path = str(source_path)
    return bundle
