"""Command-line entry point for ``camat-collate`` (0 LLM runtime dependencies)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .apply import apply_marks
from .patches import PatchError
from .prep import fetch_pages, prepare_run
from .preview import render_previews
from .review import build_collation_review
from .templates import init_validation_templates
from .zoom import prepare_phase2, zoom_measures
from ..review_page import ReviewSpecError


def _parse_kv_json(path: str | None) -> dict | None:
    if not path:
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _parse_pairs(raw: str | None) -> list[tuple[str, str]] | None:
    if not raw:
        return None
    pairs: list[tuple[str, str]] = []
    for tok in raw.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if ":" not in tok:
            raise ValueError(f"Expected staff pair 'A:B', got {tok!r}")
        a, b = tok.split(":", 1)
        pairs.append((a.strip(), b.strip()))
    return pairs


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="camat-collate",
        description="Deterministic facsimile-vs-MEI collation harness (prep, zoom, preview, review, apply, templates).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # fetch-pages
    p_fetch = sub.add_parser("fetch-pages", help="Download and cache IIIF/HTTP page images referenced by an MEI file.")
    p_fetch.add_argument("--mei", required=True, help="Input MEI file.")
    p_fetch.add_argument("--out", required=True, help="Collation run directory (writes pages/pages_meta.json).")
    p_fetch.add_argument("--max-full-width", type=int, default=4500)
    p_fetch.add_argument("--cap-width", type=int, default=4200)
    p_fetch.add_argument("--workers", type=int, default=4)

    # prep
    p_prep = sub.add_parser("prep", help="Generate offline crops, structured MEI digests, programmatic hints, and manifest.json.")
    p_prep.add_argument("--mei", required=True, help="Input MEI file.")
    p_prep.add_argument("--out", required=True, help="Collation run directory.")
    p_prep.add_argument("--pages-dir", help="Existing directory with pages_meta.json and cached images.")
    p_prep.add_argument("--pages-json", help="Optional camat-pdf-facsimile pages.json manifest.")
    p_prep.add_argument("--lint-csv", help="Optional external musical-lint suspects CSV to include as hints.")
    p_prep.add_argument("--lint-work", help="Optional work filter for --lint-csv.")
    p_prep.add_argument("--work-name", help="Display name for the work (defaults to MEI stem).")
    p_prep.add_argument("--staff-roles", help="Optional JSON file mapping staff number -> label.")
    p_prep.add_argument("--doubling-pairs", help="Optional comma-separated staff pairs for doubling checks, e.g. '1:4,7:9'.")
    p_prep.add_argument("--verovio-options", help="Optional JSON file overriding Verovio rendering options.")
    p_prep.add_argument("--skip-facsimile", action="store_true", help="Run score-only without facsimile crops.")
    p_prep.add_argument("--workers", type=int, default=4)

    # zoom
    p_zoom = sub.add_parser("zoom", help="Render zoomed facsimile + highlighted Verovio crops for selected measures.")
    p_zoom.add_argument("--run-dir", required=True, help="Collation run directory containing manifest.json.")
    p_zoom.add_argument("--measures", required=True, help="Measure(s), e.g. '42', '41-43', or '#m1,#m2'.")
    p_zoom.add_argument("--out-prefix", required=True, help="Output prefix (creates <prefix>_facs.jpg and <prefix>_vrv.png).")
    p_zoom.add_argument("--staves", default="", help="Optional comma-separated staff numbers for vertical staff-band zoom.")
    p_zoom.add_argument("--highlight", default="", help="Optional comma-separated xml:ids to highlight.")
    p_zoom.add_argument("--color", default="#c62828", help="Highlight CSS color (default red #c62828).")
    p_zoom.add_argument("--barlines", action="store_true", help="Highlight trailing barlines of measure IDs.")
    p_zoom.add_argument("--pad-lr", type=int, default=220)

    # prepare-phase2
    p_p2 = sub.add_parser("prepare-phase2", help="Combine audit/sys_*.json, dump measure XML, and zoom crops for Phase 2.")
    p_p2.add_argument("--run-dir", required=True, help="Collation run directory.")
    p_p2.add_argument("--fid-prefix", default="F", help="Finding ID prefix (default 'F').")
    p_p2.add_argument("--bonus-candidates", help="Optional JSON file with deterministic bonus candidates.")
    p_p2.add_argument("--workers", type=int, default=4)

    # preview
    p_prev = sub.add_parser("preview", help="Render isolated green-highlighted Proposed MEI crops from proposals.json.")
    p_prev.add_argument("--run-dir", required=True, help="Collation run directory.")
    p_prev.add_argument("--proposals", required=True, help="Declarative proposals.json file.")
    p_prev.add_argument("--fids", help="Optional comma-separated subset of finding IDs.")
    p_prev.add_argument("--phase2", help="Optional path to phase2_verified.json.")
    p_prev.add_argument("--out-crops-dir", help="Output directory for <FID>_prop.png crops.")
    p_prev.add_argument("--out-meta", help="Output path for proposed_meta.json.")
    p_prev.add_argument("--workers", type=int, default=4)

    # review
    p_rev = sub.add_parser("review", help="Build the 3-pane HTML collation review page (via camat-review-page v2).")
    p_rev.add_argument("--run-dir", required=True, help="Collation run directory.")
    p_rev.add_argument("out", help="Output review folder (must not exist).")
    p_rev.add_argument("--title", help="Override page title.")
    p_rev.add_argument("--storage-key", help="Override localStorage key.")
    p_rev.add_argument("--source-label", default="Facsimile")
    p_rev.add_argument("--current-label", default="Current MEI (Verovio, target in red)")
    p_rev.add_argument("--proposed-label", default="Proposed MEI (Verovio, change in green)")
    p_rev.add_argument("--phase2", help="Optional path to phase2_verified.json.")
    p_rev.add_argument("--meta", help="Optional path to proposed_meta.json.")
    p_rev.add_argument("--rechecks", help="Optional path to rechecks.json.")
    p_rev.add_argument("--marks", help="Optional partial Copy-summary marks file to prefill decisions.")
    p_rev.add_argument("--conventions", help="Optional JSON file listing active conventions.")
    p_rev.add_argument("--no-systems", action="store_true", help="Skip generating all_systems.html.")

    # apply
    p_app = sub.add_parser("apply", help="Apply adjudicated Copy-summary marks to the MEI with SHA-256 guard.")
    p_app.add_argument("--mei", required=True, help="Target MEI file.")
    p_app.add_argument("--proposals", required=True, help="Declarative proposals.json file.")
    p_app.add_argument("--marks", required=True, help="Adjudicated marks file (from Copy summary).")
    p_app.add_argument("--dry-run", action="store_true", help="Verify and print unified diff without modifying MEI.")
    p_app.add_argument("--allow-partial", action="store_true", help="Allow unanswered or missing findings (skip them).")
    p_app.add_argument("--skip-other", action="store_true", help="Skip findings marked 'other' or 'annotate' instead of failing.")
    p_app.add_argument("--require-hash", action="store_true", help="Require [sha:...] proposal hash binding on every 'apply' mark (default behavior).")
    p_app.add_argument("--allow-unhashed", action="store_true", help="Opt out of default [sha:...] proposal hash binding on 'apply' marks.")
    p_app.add_argument("--revision-note", help="Prepend a <revisionDesc><change> entry with this summary.")
    p_app.add_argument("--resp", help="Optional @resp attribute for the <revisionDesc><change> entry.")
    p_app.add_argument("--isodate", help="ISO date (YYYY-MM-DD) for <change> and --update-last-updated.")
    p_app.add_argument("--update-last-updated", action="store_true", help="Update <date type='last-updated'>.")
    p_app.add_argument("--check-relaxng", action="store_true", help="Run MEI-CMN 5.1 RelaxNG validation before writing.")
    p_app.add_argument("--check-verovio", action="store_true", help="Verify post-apply MEI loads cleanly in Verovio.")

    # init-templates
    p_tpl = sub.add_parser("init-templates", help="Copy thin synced multi-model validation prompts & schemas into DEST.")
    p_tpl.add_argument("dest", help="Destination folder for synced prompt templates and schemas.")
    p_tpl.add_argument("--overwrite", action="store_true", help="Replace existing template files.")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "fetch-pages":
            pages = fetch_pages(
                args.mei,
                args.out,
                max_full_width=args.max_full_width,
                cap_width=args.cap_width,
                workers=args.workers,
            )
            print(f"Cached {len(pages)} page(s) in {Path(args.out) / 'pages'}")
        elif args.command == "prep":
            rep = prepare_run(
                args.mei,
                args.out,
                pages_dir=args.pages_dir,
                pages_json=args.pages_json,
                lint_csv=args.lint_csv,
                lint_work=args.lint_work,
                work_name=args.work_name,
                staff_roles=_parse_kv_json(args.staff_roles),
                doubling_pairs=_parse_pairs(args.doubling_pairs),
                verovio_options=_parse_kv_json(args.verovio_options),
                skip_facsimile=args.skip_facsimile,
                workers=args.workers,
            )
            print(
                f"Prepared {rep['work']}: {rep['total_pages']} pages, {rep['total_systems']} systems, "
                f"{rep['total_measures']} measures, {rep['hints']} hints (sha256={rep['baseline_sha256'][:12]})"
            )
        elif args.command == "zoom":
            staves = [int(x) for x in args.staves.split(",") if x.strip()] if args.staves else []
            hl = [x.strip() for x in args.highlight.split(",") if x.strip()] if args.highlight else []
            info = zoom_measures(
                args.run_dir,
                args.measures,
                out_prefix=args.out_prefix,
                staves=staves,
                highlight_ids=hl,
                pad_lr=args.pad_lr,
                color=args.color,
                barlines=args.barlines,
            )
            print(json.dumps(info))
        elif args.command == "prepare-phase2":
            rep = prepare_phase2(
                args.run_dir,
                fid_prefix=args.fid_prefix,
                bonus_candidates=args.bonus_candidates,
                workers=args.workers,
            )
            print(
                f"Prepared Phase 2: {rep['checked_measures_count']}/{rep['total_measures']} measures checked, "
                f"{rep['candidate_count']} candidates"
            )
        elif args.command == "preview":
            fids = [x.strip() for x in args.fids.split(",") if x.strip()] if args.fids else None
            rep = render_previews(
                args.run_dir,
                args.proposals,
                fids=fids,
                phase2_path=args.phase2,
                out_crops_dir=args.out_crops_dir,
                out_meta=args.out_meta,
                workers=args.workers,
            )
            print(f"Rendered {rep['rendered']} proposed preview(s) in {rep['batches']} batch(es) -> {rep['out_meta']}")
        elif args.command == "review":
            rep = build_collation_review(
                args.run_dir,
                args.out,
                title=args.title,
                storage_key=args.storage_key,
                source_label=args.source_label,
                current_label=args.current_label,
                proposed_label=args.proposed_label,
                phase2_path=args.phase2,
                meta_path=args.meta,
                rechecks_path=args.rechecks,
                marks_file=args.marks,
                conventions_path=args.conventions,
                include_systems=not args.no_systems,
            )
            print(
                f"Built 3-pane review in {rep['out']}: {rep['encoding_findings']} encoding findings, "
                f"{rep['print_notes']} print notes, {rep['rejected']} rejected, {rep['bytes'] / 1024:.0f} KB"
            )
        elif args.command == "apply":
            rep = apply_marks(
                args.mei,
                args.proposals,
                args.marks,
                dry_run=args.dry_run,
                allow_partial=args.allow_partial,
                skip_other=args.skip_other,
                require_proposal_hash=not args.allow_unhashed,
                revision_note=args.revision_note,
                resp=args.resp,
                isodate=args.isodate,
                update_last_updated=args.update_last_updated,
                check_relaxng=args.check_relaxng,
                check_verovio=args.check_verovio,
            )
            mode = "DRY RUN" if rep["dry_run"] else "APPLIED"
            print(
                f"[{mode}] {rep['applied_count']} proposal(s) across {len(rep['touched_measures'])} measure(s) "
                f"(old={rep['old_sha256'][:12]}, new={rep['new_sha256'][:12]})"
            )
            if rep["dry_run"] and rep["diff"]:
                print(rep["diff"])
        elif args.command == "init-templates":
            rep = init_validation_templates(args.dest, overwrite=args.overwrite)
            print(f"Synced {len(rep['files'])} template/schema files (camat {rep['camat_version']}) -> {rep['dest']}")
    except (PatchError, ReviewSpecError, OSError, ValueError, KeyError, RuntimeError) as exc:
        print(f"camat-collate {args.command}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
