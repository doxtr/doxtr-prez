"""SVG layer filtering, viewBox camera cropping, D2 shape bbox discovery, and raster ROI crops."""

from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image

_NUM_RE = re.compile(r"[-+]?(?:\d*\.\d+|\d+)(?:[eE][-+]?\d+)?")
_INKSCAPE_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"


def parse_svg_viewbox(svg_text: str) -> tuple[float, float, float, float]:
    """Return ``(min_x, min_y, width, height)`` from an SVG string."""
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return (0.0, 0.0, 800.0, 600.0)
    vb = root.attrib.get("viewBox", "").strip()
    if vb:
        nums = [float(x) for x in _NUM_RE.findall(vb)]
        if len(nums) == 4 and nums[2] > 0 and nums[3] > 0:
            return (nums[0], nums[1], nums[2], nums[3])
    w_nums = _NUM_RE.findall(root.attrib.get("width", ""))
    h_nums = _NUM_RE.findall(root.attrib.get("height", ""))
    w = float(w_nums[0]) if w_nums else 800.0
    h = float(h_nums[0]) if h_nums else 600.0
    return (0.0, 0.0, max(w, 1.0), max(h, 1.0))


def parse_percent_rect(spec: str) -> tuple[float, float, float, float] | None:
    """Parse ``x%,y%,w%,h%`` (or ``x,y,w,h`` in 0..100) into normalized fractions."""
    raw = spec.strip()
    if not raw or "," not in raw:
        return None
    parts = [p.strip().rstrip("%") for p in raw.split(",")]
    if len(parts) != 4:
        return None
    try:
        vals = [float(p) for p in parts]
    except ValueError:
        return None
    if any(v < 0 for v in vals) or vals[2] <= 0 or vals[3] <= 0:
        return None
    if max(vals) > 1.0:
        vals = [v / 100.0 for v in vals]
    return (
        min(max(vals[0], 0.0), 0.99),
        min(max(vals[1], 0.0), 0.99),
        min(vals[2], 1.0),
        min(vals[3], 1.0),
    )


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _collect_element_bbox(elem: ET.Element) -> tuple[float, float, float, float] | None:
    """Approximate bounding box ``(min_x, min_y, max_x, max_y)`` of an SVG subtree."""
    xs: list[float] = []
    ys: list[float] = []

    def _visit(node: ET.Element) -> None:
        tag = _strip_ns(node.tag)
        if tag == "rect":
            x = float(node.attrib.get("x", 0.0))
            y = float(node.attrib.get("y", 0.0))
            w = float(node.attrib.get("width", 0.0))
            h = float(node.attrib.get("height", 0.0))
            xs.extend((x, x + w))
            ys.extend((y, y + h))
        elif tag in {"circle", "ellipse"}:
            cx = float(node.attrib.get("cx", 0.0))
            cy = float(node.attrib.get("cy", 0.0))
            rx = float(node.attrib.get("rx", node.attrib.get("r", 0.0)))
            ry = float(node.attrib.get("ry", node.attrib.get("r", 0.0)))
            xs.extend((cx - rx, cx + rx))
            ys.extend((cy - ry, cy + ry))
        elif tag in {"polygon", "polyline"}:
            nums = [float(v) for v in _NUM_RE.findall(node.attrib.get("points", ""))]
            xs.extend(nums[0::2])
            ys.extend(nums[1::2])
        elif tag == "path":
            nums = [float(v) for v in _NUM_RE.findall(node.attrib.get("d", ""))]
            if len(nums) >= 2:
                xs.extend(nums[0::2])
                ys.extend(nums[1::2])
        for child in node:
            _visit(child)

    _visit(elem)
    if not xs or not ys:
        return None
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    if max_x <= min_x or max_y <= min_y:
        return None
    return (min_x, min_y, max_x, max_y)


