"""Soft integration bridge between ``doxtr-prez`` and ``doxtr-theme-core``."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_LIGHT_PALETTE: dict[str, str] = {
    "primary": "#2A1F4D",
    "on_primary": "#FFFFFF",
    "secondary": "#E07A35",
    "on_secondary": "#1A120B",
    "accent": "#6E3EC4",
    "on_accent": "#FFFFFF",
    "info": "#2563EB",
    "on_info": "#FFFFFF",
    "success": "#15803D",
    "on_success": "#FFFFFF",
    "warning": "#B45309",
    "on_warning": "#FFFFFF",
    "danger": "#B91C1C",
    "on_danger": "#FFFFFF",
    "page": "#FFFFFF",
    "text": "#18181B",
    "text_muted": "#52525B",
    "surface": "#F8FAFC",
    "surface_alt": "#EEF2F7",
    "border": "#CBD5E1",
    "link": "#2563EB",
    "code_bg": "#F1F5F9",
    "code_fg": "#0F172A",
    "tint_success": "#ECFDF5",
    "tint_danger": "#FEF2F2",
    "tint_warning": "#FFFBEB",
    "tint_info": "#EFF6FF",
}

DEFAULT_DARK_PALETTE: dict[str, str] = {
    "primary": "#9D7CE8",
    "on_primary": "#140E24",
    "secondary": "#F59E0B",
    "on_secondary": "#1A120B",
    "accent": "#C084FC",
    "on_accent": "#180C2E",
    "info": "#60A5FA",
    "on_info": "#0B192C",
    "success": "#4ADE80",
    "on_success": "#052E16",
    "warning": "#FBBF24",
    "on_warning": "#271704",
    "danger": "#F87171",
    "on_danger": "#2C0A0A",
    "page": "#16161E",
    "text": "#F4F4F5",
    "text_muted": "#A1A1AA",
    "surface": "#1F2230",
    "surface_alt": "#2A2E3F",
    "border": "#3F455E",
    "link": "#93C5FD",
    "code_bg": "#11131C",
    "code_fg": "#E2E8F0",
    "tint_success": "#0D291A",
    "tint_danger": "#311216",
    "tint_warning": "#2E2009",
    "tint_info": "#10233D",
}

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


@dataclass
class PrezFontContext:
    """Resolved font stacks and file registrations for HTML, Beamer, and diagrams."""

    main_font: str = "DejaVu Serif"
    sans_font: str = "DejaVu Sans"
    mono_font: str = "DejaVu Sans Mono"
    heading_font: str = "DejaVu Sans"
    css_body_stack: str = "system-ui, -apple-system, sans-serif"
    css_heading_stack: str = "system-ui, -apple-system, sans-serif"
    css_mono_stack: str = "ui-monospace, SFMono-Regular, monospace"
    registered_families: list[dict[str, Any]] = field(default_factory=list)
    font_files: list[str] = field(default_factory=list)
    font_features_tex: str = ""
    extra_fonts: dict[str, str] = field(default_factory=dict)


@dataclass
class PrezThemeContext:
    """Resolved Doxtr theme snapshot used across all builders."""

    brand_name: str = "core"
    layout_family: str = "core"
    scheme: str = "auto"
    is_dark: bool = False
    wcag_level: float = 4.5
    light_palette: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_LIGHT_PALETTE))
    dark_palette: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_DARK_PALETTE))
    active_palette: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_LIGHT_PALETTE))
    fonts: PrezFontContext = field(default_factory=PrezFontContext)

    def palette_for_mode(self, mode: str | None = None) -> dict[str, str]:
        """Return light, dark, or active palette dictionary."""
        if mode == "dark":
            return self.dark_palette
        if mode == "light":
            return self.light_palette
        return self.active_palette


def infer_layout_family(config: Any, spec: Any = None) -> str:
    """Infer structural layout family (``atlas``, ``grid``, ``lcars``, or ``core``)."""
    candidates = [
        getattr(config, "doxtr_pdf_layout", None),
        getattr(config, "doxtr_html_layout", None),
        getattr(config, "doxtr_layout", None),
        getattr(config, "html_theme", None),
        getattr(config, "epub_theme", None),
        getattr(spec, "default_layout", None) if spec is not None else None,
    ]
    for raw in candidates:
        if not raw:
            continue
        val = str(raw).strip().lower()
        for family in ("lcars", "grid", "atlas", "core"):
            if family in val:
                return family
    return "core"


def normalize_hex(color: str, fallback: str = "#000000") -> str:
    """Normalize a 3/6/8-digit hex string into ``#RRGGBB``."""
    raw = str(color or "").strip()
    if not _HEX_RE.match(raw):
        return fallback
    body = raw[1:]
    if len(body) == 3:
        return "#" + "".join(ch * 2 for ch in body).upper()
    if len(body) == 8:
        return "#" + body[:6].upper()
    return "#" + body.upper()


