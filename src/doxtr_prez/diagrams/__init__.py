"""Diagram compilation, layer inspection, and static zoom-crop adapters."""

from __future__ import annotations

from doxtr_prez.diagrams.dispatcher import compile_slide_diagram
from doxtr_prez.diagrams.models import DiagramBoard, DiagramBundle

__all__ = [
    "DiagramBoard",
    "DiagramBundle",
    "compile_slide_diagram",
]
