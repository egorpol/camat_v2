"""High-resolution facsimile + highlighted Verovio cropping and Phase-2 preparation."""
from __future__ import annotations

import collections
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
import json
from pathlib import Path
import re
from typing import Iterable, Sequence

from lxml import etree
from PIL import Image

from .prep import MEI_NS, XML_ID, _open_page_image
from .svg_crop import (
    SvgPageBoxes,
    inject_highlight_css,
    parse_svg_page_boxes,
    rasterize_svg_to_image,
    stitch_images,
)


def parse_measures_spec(spec: str | Sequence[int | str]) -> list[str]:
    """Parse ``'42'``, ``'41-43'``, ``'175,176'``, ``'#m1'``, or ``'@1'`` into selectors."""
    if not isinstance(spec, str):
        return [str(x).strip() for x in spec if str(x).strip()]
    out: list[str] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part and not part.startswith(("#", "@")):
            a, b = part.split("-", 1)
            if a.strip().isdigit() and b.strip().isdigit():
                start, end = int(a.strip()), int(b.strip())
                out.extend(str(n) for n in range(start, end + 1))
                continue
        out.append(part)
    return list(dict.fromkeys(out))


def resolve_manifest_measures(manifest: dict, selectors: Sequence[str]) -> list[dict]:
    """Resolve measure selectors (``@n``, ``#xml:id``, or ``@ordinal``) to manifest records."""
    all_ms = [m for s in manifest["systems"] for m in s["measures"]]
    by_id = {m["measure_id"]: m for m in all_ms if m.get("measure_id")}
    by_ord = {int(m["measure_index"]): m for m in all_ms}
    by_n: dict[str, list[dict]] = {}
    for m in all_ms:
        by_n.setdefault(str(m["measure_n"]), []).append(m)

    resolved_by_ord: dict[int, dict] = {}
    for sel in selectors:
        if sel.startswith("#"):
            mid = sel[1:]
            if not mid or mid not in by_id:
                raise KeyError(f"Unknown measure id {sel!r} in manifest")
            rec = by_id[mid]
        elif sel.startswith("@") and sel[1:].isdigit():
            ord_idx = int(sel[1:])
            if ord_idx not in by_ord:
                raise KeyError(f"Unknown measure ordinal {sel!r} in manifest")
            rec = by_ord[ord_idx]
        else:
            hits = by_n.get(str(sel), [])
            if not hits:
                raise KeyError(f"Unknown measure {sel!r} in manifest")
            if len(hits) > 1:
                raise ValueError(
                    f"Measure n={sel!r} is ambiguous ({len(hits)} hits); use '#xml:id' or '@ordinal'"
                )
            rec = hits[0]
        resolved_by_ord[int(rec["measure_index"])] = rec
    return [resolved_by_ord[k] for k in sorted(resolved_by_ord)]


def _resolve_svg_measure_box(pb: SvgPageBoxes, m_rec: dict):
    """Find the exact :class:`RenderedMeasureBox` for ``m_rec`` on a Verovio SVG page.

    When ``m_rec`` carries an explicit MEI ``measure_id``, only an exact SVG
    ``id`` match is accepted (never falling back to positional page order, which
    could select a neighboring measure after layout reflow).
    """
    mid = m_rec.get("measure_id") or ""
    if mid:
        for rm in pb.ordered_measures:
            if rm.svg_id == mid:
                return rm
        raise ValueError(
            f"Measure m.{m_rec.get('measure_n')} (index={m_rec.get('measure_index')}, id={mid!r}) "
            "was not found on the expected rendered Verovio SVG page"
        )
    svg_id = m_rec.get("vrv_svg_id") or ""
    if svg_id:
        for rm in pb.ordered_measures:
            if rm.svg_id == svg_id:
                return rm
    p_ord = m_rec.get("vrv_page_measure_ord")
    if p_ord is not None and 0 <= int(p_ord) < len(pb.ordered_measures):
        return pb.ordered_measures[int(p_ord)]
    raise ValueError(
        f"Measure m.{m_rec.get('measure_n')} (index={m_rec.get('measure_index')}, id={mid!r}) "
        "was not found in the rendered Verovio SVG page"
    )


