"""Shared pytest fixtures and helpers for ``doxtr-prez`` tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from sphinx.application import Sphinx

SAMPLE_D2_MULTIBOARD = """
client: Client App
api: API Gateway {
  link: layers.api_detail
}
db: Database
client -> api -> db

layers: {
  api_detail: {
    auth: Auth Filter
    router: Radix Router {
      link: layers.router_deep
    }
    auth -> router
    layers: {
      router_deep: {
        trie: Prefix Trie
        cache: Route Cache
        trie -> cache
      }
    }
  }
}

scenarios: {
  outage: {
    db.style.fill: "#ef4444"
  }
}

steps: {
  1: {
    client -> api: "1. TLS Request"
  }
  2: {
    api -> db: "2. Query"
  }
}
""".strip()

SAMPLE_DRAWIO_XML = """<mxfile host="app.diagrams.net">
  <diagram id="page_overview" name="Overview">
    <mxGraphModel dx="800" dy="600" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="850" pageHeight="1100">
      <root>
        <mxCell id="0" />
        <mxCell id="1" value="Base" parent="0" />
        <mxCell id="2" value="Overlay" parent="0" />
        <mxCell id="box_api" value="API Service" style="rounded=1;whiteSpace=wrap;html=1;" vertex="1" parent="1">
          <mxGeometry x="60" y="80" width="140" height="60" as="geometry" />
        </mxCell>
        <mxCell id="box_note" value="Metrics" style="rounded=1;whiteSpace=wrap;html=1;" vertex="1" parent="2">
          <mxGeometry x="240" y="80" width="120" height="60" as="geometry" />
        </mxCell>
      </root>
    </mxGraphModel>
  </diagram>
  <diagram id="page_detail" name="Detail">
    <mxGraphModel dx="800" dy="600" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="850" pageHeight="1100">
      <root>
        <mxCell id="0" />
        <mxCell id="1" parent="0" />
        <mxCell id="sub1" value="Worker" style="rounded=1;whiteSpace=wrap;html=1;" vertex="1" parent="1">
          <mxGeometry x="80" y="80" width="120" height="60" as="geometry" />
        </mxCell>
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
""".strip()

SAMPLE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 200" width="400" height="200">
  <g id="layer-base">
    <rect id="gateway" x="20" y="20" width="120" height="60" fill="#2A1F4D" />
    <text x="80" y="55" fill="#ffffff">Gateway</text>
  </g>
  <g id="layer-extra">
    <rect id="cache" x="220" y="90" width="140" height="70" fill="#E07A35" />
    <text x="290" y="130" fill="#ffffff">Edge Cache</text>
  </g>
</svg>
""".strip()


@pytest.fixture
def sample_assets(tmp_path: Path) -> dict[str, Path]:
    """Create a temporary directory populated with D2, draw.io, SVG, DOT, MMD, PUML, PNG."""
    assets = tmp_path / "assets"
    assets.mkdir(parents=True, exist_ok=True)

    d2_file = assets / "arch.d2"
    d2_file.write_text(SAMPLE_D2_MULTIBOARD, encoding="utf-8")

    drawio_file = assets / "system.drawio"
    drawio_file.write_text(SAMPLE_DRAWIO_XML, encoding="utf-8")

    svg_file = assets / "diagram.svg"
    svg_file.write_text(SAMPLE_SVG, encoding="utf-8")

    dot_file = assets / "graph.dot"
    dot_file.write_text("digraph G { rankdir=LR; Client -> Gateway -> Cache; }", encoding="utf-8")

    mmd_file = assets / "flow.mmd"
    mmd_file.write_text("flowchart LR\n  Client --> Gateway --> DB\n", encoding="utf-8")

    puml_file = assets / "seq.puml"
    puml_file.write_text("@startuml\nAlice -> Bob: Hello\n@enduml\n", encoding="utf-8")

    png_file = assets / "hero.png"
    img = Image.new("RGB", (320, 180), color=(42, 31, 77))
    img.save(png_file)

    return {
        "dir": assets,
        "d2": d2_file,
        "drawio": drawio_file,
        "svg": svg_file,
        "dot": dot_file,
        "mmd": mmd_file,
        "puml": puml_file,
        "png": png_file,
    }


def build_sphinx_project(
    tmp_path: Path,
    *,
    docs: dict[str, str | bytes],
    buildername: str = "html",
    conf_extra: str = "",
    confoverrides: dict[str, Any] | None = None,
    extensions: list[str] | None = None,
) -> tuple[Sphinx, Path]:
    """Create and execute a Sphinx build in *tmp_path* and return ``(app, outdir)``."""
    srcdir = tmp_path / "src"
    outdir = tmp_path / "out" / buildername
    doctreedir = tmp_path / "doctrees"
    srcdir.mkdir(parents=True, exist_ok=True)
    outdir.mkdir(parents=True, exist_ok=True)
    doctreedir.mkdir(parents=True, exist_ok=True)

    exts = extensions or ["doxtr_prez"]
    conf_py = f"""
project = "Prez Test Project"
author = "Test Author"
extensions = {exts!r}
master_doc = "index"
{conf_extra}
"""
    (srcdir / "conf.py").write_text(conf_py.strip() + "\n", encoding="utf-8")

    for rel_path, content in docs.items():
        target = srcdir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")

    app = Sphinx(
        srcdir=str(srcdir),
        confdir=str(srcdir),
        outdir=str(outdir),
        doctreedir=str(doctreedir),
        buildername=buildername,
        confoverrides=confoverrides or {},
        status=None,
        warning=None,
    )
    app.build(force_all=True)
    return app, outdir
