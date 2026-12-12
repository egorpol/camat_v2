Author declarative, line-preserving MEI proposals (`proposals.json`) for verified collation findings.

INPUTS:
- Baseline MEI file: `{mei_path}` (SHA-256: `{baseline_sha256}`)
- Verified findings: `{phase2_path}` (exclude `false_positive` and `print_note` items, plus any false positives in `rechecks.json`)
- Raw measure XML snippets: `{xml_ctx_dir}`
- Target schema: `schemas/collation-patches.schema.json`

RULES:
1. Set `"version": 1` and `"baseline_sha256": "{baseline_sha256}"`.
2. For each active encoding finding, emit one object in `"proposals"` with:
   - `fid`: exact finding ID (e.g. `"F001"`).
   - `measures`: list of touched measure selectors (integers or `"#measure_xml_id"` when measure `@n` repeats across movements).
   - `summary`: concise one-sentence editorial summary of the edit.
   - `highlight_ids`: `xml:id`s that EXIST in the post-edit XML and should highlight green in the Proposed MEI preview (leave `[]` for pure deletions or set to a surviving parent/anchor ID).
   - `visual_expected`: `false` for XML metadata/ID-only fixes whose engraved notation will not change visibly (causes the review UI to auto-expand the XML diff and show an `XML metadata only` badge).
   - `guards`: optional exact existing XML lines in the touched measures that must match uniquely before editing.
   - `edits`: list of `{"before": "...", "after": "...", "scope": "measures"|"document"}` exact line-preserving replacements (strip common leading indent from the first line of `before`; keep relative indent for multi-line blocks; use `"after": ""` for deletions; use `"scope": "document"` only for `<annot>` or `<meiHead>` edits outside the touched `<measure>`).
   - `append`: optional `{"measure_open": "<measure ...>", "xml": "<slur ... />"}` (or list) to append control elements immediately before `</measure>`.
3. Preserve existing `xml:id`s on modified or converted elements (`<slur>` <-> `<tie>`, `<mSpace>` <-> `<mRest>`, pitch/accidental edits).
4. Give any newly inserted element a deterministic, valid XML NCName `xml:id` (e.g., `<work>.m<M>.st<S>.<kind>`) that does not collide with existing IDs.
5. Never leave dangling `#id` references when deleting an element.
6. Verify immediately with:
   ```bash
   camat-collate preview --run-dir {run_dir} --proposals {proposals_out}
   ```
