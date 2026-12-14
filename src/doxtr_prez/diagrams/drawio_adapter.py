"""draw.io diagram XML page/layer enumeration and headless Electron export adapter."""

from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from doxtr_prez.diagrams.models import DiagramBoard, DiagramBundle
from doxtr_prez.theme_bridge import PrezThemeContext, is_dual_theme_html


@dataclass
class DrawIOPageInfo:
    """Metadata for one ``<diagram>`` page inside a ``.drawio`` file."""

    index: int
    page_id: str
    name: str
    layers: list[tuple[int, str]]  # [(0-based idx, layer label), ...]


def inspect_drawio_file(drawio_path: Path) -> list[DrawIOPageInfo]:
    """Parse a ``.drawio`` file's pages and layers without spawning draw.io."""
    tree = ET.parse(drawio_path)
    root = tree.getroot()
    pages: list[DrawIOPageInfo] = []
    idx = 0
    for elem in root:
        if elem.tag != "diagram":
            continue
        page_id = elem.attrib.get("id", f"page-{idx}")
        page_name = elem.attrib.get("name", f"Page {idx + 1}")
        layers: list[tuple[int, str]] = []
        layer_idx = 0
        for cell in elem.iter("mxCell"):
            if cell.attrib.get("parent") == "0":
                label = cell.attrib.get("value") or (
                    "Background" if layer_idx == 0 else f"Layer {layer_idx}"
                )
                layers.append((layer_idx, label))
                layer_idx += 1
        pages.append(DrawIOPageInfo(index=idx, page_id=page_id, name=page_name, layers=layers))
        idx += 1
    return pages


def find_drawio_binary(config: Any = None) -> str | None:
    """Locate the draw.io desktop binary."""
    explicit = getattr(config, "drawio_binary_path", None) if config is not None else None
    if explicit:
        return str(explicit)
    for name in ("drawio", "draw.io"):
        found = shutil.which(name)
        if found:
            return found
    for fixed in ("/opt/drawio/drawio", "/opt/draw.io/drawio"):
        if Path(fixed).is_file():
            return fixed
    return None


def _resolve_layer_indices(layer_spec: str, page: DrawIOPageInfo | None) -> str:
    """Convert comma-separated layer indices or names into 0-based index CSV for ``--layers``."""
    raw = layer_spec.strip()
    if not raw:
        return ""
    tokens = [t.strip() for t in raw.split(",") if t.strip()]
    if all(t.isdigit() for t in tokens):
        return ",".join(tokens)
    if page is None:
        return raw
    name_to_idx = {label.lower(): str(idx) for idx, label in page.layers}
    resolved: list[str] = []
    for tok in tokens:
        if tok.isdigit():
            resolved.append(tok)
        elif tok.lower() in name_to_idx:
            resolved.append(name_to_idx[tok.lower()])
    return ",".join(resolved)


def _has_live_display(display: str | None) -> bool:
    if not display or not display.startswith(":"):
        return False
    disp_num = display[1:].split(".", 1)[0]
    return disp_num.isdigit() and Path(f"/tmp/.X11-unix/X{disp_num}").exists()


def _run_drawio_export(
    binary: str,
    src_path: Path,
    dest_path: Path,
    *,
    page_index_zero_based: int,
    fmt: str,
    theme: str | None = None,
    layers_csv: str = "",
) -> None:
    import tempfile

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        binary,
        "--export",
        "--crop",
        "--page-index",
        str(page_index_zero_based + 1),
        "--transparent",
    ]
    if theme in {"light", "dark"}:
        args.extend(["--theme", theme])
    if layers_csv:
        args.extend(["--layers", layers_csv])
    args.extend(
        [
            "--format",
            fmt,
            "--output",
            str(dest_path),
            str(src_path),
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--disable-software-rasterizer",
            "--disable-features=DefaultPassthroughCommandDecoder",
            "--no-sandbox",
        ]
    )

    env = os.environ.copy()
    env.pop("ELECTRON_RUN_AS_NODE", None)
    xvfb_proc: subprocess.Popen[bytes] | None = None

    try:
        if (
            platform.system() == "Linux"
            and not _has_live_display(env.get("DISPLAY"))
            and shutil.which("Xvfb")
        ):
            with tempfile.TemporaryFile() as fd_file:
                fd = fd_file.fileno()
                xvfb_proc = subprocess.Popen(
                    ["Xvfb", "-displayfd", str(fd), "-screen", "0", "1280x768x16"],
                    pass_fds=(fd,),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                deadline = time.monotonic() + 3.0
                disp_num = ""
                while time.monotonic() < deadline:
                    fd_file.seek(0)
                    raw = fd_file.read().decode("ascii", errors="ignore").strip()
                    if raw:
                        disp_num = raw.splitlines()[0].strip()
                        break
                    time.sleep(0.05)
                if disp_num:
                    env["DISPLAY"] = f":{disp_num}"

        proc = subprocess.run(
            args,
            env=env,
            capture_output=True,
            timeout=90,
            shell=False,
            check=False,
        )
        if proc.returncode != 0 or not dest_path.exists():
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"drawio export failed ({proc.returncode}): {err}")
    finally:
        if xvfb_proc is not None:
            xvfb_proc.terminate()
            try:
                xvfb_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                xvfb_proc.kill()
        _ = socket  # keep clean reference


