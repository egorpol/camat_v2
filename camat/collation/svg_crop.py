"""Shared Verovio SVG font-patching, bounding-box parsing, highlighting, and rasterization."""
from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
import re
import shutil
import subprocess
from typing import Iterable

from lxml import etree
from PIL import Image, ImageChops

SVG_NS = "{http://www.w3.org/2000/svg}"

# SMuFL code points that system serif fonts fail to render in librsvg unless
# mapped to standard Unicode equivalents.
SMUFL_FALLBACK = {
    "\ue522": "f",
    "\uea64": "♭",
    "\uea65": "♮",
    "\uea66": "♯",
}

_TRANSLATE_RE = re.compile(r"translate\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\)")
_PATH_COORD_RE = re.compile(r"[ML]\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)")


@dataclass(frozen=True)
class RenderedMeasureBox:
    """Geometry and identity of one ``<g class='measure'>`` on a Verovio SVG page."""

    svg_id: str
    sys_on_page: int  # 1-based system index on this SVG page
    page_measure_ord: int  # 0-based measure ordinal on this SVG page
    measure_box: tuple[float, float, float, float]
    system_box: tuple[float, float, float, float] | None
    staff_boxes: dict[int, tuple[float, float, float, float]]
    rendered_staves: list[int]


@dataclass(frozen=True)
class SvgPageBoxes:
    """Parsed layout bounding boxes for one rendered Verovio SVG page."""

    vb_w: float
    vb_h: float
    sys_boxes: list[tuple[float, float, float, float] | None]
    sys_staves: list[list[int]]
    meas_boxes: dict[str, tuple[tuple[float, float, float, float], tuple[float, float, float, float] | None]]
    staff_boxes: dict[str, dict[int, tuple[float, float, float, float]]]
    ordered_measures: list[RenderedMeasureBox]


def patch_svg_fonts(svg_text: str) -> str:
    """Substitute SMuFL figured-bass/dynamic fallback glyphs for offline SVG rasterizers."""
    for ch, rep in SMUFL_FALLBACK.items():
        if ch in svg_text:
            svg_text = svg_text.replace(ch, rep)
    return svg_text.replace('font-family="Leipzig"', 'font-family="DejaVu Serif"')