def compute_vrv_crop_box(
    image_size: tuple[int, int],
    pb: SvgPageBoxes,
    measures: list[dict],
    staves: Sequence[int],
) -> tuple[int, int, int, int]:
    """Compute pixel crop box matching exact SVG measure & staff-band bounds."""
    pw, ph = image_size
    vsx, vsy = pw / pb.vb_w, ph / pb.vb_h
    rms = [_resolve_svg_measure_box(pb, m) for m in measures]
    mbs = [rm.measure_box for rm in rms]
    sb = rms[0].system_box or mbs[0]
    vx0 = max(0, int((min(b[0] for b in mbs) - 650) * vsx))
    vx1 = min(pw, int((max(b[2] for b in mbs) + 650) * vsx))

    rendered = rms[0].rendered_staves or measures[0].get("rendered_staves") or []
    st_ys: list[float] = []
    if staves and len(rendered) > 6:
        for rm in rms:
            for st in staves:
                if st in rm.staff_boxes:
                    st_ys.extend((rm.staff_boxes[st][1], rm.staff_boxes[st][3]))
    if st_ys:
        top, bottom = min(st_ys) - 950, max(st_ys) + 1150
    else:
        top, bottom = sb[1] - 550, sb[3] + 850
    return vx0, max(0, int(top * vsy)), vx1, min(ph, int(bottom * vsy))


