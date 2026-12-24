"""Bridge a ``camat-collate`` run directory into ``camat-review-page`` v2."""
from __future__ import annotations

import collections
import json
import os
from pathlib import Path
import re

from .patches import sha256_bytes
from .zoom import (
    canonical_selector,
    index_mei_element_locations,
    parse_staff_numbers,
    resolve_manifest_measures,
    zoom_measures,
)
from ..review_page import build_review_page


def _staff_label(staff: str) -> str:
    s = str(staff or "").strip()
    if not s:
        return ""
    if s.lower().startswith("all"):
        return "all staves"
    return "st." + re.sub(r"^st\.?\s*", "", s, flags=re.I)


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (cleaned or "collation-review")[:64]


def _default_storage_key(work_label: str, baseline_sha: str, findings_spec: list[dict]) -> str:
    """Bind default localStorage key to baseline + ordered finding IDs & proposal hashes."""
    payload = {
        "baseline_sha256": baseline_sha,
        "findings": [
            {
                "id": f["id"],
                "measure": f.get("measure", ""),
                "category": f.get("category", ""),
                "proposal_hash": f.get("proposal_hash", ""),
                "proposed_fix": f.get("proposed_fix", ""),
            }
            for f in findings_spec
        ],
    }
    digest = sha256_bytes(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8"))[:8]
    prefix = _slug(work_label)[:55].rstrip("-") or "review"
    return f"{prefix}-{digest}"


def build_collation_review(
    run_dir: str | Path,
    out_dir: str | Path,
    *,
    title: str | None = None,
    storage_key: str | None = None,
    source_label: str = "Facsimile",
    current_label: str = "Current MEI (Verovio, target in red)",
    proposed_label: str = "Proposed MEI (Verovio, change in green)",
    phase2_path: str | Path | None = None,
    meta_path: str | Path | None = None,
    rechecks_path: str | Path | None = None,
    marks_file: str | Path | None = None,
    conventions_path: str | Path | None = None,
    include_systems: bool = True,
) -> dict:
    """Assemble a v2 3-pane collation review spec from ``run_dir`` and build ``out_dir``."""
    work_dir = Path(run_dir).resolve()
    audit_dir = work_dir / "audit"
    manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))
    p1_file = audit_dir / "phase1_combined.json"
    phase1 = json.loads(p1_file.read_text(encoding="utf-8")) if p1_file.is_file() else {}

    p2_file = Path(phase2_path) if phase2_path else (audit_dir / "phase2_verified.json")
    if p2_file.is_file():
        items = json.loads(p2_file.read_text(encoding="utf-8")).get("items", [])
    else:
        items = phase1.get("candidates", [])

    rec_file = Path(rechecks_path) if rechecks_path else (audit_dir / "rechecks.json")
    rechecks_raw = json.loads(rec_file.read_text(encoding="utf-8")) if rec_file.is_file() else {}

    m_file = Path(meta_path) if meta_path else (audit_dir / "proposed_meta.json")
    proposals_meta = json.loads(m_file.read_text(encoding="utf-8")) if m_file.is_file() else {}

    conventions: list[dict] = []
    if conventions_path is not None:
        cp = Path(conventions_path)
        if cp.is_file():
            loaded_c = json.loads(cp.read_text(encoding="utf-8"))
            conventions = loaded_c if isinstance(loaded_c, list) else loaded_c.get("conventions", [])

    accepted: list[dict] = []
    rejected: list[dict] = []
    for item in items:
        fid = item["fid"]
        ver = item.get("verification") or {}
        is_fp = ver.get("verdict") == "false_positive" or (
            rechecks_raw.get(fid, {}).get("verdict") == "false_positive"
        )
        (rejected if is_fp else accepted).append(item)

    all_ms_list = [m for s in manifest["systems"] for m in s["measures"]]
    all_ms_by_ord = {int(m["measure_index"]): m for m in all_ms_list}
    all_ms_by_id = {m["measure_id"]: m for m in all_ms_list if m.get("measure_id")}
    ord_to_sys = {int(m["measure_index"]): int(m["sys_index"]) for m in all_ms_list}
    n_counts = collections.Counter(str(m["measure_n"]) for m in all_ms_list)
    all_ms_unique_n = {str(m["measure_n"]): m for m in all_ms_list if n_counts[str(m["measure_n"])] == 1}
    max_staff = max((int(k) for k in manifest.get("staff_roles", {}) if str(k).isdigit()), default=16)

    # Lazy-load MEI element locations only if any Phase-2 finding was revised without a preview refresh
    el_loc_cache: dict[str, tuple[int, str | None]] | None = None

    def _get_el_loc() -> dict[str, tuple[int, str | None]]:
        nonlocal el_loc_cache
        if el_loc_cache is None:
            el_loc_cache, _, _ = index_mei_element_locations(manifest["mei"])
        return el_loc_cache

    findings_spec: list[dict] = []
    affected_bar_keys: set[object] = set()
    by_sys: dict[int, list[str]] = {}
    n_encoding = 0
    n_print_notes = 0

    for it in accepted:
        fid = it["fid"]
        v = it.get("verification") or {}
        m_str = str(it["measure"])
        m_end = it.get("measure_end")
        m_label = f"m.{m_str}→{m_end}" if (m_end is not None and str(m_end) != m_str) else f"m.{m_str}"
        cat = v.get("category") or it.get("category") or "other"
        sev = v.get("severity") or it.get("severity") or "medium"
        conf = v.get("confidence") or it.get("confidence") or ""
        verdict = v.get("verdict") or "unverified"
        is_pn = cat == "print_note"

        m_rec = (
            all_ms_by_ord.get(int(it["measure_index"]))
            if it.get("measure_index") is not None
            else (all_ms_by_id.get(it.get("measure_id") or "") or all_ms_unique_n.get(m_str, {}))
        ) or {}

        p1_ids = list(it.get("xml_ids") or ())
        ids = list(v["verified_xml_ids"]) if "verified_xml_ids" in v else p1_ids
        proposal = proposals_meta.get(fid)

        # Collect EVERY measure ordinal & system spanned by this finding (including revised Phase-2 & preview targets)
        item_ords: set[int] = set()
        if it.get("measure_indices"):
            item_ords.update(int(o) for o in it["measure_indices"])
        elif m_rec.get("measure_index") is not None:
            item_ords.add(int(m_rec["measure_index"]))
        if proposal:
            for key_name in ("crop_measures", "touched_measures"):
                if proposal.get(key_name):
                    for touched_m in resolve_manifest_measures(manifest, proposal[key_name]):
                        item_ords.add(int(touched_m["measure_index"]))
        if v and ids != p1_ids:
            el_loc_v = _get_el_loc()
            for xid in ids:
                loc = el_loc_v.get(xid)
                if loc:
                    item_ords.add(int(loc[0]))

        touched_systems = {ord_to_sys[o] for o in item_ords if o in ord_to_sys}
        if not touched_systems and it.get("sys_index") is not None:
            touched_systems.add(int(it["sys_index"]))
        sys_tag = f"{fid} {m_label}"
        for s_idx in sorted(touched_systems):
            by_sys.setdefault(s_idx, []).append(sys_tag)

        if is_pn:
            n_print_notes += 1
        else:
            n_encoding += 1
            if item_ords:
                affected_bar_keys.update(item_ords)
            else:
                affected_bar_keys.add(m_rec.get("measure_index", m_str))
        pr = v.get("verified_print_reading") or it.get("print_reading") or ""
        mr = v.get("verified_mei_reading") or it.get("mei_reading") or ""
        fix = v.get("verified_proposed_fix") or it.get("proposed_fix") or ""
        vnote = v.get("verifier_note") or ""

        facs_rel = it.get("zoom_facs") or it.get("zoom_bsb") or f"review/crops/{fid}_facs.jpg"
        vrv_rel = it.get("zoom_vrv") or f"review/crops/{fid}_vrv.png"
        sizes = dict(it.get("crop_sizes", {}))
        facs_sz = sizes.get("facs") or sizes.get("bsb")
        vrv_sz = sizes.get("vrv")

        # Prefer refreshed crops rendered by preview.py for revised Phase-2 targets
        if proposal and proposal.get("current_vrv_path"):
            cand_vrv = (m_file.parent / proposal["current_vrv_path"]).resolve()
            if cand_vrv.is_file():
                vrv_rel = os.path.relpath(cand_vrv, work_dir)
                vrv_sz = proposal.get("current_vrv_size") or vrv_sz
            if proposal.get("current_facs_path"):
                cand_facs = (m_file.parent / proposal["current_facs_path"]).resolve()
                if cand_facs.is_file():
                    facs_rel = os.path.relpath(cand_facs, work_dir)
                    facs_sz = proposal.get("current_facs_size") or facs_sz
        elif v and (ids != p1_ids or cat != (it.get("category") or "")):
            # Revised Phase-2 finding without preview refresh: re-zoom using verified xml_ids!
            el_loc = _get_el_loc()
            staves = parse_staff_numbers(it.get("staff", ""), ids, el_loc, max_staff=max_staff)
            st_use = staves if 1 <= len(staves) <= 4 else []
            ords: set[int] = set(it.get("measure_indices") or ())
            if it.get("measure_index") is not None:
                ords.add(int(it["measure_index"]))
            for xid in ids:
                loc = el_loc.get(xid)
                if loc:
                    ords.add(loc[0])
            selectors = (
                [canonical_selector(all_ms_by_ord[o], n_counts) for o in sorted(ords) if o in all_ms_by_ord]
                or it.get("zoom_measures")
                or [m_str]
            )
            refreshed = zoom_measures(
                work_dir,
                selectors,
                out_prefix=f"review/crops/{fid}_verified",
                staves=st_use,
                highlight_ids=ids,
                color="#c62828",
                barlines=(cat == "clef_barline"),
            )
            if "facs" in refreshed:
                facs_rel = os.path.relpath(refreshed["facs"], work_dir)
                facs_sz = refreshed.get("facs_size")
            if "vrv" in refreshed:
                vrv_rel = os.path.relpath(refreshed["vrv"], work_dir)
                vrv_sz = refreshed.get("vrv_size")

        source_obj: dict = {
            "src": facs_rel,
            "caption": f"{source_label} (p.{it.get('page_label', '?')} {m_label})",
        }
        if facs_sz and len(facs_sz) == 2:
            source_obj["width"], source_obj["height"] = int(facs_sz[0]), int(facs_sz[1])
        full_facs = m_rec.get("facs_measure_crop") or m_rec.get("bsb_measure_crop")
        if full_facs and (work_dir / full_facs).is_file():
            source_obj["full_src"] = full_facs

        current_obj: dict = {
            "src": vrv_rel,
            "caption": current_label,
        }
        if vrv_sz and len(vrv_sz) == 2:
            current_obj["width"], current_obj["height"] = int(vrv_sz[0]), int(vrv_sz[1])
        full_vrv = m_rec.get("vrv_measure_crop")
        if full_vrv and (work_dir / full_vrv).is_file():
            current_obj["full_src"] = full_vrv

        # Score-only fallback when facsimile was skipped
        if not (work_dir / facs_rel).is_file() and (work_dir / vrv_rel).is_file():
            source_obj["src"] = vrv_rel
            source_obj["caption"] = f"Score context ({m_label})"

        proposed_obj = None
        xml_diff = ""
        proposal_hash = ""
        visual_expected = True
        deleted_ids: list[str] = []
        highlight_ids: list[str] = []
        if not is_pn and proposal:
            xml_diff = proposal.get("xml_diff", "")
            proposal_hash = proposal.get("proposal_hash", "")
            visual_expected = bool(proposal.get("visual_expected", True))
            deleted_ids = list(proposal.get("deleted_ids", []))
            highlight_ids = list(proposal.get("highlight_ids", []))
            prop_path = None
            if proposal.get("prop_path"):
                cand = (m_file.parent / proposal["prop_path"]).resolve()
                if cand.is_file():
                    prop_path = cand
            if prop_path is None:
                cand = work_dir / "review" / "crops" / f"{fid}_prop.png"
                if cand.is_file():
                    prop_path = cand
            if prop_path is not None:
                proposed_obj = {
                    "src": os.path.relpath(prop_path, work_dir),
                    "caption": proposed_label,
                }
                psz = proposal.get("prop_size")
                if psz and len(psz) == 2:
                    proposed_obj["width"], proposed_obj["height"] = int(psz[0]), int(psz[1])

        st_lbl = _staff_label(it.get("staff", ""))
        src_tag = f", {it['source_id']}" if it.get("source_id") else ""
        heading = f"{fid} — {m_label} (p.{it.get('page_label', '?')}{src_tag})" + (f", {st_lbl}" if st_lbl else "")

        f_entry: dict = {
            "id": fid,
            "label": heading,
            "measure": m_str,
            "staff": st_lbl,
            "category": cat,
            "severity": sev,
            "confidence": conf,
            "verdict": verdict,
            "print_note": is_pn,
            "source_reading": pr,
            "current_reading": mr,
            "proposed_fix": fix,
            "verifier_note": vnote,
            "xml_ids": list(ids),
            "source": source_obj,
            "current": current_obj,
            "proposed": proposed_obj,
            "xml_diff": xml_diff,
            "visual_expected": visual_expected,
            "deleted_ids": deleted_ids,
            "highlight_ids": highlight_ids,
        }
        if proposal_hash:
            f_entry["proposal_hash"] = proposal_hash
        elif not is_pn:
            # Never offer 'apply' on a run-generated finding that has no hashed/rendered proposal preview
            f_entry["choices"] = [
                {"value": "keep_mei", "label": "keep MEI (no change)"},
                {"value": "other", "label": "other / revise (render preview before applying)"},
            ]
        if m_end is not None:
            f_entry["measure_end"] = str(m_end)
        findings_spec.append(f_entry)

    rechecks_spec: list[dict] = []
    rejected_spec: list[dict] = []
    for it in rejected:
        fid = it["fid"]
        v = it.get("verification") or {}
        is_recheck = rechecks_raw.get(fid, {}).get("verdict") == "false_positive"
        reason = rechecks_raw[fid].get("reason", "") if is_recheck else v.get("verifier_note", "")
        if is_recheck:
            rec_item = {
                "label": f"{fid} m.{it['measure']} {_staff_label(it.get('staff', ''))}".strip(),
                "reason": reason or "Confirmed false positive on recheck",
            }
            ev = rechecks_raw[fid].get("evidence")
            if ev and (work_dir / ev).is_file():
                rec_item["evidence"] = ev
            rechecks_spec.append(rec_item)
        rejected_spec.append({
            "id": fid,
            "location": f"m.{it['measure']} (p.{it.get('page_label', '?')})",
            "staff": _staff_label(it.get("staff", "")),
            "category": it.get("category", ""),
            "claim": it.get("print_reading", ""),
            "reason": reason,
        })

    work_label = manifest.get("work", "work")
    page_title = title or f"{work_label} — Measure-by-Measure Collation Review"
    s_key = storage_key or _default_storage_key(
        work_label, manifest.get("baseline_sha256", ""), findings_spec
    )
    total_measures = int(manifest.get("total_measures", 0))
    checked_set: set[int] | None = None
    if "checked_measure_indices" in phase1:
        checked_set = {int(x) for x in phase1["checked_measure_indices"]}
        checked_count = len(checked_set)
        clean_bars = len(checked_set - {k for k in affected_bar_keys if isinstance(k, int)})
    elif "checked_measures_count" in phase1:
        checked_count = int(phase1["checked_measures_count"])
        clean_bars = max(0, checked_count - len(affected_bar_keys))
    else:
        checked_count = 0
        clean_bars = 0

    stats = [
        {"value": f"{checked_count} / {total_measures}", "label": "Measures visually collated"},
        {"value": str(n_encoding), "label": f"Verified encoding findings ({len(affected_bar_keys)} bars)"},
        {"value": str(clean_bars), "label": "Clean audited measures"},
    ]
    if n_print_notes:
        stats.append({"value": str(n_print_notes), "label": "Source print notes"})
    stats.append({"value": str(len(rejected)), "label": "Rejected false positives"})

    systems_spec: list[dict] = []
    if include_systems:
        for s in manifest.get("systems", []):
            facs_sys = s.get("facs_sys_crop") or s.get("bsb_sys_crop")
            vrv_sys = s.get("vrv_sys_crop")
            if facs_sys and vrv_sys and (work_dir / facs_sys).is_file() and (work_dir / vrv_sys).is_file():
                ms = s.get("measures", [])
                m_span = f"mm. {ms[0]['measure_n']}–{ms[-1]['measure_n']}" if ms else ""
                sys_ords = {int(m["measure_index"]) for m in ms}
                sys_audited = bool(checked_set is not None and sys_ords and sys_ords <= checked_set)
                systems_spec.append({
                    "id": f"sys-{s['sys_index']:02d}",
                    "label": f"System {s['sys_index']:02d} — p.{s.get('page_label', s['page_index'])}, {m_span}".strip(", "),
                    "source_image": facs_sys,
                    "current_image": vrv_sys,
                    "findings": by_sys.get(int(s["sys_index"]), []),
                    "audited": sys_audited,
                })

    spec: dict = {
        "version": 2,
        "title": page_title,
        "subtitle": (
            f"Score: {Path(manifest['mei']).name} "
            f"({total_measures} measures, {manifest.get('total_pages', 0)} pages, "
            f"{manifest.get('total_systems', 0)} systems)."
        ),
        "summary_header": f"{work_label} measure-by-measure review:",
        "storage_key": s_key,
        "labels": {
            "source": source_label,
            "current": current_label,
            "proposed": proposed_label,
        },
        "stats": stats,
        "findings": findings_spec,
    }
    if conventions:
        spec["conventions"] = conventions
    if rechecks_spec:
        spec["rechecks"] = rechecks_spec
    if rejected_spec:
        spec["rejected"] = rejected_spec
    if systems_spec:
        spec["systems"] = systems_spec
    if marks_file is not None:
        mp = Path(marks_file).resolve()
        if mp.is_file():
            spec["marks_file"] = os.path.relpath(mp, work_dir)

    return build_review_page(spec, out_dir, base_dir=work_dir)