def _css_escape_attr(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _svg_element_has_class(svg_text: str, eid: str, token: str) -> bool:
    """Return True if the SVG opening tag with ``id="{eid}"`` includes CSS class ``token``."""
    m = re.search(rf'<[^>]*\bid="{re.escape(eid)}"[^>]*>', svg_text)
    if not m:
        return False
    cm = re.search(r'\bclass="([^"]*)"', m.group(0))
    return bool(cm and token in cm.group(1).split())


def inject_highlight_css(
    svg_text: str,
    ids: Iterable[str],
    *,
    color: str = "#c62828",
    barlines: bool = False,
) -> str:
    """Inject inline CSS coloring the listed ``xml:id`` SVG groups (and descendants).

    When ``barlines=True``, measure targets are narrowed to their trailing
    ``.barLine`` while non-measure targets (such as ``<clef>``) remain directly
    highlighted.
    """
    clean_ids = [eid.strip() for eid in ids if eid and eid.strip()]
    if not clean_ids:
        return svg_text
    selectors: list[str] = []
    for eid in clean_ids:
        base = f'[id="{_css_escape_attr(eid)}"]'
        if barlines and _svg_element_has_class(svg_text, eid, "measure"):
            selectors.append(f"{base} > .barLine:last-of-type")
        else:
            selectors.append(base)
    targets = ", ".join(part for sel in selectors for part in (sel, f"{sel} *"))
    style = f"<style>{targets} {{ fill: {color} !important; stroke: {color} !important; }}</style>"
    if "<defs>" in svg_text:
        return svg_text.replace("<defs>", style + "<defs>", 1)
    idx = svg_text.find(">")
    return svg_text[: idx + 1] + style + svg_text[idx + 1 :] if idx != -1 else svg_text


def parse_svg_page_boxes(
    svg_bytes: bytes,
    staff_n_by_id: dict[str, int],
    *,
    measure_staff_ns: dict[str, list[int]] | None = None,
    fallback_staff_ns: list[int] | None = None,
) -> SvgPageBoxes:
    """Extract system, measure, staff, and ordered measure boxes in Verovio SVG viewBox units.

    When source ``<staff>`` elements lack ``xml:id`` (so ``staff_n_by_id`` does
    not match Verovio's generated SVG staff IDs), falls back to matching
    rendered staff groups against ``measure_staff_ns[mid]`` or
    ``fallback_staff_ns`` in document order.
    """
    root = etree.fromstring(svg_bytes)
    def_svg = root.find(f".//{SVG_NS}svg[@class='definition-scale']")
    if def_svg is None:
        raise ValueError("Verovio SVG is missing svg.definition-scale")
    vb = [float(x) for x in def_svg.get("viewBox", "").split()]
    if len(vb) != 4:
        raise ValueError("Verovio SVG definition-scale is missing a 4-part viewBox")
    vb_w, vb_h = vb[2], vb[3]

    tx, ty = 0.0, 0.0
    pm = def_svg.find(f".//{SVG_NS}g[@class='page-margin']")
    if pm is not None and pm.get("transform"):
        tm = _TRANSLATE_RE.search(pm.get("transform"))
        if tm:
            tx, ty = float(tm.group(1)), float(tm.group(2))

    def bbox_of(el) -> tuple[float, float, float, float] | None:
        xs: list[float] = []
        ys: list[float] = []
        for p in el.iter(f"{SVG_NS}path"):
            for m in _PATH_COORD_RE.finditer(p.get("d", "")):
                xs.append(float(m.group(1)) + tx)
                ys.append(float(m.group(2)) + ty)
        for u in el.iter(f"{SVG_NS}use"):
            if u.get("x") and u.get("y"):
                xs.append(float(u.get("x")) + tx)
                ys.append(float(u.get("y")) + ty)
            tr = u.get("transform")
            if tr:
                um = _TRANSLATE_RE.search(tr)
                if um:
                    xs.append(float(um.group(1)) + tx)
                    ys.append(float(um.group(2)) + ty)
        for te in el.iter(f"{SVG_NS}text"):
            if te.get("x") and te.get("y") and (te.text or "".join(te.itertext())).strip():
                xs.append(float(te.get("x")) + tx)
                ys.append(float(te.get("y")) + ty)
        return (min(xs), min(ys), max(xs), max(ys)) if xs else None

    sys_boxes: list[tuple[float, float, float, float] | None] = []
    sys_staves: list[list[int]] = []
    meas_boxes: dict[str, tuple[tuple[float, float, float, float], tuple[float, float, float, float] | None]] = {}
    staff_boxes: dict[str, dict[int, tuple[float, float, float, float]]] = {}
    ordered_measures: list[RenderedMeasureBox] = []

    page_ord = 0
    for sys_ord, sg in enumerate(
        (el for el in root.iter(f"{SVG_NS}g") if "system" in (el.get("class") or "").split()),
        1,
    ):
        sb = bbox_of(sg)
        sys_boxes.append(sb)
        rendered_ns: set[int] = set()
        sys_entries: list[tuple[str, int, tuple[float, float, float, float], dict[int, tuple[float, float, float, float]]]] = []
        for mg in (el for el in sg if el.tag == f"{SVG_NS}g" and "measure" in (el.get("class") or "").split()):
            mb = bbox_of(mg)
            mid = mg.get("id") or ""
            smap: dict[int, tuple[float, float, float, float]] = {}
            staff_groups = [el for el in mg if el.tag == f"{SVG_NS}g" and "staff" in (el.get("class") or "").split()]
            fallback_ns = (measure_staff_ns.get(mid) if measure_staff_ns and mid in measure_staff_ns else None) or fallback_staff_ns or []
            for st_idx, stg in enumerate(staff_groups):
                sn = staff_n_by_id.get(stg.get("id") or "")
                if sn is None:
                    if len(staff_groups) == len(fallback_ns):
                        sn = fallback_ns[st_idx]
                    elif st_idx < len(fallback_ns):
                        sn = fallback_ns[st_idx]
                    else:
                        sn = st_idx + 1
                rendered_ns.add(sn)
                stb = bbox_of(stg)
                if stb:
                    smap[sn] = stb
            if mid and mb:
                meas_boxes[mid] = (mb, sb)
            if mid:
                staff_boxes[mid] = smap
            if mb is not None:
                sys_entries.append((mid, page_ord, mb, smap))
            page_ord += 1
        sorted_staves = sorted(rendered_ns)
        sys_staves.append(sorted_staves)
        for mid, p_ord, mb, smap in sys_entries:
            ordered_measures.append(
                RenderedMeasureBox(
                    svg_id=mid,
                    sys_on_page=sys_ord,
                    page_measure_ord=p_ord,
                    measure_box=mb,
                    system_box=sb,
                    staff_boxes=smap,
                    rendered_staves=sorted_staves,
                )
            )

    return SvgPageBoxes(
        vb_w=vb_w,
        vb_h=vb_h,
        sys_boxes=sys_boxes,
        sys_staves=sys_staves,
        meas_boxes=meas_boxes,
        staff_boxes=staff_boxes,
        ordered_measures=ordered_measures,
    )


def parse_svg_boxes(
    svg_bytes: bytes,
    staff_n_by_id: dict[str, int],
) -> tuple[float, float, list[tuple[float, float, float, float] | None], list[list[int]], dict, dict]:
    """Back-compatible 6-tuple view over :func:`parse_svg_page_boxes`."""
    pb = parse_svg_page_boxes(svg_bytes, staff_n_by_id)
    return pb.vb_w, pb.vb_h, pb.sys_boxes, pb.sys_staves, pb.meas_boxes, pb.staff_boxes


def rasterize_svg(svg_text: str, *, width: int = 3200) -> bytes:
    """Rasterize an SVG string to white-background PNG bytes."""
    svg_bytes = svg_text.encode("utf-8")
    rsvg = shutil.which("rsvg-convert")
    if rsvg is not None:
        proc = subprocess.run(
            [rsvg, "-b", "white", "-w", str(int(width))],
            input=svg_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()
            raise RuntimeError(f"rsvg-convert failed ({proc.returncode}): {err}")
        return proc.stdout

    try:
        import cairosvg  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "SVG rasterization requires 'rsvg-convert' (librsvg) on PATH or the 'cairosvg' Python package."
        ) from exc
    return cairosvg.svg2png(bytestring=svg_bytes, output_width=int(width), background_color="white")


def rasterize_svg_to_image(svg_text: str, *, width: int = 3200) -> Image.Image:
    png_bytes = rasterize_svg(svg_text, width=width)
    with Image.open(io.BytesIO(png_bytes)) as img:
        return img.convert("RGB")


def stitch_images(
    parts: list[Image.Image],
    *,
    gap: int = 14,
    bar_color: tuple[int, int, int] = (180, 40, 40),
) -> Image.Image:
    """Horizontally stitch cross-system/cross-page crops with a separator rule."""
    if not parts:
        raise ValueError("Cannot stitch an empty list of images")
    if len(parts) == 1:
        return parts[0].convert("RGB")
    height = max(p.height for p in parts)
    width = sum(p.width for p in parts) + gap * (len(parts) - 1)
    out = Image.new("RGB", (width, height), (255, 255, 255))
    x = 0
    for i, part in enumerate(parts):
        if i:
            bar_x = x + max(0, (gap - 4) // 2)
            out.paste(bar_color, (bar_x, 0, bar_x + 4, height))
            x += gap
        out.paste(part.convert("RGB"), (x, 0))
        x += part.width
    return out


def _ink_mask(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Binarize dark ink pixels on an unhighlighted monochrome score render."""
    gray = image.convert("L").point(lambda p: 255 if p < 180 else 0)
    padded = Image.new("L", size, 0)
    padded.paste(gray, (0, 0))
    return padded


def compare_ink_masks(current: str | Path | Image.Image, proposed: Image.Image) -> tuple[int, float]:
    """Compare dark-ink coverage between two unhighlighted Verovio crops.

    Returns ``(changed_pixels, visual_diff_pct)``. Pass unhighlighted renders
    so red-vs-green highlight hues never introduce antialiasing noise.
    """
    if isinstance(current, Image.Image):
        cur_img = current
        close_cur = False
    else:
        cur_img = Image.open(current)
        close_cur = True
    try:
        size = (max(cur_img.width, proposed.width), max(cur_img.height, proposed.height))
        if size[0] == 0 or size[1] == 0:
            return 0, 0.0
        changed = ImageChops.difference(_ink_mask(cur_img, size), _ink_mask(proposed, size))
        pixels = int(changed.histogram()[255])
        return pixels, round(100.0 * pixels / (size[0] * size[1]), 4)
    finally:
        if close_cur:
            cur_img.close()