def zoom_measures(
    run_dir: str | Path,
    measures: str | Sequence[int | str],
    *,
    out_prefix: str | Path,
    staves: Sequence[int] = (),
    highlight_ids: Sequence[str] = (),
    pad_lr: int = 220,
    color: str = "#c62828",
    barlines: bool = False,
    raster_width: int = 3200,
) -> dict:
    """Create zoomed facsimile + highlighted Verovio crops for one or more measures.

    Facsimile crops open each measure's own ``facs_surface_id`` image; Verovio
    crops open each measure's actual rendered ``vrv_page_index`` SVG.
    """
    work_dir = Path(run_dir).resolve()
    manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))
    pages_dir = Path(manifest["pages_dir"]) if manifest.get("pages_dir") else (work_dir / "pages")
    pages_meta_path = pages_dir / "pages_meta.json"
    pages_list = json.loads(pages_meta_path.read_text(encoding="utf-8")) if pages_meta_path.is_file() else []
    meta_by_surf = {p["surface_id"]: p for p in pages_list if p.get("surface_id")}
    meta_by_pidx = {p["page_index"]: p for p in pages_list if p.get("page_index")}
    staff_n_by_id = json.loads((work_dir / "pages_vrv" / "staff_n_by_id.json").read_text(encoding="utf-8"))

    selectors = parse_measures_spec(measures)
    ms = resolve_manifest_measures(manifest, selectors)
    stave_list = [int(s) for s in staves if int(s) > 0]
    hl_list = [x.strip() for x in highlight_ids if x and x.strip()]

    prefix = Path(out_prefix)
    if not prefix.is_absolute():
        prefix = work_dir / prefix
    prefix.parent.mkdir(parents=True, exist_ok=True)

    # 1. Facsimile crops grouped by (facs_surface_id, sys_index)
    facs_parts: list[Image.Image] = []
    for (surf_id, _sys), grp_iter in groupby(
        ms, key=lambda m: (m.get("facs_surface_id") or "", m.get("sys_index", 0))
    ):
        grp = list(grp_iter)
        pm = meta_by_surf.get(surf_id) if surf_id else meta_by_pidx.get(grp[0]["page_index"])
        boxes = [m["zone_box"] for m in grp if m.get("zone_box")]
        if pm is None or not boxes:
            continue
        rendered = grp[0].get("rendered_staves") or []
        n_rend = len(rendered)
        with Image.open(_open_page_image(pm, pages_dir)) as img:
            iw, ih = img.size
            sx = iw / (pm["graphic_w"] or iw)
            sy = ih / (pm["graphic_h"] or ih)
            ulx = min(b[0] for b in boxes)
            uly = min(b[1] for b in boxes)
            lrx = max(b[2] for b in boxes)
            lry = max(b[3] for b in boxes)
            sys_h = lry - uly
            matched_ords = [rendered.index(st) + 1 for st in stave_list if st in rendered] if stave_list else []
            if matched_ords and n_rend > 6:
                o_min, o_max = min(matched_ords), max(matched_ords)
                frac_top = max(0.0, (o_min - 1.8) / float(n_rend))
                frac_bot = min(1.0, (o_max + 1.35) / float(n_rend))
                cy0 = max(0, int((uly - 180 + frac_top * (sys_h + 360)) * sy))
                cy1 = min(ih, int((uly - 180 + frac_bot * (sys_h + 360)) * sy))
            else:
                cy0 = max(0, int((uly - 200) * sy))
                cy1 = min(ih, int((lry + 200) * sy))
            cx0 = max(0, int((ulx - pad_lr) * sx))
            cx1 = min(iw, int((lrx + pad_lr) * sx))
            facs_parts.append(img.crop((cx0, cy0, cx1, cy1)).convert("RGB"))

    # 2. Highlighted Verovio crops grouped by actual rendered (vrv_page_index, vrv_sys_on_page)
    fallback_staff_ns = [int(k) for k in manifest.get("staff_roles", {}) if str(k).isdigit()]
    vrv_parts: list[Image.Image] = []
    for (vpidx, _vsop), grp_iter in groupby(
        ms, key=lambda m: (m.get("vrv_page_index", m["page_index"]), m.get("vrv_sys_on_page", m["sys_on_page"]))
    ):
        grp = list(grp_iter)
        svg_path = work_dir / "pages_vrv" / f"p{vpidx:02d}.svg"
        svg_text = inject_highlight_css(
            svg_path.read_text(encoding="utf-8"),
            hl_list,
            color=color,
            barlines=barlines,
        )
        pb = parse_svg_page_boxes(
            svg_text.encode("utf-8"),
            staff_n_by_id,
            fallback_staff_ns=fallback_staff_ns,
        )
        vpng = rasterize_svg_to_image(svg_text, width=raster_width)
        box = compute_vrv_crop_box(vpng.size, pb, grp, stave_list)
        vrv_parts.append(vpng.crop(box).copy())

    result: dict = {}
    if facs_parts:
        facs_img = stitch_images(facs_parts)
        facs_out = Path(f"{prefix}_facs.jpg")
        facs_img.save(facs_out, quality=93)
        result["facs"] = str(facs_out)
        result["facs_size"] = list(facs_img.size)
    if vrv_parts:
        vrv_img = stitch_images(vrv_parts)
        vrv_out = Path(f"{prefix}_vrv.png")
        vrv_img.save(vrv_out)
        result["vrv"] = str(vrv_out)
        result["vrv_size"] = list(vrv_img.size)
    return result


def parse_staff_numbers(
    staff_str: str | None,
    xml_ids: Iterable[str] | None,
    el_loc: dict[str, tuple[int, str | None]],
    max_staff: int = 32,
) -> list[int]:
    """Infer integer staff numbers from ``xml_ids`` and a free-text ``staff`` label."""
    staves: set[int] = set()
    for x in xml_ids or ():
        loc = el_loc.get(x)
        if loc and loc[1] and str(loc[1]).isdigit():
            staves.add(int(loc[1]))
    for match in re.finditer(r"(?:st\.?\s*|staff\s*|(?<![\dA-Za-z]))([1-9][0-9]?)(?!\d)", str(staff_str or ""), re.I):
        num = int(match.group(1))
        if 1 <= num <= max_staff:
            staves.add(num)
    return sorted(staves)