def hex_to_rgb_floats(hex_color: str) -> tuple[float, float, float]:
    """Convert a hex color string to normalized ``(r, g, b)`` floats in ``[0.0, 1.0]``."""
    norm = normalize_hex(hex_color, "#18181B")
    r = int(norm[1:3], 16) / 255.0
    g = int(norm[3:5], 16) / 255.0
    b = int(norm[5:7], 16) / 255.0
    return (round(r, 4), round(g, 4), round(b, 4))


def hex_to_rgb_str(hex_color: str) -> str:
    """Format a hex color as ``r, g, b`` suitable for LaTeX ``{rgb}{r, g, b}``."""
    r, g, b = hex_to_rgb_floats(hex_color)
    return f"{r:.4f}, {g:.4f}, {b:.4f}"


def _resolve_scheme_from_config(config: Any) -> tuple[str, bool]:
    raw_scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
    dark_flag = bool(getattr(config, "doxtr_dark_mode", False))
    if raw_scheme == "dark" or dark_flag:
        return "dark", True
    if raw_scheme == "light":
        return "light", False
    return "auto", False


def _collect_fonts(config: Any, spec: Any, confdir: str | None) -> PrezFontContext:
    ctx = PrezFontContext()
    extra_fonts = dict(getattr(config, "doxtr_prez_extra_fonts", {}) or {})
    ctx.extra_fonts = {str(k): str(v) for k, v in extra_fonts.items() if k and v}

    if spec is None:
        return ctx

    fonts_spec = getattr(spec, "fonts", None)
    if fonts_spec is None:
        return ctx

    ctx.main_font = str(getattr(fonts_spec, "main_font", None) or ctx.main_font)
    ctx.sans_font = str(getattr(fonts_spec, "sans_font", None) or ctx.sans_font)
    ctx.mono_font = str(getattr(fonts_spec, "mono_font", None) or ctx.mono_font)
    heading_map = getattr(fonts_spec, "heading_fonts", {}) or {}
    ctx.heading_font = str(
        heading_map.get("section") or heading_map.get("chapter") or ctx.sans_font or ctx.main_font
    )
    ctx.css_body_stack = str(getattr(fonts_spec, "css_body_stack", None) or ctx.css_body_stack)
    ctx.css_heading_stack = str(
        getattr(fonts_spec, "css_heading_stack", None) or ctx.css_heading_stack
    )
    ctx.css_mono_stack = str(getattr(fonts_spec, "css_mono_stack", None) or ctx.css_mono_stack)

    try:
        from doxtr_theme_core import collect_font_files, collect_theme_fonts, generate_font_features

        registered = collect_theme_fonts(spec, config, confdir=confdir)
        ctx.registered_families = list(registered)
        ctx.font_files = list(collect_font_files(registered))
        ctx.font_features_tex = str(generate_font_features(registered) or "")
    except ImportError:
        pass
    except Exception:
        pass

    return ctx


