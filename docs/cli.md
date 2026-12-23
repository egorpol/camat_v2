---
title: CLI reference
---

# CLI reference

Installing `camat` registers the 19 commands below. Run any command or
subcommand with `--help` to see its full argument list. Examples use paths
such as `score.mei` and `score-pages/` that you can replace with your own files.
Tool requirements beyond the base installation are listed where they apply.

## Tutorials and workspace

### `camat-fetch-tutorials`

Copy the tutorial notebooks and example corpus into a local workspace.

```bash
camat-fetch-tutorials
```

An optional destination defaults to `camat_tutorials`. `--ref` selects a tag
or branch. If omitted, the command tries the installed version with and
without the `v` prefix, then `main`. `--repo` overrides the repository.
GitHub archive downloads need network access. Other remotes require Git for
a sparse clone. Install the `notebooks` extra if you need JupyterLab to run
the copied notebooks.
[Cloud notebooks](cloud-notebooks.md) · [Notebook workspace API](api/notebook_workspace.md)

## Format conversion

### `camat-convert`

Convert one score or a mixed batch to MEI and write a conversion report.

```bash
camat-convert --source score.musicxml --output-dir converted
```

Repeat `--source` for more files or URLs, or pass a local `.txt` file with
one source per line. `--n-jobs` sets the number of workers, with `-1` using
all CPUs. `--resume` reuses matching outputs and `--force` refreshes and
reconverts them. Use `--no-render` to skip the SVG smoke test or `--midi-grid`
to choose MIDI quantization (`auto` or comma-separated divisors).
`--mei-version 5.1` requests schema-validated rewrites and needs `xmllint`.
Converting MuseScore files needs a MuseScore executable.
[Convert to MEI](guides/formats.md) · [Batch conversion](guides/batch-conversion.md) · [Conversion API](api/conversion.md)

## General MEI validation and consistency

### `camat-validate-mei`

Run read-only general validation and write findings and execution records to
the required output directory.

```bash
camat-validate-mei score.mei --output-dir validation
```