def compile_drawio_diagram(
    *,
    diagram_key: str,
    source_path: Path | None,
    node_attrs: dict[str, Any],
    builder: Any,
    config: Any,
    theme_ctx: PrezThemeContext,
    cache_dir: Path,
    target_format: str,
) -> DiagramBundle:
    """Compile a ``.drawio`` diagram (pages & layer subsets) into SVG or PDF boards."""
    bundle = DiagramBundle(diagram_key=diagram_key, source_format="drawio")
    if source_path is None or not source_path.is_file():
        bundle.warnings.append("draw.io diagram requires an existing .drawio file.")
        return bundle

    binary = find_drawio_binary(config)
    if not binary:
        bundle.warnings.append("draw.io executable not found in PATH or /opt/drawio/drawio.")
        return bundle

    pages = inspect_drawio_file(source_path)
    if not pages:
        pages = [DrawIOPageInfo(index=0, page_id="page-0", name="Page 1", layers=[])]

    requested_page = str(node_attrs.get("page", "") or "").strip()
    requested_layers = str(node_attrs.get("layers", "") or "").strip()

    # Determine which pages to compile (selected page, zoom-step pages, or first page).
    selected_idx = 0
    if requested_page:
        if requested_page.isdigit():
            selected_idx = min(max(int(requested_page), 0), len(pages) - 1)
        else:
            for p in pages:
                if p.name.lower() == requested_page.lower() or p.page_id == requested_page:
                    selected_idx = p.index
                    break

    diag_cache = cache_dir / f"drawio-{diagram_key[:16]}"
    diag_cache.mkdir(parents=True, exist_ok=True)
    mode_tag = "dark" if theme_ctx.is_dark else "light"
    dual = target_format != "pdf" and is_dual_theme_html(builder, config, theme_ctx)

    bundle.default_board = f"page-{selected_idx}"
    for p in pages:
        board_id = f"page-{p.index}"
        layers_csv = (
            _resolve_layer_indices(requested_layers, p)
            if p.index == selected_idx and requested_layers
            else ""
        )
        suffix = f"-l{layers_csv.replace(',', '_')}" if layers_csv else ""

        if target_format == "pdf":
            pdf_out = diag_cache / f"{board_id}{suffix}-{mode_tag}.pdf"
            svg_out = diag_cache / f"{board_id}{suffix}-{mode_tag}.svg"
            if not pdf_out.exists():
                _run_drawio_export(
                    binary,
                    source_path,
                    pdf_out,
                    page_index_zero_based=p.index,
                    fmt="pdf",
                    theme=mode_tag,
                    layers_csv=layers_csv,
                )
            if not svg_out.exists():
                _run_drawio_export(
                    binary,
                    source_path,
                    svg_out,
                    page_index_zero_based=p.index,
                    fmt="svg",
                    theme=mode_tag,
                    layers_csv=layers_csv,
                )
            board = DiagramBoard(
                board_id=board_id,
                label=p.name,
                kind="page",
                svg_text=svg_out.read_text(encoding="utf-8"),
                asset_path=str(svg_out),
                pdf_path=str(pdf_out),
            )
        else:
            svg_out = diag_cache / f"{board_id}{suffix}-{mode_tag}.svg"
            if not svg_out.exists():
                _run_drawio_export(
                    binary,
                    source_path,
                    svg_out,
                    page_index_zero_based=p.index,
                    fmt="svg",
                    theme=mode_tag,
                    layers_csv=layers_csv,
                )
            dark_svg_path: str | None = None
            if dual:
                dark_out = diag_cache / f"{board_id}{suffix}-dark.svg"
                if not dark_out.exists():
                    _run_drawio_export(
                        binary,
                        source_path,
                        dark_out,
                        page_index_zero_based=p.index,
                        fmt="svg",
                        theme="dark",
                        layers_csv=layers_csv,
                    )
                dark_svg_path = str(dark_out)
            board = DiagramBoard(
                board_id=board_id,
                label=p.name,
                kind="page",
                svg_text=svg_out.read_text(encoding="utf-8"),
                asset_path=str(svg_out),
                dark_asset_path=dark_svg_path,
            )

        bundle.boards.append(board)
        bundle.board_map[board_id] = board
        bundle.board_map[p.name] = board

    active_board = bundle.get_board(bundle.default_board)
    if active_board is not None:
        bundle.raw_asset_path = active_board.asset_path
        bundle.dark_asset_path = active_board.dark_asset_path
        bundle.pdf_path = active_board.pdf_path
    bundle.metadata["layers"] = {
        f"page-{p.index}": [{"index": i, "label": lbl} for i, lbl in p.layers] for p in pages
    }
    return bundle