def resolve_prez_theme(config: Any, *, confdir: str | None = None) -> PrezThemeContext:
    """Resolve the active Doxtr theme specification, light/dark palettes, and fonts."""
    scheme, is_dark = _resolve_scheme_from_config(config)

    try:
        from doxtr_theme_core import (
            get_active_theme,
            resolve_active_palette,
            resolve_theme_palettes,
        )

        spec = get_active_theme(config)
        _spec2, light_pal, dark_pal, wcag_level, _debug, tc_scheme = resolve_theme_palettes(config)
        active_pal, tc_is_dark, active_wcag, _ = resolve_active_palette(config)

        # Merge extra swatches (e.g. lcars_amber, aubergine, base03) from active spec.
        for mode_attr, target in (("light", light_pal), ("dark", dark_pal)):
            pal_obj = getattr(spec, mode_attr, None)
            extra = getattr(pal_obj, "extra", None) if pal_obj is not None else None
            if isinstance(extra, dict):
                for k, v in extra.items():
                    target.setdefault(str(k), str(v))
        for k, v in (dark_pal if tc_is_dark else light_pal).items():
            active_pal.setdefault(k, v)

        brand = str(getattr(spec, "name", "core") or "core").strip().lower()
        layout_family = infer_layout_family(config, spec)
        fonts_ctx = _collect_fonts(config, spec, confdir)

        return PrezThemeContext(
            brand_name=brand,
            layout_family=layout_family,
            scheme=tc_scheme,
            is_dark=tc_is_dark,
            wcag_level=float(active_wcag or wcag_level or 4.5),
            light_palette={str(k): str(v) for k, v in light_pal.items()},
            dark_palette={str(k): str(v) for k, v in dark_pal.items()},
            active_palette={str(k): str(v) for k, v in active_pal.items()},
            fonts=fonts_ctx,
        )
    except ImportError:
        pass

    light = dict(DEFAULT_LIGHT_PALETTE)
    dark = dict(DEFAULT_DARK_PALETTE)
    active = dict(dark if is_dark else light)
    return PrezThemeContext(
        brand_name="core",
        layout_family=infer_layout_family(config, None),
        scheme=scheme,
        is_dark=is_dark,
        light_palette=light,
        dark_palette=dark,
        active_palette=active,
        fonts=_collect_fonts(config, None, confdir),
    )


def resolve_prez_color(
    raw: str | None,
    theme_ctx: PrezThemeContext,
    *,
    mode: str | None = None,
) -> str | None:
    """Resolve a raw CSS hex/color or ``dd:...`` expression against *theme_ctx*."""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None

    if not text.lower().startswith("dd:"):
        return text

    palette = theme_ctx.palette_for_mode(mode)
    page_bg = palette.get("page", "#FFFFFF" if mode != "dark" else "#16161E")

    try:
        from doxtr_theme_core import resolve_color

        resolved = resolve_color(
            text,
            palette,
            page_bg,
            "prez",
            {},
            {},
            {},
            {},
            wcag_level=theme_ctx.wcag_level,
        )
        if resolved and not str(resolved).startswith("dd:"):
            return str(resolved)
    except ImportError:
        pass
    except Exception:
        pass

    # Standalone fallback for dd:<key> or dd:#HEX.
    expr = text[3:].strip()
    if expr.startswith("#"):
        return normalize_hex(expr, page_bg)
    key = expr.split(":", 1)[0].strip().lower().replace("-", "_")
    if key in palette:
        return palette[key]
    return palette.get("primary", "#2A1F4D")


def is_dual_theme_html(builder: Any, config: Any, theme_ctx: PrezThemeContext) -> bool:
    """Return True when HTML/EPUB output should emit dual light+dark variants."""
    if theme_ctx.scheme != "auto":
        return False
    bname = getattr(builder, "name", "")
    return bname in {"html", "dirhtml", "singlehtml", "readthedocs", "epub", "epub3"}


def mark_pdf_dark_ready(app: Any, filename: str) -> None:
    """Notify ``doxtr_theme_core`` that a compiled Beamer PDF handles its own dark colors."""
    if app is None or not filename:
        return
    try:
        from doxtr_theme_core import mark_image_dark_ready, mark_image_native_handled

        mark_image_dark_ready(app, filename)
        mark_image_native_handled(app, filename)
    except ImportError:
        pass


def copy_extra_font_files(extra_fonts: dict[str, str], fonts_dir: Path) -> list[tuple[str, str]]:
    """Copy local font files listed in ``doxtr_prez_extra_fonts`` into *fonts_dir*.

    Returns ``[(family_name, basename)]`` for generated ``@font-face`` rules.
    """
    import shutil

    copied: list[tuple[str, str]] = []
    if not extra_fonts:
        return copied
    for family, raw_path in extra_fonts.items():
        path = Path(raw_path)
        if path.is_file():
            fonts_dir.mkdir(parents=True, exist_ok=True)
            dest = fonts_dir / path.name
            if not dest.exists():
                shutil.copyfile(path, dest)
            copied.append((family, path.name))
    return copied