Install `camat[validation]` for Schematron and put `xmllint` on `PATH` for
RELAX NG. Use `--schema` to override the bundled CMN schema, `--profile` to
label it in the report, and `--document-mode assembly` for a related page set
with cross-page references. `--no-relaxng`, `--no-schematron`, and
`--no-resources` skip individual passes. `--network` enables HTTP checks,
and `--verovio` and `--camat-parse` enable consumer diagnostics.
`--parsing-backend` selects the CAMAT probe backend.
[General MEI validation](guides/mei-validation.md) · [Validation API](api/mei_consistency.md#execution-record-validation-api)

### `camat-check-mei`

Run MEI consistency diagnostics on files or directories and write a CSV report.

```bash
camat-check-mei score.mei --output findings.csv
```

`--json` adds a JSON report. `--document-mode assembly` checks a related page
set. `--editorial-diagnostics` and `--group-diagnostics` enable additional
checks, while `--publication-profile` selects the legacy DdT profile.
`--check-ppq` and `--check-accid-ges` enable gestural diagnostics, and
`--fail-on error` or `--fail-on warning` sets the failure threshold.
Use `--strip-ppq-output` to check cleaned copies or `--strip-ppq-in-place`
to explicitly edit the originals first.
[Check, combine, and review reports](guides/edition-building.md#check-combine-and-review-reports) · [Consistency checker API](api/mei_consistency.md#consistency-checker)

### `camat-convert-harm-startid`

Report or convert figured-bass `<harm>` anchors from `startid` to `staff`
and `tstamp`.

```bash
camat-convert-harm-startid score.mei --report anchors.csv
```

`--apply` rewrites the input files. `--normalize-accidentals` also replaces
ASCII accidentals in figured-bass text. `--report` writes a CSV.
[Check, combine, and review reports](guides/edition-building.md#check-combine-and-review-reports) · [Figured-bass anchor API](api/mei_consistency.md#figured-bass-anchors)

### `camat-link-pb-surface`

Report or fill links from MEI page breaks to facsimile surfaces.

```bash
camat-link-pb-surface score.mei --report page-breaks.csv
```

`--apply` rewrites the input files. Add `--overwrite` to replace existing
mismatched `facs` links. `--report` writes a CSV.
[Check, combine, and review reports](guides/edition-building.md#check-combine-and-review-reports) · [Page-break link API](api/mei_consistency.md#page-break-facsimile-links)

## IIIF and PDF facsimiles

### `camat-facsimile-download`

Download BSB IIIF images for page-level MEI files into `img/` under the score
directory by default. This command needs network access.

```bash
camat-facsimile-download score-pages --width 2400
```

Choose `--width`, `--quality-rank` (1 is best), or `--target-dpi` with
`--page-width-mm` for an approximate DPI. `--output-dir` changes the image
directory. `--pages` and `--skip-pages` filter page numbers or ranges, and
`--overwrite` refreshes existing images.
[Add a facsimile and measure zones](guides/edition-building.md#add-a-facsimile-and-measure-zones) · [Facsimile acquisition API](api/edition_pipeline.md#facsimile-acquisition)

### `camat-check-bsb-page-coverage`

Compare page MEI files, images, annotations, and integrated output against
a BSB manifest. This command needs network access.

```bash
camat-check-bsb-page-coverage score-pages
```

`--bsb-id` overrides the inferred identifier, `--timeout` sets the HTTP
timeout in seconds, and `--no-write` suppresses JSON and CSV reports.
[Add a facsimile and measure zones](guides/edition-building.md#add-a-facsimile-and-measure-zones) · [BSB coverage API](api/edition_pipeline.md#page-selection-and-bsb-coverage)

### `camat-integrate-annotation-file`

Merge an existing local measure-annotation file into one source MEI and
write a separate output MEI.

```bash
camat-integrate-annotation-file page.mei annotations.xml page_facs_zones.mei
```

`--graphic-target-prefix` sets the prefix for bare image targets (default
`img/`). `--max-measure-mismatch` sets the tolerance for unmatched measure
numbers (default zero). `--force` removes that limit.
[Add a facsimile and measure zones](guides/edition-building.md#add-a-facsimile-and-measure-zones) · [Annotation integration API](api/edition_pipeline.md#measure-detection-and-integration)

### `camat-integrate-annotations`

Upload page images to a measure detector or reuse saved annotation XML,
then integrate the resulting facsimile zones into a batch of MEI files.

```bash
camat-integrate-annotations score-pages --reuse-annotations
```

`--reuse-annotations` uses saved annotations when available and can still
upload images without saved annotations. `--image-dir` and `--detector-url`
override the image directory and upload endpoint. Use
`--graphic-target-mode iiif` for IIIF image targets or `local` for the default
local paths. `--pages` and `--skip-pages` filter inputs. `--minimum-measures`
skips short pages, `--max-measure-mismatch` sets the tolerance, `--force`
removes that limit, and `--overwrite` replaces integrated outputs.
[Add a facsimile and measure zones](guides/edition-building.md#add-a-facsimile-and-measure-zones) · [Annotation integration API](api/edition_pipeline.md#measure-detection-and-integration)

### `camat-validate-iiif`

Compare local facsimile images with remote IIIF responses. This command
needs network access.

```bash
camat-validate-iiif score-pages --check-output-mei
```

`--check-output-mei` also checks the image targets in integrated MEI.
`--image-dir` changes the local image directory and `--output-suffix`
identifies the integrated files. Use `--iiif-url-template` to override the
remote URL pattern and `--pages` or `--skip-pages` to select inputs.
[Add a facsimile and measure zones](guides/edition-building.md#add-a-facsimile-and-measure-zones) · [IIIF validation API](api/edition_pipeline.md#iiif-validation-and-orchestration)

### `camat-run-pipeline`

Run the five-step BSB workflow for a score directory. It downloads images,
integrates annotations with local targets, compares IIIF and local images,
reintegrates with IIIF targets, and validates the final image links.

```bash
camat-run-pipeline score-pages --skip-pages 1-29
```

Use `--steps 4 5` to run only the named steps on prepared input. Use
`--pages` and `--skip-pages` to select pages, `--overwrite-images` to refresh
cached images, and `--minimum-measures` or `--max-measure-mismatch` to control
integration. These steps can contact BSB and the measure detector. The
integration steps reuse existing annotations when available.
[Add a facsimile and measure zones](guides/edition-building.md#add-a-facsimile-and-measure-zones) · [IIIF orchestration API](api/edition_pipeline.md#iiif-validation-and-orchestration)

### `camat-pdf-facsimile`

Link measures in MEI to a local PDF facsimile and optionally write reviewed
page and system breaks. The `render` step needs Poppler (`pdftoppm` and
`pdfinfo` on `PATH`). Alignment overlays use Pillow from the base installation.

```bash
camat-pdf-facsimile render source.pdf --output-dir facsimile
```

- `render PDF --output-dir DIR` rasterizes the physical pages and writes
  `pages.json`. Set `--dpi` or `--source-id` to override rendering defaults.
- `detect PAGES_JSON` reuses saved boxes. `--allow-upload` authorizes detector
  uploads, and `--detector-url` and `--timeout` configure those requests.
- `align PAGES_JSON` builds a measure alignment and overlays for review.
  `--no-overlays` skips image overlays.
- `integrate MEI PAGES_JSON ALIGNMENT_JSON OUTPUT_MEI` links the reviewed
  regions. Use `--source-ref` to set the source reference.
- `breaks MEI PAGES_JSON OUTPUT_MEI` writes reviewed page and system breaks.

[PDF facsimiles](guides/pdf-facsimiles.md) · [PDF facsimile API](api/edition_pipeline.md#pdf-facsimiles)

## Web editions, review pages, and collation

### `camat-build-site`

Build a static score and facsimile viewer from a site JSON config.

```bash
camat-build-site site.json _site
```

The two positional arguments are the config and output directory. Config
paths resolve relative to the config file. The build replaces the output
directory as a whole. The browser loads the pinned Verovio bundle and any
remote facsimiles when displaying the edition.
[From MEI to a web edition](guides/web-edition.md) · [Web edition API](api/edition_pipeline.md#web-edition)

### `camat-review-page`

Build a local HTML page for comparing score readings with a facsimile.

```bash
camat-review-page review.json review-out
camat-review-page --run collation-run review-out-v2
```

Pass a v1 or v2 JSON spec and a new output directory, or use `--run` with a
collation run directory and pass only the new output directory. In `--run`
mode, `--title` and `--storage-key` override page settings, `--phase2`,
`--meta`, and `--rechecks` select input files, `--marks` prefills editorial
decisions, and `--conventions` supplies edition conventions. `--no-systems`
omits the system browser. Building from a run needs `camat[validation]`.
Using a Git revision as the before-reading in v1 needs Git.
[Review pages](guides/review-pages.md) · [Review page API](api/edition_pipeline.md#review-pages)

### `camat-collate`

Prepare facsimile and score comparisons, preview proposed MEI changes, and
apply editor-approved patches. Install `camat[validation]`. For SVG
rasterization, put `rsvg-convert` on `PATH` or install `cairosvg`. Optional
`apply --check-relaxng` validation needs `xmllint`.

```bash
camat-collate prep --mei score.mei --out collation-run
```

- `fetch-pages --mei MEI --out RUN` downloads and caches remote page images.
  `--max-full-width`, `--cap-width`, and `--workers` control fetching.
- `prep --mei MEI --out RUN` creates crops, digests, hints, and a run manifest.
  Use `--pages-dir` for cached images, `--pages-json` for a PDF page manifest,
  `--lint-csv` for external lint hints, or `--skip-facsimile` for score-only prep.
- `zoom --run-dir RUN --measures SELECTION --out-prefix PREFIX` creates
  detailed crops. Use `--staves` for staff bands and `--highlight` for XML IDs.
- `prepare-phase2 --run-dir RUN` collects system audits, measure XML, and
  zoom crops. Set `--fid-prefix` or add `--bonus-candidates` as needed.
- `preview --run-dir RUN --proposals JSON` renders proposed changes and
  writes preview metadata. `--fids` limits previews to selected finding IDs.
- `review --run-dir RUN OUT` builds a v2 review page in a new directory.
  `--marks` prefills decisions, `--conventions` supplies editorial rules, and
  `--no-systems` skips the system browser.
- `apply --mei MEI --proposals JSON --marks FILE` applies reviewed patches
  with hash checks. Use `--dry-run` to see a diff, `--allow-partial` to skip
  unanswered findings, or `--skip-other` to skip `other` or `annotate`
  decisions. `--check-relaxng` and `--check-verovio` enable post-edit checks.
- `init-templates DEST` copies the audit templates and JSON schemas.
  `--overwrite` replaces existing template files.

[Measure-by-measure collation](guides/collation-workflow.md) · [Collation API](api/collation.md)

## Corpus maintenance

### `camat-fetch-bsb-metadata`

Fetch BSB IIIF manifests for a DdT inventory and write a metadata CSV.
This command needs network access.

```bash
camat-fetch-bsb-metadata --input metadata/DdT_BSB_IDs.csv --output metadata/DdT_BSB_metadata.csv
```

The example shows the default input and output paths. The input inventory
uses the `DdT Folge` header row and a `ZEND ID` column. Use `--cafile` for a
custom CA bundle and `--timeout`, `--retries`, and `--sleep` for fetch timing.
[Editorial production](guides/edition-building.md#editorial-production-as-part-of-this-workflow) · [Corpus maintenance API](api/edition_pipeline.md#corpus-maintenance)

### `camat-generate-volume-pages`

Generate per-volume Markdown pages and a DdT index from BSB IIIF manifests.
This command needs network access.

```bash
camat-generate-volume-pages --bsb-ids metadata/bsb_ids.txt
```

`--metadata-dir` sets the output directory. `--bsb-ids` selects the ID list
(one ID per line), `--index` selects the index output, and `--delay` sets
the pause between IIIF requests. The command keeps existing volume pages
and rewrites the index.
[Edition corpora](guides/edition-corpora.md) · [Corpus maintenance API](api/edition_pipeline.md#corpus-maintenance)

### `camat-corpus-cleanup`

List files that would be removed from a corpus directory. Cleanup preserves
files whose stem ends in `_facs_zones` and marks `img/` for removal.

```bash
camat-corpus-cleanup score-pages
```

Pass one or more paths or omit them to inspect numbered directories in the
current directory. `--run` deletes listed items after a confirmation prompt.
[Editorial production](guides/edition-building.md#editorial-production-as-part-of-this-workflow) · [Corpus maintenance API](api/edition_pipeline.md#corpus-maintenance)