def index_mei_element_locations(mei_path: str | Path) -> tuple[dict[str, tuple[int, str | None]], dict[int, etree._Element], set[str]]:
    """Map every ``xml:id`` in ``<music>`` to ``(1-based measure_index, staff_n)``."""
    tree = etree.parse(str(mei_path))
    all_ids = {el.get(XML_ID) for el in tree.iter() if el.get(XML_ID)}
    meas_by_ord: dict[int, etree._Element] = {}
    el_loc: dict[str, tuple[int, str | None]] = {}
    for ord_idx, m_el in enumerate(tree.iterfind(f".//{MEI_NS}music//{MEI_NS}measure"), 1):
        meas_by_ord[ord_idx] = m_el
        mid = m_el.get(XML_ID)
        if mid:
            el_loc[mid] = (ord_idx, None)
        for ch in m_el:
            tag = ch.tag.rsplit("}", 1)[-1] if isinstance(ch.tag, str) else ""
            if tag == "staff":
                sn = ch.get("n")
                for ev in ch.iter():
                    eid = ev.get(XML_ID)
                    if eid:
                        el_loc[eid] = (ord_idx, sn)
            else:
                cid = ch.get(XML_ID)
                if cid:
                    el_loc[cid] = (ord_idx, ch.get("staff"))
    return el_loc, meas_by_ord, all_ids


def canonical_selector(m_rec: dict, n_counts: collections.Counter) -> str:
    """Return an unambiguous selector (original ``@n``, ``#xml:id``, or ``@ordinal``) for ``m_rec``."""
    raw_n = str(m_rec["measure_n"])
    if n_counts[raw_n] == 1:
        return raw_n
    if m_rec.get("measure_id"):
        return f"#{m_rec['measure_id']}"
    return f"@{m_rec['measure_index']}"


