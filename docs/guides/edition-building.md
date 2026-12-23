---
title: Editing music with the MEI data format
---
# Editing music with the MEI data format

Editing music with the MEI data format is the first CAMAT workflow. It covers the source document
itself: importing other formats into MEI, understanding MEI and XML, rendering
MEI while editing, checking and cleaning files, inspecting facsimile links,
and creating or enriching scholarly editions. Conversion and edition building
are both part of this workflow.

These helpers were developed while encoding *Denkmäler deutscher Tonkunst*
volumes and dealing with the editorial problems that work raised: page-level
OMR from [musiconn.scoresearch](https://www.musiconn.de/services/musiconnscoresearch),
BSB IIIF facsimiles, assembly into work-level MEI, correction in
[mei-friend](https://mei-friend.mdw.ac.at/), and automated checks before
publication. The reusable tools are in this package. The MEI files live in
separate work-in-progress [edition corpora](edition-corpora.md).

In that production loop, combined or corrected MEI files are edited in
mei-friend, checked with shared mechanisms plus the corpus's publication policy,
fixed from the report, and re-checked. The two checking tutorial notebooks run
general validation read-only; optional legacy rewrite helpers stay in
[`mei_corrected_full_checks.ipynb`](../../CAMAT_old/mei_corrected_full_checks.ipynb).

## Choose a starting point

| If you want to…                                                                     | Start with                                                                                                                                  |
| ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------- |
| understand MEI elements, attributes, schemas, and document structure                 | [Introduction to MEI and XML](mei-introduction.md)                                                                                           |
| import a score from MusicXML, Humdrum, MuseScore, or another symbolic format | [Convert to MEI](formats.md) |
| convert a mixed corpus and inspect a conversion report | [Batch conversion](batch-conversion.md) |
| paste or edit MEI and immediately render the score in Jupyter                        | [`mei_render.ipynb`](../../notebooks/mei_render.ipynb)                                             |
| inspect notation together with linked facsimile zones                                | [`mei_facsimile_viewer.ipynb`](../../notebooks/mei_facsimile_viewer.ipynb)                         |
| add a IIIF facsimile and detected measure zones to one clean MEI file                | [`mei_single_file_iiif_integration.ipynb`](../../notebooks/mei_single_file_iiif_integration.ipynb) |
| add IIIF facsimiles and measure zones to several MEI files                           | [`mei_batch_iiif_integration.ipynb`](../../notebooks/mei_batch_iiif_integration.ipynb) |
| link MEI to the pages of a PDF score, with local page images instead of IIIF         | [`mei_pdf_facsimile_integration.ipynb`](../../notebooks/mei_pdf_facsimile_integration.ipynb) ([guide](pdf-facsimiles.md)) |
| do the same step by step, new to Python and Jupyter (one movement)                  | [`mei_pdf_facsimile_guided.ipynb`](../../notebooks/mei_pdf_facsimile_guided.ipynb) |
| join facsimile-linked page files into one score                                      | [`mei_combine_pages.ipynb`](../../notebooks/mei_combine_pages.ipynb) |
| run general MEI checks and write findings plus execution records (read-only)         | [`mei_check_report.ipynb`](../../notebooks/mei_check_report.ipynb) |
| understand schemas, checks, statuses, reports and validation installation             | [General MEI validation](mei-validation.md) |
| combine and check in one run, with extra flags                                       | [`mei_consistency_checks.ipynb`](../../notebooks/mei_consistency_checks.ipynb) |
| check corrected full-score files with optional rewrite/cleanup flags                 | [`mei_corrected_full_checks.ipynb`](../../CAMAT_old/mei_corrected_full_checks.ipynb)                         |
| make an MEI file play correctly: sounding pitch, instruments and tempo               | [Playback data](playback.md) |
| compare MEI with the source facsimile and preview proposed edits                    | [Measure-by-measure collation](collation-workflow.md) (`camat-collate`) |
| publish finished MEI as a static web edition with notes and facsimile                | [From MEI to a web edition](web-edition.md) ([`mei_web_edition.ipynb`](../../notebooks/mei_web_edition.ipynb))                               |
| confirm corrected readings against the source, one card per question                | [Review pages](review-pages.md) |
| see the editions that motivated this tooling                                         | [Edition corpora](edition-corpora.md)                                                                                                       |
| build facsimile-linked MEI across a corpus                                           | [Add a facsimile and measure zones](#add-a-facsimile-and-measure-zones) below                                                                |

## Tutorial sequence

Follow this order when learning Workflow 1 end to end. Each step links to the next
guide or notebook; you can stop after any step if your file is not ready for the
rest.

1. **[Introduction to MEI and XML](mei-introduction.md)** — document structure,
   identifiers, written vs gestural attributes, and what the later checks look for.
2. **Convert other formats to MEI, if needed** —
   [`camat_formats.ipynb`](../../notebooks/camat_formats.ipynb) for one score or
   [`camat_batch_conversion.ipynb`](../../notebooks/camat_batch_conversion.ipynb)
   for a mixed corpus. Inspect the imported MEI in the following steps.
3. **[`mei_render.ipynb`](../../notebooks/mei_render.ipynb)** —
   paste or edit MEI and render with Verovio while you work.
4. **[`mei_facsimile_viewer.ipynb`](../../notebooks/mei_facsimile_viewer.ipynb)** —
   open an existing MEI (with or without facsimile data) and inspect layout and
   links read-only.
5. **Facsimile integration** — add graphics and measure zones:
   [`mei_single_file_iiif_integration.ipynb`](../../notebooks/mei_single_file_iiif_integration.ipynb)
   for one IIIF page,
   [`mei_batch_iiif_integration.ipynb`](../../notebooks/mei_batch_iiif_integration.ipynb)
   for many IIIF pages, or
   [`mei_pdf_facsimile_integration.ipynb`](../../notebooks/mei_pdf_facsimile_integration.ipynb)
   for a multi-page PDF.
6. **Combine pages, then check** — two short beginner notebooks, or one full toolkit:
   - [`mei_combine_pages.ipynb`](../../notebooks/mei_combine_pages.ipynb)
     joins facsimile-linked page files into one `*_full.mei`. The join keeps the
     first page's opening `<scoreDef>` and copies a later page's opening
     `<scoreDef>` into the combined `<section>` when that page's staff list,
     meter, key, or clefs change;
   - [`mei_check_report.ipynb`](../../notebooks/mei_check_report.ipynb)
     runs general MEI validation on one page, several pages, or a combined score,
     with an explicit schema/profile, CSV findings and execution records under
     `TARGET_DIR`; corpus publication rules belong to the corpus wrapper;
   - [`mei_consistency_checks.ipynb`](../../notebooks/mei_consistency_checks.ipynb)
     is the full toolkit when you want combine-then-check in one run, toggle
     individual checks, or optional `<annot>` export (limited by mei-friend's
     annotation display cap).
7. **[`mei_facsimile_viewer.ipynb`](../../notebooks/mei_facsimile_viewer.ipynb) again** —
   inspect the checked page or combined score against the facsimile; repeat
   edit → check → view until the report is acceptable.

Maintainer notebooks such as
[`mei_corrected_full_checks.ipynb`](../../CAMAT_old/mei_corrected_full_checks.ipynb)
sit beside this sequence as legacy development probes with opt-in `CLEAN_*` /
`FIX_*` rewrites and older publication defaults. They do not provide the new
complete Schematron/execution-record workflow and are not required by it.

The introductory guide was migrated from the project's earlier HfM Weimar
wiki. The MkDocs copy is now the project version to maintain; the
[original page](https://analyse.hfm-weimar.de/doku.php?id=en:mei) remains
available during the wider documentation migration.

## Convert other formats to MEI

Conversion prepares MusicXML, Humdrum, MuseScore, MIDI, and other symbolic
sources for MEI editing and later parsing. Verovio writes the final MEI;
Music21 or MuseScore can provide an intermediate MusicXML bridge. MIDI
notation conversion is experimental.

Use [Convert to MEI](formats.md) for individual files and conversion routes,
or [Batch conversion](batch-conversion.md) for mixed corpora, technical
validation, and JSON reports. [Test sources](sources.md) provides example
corpora. Keep the original source alongside the MEI, then render and inspect
the imported score before continuing.

## Editorial production as part of this workflow

The [edition corpora](edition-corpora.md) are where volume-level MEI is
assembled and corrected. That work includes:

- volume and source metadata;
- acquisition of page facsimiles through IIIF;
- measure detection and integration of facsimile zones into MEI;
- links from encoded measures to image regions;
- MEI consistency and page-coverage checks;
- interactive inspection of notation and facsimile alignment.

With linked measure zones, use [measure-by-measure collation](collation-workflow.md)
to compare the current score with the source. `camat-review-page` v2 presents
the facsimile, current MEI, and proposed MEI together so an editor can decide
which changes to apply. After review and validation, `camat-build-site` packages
the finished MEI for readers. See [Review pages](review-pages.md) and
[From MEI to a web edition](web-edition.md).

These are **editorial tasks** within the same workflow as conversion.
Conversion imports one symbolic encoding into another; editorial review
checks the resulting score against its source.

## Hand-off from an edition

The integration point is the MEI file:

```text
edition repository
    -> reviewed MEI with metadata, facsimiles, and stable identifiers
    -> CAMAT parsing
    -> DataFrames and derived representations
    -> analysis, pattern search, and score overlays
```

For reliable downstream work, an edition should preserve unique `xml:id`
values. Measure numbering, facsimile links, and source metadata remain in the
MEI even when an analysis only uses note rows.

| Concern | Where |
| --- | --- |
| Edition MEI, facsimiles, work-level status, and reports | [edition corpora](edition-corpora.md) |
| Reusable IIIF, cleanup, consistency, and facsimile inspection | this package |
| Conversion, parsing, and analysis | this package |

## Add a facsimile and measure zones

The focused
[`mei_single_file_iiif_integration.ipynb`](../../notebooks/mei_single_file_iiif_integration.ipynb)
notebook is the first editorial Workflow 1 tutorial. Its example is the clean
`test_corpus/Buxtehude-Anhang-S._185_musicxml_verovio.mei` file in this
repository. A read-only preflight confirms that the source has 17 measures and
no existing facsimile data. “Clean” is scoped to this integration step; schema
and editorial consistency are checked later. Identify the source page with a
Digitale Sammlungen `ARCHIVE_URL`, a pasted `IIIF_IMAGE_URL`, or both. After
the user explicitly enables the production flag, the notebook:

1. copies the source to a working name in `converted_mei/iiif_tutorial/`
   without changing the original;
2. downloads the facsimile image (the pasted IIIF URL when set, otherwise the
   BSB URL derived from the archive page);
3. sends that picture to the Edirom measure-detector network and integrates
   the returned measure boxes;
4. verifies the local image against the IIIF URL that was fetched;
5. writes and checks `{stem}_facs_zones.mei` with that IIIF graphic target.

The batch notebook
[`mei_batch_iiif_integration.ipynb`](../../notebooks/mei_batch_iiif_integration.ipynb)
runs the same job over a list of files (or a folder of already-named
`bsb…_NNNNN.mei` pages) through `plan_iiif_pages` and `integrate_iiif_pages`.
Its example is three clean Buxtehude pages in `test_corpus/`. Writes go to
`converted_mei/iiif_batch/` and stay off until `RUN_IIIF_INTEGRATION` is True.

Boxes are joined to bars by number, so a page whose bars and boxes differ stops
and the next page goes on. Look at that page before raising
`MAX_MEASURE_MISMATCH`: above 0, a page with a missed box passes and its later
bars take the wrong region. The fault may be in the MEI rather than the
detector, such as two bars fused by OMR. In the batch example, page 178 stops
this way: the detector returned 10 boxes for its 11 bars.

The archived maintainer notebooks in `CAMAT_old/` expose the same production work at broader
scales:

- [`run_pipeline_workflow.ipynb`](../../CAMAT_old/run_pipeline_workflow.ipynb)
  inventories a score directory, optionally checks BSB manifest coverage, runs
  selected batch steps, and summarizes run/validation reports.

The tutorial notebook uses an example in this repository and writes
generated files under `converted_mei/`. The maintainer notebooks have
cleared outputs and disable network calls and writes by default; configure
their score-directory paths before enabling `RUN_*` flags. The equivalent
batch command is:

```bash
camat-run-pipeline /path/to/score-directory --skip-pages 1-29
```

Its five stages download facsimiles, upload/detect and integrate local measure
zones, compare local images with IIIF, rewrite graphic targets to IIIF, and
validate the final MEI. Individual commands such as
`camat-facsimile-download`, `camat-integrate-annotations`, and
`camat-validate-iiif` are also installed. The detector upload and BSB checks
require network access; reuse existing annotation XML when a repeated upload is
not intended. See the [edition pipeline API](../api/edition_pipeline.md).

### From a PDF instead of IIIF

When the source is a PDF, such as an IMSLP scan or a publisher's file, CAMAT
rasterizes its pages to local images and links measures to regions on them.
Several pages, movements with restarting measure numbers and measures split
across systems are supported, and every step records the hashes of its
inputs. Follow
[`mei_pdf_facsimile_integration.ipynb`](../../notebooks/mei_pdf_facsimile_integration.ipynb)
for a worked example, or see [Link MEI to a PDF facsimile](pdf-facsimiles.md).

## Check, combine, and review reports

Begin with the two short notebooks when you only need one task:

- [`mei_combine_pages.ipynb`](../../notebooks/mei_combine_pages.ipynb)
  joins page files into `{stem}_full.mei` under `converted_mei/combine_tutorial/`.
- [`mei_check_report.ipynb`](../../notebooks/mei_check_report.ipynb)
  runs general validation and writes findings plus execution records under
  `converted_mei/check_tutorial/`. Both checking notebooks default explicitly to
  the packaged official MEI 5.1 CMN schema and apply no DdT publication policy.

The full tutorial
[`mei_consistency_checks.ipynb`](../../notebooks/mei_consistency_checks.ipynb)
runs the same helpers with extra flags. It supports two
modes in one notebook:

| Mode | Flag | Typical input |
| --- | --- | --- |
| Check only | `COMBINE_PAGES = False` | one `*_facs_zones.mei` page after IIIF integration, several pages checked separately, or an existing `*_full.mei` / `*_corr.mei` |
| Combine then check | `COMBINE_PAGES = True` | several page files that belong to one piece (example: `test_corpus/buxtehude_pages/`) |

After the user enables `RUN_PIPELINE`, the notebook writes **CSV/JSON reports**
under `TARGET_DIR` (default `converted_mei/consistency_tutorial/`). In
**check-only** mode, `validation/` contains `run.json`, `findings.csv`,
`findings.json` and Schematron artifacts. A score-named
`{stem}_consistency_report.csv` (or `editorial_consistency_report.csv` for several
inputs) is an exact copy of those findings, including the `origin` column.
It is a convenient export of the same results, not another checking pass.
`WRITE_JSON` adds an identical score-named JSON copy.

In **combine** mode the notebook also writes a joined `{stem}_full.mei` and
`page_consistency_report.csv` for the earlier assembly checks on prepared pages.
Prepared copies normally use a temporary directory that is removed after
combining; `KEEP_PREPARED_PAGES=True` retains them under `TARGET_DIR`.
The joined score then receives its own complete general validation and
`{stem}_full_consistency_report.csv` findings copy.
Each later page's opening `<scoreDef>` is copied into the joined section
when it changes staffing, meter, key, or clefs; identical page headers are
left out. `MEI_INPUTS` may list local paths, directories, or `http(s)://`
links (cached on first use). Source files in `MEI_INPUTS` are not overwritten.

The printout distinguishes MEI conformance, consumer diagnostics, individual
check execution and grouped finding counts. A finding summary can have fewer
rows than the CSV because each summary row counts one severity/category/check
group. `run.json` records checks, dependencies, actual CAMAT source identity and
before/after input hashes. Reusing `TARGET_DIR/validation` replaces that run's
reports; keep a complete run folder when preserving evidence. See
[General MEI validation](mei-validation.md) for schema layers and statuses.

**Recommended workflow:** open the CSV/JSON reports under `TARGET_DIR`, filter
and track rows there (spreadsheet, pandas, or any text editor), correct the MEI
in mei-friend, inspect with the facsimile viewer, and re-run until the findings
you care about are resolved.

### `<annot>` export (integrated, CSV preferred)

CAMAT can also write selected findings into `<annot>` on a new
`*_annotated.mei` via `annotate_mei_from_report(...)` and
`ANNOTATE_COMBINED = True` in the notebook. That integration is useful for
small, filtered error sets you want to step through inside mei-friend.

In practice we rely on **CSV/JSON reports** because our correction loop runs
through [mei-friend](https://mei-friend.mdw.ac.at/), and mei-friend only
displays a limited number of annotations per score (`annotationDisplayLimit`,
default **100**, maximum **300** in
[settings](https://mei-friend.github.io/docs/basic/settings/)). A typical
combined-score report has far more rows than that. CSV/JSON is a practical
hand-off: easy to view, sort, filter, and edit while you fix the source MEI.

CAMAT mirrors mei-friend's scale with `MAX_ANNOTATIONS` (default 100) when
annotation export is enabled. The MEI schema itself does not cap `<annot>`
count ([`annot` element](https://music-encoding.org/guidelines/v5/elements/annot.html));
the limit is editor display, not encoding. For better support of large
machine-generated validation sets in mei-friend, see
[mei-friend/mei-friend issues](https://github.com/mei-friend/mei-friend/issues).

General checks include XML/references, the selected RELAX NG and embedded
Schematron, offline resources and unchanged input hashes. Musical diagnostics
and optional Verovio/CAMAT consumers or HTTP image checks are reported separately.
No facsimile, BuxWV identity, publication metadata or DdT page topology is
required in general mode. The corpus wrapper owns publication acceptance.
Copy preparation/assembly, figured-bass conversion and cleanup are explicit
transformations, separate from validation.

The maintainer notebook
[`mei_corrected_full_checks.ipynb`](../../CAMAT_old/mei_corrected_full_checks.ipynb)
checks already-combined score files and can rewrite them. Configure its `ROOT`
and `FULL_MEI_INPUTS`; its default flags are read-only. The passes cover:

- internal references, identifiers, meters, durations, terms, and optional
  publication-profile rules;
- the packaged MEI 5.1 CMN RELAX NG schema;
- page-break links to facsimile surfaces;
- figured-bass `@startid` anchors that can be represented as `@tstamp` and
  `@staff`;
- Verovio load/render warnings.

Complete general validation is also available without a notebook:

```python
from pathlib import Path
from camat import run_mei_validation

mei_path = Path("/path/to/edited.mei")
result = run_mei_validation(
    [mei_path],
    root=mei_path.parent,
    output_dir=mei_path.parent / "validation-output",
)
print(result.record["conformance"])
```

The equivalent command is
`camat-validate-mei /path/to/edited.mei --output-dir /path/to/validation-output`.
Install the `validation` extra and external `xmllint` first. Legacy
`check_mei_files`, `run_checker`, `run_editorial_checks` and `camat-check-mei`
remain available for existing callers; they are not the complete new execution
suite. `run_editorial_checks` retains its old publication default, so explicitly
select `publication_profile=False` when using it for general checks. Cleanup
and repair helpers rewrite only when explicitly requested. See the
[MEI consistency API](../api/mei_consistency.md) for migration and individual passes.

## Inspect an MEI page

Use the
[`mei_facsimile_viewer.ipynb`](../../notebooks/mei_facsimile_viewer.ipynb)
notebook or launch the viewer directly:

```python
from camat import launch_interactive_facsimile_viewer

viewer = launch_interactive_facsimile_viewer(
    "/path/to/page.mei",  # or an HTTP(S) / GitHub link
    allow_missing_facsimile=True,
    auto_watch_mei=True,
)
```

The viewer always renders the score with Verovio. Without facsimile records it
uses a full-width score-only view; when records exist it validates measure
`@facs` references, overlays zones on the first surface, and links both panes.
It is read-only: corrections remain part of the editorial workflow and must be
saved to the source MEI. See the
[facsimile viewer API](../api/facsimile_viewer.md) for the exact input contract,
local-image handling, caching, and file-watch behaviour.

## Next step

Once an MEI file has been rendered, checked, and prepared for downstream use,
continue with [Parse music into CAMAT representations](parsing-representations.md). If the
source is not yet MEI, use [Convert to MEI](formats.md) first and treat the
converted file as an import candidate requiring review. To publish finished
MEI for readers, build a [web edition](web-edition.md).