def find_svg_target_bbox(svg_text: str, target: str) -> tuple[float, float, float, float] | None:
    """Locate *target* inside *svg_text* and return ``(x, y, width, height)`` in SVG units.

    Supports:
    - D2 base64-encoded shape IDs (``<g class="<base64(id)>">``)
    - Explicit XML ``id`` / ``data-cell-id`` attributes (``#id`` or ``id``)
    - Text / ``<title>`` substring match
    """
    cleaned = target.strip().lstrip("#")
    if not cleaned:
        return None
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return None

    b64_target = base64.b64encode(cleaned.encode("utf-8")).decode("ascii")

    for elem in root.iter():
        elem_id = elem.attrib.get("id", "")
        cell_id = elem.attrib.get("data-cell-id", "")
        classes = elem.attrib.get("class", "").split()
        label = elem.attrib.get(_INKSCAPE_LABEL, "")
        if (
            elem_id == cleaned
            or cell_id == cleaned
            or label == cleaned
            or b64_target in classes
            or cleaned in classes
        ):
            bbox = _collect_element_bbox(elem)
            if bbox is not None:
                return (bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])

    # Fallback: match inner text / <title> content.
    low = cleaned.lower()
    for elem in root.iter():
        if _strip_ns(elem.tag) == "g":
            joined = " ".join(t.strip() for t in elem.itertext() if t and t.strip()).lower()
            if low in joined:
                bbox = _collect_element_bbox(elem)
                if bbox is not None:
                    return (bbox[0], bbox[1], bbox[2] - bbox[0], bbox[3] - bbox[1])
    return None


def crop_svg_to_focus(
    svg_text: str,
    focus: str,
    *,
    padding_pct: float = 12.0,
) -> str:
    """Rewrite an SVG's ``viewBox`` around *focus* (either ``x%,y%,w%,h%`` or target ID/label)."""
    if not focus.strip():
        return svg_text
    vb_x, vb_y, vb_w, vb_h = parse_svg_viewbox(svg_text)

    pct_rect = parse_percent_rect(focus)
    if pct_rect is not None:
        fx, fy, fw, fh = pct_rect
        target_rect = (
            vb_x + fx * vb_w,
            vb_y + fy * vb_h,
            max(fw * vb_w, 1.0),
            max(fh * vb_h, 1.0),
        )
    else:
        found = find_svg_target_bbox(svg_text, focus)
        if found is None:
            return svg_text
        target_rect = found

    tx, ty, tw, th = target_rect
    pad_x = max(tw * (padding_pct / 100.0), vb_w * 0.03)
    pad_y = max(th * (padding_pct / 100.0), vb_h * 0.03)
    new_x = max(vb_x, tx - pad_x)
    new_y = max(vb_y, ty - pad_y)
    new_w = min(vb_w - (new_x - vb_x), tw + 2 * pad_x)
    new_h = min(vb_h - (new_y - vb_y), th + 2 * pad_y)
    if new_w <= 1 or new_h <= 1:
        return svg_text

    new_vb = f"{new_x:.2f} {new_y:.2f} {new_w:.2f} {new_h:.2f}"
    # Preserve original XML namespaces cleanly via attribute regex on root <svg ...>.
    if re.search(r'\bviewBox\s*=\s*"[^"]*"', svg_text):
        return re.sub(
            r'\bviewBox\s*=\s*"[^"]*"',
            f'viewBox="{new_vb}"',
            svg_text,
            count=1,
        )
    return re.sub(r"<svg\b", f'<svg viewBox="{new_vb}"', svg_text, count=1)


def apply_svg_layer_visibility(svg_text: str, visible_layers: list[str]) -> str:
    """Hide top-level SVG layer groups not listed in *visible_layers*."""
    wanted = {layer.strip() for layer in visible_layers if layer.strip()}
    if not wanted:
        return svg_text
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        return svg_text

    changed = False
    for child in list(root):
        if _strip_ns(child.tag) != "g":
            continue
        gid = child.attrib.get("id", "")
        ilabel = child.attrib.get(_INKSCAPE_LABEL, "")
        if not gid and not ilabel:
            continue
        if gid in wanted or ilabel in wanted:
            style = child.attrib.get("style", "")
            if "display:none" in style or "display: none" in style:
                child.attrib["style"] = re.sub(r"display\s*:\s*none\s*;?", "", style)
                changed = True
        elif gid or ilabel:
            style = child.attrib.get("style", "")
            if "display:none" not in style:
                child.attrib["style"] = (f"{style};display:none").lstrip(";")
                changed = True

    if not changed:
        return svg_text
    return ET.tostring(root, encoding="unicode")


def raster_crop_image(
    src_path: Path,
    dest_path: Path,
    focus: str,
) -> Path:
    """Crop *src_path* to percentage rect *focus* into *dest_path*; returns *src_path* if noop."""
    rect = parse_percent_rect(focus)
    if rect is None:
        return src_path
    fx, fy, fw, fh = rect
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src_path) as img:
        w, h = img.size
        left = max(0, int(round(fx * w)))
        top = max(0, int(round(fy * h)))
        right = min(w, max(left + 1, int(round((fx + fw) * w))))
        bottom = min(h, max(top + 1, int(round((fy + fh) * h))))
        cropped = img.crop((left, top, right, bottom))
        cropped.save(dest_path)
    return dest_path
