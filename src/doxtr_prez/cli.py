"""Command-line interface for ``doxtr-prez`` (``export-pdf`` and ``list``)."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

import click
from rich.console import Console
from rich.table import Table

console = Console()


def _prepare_sphinx_project(
    source: Path,
    tmp_root: Path,
    *,
    theme: str | None = None,
    dark: bool = False,
    aspect_ratio: str | None = None,
    transitions: bool = True,
    deck_id: str | None = None,
    tex_only: bool = False,
) -> tuple[Path, Path, dict[str, Any]]:
    """Return ``(srcdir, confdir, confoverrides)`` for either a project dir or single ``.rst``."""
    overrides: dict[str, Any] = {
        "doxtr_prez_pdf_transitions": transitions,
        "_doxtr_prez_tex_only": tex_only,
    }
    if aspect_ratio:
        overrides["doxtr_prez_aspect_ratio"] = aspect_ratio
    if deck_id:
        overrides["_doxtr_prez_filter_deck_id"] = deck_id
    if dark:
        overrides["doxtr_color_scheme"] = "dark"
        overrides["doxtr_dark_mode"] = True

    if source.is_dir():
        conf_candidate = source / "conf.py"
        if conf_candidate.is_file():
            return source, source, overrides
        src_sub = source / "source"
        if (src_sub / "conf.py").is_file():
            return src_sub, src_sub, overrides
        raise click.ClickException(f"No conf.py found under directory {source}")

    if not source.is_file():
        raise click.ClickException(f"Source path not found: {source}")

    # Single-file mode: create a lightweight Sphinx source tree wrapping the input file.
    srcdir = tmp_root / "src"
    srcdir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, srcdir / "index.rst")
    # Copy sibling local assets/diagrams if referenced relatively.
    for sibling in source.parent.iterdir():
        if sibling != source and sibling.name not in {"_build", ".git"}:
            dest = srcdir / sibling.name
            if sibling.is_dir():
                shutil.copytree(sibling, dest, dirs_exist_ok=True)
            elif sibling.is_file():
                shutil.copyfile(sibling, dest)

    exts = ["doxtr_prez"]
    if theme:
        theme_mod = f"doxtr_theme_{theme.strip().lower()}"
        exts.insert(0, theme_mod)

    conf_lines = [
        "project = 'doxtr-prez CLI Export'",
        f"extensions = {exts!r}",
        "master_doc = 'index'",
    ]
    if not transitions:
        conf_lines.append("doxtr_prez_pdf_transitions = False")
    (srcdir / "conf.py").write_text("\n".join(conf_lines) + "\n", encoding="utf-8")
    return srcdir, srcdir, overrides


@click.group(help="Export and inspect doxtr-prez presentations.")
def main() -> None:
    """Root CLI entry point."""


@main.command("export-pdf")
@click.argument("source", type=click.Path(exists=True, path_type=Path))
@click.option(
    "-o", "--output", "output_dir", type=click.Path(path_type=Path), default=Path("./_prez_pdf")
)
@click.option(
    "--theme", default=None, help="Doxtr brand theme name (e.g. aubergine, lcars, grid, solarized)."
)
@click.option(
    "--dark", is_flag=True, default=False, help="Render Beamer PDF using dark color scheme."
)
@click.option("--deck", "deck_id", default=None, help="Export only the matching presentation ID.")
@click.option("--aspect-ratio", type=click.Choice(["16:9", "16:10", "4:3"]), default=None)
@click.option(
    "--transitions/--no-transitions", default=True, help="Include native PDF slide transitions."
)
@click.option(
    "--tex-only",
    is_flag=True,
    default=False,
    help="Emit Beamer .tex/.sty without invoking lualatex.",
)
def export_pdf(
    source: Path,
    output_dir: Path,
    theme: str | None,
    dark: bool,
    deck_id: str | None,
    aspect_ratio: str | None,
    transitions: bool,
    tex_only: bool,
) -> None:
    """Compile presentations from a Sphinx project or RST file into standalone Beamer PDFs."""
    from sphinx.application import Sphinx

    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        srcdir, confdir, overrides = _prepare_sphinx_project(
            source.resolve(),
            tmp_path,
            theme=theme,
            dark=dark,
            aspect_ratio=aspect_ratio,
            transitions=transitions,
            deck_id=deck_id,
            tex_only=tex_only,
        )
        doctreedir = tmp_path / "doctrees"
        app = Sphinx(
            srcdir=str(srcdir),
            confdir=str(confdir),
            outdir=str(output_dir),
            doctreedir=str(doctreedir),
            buildername="prez-beamer",
            confoverrides=overrides,
            status=None,
            warning=None,
        )
        app.build(force_all=True)

    manifest = output_dir / "prez-manifest.json"
    items = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else []
    if not items:
        console.print("[yellow]No presentations found.[/yellow]")
        return

    for item in items:
        pdf_path = item.get("pdf")
        if pdf_path:
            console.print(
                f"[green]Exported[/green] {item['deck_id']} ({item['page_count']} pages) -> {pdf_path}"
            )
        elif tex_only:
            console.print(f"[cyan]Generated TeX[/cyan] {item['deck_id']} -> {item['tex']}")
        else:
            console.print(
                f"[red]Failed[/red] {item['deck_id']}: {item.get('error', 'unknown error')}"
            )
            raise click.ClickException(f"Failed compiling deck {item['deck_id']}")


@main.command("list")
@click.argument("source", type=click.Path(exists=True, path_type=Path))
def list_decks(source: Path) -> None:
    """List presentations discovered in a Sphinx project or RST file."""
    from sphinx.application import Sphinx

    from doxtr_prez.nodes import get_prez_env

    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        srcdir, confdir, overrides = _prepare_sphinx_project(
            source.resolve(), tmp_path, tex_only=True
        )
        app = Sphinx(
            srcdir=str(srcdir),
            confdir=str(confdir),
            outdir=str(tmp_path / "out"),
            doctreedir=str(tmp_path / "doctrees"),
            buildername="text",
            confoverrides=overrides,
            status=None,
            warning=None,
        )
        app.build(force_all=True)
        state = get_prez_env(app.env)

    table = Table(title="Presentations")
    table.add_column("ID", style="cyan")
    table.add_column("Title")
    table.add_column("Doc")
    table.add_column("Slides", justify="right")
    table.add_column("Aspect")
    table.add_column("Transition")

    for rec in state.decks.values():
        table.add_row(
            rec.deck_id,
            rec.title or "(untitled)",
            rec.docname,
            str(rec.slide_count),
            rec.aspect_ratio,
            rec.transition or "inherit",
        )
    console.print(table)
