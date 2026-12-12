---
title: Measure-by-measure collation
---
# Measure-by-measure collation

`camat-collate` provides a deterministic, offline-first harness (zero LLM
dependencies; requires `camat[validation]` plus `rsvg-convert` or `cairosvg`
for SVG rasterization) for collating a facsimile-linked MEI score against its
source scans, previewing proposed XML fixes in isolation, reviewing them in
`camat-review-page` v2, and applying editor-adjudicated decisions
transactionally.

## Architecture

CAMAT splits collation cleanly into two layers:

1. **Deterministic Python harness (`camat-collate` + `camat-review-page` v2):**
   page caching, Verovio rendering with SMuFL font fallback, system/measure and
   staff-band vertical cropping, structured MEI digests, general programmatic
   hints, guarded line-preserving declarative patches (`proposals.json`),
   disjoint-measure batch preview rendering, 3-pane HTML review generation, and
   SHA-256-guarded apply.
2. **Thin synced validation templates (`camat-collate init-templates`):**
   model-agnostic prompt templates, JSON schemas (`collation-phase1`,
   `collation-phase2`, `collation-patches`, `review-v2`), and thin pluggable
   multi-model workflow stubs with no LLM SDK dependencies inside `camat`.

## Step-by-step commands

### 1. Optional: cache remote IIIF pages

Local `<graphic>` targets and `camat-pdf-facsimile` `pages.json` manifests work
entirely offline. For remote IIIF facsimiles, cache full pages explicitly first
(respecting the hosting library's terms of use):

```bash
camat-collate fetch-pages --mei edition/work.mei --out validation/runs/work-pass
```

### 2. Prepare crops, digests, and programmatic hints

```bash
camat-collate prep --mei edition/work.mei --out validation/runs/work-pass \
  [--pages-json edition/pages.json] [--lint-csv validation/suspects.csv] \
  [--doubling-pairs 1:4,7:9]
```

This writes `manifest.json` (recording the baseline MEI SHA-256 and Verovio
options), `digests/sys_XX.txt` (with exact `xml:id`s), `prog_hints.json`
(grace notes, internal barlines, hairpins, unusual dynamics, figured bass,
inline clefs, tie checks, cross-system/cross-page tie candidates,
`@staff`/`@startid` mismatches, zone spread, and optional doubling/lint hints),
and system/measure crops.

### 3. Visual collation & Phase-2 crop preparation

After Phase-1 system audits write `audit/sys_XX.json` (conforming to
`camat/schemas/collation-phase1.schema.json`), aggregate coverage, dump raw
`<measure>` XML snippets, and generate zoomed red-highlighted crops:

```bash
camat-collate prepare-phase2 --run-dir validation/runs/work-pass --fid-prefix F
```

You can also zoom any ad-hoc measure range or staff band at any time:

```bash
camat-collate zoom --run-dir validation/runs/work-pass \
  --measures 41-42 --staves 7,8 --highlight n123,h456 \
  --out-prefix review/crops/check_m41
```

### 4. Declarative proposals & isolated 3-pane previews

Store verified encoding edits as declarative line-preserving XML patches in
`audit/proposals.json` (conforming to
`camat/schemas/collation-patches.schema.json`). Every proposal checks exact
precondition lines (`guards` / `edits.before`), rejects duplicate `xml:id`s and
dangling `#id` references, and preserves untouched formatting.

Render isolated green-highlighted `Proposed MEI` crops using greedy
disjoint-measure batching:

```bash
camat-collate preview --run-dir validation/runs/work-pass \
  --proposals validation/runs/work-pass/audit/proposals.json
```

`preview` writes content-hashed `review/crops/<FID>_prop_<hash>.png` crops and
`audit/proposed_meta.json` (including compact unified XML diffs, proposal hashes,
and unhighlighted ink-mask pixel diffs).

### 5. Build the 3-pane human review page

```bash
camat-collate review --run-dir validation/runs/work-pass \
  validation/runs/work-pass/review-v1 \
  [--conventions conventions.json] [--marks marks_partial.txt]
```

Equivalently, call `camat-review-page --run validation/runs/work-pass validation/runs/work-pass/review-v1`.
Open `review-v1/index.html` in a browser, adjudicate each finding, and paste
**Copy summary** into `marks.txt`.

### 6. Dry-run and apply transactionally

```bash
camat-collate apply --mei edition/work.mei \
  --proposals validation/runs/work-pass/audit/proposals.json \
  --marks validation/runs/work-pass/marks.txt \
  --check-relaxng --check-verovio --dry-run
```

Remove `--dry-run` (and optionally pass `--revision-note "..." --resp "#resp.editor" --update-last-updated`)
to write the MEI atomically. `apply` refuses to run if the baseline SHA-256 no
longer matches, if an `apply` mark lacks a matching `[sha:...]` proposal hash
(unless `--allow-unhashed`), if unanswered/missing findings remain (unless
`--allow-partial`), or if any finding is marked `other` or `annotate` (unless
`--skip-other`).

### 7. Sync thin multi-model validation templates

```bash
camat-collate init-templates validation/templates
```

Pass `--overwrite` to refresh synced templates after upgrading `camat`. The
folder includes `.camat-templates.json` with the `camat` version and SHA-256
hash of every synced file.
