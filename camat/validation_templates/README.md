# CAMAT Measure-by-Measure Collation Templates

These model-agnostic prompt templates, JSON schemas, and thin orchestration
stubs pair with `camat-collate` and `camat-review-page` v2 (`camat[validation]`,
zero LLM runtime dependencies).

Sync or refresh this directory from your installed `camat` version with:

```bash
camat-collate init-templates validation/templates --overwrite
```

## End-to-End Workflow

1. **Cache pages (only for remote IIIF/HTTP facsimiles; check library terms first):**
   ```bash
   camat-collate fetch-pages --mei path/to/work.mei --out validation/runs/work-pass
   ```
   Local page images and `camat-pdf-facsimile` `pages.json` manifests work
   entirely offline without this step.

2. **Prepare deterministic collation assets (crops, digests, programmatic hints):**
   ```bash
   camat-collate prep --mei path/to/work.mei --out validation/runs/work-pass \
     [--pages-json path/to/pages.json] [--lint-csv path/to/suspects.csv] \
     [--doubling-pairs 1:4,7:9]
   ```

3. **Phase 1 — Visual collation (system by system):**
   Run multimodal visual inspection over every system in `manifest.json` using
   `phase1_audit_prompt.md` and `schemas/collation-phase1.schema.json`, writing
   one JSON file per system to `validation/runs/work-pass/audit/sys_XX.json`.
   - In Antigravity: run `antigravity_phase1_workflow.py` with `run_dir="validation/runs/work-pass"`.
   - In any other IDE/agent: feed `phase1_audit_prompt.md` populated from `manifest.json`, `prog_hints.json`, and `digests/sys_XX.txt`.

4. **Prepare Phase 2 crops & raw XML context:**
   ```bash
   camat-collate prepare-phase2 --run-dir validation/runs/work-pass --fid-prefix F
   ```

5. **Phase 2 — Independent adversarial verification (cross-model recommended):**
   Verify every candidate in `audit/phase1_combined.json` against its zoomed
   facsimile crop, red-highlighted Verovio crop, and raw measure XML (`audit/xml_ctx/*.xml`)
   using `phase2_verify_prompt.md` and `schemas/collation-phase2.schema.json`.
   See `cross_vendor_verify.md` for catching single-vendor visual blind spots on
   pitch, figured-bass, and disputed items.

6. **Author declarative proposals & render 3-pane previews:**
   Produce `audit/proposals.json` conforming to `schemas/collation-patches.schema.json`
   (see `proposals_prompt.md`), then render isolated green-highlighted proposed crops:
   ```bash
   camat-collate preview --run-dir validation/runs/work-pass \
     --proposals validation/runs/work-pass/audit/proposals.json
   ```

7. **Build the 3-pane human review page (`Facsimile => Current MEI => Proposed MEI`):**
   ```bash
   camat-collate review --run-dir validation/runs/work-pass validation/runs/work-pass/review-v1 \
     [--conventions conventions.json] [--marks marks_partial.txt]
   ```
   Open `review-v1/index.html` locally in a browser, adjudicate every card, and
   save **Copy summary** to `marks.txt`.

8. **Dry-run and apply adjudicated changes transactionally:**
   ```bash
   camat-collate apply --mei path/to/work.mei \
     --proposals validation/runs/work-pass/audit/proposals.json \
     --marks validation/runs/work-pass/marks.txt \
     --check-relaxng --check-verovio --dry-run
   ```
   Remove `--dry-run` (and optionally add `--revision-note "..." --update-last-updated`)
   to write the MEI atomically.
