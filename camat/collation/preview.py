"""Isolated batch-partitioned rendering of proposed MEI previews for 3-pane review."""
from __future__ import annotations

import collections
from concurrent.futures import ThreadPoolExecutor
import io
from itertools import groupby
import json
import os
from pathlib import Path
import tempfile
from typing import Sequence

from lxml import etree
import verovio

from .patches import (
    PatchError,
    ProposalRegistry,
    apply_proposals,
    load_proposals,
    partition_disjoint_proposals,
    sha256_bytes,
)
from .prep import COLLATION_VEROVIO_OPTIONS, MEI_NS, XML_ID
from .svg_crop import (
    SvgPageBoxes,
    compare_ink_masks,
    inject_highlight_css,
    parse_svg_page_boxes,
    patch_svg_fonts,
    rasterize_svg_to_image,
    stitch_images,
)
from .zoom import (
    canonical_selector,
    compute_vrv_crop_box,
    index_mei_element_locations,
    parse_measures_spec,
    parse_staff_numbers,
    resolve_manifest_measures,
    zoom_measures,
)

PROPOSED_HIGHLIGHT_GREEN = "#157a3c"


def _write_bytes_atomic(dest: Path, data: bytes) -> None:
    """Write ``data`` to ``dest`` atomically via a unique temporary file in the same directory."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_path, dest)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _render_proposed_pages(
    tk,
    mei_text: str,
    target_measures: Sequence[dict],
    fallback_staff_ns: list[int],
    total_manifest_measures: int,
) -> tuple[dict[int, tuple[str, SvgPageBoxes]], dict[int, tuple[int, object]]]:
    """Render proposed pages and locate every target measure's actual proposed page & SVG box.

    Starts with the target measures' baseline pages; if any explicit target ID
    moved to another page due to layout reflow (or an ID-less measure needs
    global ordering), renders the remaining proposed pages so crops always
    frame the exact target measure rather than falling back to a neighbor.
    """
    root = etree.fromstring(mei_text.encode("utf-8"))
    staff_n_by_id = {
        staff.get(XML_ID): int(staff.get("n"))
        for staff in root.iterfind(f".//{MEI_NS}music//{MEI_NS}staff")
        if staff.get(XML_ID) and (staff.get("n") or "").isdigit()
    }
    measure_staff_ns: dict[str, list[int]] = {}
    for m_el in root.iterfind(f".//{MEI_NS}music//{MEI_NS}measure"):
        mid = m_el.get(XML_ID)
        if mid:
            sns = [int(st.get("n")) for st in m_el.findall(f"{MEI_NS}staff") if (st.get("n") or "").isdigit()]
            if sns:
                measure_staff_ns[mid] = sns

    if not tk.loadData(mei_text):
        raise PatchError("Verovio could not load proposed MEI")
    actual_pages = tk.getPageCount()
    if actual_pages < 1:
        raise PatchError("Verovio produced zero pages for proposed MEI")

    rendered: dict[int, tuple[str, SvgPageBoxes]] = {}
    by_id: dict[str, tuple[int, object]] = {}

    def _ensure_page(pidx: int) -> None:
        if pidx in rendered or pidx < 1 or pidx > actual_pages:
            return
        svg = patch_svg_fonts(tk.renderToSVG(pidx))
        pb = parse_svg_page_boxes(
            svg.encode("utf-8"),
            staff_n_by_id,
            measure_staff_ns=measure_staff_ns,
            fallback_staff_ns=fallback_staff_ns,
        )
        rendered[pidx] = (svg, pb)
        for rm in pb.ordered_measures:
            if rm.svg_id and rm.svg_id not in by_id:
                by_id[rm.svg_id] = (pidx, rm)

    needed_pages = {
        min(actual_pages, max(1, int(m.get("vrv_page_index", m["page_index"]))))
        for m in target_measures
    }
    for pidx in sorted(needed_pages):
        _ensure_page(pidx)

    # Check whether every target measure was located on its baseline page; if not, scan all pages
    missing_explicit = any(m.get("measure_id") and m["measure_id"] not in by_id for m in target_measures)
    has_idless = any(not m.get("measure_id") for m in target_measures)
    if missing_explicit or (has_idless and len(rendered) < actual_pages):
        for pidx in range(1, actual_pages + 1):
            _ensure_page(pidx)

    ordered_all: list[tuple[int, object]] = []
    if len(rendered) == actual_pages:
        for pidx in range(1, actual_pages + 1):
            for rm in rendered[pidx][1].ordered_measures:
                ordered_all.append((pidx, rm))

    located: dict[int, tuple[int, object]] = {}
    for m in target_measures:
        m_ord = int(m["measure_index"])
        if m_ord in located:
            continue
        mid = m.get("measure_id") or ""
        if mid:
            hit = by_id.get(mid)
            if hit is None:
                raise PatchError(
                    f"Target measure m.{m.get('measure_n')} (#{mid}) was not rendered in proposed MEI"
                )
            located[m_ord] = hit
        else:
            # ID-less measure: prefer global position across all pages when counts match
            pos_idx = m.get("_manifest_pos")
            if ordered_all and len(ordered_all) == total_manifest_measures and pos_idx is not None:
                located[m_ord] = ordered_all[int(pos_idx)]
            else:
                bp = int(m.get("vrv_page_index", m["page_index"]))
                _ensure_page(bp)
                if bp not in rendered:
                    raise PatchError(
                        f"Target ID-less measure m.{m.get('measure_n')} (@{m_ord}) page {bp} out of range (1..{actual_pages})"
                    )
                pb = rendered[bp][1]
                p_ord = m.get("vrv_page_measure_ord")
                if p_ord is not None and 0 <= int(p_ord) < len(pb.ordered_measures):
                    located[m_ord] = (bp, pb.ordered_measures[int(p_ord)])
                else:
                    raise PatchError(
                        f"Target ID-less measure m.{m.get('measure_n')} (@{m_ord}) could not be located in proposed MEI"
                    )
    return rendered, located


def _effective_item_targets(
    item: dict | None,
    touched_selectors: Sequence[str],
    manifest: dict,
    el_loc: dict[str, tuple[int, str | None]],
    n_counts: collections.Counter,
    max_staff: int,
) -> tuple[list[dict], list[int], list[str], str, bool]:
    """Return ``(measures, staves, current_hl_ids, category, needs_current_refresh)``."""
    v = (item.get("verification") or {}) if item else {}
    cat = (v.get("category") or (item.get("category") if item else "")) or ""
    p1_ids = list(item.get("xml_ids") or ()) if item else []
    cur_ids = list(v["verified_xml_ids"]) if "verified_xml_ids" in v else p1_ids
    staff_str = item.get("staff", "") if item else ""
    staves = parse_staff_numbers(staff_str, cur_ids, el_loc, max_staff=max_staff) if item else []
    if len(staves) > 4:
        staves = []

    raw_selectors: list[str] = list(parse_measures_spec(touched_selectors))
    if item:
        if item.get("zoom_measures"):
            raw_selectors.extend(parse_measures_spec(item["zoom_measures"]))
        elif item.get("measure_index") is not None:
            raw_selectors.append(f"@{item['measure_index']}")
        else:
            raw_selectors.append(str(item["measure"]))
        for xid in cur_ids:
            loc = el_loc.get(xid)
            if loc:
                raw_selectors.append(f"@{loc[0]}")

    measures = resolve_manifest_measures(manifest, raw_selectors)

    p1_ords = set(item.get("measure_indices") or ()) if item else set()
    if item and not p1_ords and item.get("measure_index") is not None:
        p1_ords = {int(item["measure_index"])}
    new_ords = {int(m["measure_index"]) for m in measures}
    p1_staves = list(item.get("parsed_staves") or ()) if item else []
    if len(p1_staves) > 4:
        p1_staves = []

    needs_refresh = bool(
        item is not None
        and (
            cur_ids != p1_ids
            or cat != (item.get("category") or "")
            or staves != p1_staves
            or (p1_ords and new_ords != p1_ords)
        )
    )
    return measures, staves, cur_ids, cat, needs_refresh


def render_previews(
    run_dir: str | Path,
    proposals_path: str | Path | ProposalRegistry,
    *,
    fids: Sequence[str] | None = None,
    phase2_path: str | Path | None = None,
    out_crops_dir: str | Path | None = None,
    out_meta: str | Path | None = None,
    raster_width: int = 3200,
    workers: int = 4,
    check_combined: bool = True,
) -> dict:
    """Render isolated green-highlighted ``<FID>_prop.png`` crops.

    Proposals sharing a rendered Verovio page (under ``breaks="encoded"``) are
    always placed in separate batches so edits in one bar never shift the
    layout of another finding's preview crop. Under non-encoded breaks
    (``breaks="auto"``), every finding renders in complete isolation.

    Geometry pixel diffs (``changed_pixels``, ``visual_diff_pct``) are computed
    on **unhighlighted** current-vs-proposed renders so switching red to green
    highlights produces zero antialiasing false diffs.
    """
    work_dir = Path(run_dir).resolve()
    manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))
    mei_path = Path(manifest["mei"])
    raw_bytes = mei_path.read_bytes()
    actual_sha = sha256_bytes(raw_bytes)
    text = raw_bytes.decode("utf-8")

    registry = (
        proposals_path
        if isinstance(proposals_path, ProposalRegistry)
        else load_proposals(proposals_path)
    )
    if manifest.get("baseline_sha256") and manifest["baseline_sha256"] != actual_sha:
        raise PatchError(
            f"Stale collation run: manifest baseline is {manifest['baseline_sha256']} "
            f"but live MEI has {actual_sha}; re-run 'camat-collate prep'"
        )
    if registry.baseline_sha256 != actual_sha:
        raise PatchError(
            f"Baseline MEI SHA-256 mismatch: file has {actual_sha}, "
            f"proposals expect {registry.baseline_sha256}"
        )

    selected = list(registry.order) if fids is None else list(fids)
    if len(set(selected)) != len(selected) or set(selected) - registry.proposals.keys():
        raise PatchError("Selected fids must be distinct active proposal IDs")

    if check_combined and len(selected) > 1:
        apply_proposals(text, registry, selected, document_path=mei_path)

    items_by_fid: dict[str, dict] = {}
    p2_candidate = Path(phase2_path) if phase2_path else (work_dir / "audit" / "phase2_verified.json")
    p1_candidate = work_dir / "audit" / "phase1_combined.json"
    if p2_candidate.is_file():
        p2_data = json.loads(p2_candidate.read_text(encoding="utf-8"))
        items_by_fid = {it["fid"]: it for it in p2_data.get("items", [])}
    elif p1_candidate.is_file():
        p1_data = json.loads(p1_candidate.read_text(encoding="utf-8"))
        items_by_fid = {it["fid"]: it for it in p1_data.get("candidates", [])}

    all_ms = [m for s in manifest["systems"] for m in s["measures"]]
    manifest_pos_by_ord = {int(m["measure_index"]): i for i, m in enumerate(all_ms)}
    total_manifest_measures = len(all_ms)
    n_counts = collections.Counter(str(m["measure_n"]) for m in all_ms)
    max_staff = max((int(k) for k in manifest.get("staff_roles", {}) if str(k).isdigit()), default=16)
    el_loc, _meas_by_ord, _all_ids = index_mei_element_locations(mei_path)
    staff_n_by_id = json.loads((work_dir / "pages_vrv" / "staff_n_by_id.json").read_text(encoding="utf-8"))

    crops_dir = Path(out_crops_dir).resolve() if out_crops_dir else (work_dir / "review" / "crops")
    meta_path = Path(out_meta).resolve() if out_meta else (work_dir / "audit" / "proposed_meta.json")
    crops_dir.mkdir(parents=True, exist_ok=True)
    meta_path.parent.mkdir(parents=True, exist_ok=True)

    # Precompute effective target measures & Verovio page-level conflict keys
    targets_by_fid: dict[str, tuple[list[dict], list[int], list[str], str, bool]] = {}
    conflict_keys_by_fid: dict[str, set[object]] = {}
    for fid in selected:
        prop = registry.proposals[fid]
        measures_raw, staves, cur_ids, cat, needs_refresh = _effective_item_targets(
            items_by_fid.get(fid), prop.measures, manifest, el_loc, n_counts, max_staff
        )
        measures = [
            {**m, "_manifest_pos": manifest_pos_by_ord.get(int(m["measure_index"]))}
            for m in measures_raw
        ]
        targets_by_fid[fid] = (measures, staves, cur_ids, cat, needs_refresh)
        # Page-level isolation: any two findings touching the same Verovio page go to different batches
        conflict_keys_by_fid[fid] = {
            ("vrv_page", int(m.get("vrv_page_index", m["page_index"]))) for m in measures
        }

    vrv_opts = {**COLLATION_VEROVIO_OPTIONS, **manifest.get("verovio_options", {})}
    isolate_all = vrv_opts.get("breaks", "encoded") != "encoded"
    batches = partition_disjoint_proposals(
        registry,
        selected,
        mei_text=text,
        conflict_keys_by_fid=conflict_keys_by_fid,
        isolate_all=isolate_all,
    )

    verovio.enableLog(verovio.LOG_ERROR)
    tk = verovio.toolkit()
    tk.setOptions(vrv_opts)

    # Cache unhighlighted baseline page SVGs + raster crops for clean geometry comparison
    fallback_staff_ns = [int(k) for k in manifest.get("staff_roles", {}) if str(k).isdigit()]
    base_svg_cache: dict[int, tuple[str, SvgPageBoxes]] = {}

    def _baseline_page(vpidx: int) -> tuple[str, SvgPageBoxes]:
        if vpidx not in base_svg_cache:
            svg_text = (work_dir / "pages_vrv" / f"p{vpidx:02d}.svg").read_text(encoding="utf-8")
            base_svg_cache[vpidx] = (
                svg_text,
                parse_svg_page_boxes(
                    svg_text.encode("utf-8"),
                    staff_n_by_id,
                    fallback_staff_ns=fallback_staff_ns,
                ),
            )
        return base_svg_cache[vpidx]

    metadata: dict[str, dict] = {}

    def _render_one(
        fid: str,
        result: dict,
        pages_rendered: dict[int, tuple[str, SvgPageBoxes]],
        prop_locs: dict[int, tuple[int, object]],
    ) -> tuple[str, dict]:
        measures, staves, cur_ids, cat, needs_refresh = targets_by_fid[fid]
        selectors = [canonical_selector(m, n_counts) for m in measures]

        # Refresh current facsimile + red-highlighted Verovio crops under image-content-hashed names if Phase 2 revised targets
        refreshed_paths: dict[str, object] = {}
        if needs_refresh:
            with tempfile.TemporaryDirectory(dir=crops_dir, prefix=f".{fid}_cur_") as td:
                z_info = zoom_measures(
                    work_dir,
                    selectors,
                    out_prefix=Path(td) / "crop",
                    staves=staves,
                    highlight_ids=cur_ids,
                    color="#c62828",
                    barlines=(cat == "clef_barline"),
                    raster_width=raster_width,
                )
                if "facs" in z_info:
                    facs_bytes = Path(z_info["facs"]).read_bytes()
                    facs_file = crops_dir / f"{fid}_cur_{sha256_bytes(facs_bytes)[:12]}_facs.jpg"
                    _write_bytes_atomic(facs_file, facs_bytes)
                    refreshed_paths["current_facs_path"] = os.path.relpath(facs_file, meta_path.parent)
                    refreshed_paths["current_facs_size"] = z_info["facs_size"]
                if "vrv" in z_info:
                    vrv_bytes = Path(z_info["vrv"]).read_bytes()
                    vrv_file = crops_dir / f"{fid}_cur_{sha256_bytes(vrv_bytes)[:12]}_vrv.png"
                    _write_bytes_atomic(vrv_file, vrv_bytes)
                    refreshed_paths["current_vrv_path"] = os.path.relpath(vrv_file, meta_path.parent)
                    refreshed_paths["current_vrv_size"] = z_info["vrv_size"]

        # Proposed crops grouped by each measure's ACTUAL proposed page & system (handles reflow cleanly!)
        prop_measures = []
        for m in measures:
            p_page, p_rm = prop_locs[int(m["measure_index"])]
            prop_measures.append({
                **m,
                "vrv_page_index": p_page,
                "vrv_sys_on_page": p_rm.sys_on_page,
                "vrv_svg_id": p_rm.svg_id,
                "vrv_page_measure_ord": p_rm.page_measure_ord,
            })

        prop_parts = []
        prop_plain_parts = []
        for (vpidx, _vsop), grp_iter in groupby(
            prop_measures, key=lambda m: (m["vrv_page_index"], m["vrv_sys_on_page"])
        ):
            grp = list(grp_iter)
            svg, pb = pages_rendered[vpidx]
            hl_svg = inject_highlight_css(
                svg,
                result["highlight_ids"],
                color=PROPOSED_HIGHLIGHT_GREEN,
                barlines=(cat == "clef_barline"),
            )
            img_hl = rasterize_svg_to_image(hl_svg, width=raster_width)
            box = compute_vrv_crop_box(img_hl.size, pb, grp, staves)
            prop_parts.append(img_hl.crop(box).copy())

            img_plain = rasterize_svg_to_image(svg, width=raster_width)
            prop_plain_parts.append(img_plain.crop(box).copy())

        # Baseline unhighlighted crops grouped by baseline page & system
        base_plain_parts = []
        for (vpidx, _vsop), grp_iter in groupby(
            measures, key=lambda m: (m.get("vrv_page_index", m["page_index"]), m.get("vrv_sys_on_page", m["sys_on_page"]))
        ):
            grp = list(grp_iter)
            b_svg, b_pb = _baseline_page(vpidx)
            b_img = rasterize_svg_to_image(b_svg, width=raster_width)
            b_box = compute_vrv_crop_box(b_img.size, b_pb, grp, staves)
            base_plain_parts.append(b_img.crop(b_box).copy())

        proposed = stitch_images(prop_parts)
        buf = io.BytesIO()
        proposed.save(buf, format="PNG")
        prop_bytes = buf.getvalue()
        # Content-addressed filename derived from rendered PNG bytes prevents overwriting prior published crops
        prop_file = crops_dir / f"{fid}_prop_{sha256_bytes(prop_bytes)[:12]}.png"
        _write_bytes_atomic(prop_file, prop_bytes)

        pixels, pct = compare_ink_masks(stitch_images(base_plain_parts), stitch_images(prop_plain_parts))
        entry = {
            **result,
            "prop_path": os.path.relpath(prop_file, meta_path.parent),
            "prop_size": list(proposed.size),
            "changed_pixels": pixels,
            "visual_diff_pct": pct,
            "crop_measures": selectors,
            **refreshed_paths,
        }
        return fid, entry

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for batch in batches:
            proposed_text, results = apply_proposals(text, registry, batch, document_path=mei_path)
            batch_targets: list[dict] = [
                m for res in results for m in targets_by_fid[res["fid"]][0]
            ]
            pages_rendered, prop_locs = _render_proposed_pages(
                tk,
                proposed_text,
                batch_targets,
                fallback_staff_ns,
                total_manifest_measures,
            )
            jobs = [
                pool.submit(_render_one, res["fid"], res, pages_rendered, prop_locs)
                for res in results
            ]
            for job in jobs:
                fid, entry = job.result()
                metadata[fid] = entry

    ordered = {fid: metadata[fid] for fid in selected}
    # Atomic publish via unique temp file only after every crop succeeds
    _write_bytes_atomic(meta_path, (json.dumps(ordered, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    return {
        "rendered": len(ordered),
        "batches": len(batches),
        "out_crops_dir": str(crops_dir),
        "out_meta": str(meta_path),
        "items": ordered,
    }