def prepare_phase2(
    run_dir: str | Path,
    *,
    fid_prefix: str = "F",
    bonus_candidates: str | Path | list[dict] | None = None,
    workers: int = 4,
) -> dict:
    """Aggregate Phase-1 system JSONs, dump raw measure XML, and build zoomed crops."""
    work_dir = Path(run_dir).resolve()
    audit_dir = work_dir / "audit"
    xml_ctx_dir = audit_dir / "xml_ctx"
    crops_dir = work_dir / "review" / "crops"
    xml_ctx_dir.mkdir(parents=True, exist_ok=True)
    crops_dir.mkdir(parents=True, exist_ok=True)

    manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))
    mei_path = Path(manifest["mei"])
    el_loc, meas_by_ord, all_ids = index_mei_element_locations(mei_path)

    all_ms = [m for s in manifest["systems"] for m in s["measures"]]
    m_by_ord = {int(m["measure_index"]): m for m in all_ms}
    m_by_id = {m["measure_id"]: m for m in all_ms if m.get("measure_id")}
    n_counts = collections.Counter(str(m["measure_n"]) for m in all_ms)
    m_by_unique_n = {str(m["measure_n"]): m for m in all_ms if n_counts[str(m["measure_n"])] == 1}
    max_staff = max((int(k) for k in manifest.get("staff_roles", {}) if str(k).isdigit()), default=16)

    def _resolve_in_context(raw_token: object, sys_ms: list[dict], xml_ids: Sequence[str] = ()) -> dict | None:
        tok = ("" if raw_token is None else str(raw_token)).strip()
        if tok.startswith("#"):
            return m_by_id.get(tok[1:])
        if tok.startswith("@") and tok[1:].isdigit():
            return m_by_ord.get(int(tok[1:]))
        hits = [m for m in sys_ms if str(m["measure_n"]) == tok or str(m["measure"]) == tok]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            for xid in xml_ids:
                loc = el_loc.get(xid)
                if loc and loc[0] in m_by_ord:
                    return m_by_ord[loc[0]]
            return hits[0]
        return m_by_unique_n.get(tok)

    missing_sys: list[int] = []
    checked_ordinals: set[int] = set()
    raw_findings: list[dict] = []
    sys_summaries: list[dict] = []

    for s in manifest["systems"]:
        idx = s["sys_index"]
        f = audit_dir / f"sys_{idx:02d}.json"
        if not f.is_file():
            missing_sys.append(idx)
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        sys_ms = s["measures"]
        for tok in data.get("measures_checked", []):
            mm = _resolve_in_context(tok, sys_ms)
            if mm is not None:
                checked_ordinals.add(int(mm["measure_index"]))
        fs = data.get("findings", [])
        sys_summaries.append({
            "sys_index": idx,
            "page_label": s.get("page_label", str(s["page_index"])),
            "source_id": s.get("source_id", ""),
            "sys_on_page": s["sys_on_page"],
            "measures": [m["measure"] for m in sys_ms],
            "measure_indices": [int(m["measure_index"]) for m in sys_ms],
            "rendered_staves": s.get("rendered_staves", []),
            "clean_measures": data.get("clean_measures", []),
            "finding_count": len(fs),
            "notes": data.get("notes", ""),
        })
        for finding in fs:
            rec = dict(finding)
            rec["sys_index"] = idx
            mm = _resolve_in_context(rec.get("measure"), sys_ms, rec.get("xml_ids") or ())
            if mm is not None:
                rec["measure_index"] = int(mm["measure_index"])
                rec["measure_id"] = mm.get("measure_id") or ""
                rec["page_label"] = mm.get("page_label")
                rec["source_id"] = mm.get("source_id")
                rec["meter"] = mm.get("meter")
                rec.setdefault("zoom_measures", [canonical_selector(mm, n_counts)])
            raw_findings.append(rec)

    bonus_list: list[dict] = []
    if isinstance(bonus_candidates, list):
        bonus_list = bonus_candidates
    elif bonus_candidates is not None:
        bp = Path(bonus_candidates)
        if bp.is_file():
            loaded = json.loads(bp.read_text(encoding="utf-8"))
            bonus_list = loaded if isinstance(loaded, list) else loaded.get("candidates", [])

    deduped = list(raw_findings)
    existing_keys = {(r.get("measure_index", str(r["measure"])), tuple(sorted(r.get("xml_ids") or []))) for r in deduped}
    for b in bonus_list:
        mm = _resolve_in_context(b.get("measure"), all_ms, b.get("xml_ids") or ())
        ord_key = int(mm["measure_index"]) if mm else str(b["measure"])
        k = (ord_key, tuple(sorted(b.get("xml_ids") or [])))
        if k not in existing_keys:
            rec = dict(b)
            if mm is not None:
                rec["measure_index"] = int(mm["measure_index"])
                rec["measure_id"] = mm.get("measure_id") or ""
                rec["sys_index"] = mm["sys_index"]
                rec["page_label"] = mm.get("page_label")
                rec["source_id"] = mm.get("source_id")
                rec["meter"] = mm.get("meter")
                rec.setdefault("zoom_measures", [canonical_selector(mm, n_counts)])
            deduped.append(rec)

    # Auto-detect cross-measure spans from canonical measure_index + xml_ids
    for r in deduped:
        ords: set[int] = set()
        if r.get("measure_index") is not None:
            ords.add(int(r["measure_index"]))
        if r.get("measure_end") is not None:
            end_mm = _resolve_in_context(r["measure_end"], all_ms)
            if end_mm is not None:
                ords.add(int(end_mm["measure_index"]))
        for x in r.get("xml_ids") or ():
            loc = el_loc.get(x)
            if loc:
                ords.add(loc[0])
        if ords:
            ordered = [m_by_ord[o] for o in sorted(ords) if o in m_by_ord]
            r["measure_index"] = int(ordered[0]["measure_index"])
            r["measure_indices"] = [int(m["measure_index"]) for m in ordered]
            r["measure"] = ordered[0]["measure"]
            r["measure_id"] = ordered[0].get("measure_id") or ""
            r["zoom_measures"] = [canonical_selector(m, n_counts) for m in ordered]
            if len(ordered) > 1:
                r["measure_end"] = ordered[-1]["measure"]
                r["page_label"] = ordered[0].get("page_label")
                if ordered[0].get("source_id") and ordered[0].get("source_id") != ordered[-1].get("source_id"):
                    r["source_id"] = f"{ordered[0]['source_id']}→{ordered[-1]['source_id']}"

    deduped.sort(key=lambda r: (int(r.get("measure_index", 10**9)), str(r.get("staff", "")), str(r.get("category", ""))))
    for i, r in enumerate(deduped, 1):
        r["fid"] = f"{fid_prefix}{i:03d}"

    zoom_jobs: list[tuple[dict, list[int]]] = []
    for r in deduped:
        ords = r.get("measure_indices") or ([int(r["measure_index"])] if r.get("measure_index") is not None else [])
        xml_parts = [
            re.sub(r'\s+xmlns(:\w+)?="[^"]*"', "", etree.tostring(meas_by_ord[o], encoding="unicode"))
            for o in ords
            if o in meas_by_ord
        ]
        ctx_path = xml_ctx_dir / f"{r['fid']}.xml"
        ctx_path.write_text("\n\n".join(xml_parts) + ("\n" if xml_parts else ""), encoding="utf-8")
        r["xml_ctx"] = f"audit/xml_ctx/{r['fid']}.xml"
        r["invalid_xml_ids"] = [x for x in (r.get("xml_ids") or ()) if x not in all_ids]
        staves = parse_staff_numbers(r.get("staff"), r.get("xml_ids"), el_loc, max_staff=max_staff)
        r["parsed_staves"] = staves
        zoom_jobs.append((r, staves))

    def _run_zoom(pair: tuple[dict, list[int]]) -> tuple[str, dict]:
        item, staves = pair
        fid = item["fid"]
        st_use = list(staves) if 1 <= len(staves) <= 4 else []
        m_spec = item.get("zoom_measures") or [f"@{item['measure_index']}"]
        info = zoom_measures(
            work_dir,
            m_spec,
            out_prefix=f"review/crops/{fid}",
            staves=st_use,
            highlight_ids=item.get("xml_ids") or (),
            color="#c62828",
            barlines=(item.get("category") == "clef_barline"),
        )
        return fid, info

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        crop_results = dict(pool.map(_run_zoom, zoom_jobs))

    for r in deduped:
        fid = r["fid"]
        info = crop_results[fid]
        if "facs" in info:
            r["zoom_facs"] = f"review/crops/{fid}_facs.jpg"
        if "vrv" in info:
            r["zoom_vrv"] = f"review/crops/{fid}_vrv.png"
        r["crop_sizes"] = {k: info[f"{k}_size"] for k in ("facs", "vrv") if f"{k}_size" in info}

    all_ordinals = {int(m["measure_index"]) for m in all_ms}
    missing_ords = sorted(all_ordinals - checked_ordinals)
    out = {
        "total_systems": manifest["total_systems"],
        "audited_systems": len(sys_summaries),
        "missing_systems": missing_sys,
        "total_measures": manifest["total_measures"],
        "checked_measures_count": len(checked_ordinals),
        "checked_measure_indices": sorted(checked_ordinals),
        "missing_measure_indices": missing_ords,
        "missing_measures": [m_by_ord[o]["measure"] for o in missing_ords],
        "candidate_count": len(deduped),
        "by_category": dict(collections.Counter(r["category"] for r in deduped)),
        "by_severity": dict(collections.Counter(r["severity"] for r in deduped)),
        "systems": sys_summaries,
        "candidates": deduped,
    }
    (audit_dir / "phase1_combined.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return out
