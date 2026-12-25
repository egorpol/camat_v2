# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased][Unreleased]

## [0.2.14][0.2.14] - 2026-12-25

### Added

- Standalone transition and information-theoretic statistics in
  `camat.analysis_utils` (re-exported at top level `camat`):
  `build_successive_pitch_transitions`, `shannon_entropy` (Shannon entropy,
  normalized entropy, perplexity), `markov_transition_entropy` (empirical,
  uniform, stationary, and explicit row weights), and
  `jensen_shannon_divergence` (with label alignment for CAMAT distribution
  tables).
- Ternary-ready retrograde and inversion pattern search: `transform_kernel` in
  `camat.pattern_search` (re-exported at top level `camat`) with ternary-safe
  `0/1/2` onset-run reversal and explicit chroma inversion pivots, plus
  `kernel_transformations`/`kernel_representation`/`kernel_inversion_pivot`/
  `kernel_encoding` in `run_pattern_search` and `transformations`/
  `inversion_pivot` in `camat.binary_query.search_binary_query` and its
  plotting helpers.
- Bundled v1 recording manifest JSON Schemas
  (`camat/schemas/recording.schema.json` and
  `camat/schemas/recording-index.schema.json`), the "Recording manifests" guide
  (`docs/guides/recording-manifests.md`), and schema contract tests.
- Set-overlap similarity metrics (`precision`, `iou`/`jaccard`, `f1`/`dice`,
  and `tversky` with `tversky_alpha`/`tversky_beta`) across
  `camat.pattern_search`, `camat.binary_query`, and `camat.binary_convolution`,
  plus overlap-coefficient non-maximum suppression (`max_time_overlap_coef` in
  `camat.binary_query` and `max_window_overlap_coef` in
  `camat.binary_roundtrip`).
- Rest-gap, grace-note, and tied-continuation controls (`break_on_rest`,
  `max_gap`, `include_grace_notes`, `drop_tied_continuations`, and
  `overlap_tolerance`) on `melodic_interval_distribution`,
  `display_melodic_interval_distribution`, and
  `display_successive_pitch_transition_heatmaps`, plus `backend="none"` support
  across `camat.analysis_utils` display helpers and export of
  `display_filtered_piano_roll` in `camat.analysis_utils.__all__`.

### Changed

- `camat.pattern_search` replaces the 4D sliding correlation loop with a
  pure-NumPy `rfft2` and integral-image NCC path in `O(H·W)` memory (with a
  chunked vectorized fallback for extreme-magnitude inputs, exact-zero
  nonnegative FFT cleanup, and 1-ulp constant-window zeroing) and documents all
  16 exports in `camat.pattern_search.__all__`.
- `build_duration_counts`, `display_duration_distribution`, and
  `notebooks/df_statistics.ipynb` prefer `Logical Duration` by default so tied
  notes are counted by their full logical length rather than only the first
  tied segment.
- Updated DdT Vol. 2–5 repository links in `docs/guides/edition-corpora.md`.

### Fixed

- `camat.analysis_utils` onset-position histograms, pitch and duration counts,
  filtering, and melodic transitions: preserved deliberate short internal
  measures, inferred measure metadata from the full reference score instead of
  filtered slices, fixed bin-edge wrapping and float tolerance, kept
  zero-duration final bars, avoided duplicate Bokeh factor labels and
  display-formatted meter group collisions, dropped `NaN` pitches before
  normalization, stopped leaking `sort_*` helper columns into
  `display_pitch_class_distributions`, normalized transition matrices before
  `max_pitches` truncation, and fixed CSS color parsing,
  `display_filtered_piano_roll` barline rendering, flat pitch parsing (`B-4`),
  and multi-source label and color handling.
- `camat.pattern_search`, `camat.binary_query`, `camat.binary_convolution`,
  `camat.binary_roundtrip`, and `camat.overlay`: made `transpositions="all"`
  tie-breaking and `pitch_mode="intervals"` scaling independent of `row_order`,
  fixed non-array kernel inputs and NCC zero-variance and `[-1, 1]` bounds,
  prevented duplicate pickup labels under `padding="same"`, handled
  MIDI-indexed rows and `source_row_position` fallback in `binary_roundtrip`,
  fixed subsetted `plot_query_heatmaps` maps, added `1e-9` coordinate snapping
  in `_quantize_coordinates`, fixed cumulative replay in
  `animate_sliding_window`, and fixed chroma, named-index, and `NaN`-range
  handling in `camat.overlay`.

## [0.2.13][0.2.13] - 2026-12-23

### Added

- `camat-review-page` v2 builds a three-pane facsimile, current MEI, and
  proposed MEI review before edits are applied. Build it from a
  `review-v2.schema.json` spec or pass `--run` to build it from a collation run.
  The page includes XML diffs, filters, batch triage, and a decision export.
- The deterministic `camat-collate` CLI has zero LLM runtime dependencies.
  Its `fetch-pages`, `prep`, `zoom`, `prepare-phase2`, `preview`, `review`,
  `apply`, and `init-templates` subcommands cover page caching, measure-level
  comparison, guarded proposals, and transactional application of editorial
  decisions. Bundled JSON schemas define audit, verification, patch, and review
  data. The thin files in `camat/validation_templates/` support external audits.
- The documentation includes a consolidated reference for all 19 CLI commands
  and API pages for `camat.collation` and `camat.notebook_workspace`.
- `scripts/check_verovio_pin.py` checks the web-edition Verovio pin, can verify
  its SRI online, and can update the pin and guide together.

### Changed

- The web-edition template pins Verovio 6.4.1 with SRI. It condenses only
  `<mSpace/>` measures, updates spacing and justification defaults, uses
  `setStatus()` for viewer messages, and schedules resize work with
  `requestAnimationFrame`.
- `camat-fetch-tutorials` and `camat.notebook_workspace` use GitHub's public
  `github.com/.../archive/refs/...tar.gz` URLs so source downloads can follow
  repository redirects after future transfers.
- Read the Docs now describes the current edition corpora and planned DdT I
  editions, links the institutional hub, and expands the editorial and corpus
  maintenance references. The Material theme adds navigation tabs, search
  suggestions and highlighting, code copying, and light and dark modes. The
  README points to the published MEI validation guide.

## [0.2.12][0.2.12] - 2026-11-20

### Fixed

- MEI parsers (`verovio` and `partitura`), sounding-pitch resolution, tie and
  event extraction, and `camat-check-mei` rhythm and facsimile checks now
  select a single branch inside `<choice>`, `<app>`, and `<subst>` containers
  instead of dropping or double-counting wrapped notes and shifting later
  onsets. Default selection matches Verovio 6.3.0 on schema-valid MEI 5.1:
  first child element for `<choice>` and `<subst>`, and `<lem>` (else first
  `<rdg>`) for `<app>`. Unselected branches do not leak carried accidentals,
  ties, meter changes, or event text, while document-wide XML reference checks
  continue to validate pointers in unselected readings. Standalone wrappers
  outside those three containers remain unchanged.
- Notes and chords inside `<graceGrp>` no longer advance the metric cursor in
  symbolic timing or trigger false bar-duration errors in `camat-check-mei`.

## [0.2.11][0.2.11] - 2026-11-19

### Changed

- MEI notes and events now use the score's bar numbers when every bar has a
  strictly increasing integer `n` attribute. Webern-style pickups now read as
  bar 0 in both MEI parsers, with matching note, rest, and event numbers in
  Verovio. Scores numbered consecutively from 1 with one timed grid start per
  bar keep their existing measure numbers.
- In MEI files whose bar numbers repeat, restart, decrease or are missing,
  event rows (barlines, dynamics, text) now read the bar positions that
  Verovio's notes use instead of the raw `n` attribute.
- Verovio rest rows in `df_events` now carry their bar's raw `n` attribute in
  `measure_n`.

## [0.2.10][0.2.10] - 2026-11-06

### Added

- `add_facsimile_columns(table, mei)` adds the page, image and zone of each
  row's bar to a note or event table: `zone_id`, `surface_id`, `page`, `image`,
  the four zone corners and `zone_status`. It joins on `xml_id`, goes from the
  element to its bar and follows that bar's `facs`, so the link is bar-level
  and never says where inside the bar a note sits. A bar with several zones
  keeps one row per note, with one space-separated value per zone in each cell,
  in `facs` order. `zone_status` says why a row has no link. An MEI with no
  usable facsimile raises unless `allow_missing_facsimile=True`; invalid
  facsimile records always raise. API page: "Facsimile columns".

- Guide "Playback data": what an MEI file needs to play correctly in Verovio
  and music21 (sounding pitch, instruments, tempo), and the Verovio behaviour
  to plan around.

## [0.2.9][0.2.9] - 2026-11-06

### Added

- `resolve_mei_note_alters`, `regenerate_accid_ges_text` and `AccidGesReport`
  resolve written MEI pitches and regenerate sounding `accid.ges` values
  while preserving every other byte. The standalone checker gains
  `--check-accid-ges` (`check_accid_ges=True` in Python); mismatches are review
  warnings, also enabled by `publication_profile`.

- A review-page template: `camat.review_page.build_review_page(spec, out)`
  and `camat-review-page SPEC OUT` build a local page with one card per
  reading to confirm. Each card shows facsimile crops, the bars rendered
  by Verovio at a git ref (default `HEAD`) and in the working tree, and a
  description. Cards may show one row per bar, changed events matched by
  `xml:id`, and extra images with captions. Reviewers mark cards or rows
  ok or problem, add notes and copy a summary back to the editor; marks
  stay in the browser under the spec's `storage_key`. IIIF regions and
  locally cut images use the MEI's facsimile zones, with downloads cached.
  Every check runs before the output is written, and each review needs a
  new folder. camat ships the JSON Schema as
  `camat/schemas/review.schema.json`. Guide: "Review pages".

### Changed

- `combine_meis` regenerates gestural accidentals on the joined file by
  default so MIDI readers retain sounding pitch. Opt out with
  `regenerate_accid_ges=False`. Its result includes a regeneration report or
  an error; unsupported resolution leaves the joined file as written.
- `apply_safe_cleanup(clean_accid_ges=True)` now regenerates values instead
  of removing them, after accidental and tie fixes. The default remains off.

- CI runs the checkout test suite with the `validation` extra, Poppler and
  `xmllint`, and fails if any test skips. Fifteen tests that needed them had
  never run on CI: MEI version and conversion checks against RELAX NG, PDF
  page rendering, and the end-to-end validation of the PDF tutorial.
- CI and the release workflow use the Node 24 releases of their GitHub
  actions: checkout v7, setup-python v7, upload-artifact v7,
  download-artifact v8 and action-gh-release v3.
- On the IIIF route, any difference between a page's bars and the detector's
  boxes now stops that page by default; the other pages go on.
  `camat-run-pipeline`, `camat.iiif_page.integrate_iiif_page` and the two IIIF
  notebooks default `max_measure_mismatch` to 0 (was 1), as the lower-level
  commands already did. Boxes are joined to bars by number, so at 1 a page
  with one missed box passed and its later bars took the next bar's region.
  Pages that relied on it now need checking, or `--max-measure-mismatch 1`.
  The batch notebook's example page 178, with 10 boxes for 11 bars, now stops.

### Fixed

- MEI pitch resolution follows the printed staff on cross-staff notes and
  resolves consecutive graces before their main note. Notes inside
  `<graceGrp>` are resolved in order without advancing musical time.

- Scores with repeat ends that have no repeat start between them and no
  `<expansion>` no longer crash Python when parsed with the default Verovio
  parser or shown in the facsimile viewer. Verovio's automatic repeat expansion
  segfaults on them (upstream verovio#4533), so both now work in source order,
  which is what their rows and positions already model. Rows for scores that
  parsed before are unchanged, and the PDF facsimile tutorial no longer needs
  `--parsing-backend music21`.
- `vrv_timemap` and `vrv_find_elements_at_time` raise a `RuntimeError` naming
  `<expansion>` on those scores instead of crashing. Other scores keep their
  repeats in the timing, including after a parse or a viewer render.
- Facsimile viewer annotations placed with `tstamp` stay in their bar. They
  could land on a neighbouring bar's notes when the bar started between two
  whole milliseconds, or when the bar had nothing to show at that beat, such as
  an empty bar or one opening on rests. Those now fall back to the bar itself.
- `camat.pdf_facsimile.render_pdf_pages` renders each page's crop box, the
  area a PDF reader shows, instead of the whole media box with the margins
  the PDF hides. Pages without a crop box render as before.
- The web-edition facsimile is drawn at the canvas's device-pixel size and
  redrawn when that size changes. The bitmap used to miss its box by a pixel
  at many window widths and display scales, so the browser resampled the
  scan and staff lines blurred. A page with no linked facsimile no longer
  leaves a blank area.

## [0.2.8][0.2.8] - 2026-10-21

### Added

- A web-edition template: `camat.web_edition.build_site(config, out)` and
  `camat-build-site CONFIG OUT` build a static site from MEI files and a JSON
  site config. Visitors' browsers render each work with Verovio 6.3.0 (from
  jsDelivr, with SRI) at its encoded page and system breaks, with editorial
  notes, bar boxes, deep links `#<work>/<bar>`, and settings stored under the
  config's `storage_prefix`. The `pdf` facsimile adapter reads the
  `pages.json` of `camat.pdf_facsimile` and the zones that
  `integrate_pdf_facsimile` writes: visitors open their own copy of the PDF
  (pdf.js 6.3.289; a different PDF gets a warning) or see page images, copied
  into the site or hosted elsewhere and checked against their hashes, shown at
  once or after a confirmation. The `iiif` adapter loads each page from the
  IIIF Image API request in its `<graphic>`, as camat's IIIF integration writes
  it, at the width the pane needs (in 500-pixel steps, never wider than the
  graphic), shown at once or after a confirmation; MEI from the IIIF route
  needs `camat-link-pb-surface --apply FILE.mei` first, because that route
  leaves the `facs` attribute of `pb` unset. Works come as tabs, or as a
  select when there are more than eight (`work_menu` overrides). Every input is
  checked before anything is written; the output folder is replaced only if it
  is empty or an earlier build, and inside a git repository only if it is named
  `_site`. The builder uses only the standard library. The config may give
  `"version": 1` (the only version so far) and a footer with links; camat
  ships its JSON Schema as `camat/schemas/site.schema.json` for editors.
  Guide: "From MEI to a web edition".
- Notebook `mei_web_edition.ipynb`: builds a web edition from the result of
  the PDF tutorial (default), the IIIF tutorial or the guided PDF notebook,
  adding missing page-break links to the MEI, and serves a local preview with
  a stop cell. Without a result it builds a site of the score alone from
  `test_corpus/`.
- Docs: "Edition corpora" adds the Webern Op. 27 edition, both editions' web
  viewers and their 0.9.0 pre-releases.

### Changed

- `import camat` no longer imports every submodule up front. A public name such
  as `camat.parse_files` imports its submodule on first access (PEP 562), so
  `import camat` takes about 15 ms instead of about 1.3 s and loads only the
  standard library; after `pip install --no-deps camat`, `import camat` and the
  submodules that need no third-party packages work. `from camat import …`,
  `camat.<submodule>` and `__all__` are unchanged. The partitura and Verovio
  compatibility shims are now installed when a parser backend first loads,
  not on `import camat`.

## [0.2.7][0.2.7] - 2026-10-21

### Fixed

- Regular MEI consistency reports now retain underfull and overfull layer
  warnings when a measure carries `metcon="false"`. The finding context records
  the marker and explains that pickups or partial voices may be intentional;
  the marker no longer silently suppresses duration findings. Checks remain
  read-only, and the existing warning severity and expected/actual values are
  preserved. Layer duration findings now also record `layer_n`, which was
  previously empty.

## [0.2.6][0.2.6] - 2026-10-14

### Added

- Reusable PDF facsimile building blocks for Poppler checks, layout text and
  MEI checks, repeatable box corrections, review approval and single-movement
  numbering; both PDF notebooks share these and the BSB example downloader.
  The beginner notebook's helper code now lives in `camat.pdf_facsimile_guided`.
- Guided notebook `notebooks/mei_pdf_facsimile_guided.ipynb` for readers new
  to Python and Jupyter: the same Buxtehude example in five steps (PDF to page
  images, page description as plain text lines, measure boxes, merge into the
  MEI, viewer), one movement only, with plain-language messages and an
  exercise in which the reader adds the box the detector misses.
- Tutorial notebook `notebooks/mei_pdf_facsimile_integration.ipynb` walks
  through `camat.pdf_facsimile` on the Buxtehude Suite (DdT vol. 11,
  appendix no. 1): fixture `test_corpus/Buxtehude-DdT11-app01-suite.mei`
  rebuilt by `scripts/strip_facsimile.py` from the public MIT encoding in
  egorpol/DdT_1_vol_11 with its IIIF facsimile removed.
- `camat.pdf_facsimile` and the `camat-pdf-facsimile` command link MEI to a
  PDF facsimile: rasterize the PDF with Poppler into hashed page images and a
  page manifest, reuse or opt-in upload measure boxes from the Edirom
  detector, align boxes to the reviewed system lists with a per-page count
  gate, draw review overlays, integrate one surface per page with zones joined
  on movement and measure number (split measures included), and write page
  and system breaks from the manifest. Both write steps copy XML in other
  namespaces (such as the `humxml` and MADS blocks of Verovio's Humdrum
  import) byte for byte. See the new guide "Link MEI to a PDF facsimile".
- `camat-convert --mei-version 5.1` (`convert_sources(..., mei_version="5.1")`)
  turns Verovio's `meiversion="6.0-dev"` output into MEI 5.1 checked against
  the bundled CMN schema. Besides relabelling the root, it rewrites the three
  invalid constructs Verovio's Humdrum import writes: hidden `mRest` becomes
  `mSpace`, the repeat-list `choice` becomes sibling `<expansion>` elements in
  source order, and the `enclose` attribute of `dynam` inside `<supplied>` is
  dropped (each drop listed). Edits are anchored on `xml:id` in the original
  text, so embedded namespaces and everything else keep their bytes. A file
  that would still be invalid stays exactly as Verovio wrote it; the new
  `mei_version_rewrite` record block lists what remains, and the command exits
  with 1. New module `camat.mei_version`.

### Changed

- `pillow>=10.1` is now a declared runtime dependency. The PDF facsimile
  modules draw overlays and page sheets with Pillow, and their font fallback
  `ImageFont.load_default(size=...)` needs Pillow 10.1. Pillow was previously
  installed only through matplotlib, which allows Pillow 9.

### Fixed

- The interactive facsimile viewer now retains the rendered score page, both
  zoom levels and pane scroll offsets, the facsimile surface, and the active
  measure across reloads, including auto-watch saves. A fresh launch still uses
  the configured initial page and zoom levels, even with a reused `viewer_id`.
- The documentation build works again with pymdown-extensions 12.2, which
  broke every API page under mkdocstrings 1.0.3. `docs/requirements.txt` now
  pins mkdocstrings 1.0.7 and pymdown-extensions 12.2.

## [0.2.5][0.2.5] - 2026-10-02

### Added

- Added read-only `run_mei_validation` / `camat-validate-mei` with separate
  conformance, required-check and consumer results. `run.json` records requested
  and executed checks, paths, schema/profile, tool versions, installation/Git
  provenance, source hashes and input hashes. Missing/skipped required validators
  and empty input selections cannot pass. Incomplete attempts checkpoint progress
  instead of retaining an earlier completed report.
- Added real XPath 2 Schematron execution with bundled SchXslt 1.10.1 and
  SaxonC, retained SVRL, namespace-preserving extraction, stable rule IDs and
  compiled-validator caching. Schema warnings retain their declared severity;
  the official MEI 5.1 CMN schema is unchanged. The `validation` extra requires
  lxml, SaxonC and Pillow; RELAX NG also requires external `xmllint`. Core CAMAT
  installation does not require SaxonC. Bundled compiler/license files are
  included in the package.
- Added general local raster/SVG resource checks, declared surface geometry,
  multiple-graphic support and optional direct-HTTP image checks. Requested
  image-network checks without HTTP targets report `not-applicable` with a
  reason and resource/request counts; local decoding remains offline. General
  checking does not require facsimiles or images.
- Added optional CAMAT parsing alongside Verovio load/full-render checks.
  CAMAT probes record backend and event-table counts with interactive
  plots/previews/progress disabled. Consumer results remain separate from general
  conformance; callers may require them for an overall pass.
- Added a general validation guide covering schema layers, pass/status/report
  meanings, dependencies, compatibility migration, reproducibility and explicit
  local/Git/PyPI updates. Linked it from the documentation navigation, setup,
  workflow and API pages; marked the original boundary assessment as historical.
- Added a frozen MEI checking baseline with a tiny synthetic CMN score, pinned
  Hummel and Webern sample encodings, input hashes, and a local DdT pilot snapshot.
  Added regressions for standalone/assembly references, `resp`/`source`, optional
  group comparisons, explicit schema selection, Schematron-only violations,
  missing validators, resource/network scope, interrupted records and input
  hash preservation. Retained dated execution evidence alongside the baseline.
- Added worked musical examples to the convolution explainer: a notated phrase
  translated into a grid, exact/missing-note/accompaniment overlap scores,
  rhythmic diminution and augmentation, and pitch-interval scaling around a
  fixed anchor. A reading guide introduces the existing augmentation comparison
  plots; sampling and rounding details follow the musical examples.
- The facsimile viewer now prints a **Hovered** status row with the MEI element
  name and source `xml:id` of the nearest identified score element under the
  pointer. Notes, dynamics, rests, clefs, accidentals, slurs, and other
  rendered types work in linked and score-only mode; Verovio-generated stems
  and noteheads resolve to their identified MEI ancestor. Moving within a
  measure updates the element details without reselecting its facsimile zone.
  `read_facsimile_model` indexes every source ID as `source_elements` so the
  browser can ignore SVG-only ids. Documented in the API page and the companion
  notebook.

### Changed

- Installed-wheel smoke tests use a fixed local Bach chorale together with the
  existing Hummel and basic MEI fixtures. The offline set records source revisions,
  checksums and expected counts. The robustness runner rejects empty inputs and
  missing lists, refreshes empty reports, and accounts for filtered grace notes.
- Release preparation accepts plain and reference-linked changelog version
  headings. The tag workflow validates release metadata before running the
  compatibility matrix, so invalid release notes fail early.
- Releases require installed-wheel MEI validation on Python 3.11 and 3.14 with
  SaxonC and `xmllint`. The validation gate rejects skipped or empty test runs,
  checks bundled schema/compiler/license files, and verifies passing and failing
  inputs without modifying them. CI retains test and validation reports.
- CI builds the release source archive and its wheel once. All installed-wheel
  jobs test that shared wheel, and releases publish the same files after every
  required check passes. Downloads verify SHA-256 checksums; test evidence records
  the exact wheel fingerprint.
- General MEI consistency checking no longer requires facsimile coverage or
  applies numbering, naming, and group conventions implicitly. Such diagnostics
  are explicit options; the legacy DdT publication flag retains its rules.
  Bare fragments resolve in their own file by default; cross-page resolution
  requires `document_mode="assembly"`. Checking and ID copying share the local
  pointer registry, including `resp` and `source`, and score checks exclude
  metadata incipits. The workflow accepts an explicit RELAX NG schema.
- URI resolution handles lists, explicit documents, escaping and `xml:base`.
  Copy/assembly transformations rebase known resource/document pointers and
  rewrite selected-page fragments; ambiguous IDs and copy-name collisions are
  rejected before rewriting.
- Both MEI checking notebooks use the general validation API with an explicit
  schema/profile and no DdT publication defaults. They do not install/update
  CAMAT during checks. The consistency notebook documents a portable frozen
  Hummel example, runs base checks once in check-only mode, and rejects cleanup
  flags for originals. Page assembly explicitly prepares copies and writes a
  separate page-check report.
- The checking notebooks explain schema layers, each pass, execution statuses,
  finding fields and validation dependencies. Score-named reports copy the
  canonical findings exactly, preserving `origin`; printouts distinguish
  executed checks, grouped findings and report roles.
- The convolution explainer now calls the opening grids an example passage and
  an example pattern, and explains the two edge policies in those words before
  the code names `padding="valid"` (fully inside the passage) and
  `padding="same"` (an artificial empty border allows the pattern to hang off
  the edge). A zero means no activity at that pitch and time; padding does not
  establish that the omitted score is silent.
  Figure labels and the pattern-search guide use the same wording. The catalog
  and helpers are `EXAMPLE_PASSAGE_SHAPE`, `EXAMPLE_PATTERNS`,
  `resolve_example_pattern`, and `show_example_overview`, replacing
  `TOY_HOST_SHAPE`, `TOY_KERNELS`, `resolve_toy_kernel`, and `show_toy_overview`
  respectively; the notebook variables are `PATTERN_NAME`,
  `example_passage`, and `example_pattern`.
- The convolution explainer introduces overlap in musical terms before the
  formula, distinguishes occupied cells from note events, and explains duration
  weighting and merged repeated attacks. It clarifies why added accompaniment
  can retain a perfect overlap score, why normalised cross-correlation returns
  zero for constant patterns, and how stride and grid alignment affect which
  placements are checked. Padding and stride figures label passage coordinates
  and actual candidate starts.
- `scripts/prepare_release.py` rejects GitHub mention tokens such as
  `` `facs` `` written with a leading `@` in the dated release notes, so MEI
  attribute names do not appear as false Contributors on the GitHub release
  page.
- `camat-fetch-tutorials` downloads GitHub's source archive and extracts
  `notebooks/` and `test_corpus/` with the Python standard library.
  Other remotes still use a sparse clone.

### Fixed

- The facsimile viewer's split view no longer squeezes the score on small
  displays and tablets. The default facsimile column is capped at 42% of the
  viewer width, the panes stack at a viewer width of 720px or less (measured with a container
  query, so standalone HTML behaves the same), and pane height follows the
  visible screen height up to `viewer_max_height`. Touch screens get 40px
  controls, and the notebook iframe now also shrinks when its content does.
  Selecting a measure scrolls the partner pane to it when it is out of view
  (including the initial measure), without scrolling the surrounding notebook.
  A **Layout** control (Auto, Side by side, Stacked) and a draggable,
  keyboard-accessible divider between the panes let users override the
  automatic split; both choices persist across reloads when browser storage is
  available.
- Conversion subprocesses now call `python_executable()` so Verovio still runs
  when the host rewrites `sys.executable` (for example Cursor's AppImage).
- The facsimile notebook default example is now
  `test_corpus/Buxtehude-Anhang-S._175_musicxml_verovio.mei`. The packaged
  miniature demo remains available as a commented alternative.
- All rendered notation in the convolution explainer now has an opaque white
  background and black captions, so the examples remain readable in dark-themed
  notebooks. Refreshed the saved notation outputs.

## [0.2.4][0.2.4] - 2026-09-18

### Added

- Added a top-level `presentations/` tree for conference posters and talks,
  starting with the ICCCM 2026 poster. Linked it from the README repository
  layout and from About → Talks and posters.

### Changed

- Restored the MkDocs navigation section label from Documentation to
  API reference.
- Mapping measures to score pages no longer runs a substring search per measure
  against every page's SVG; each page's element ids are collected in one pass.
  On a 183-measure edition with 5.6 MB of SVG this drops from 260 ms to 7.5 ms
  per render, with an identical mapping.
- The facsimile viewer now downloads HTTP(S)/IIIF `<graphic &#64;target>` images at
  a display width and embeds them as data URIs. Notebook iframes were leaving
  full-resolution BSB URLs in `<img src>`, so the pane stayed empty while the
  MEI zones themselves parsed. Packaged `camat/examples` copies also include
  the demo SVG beside the demo MEI.
- Auto-watch on a remote MEI URL no longer looks inert. The toggle is disabled,
  and the status keeps the “use Reload source” explanation instead of being
  overwritten by “Auto-watch off” when the control snaps back.
- Animation encoding in the convolution explainer now uses a stdout `tqdm`
  bar with Matplotlib's `_save_count` frame total. `tqdm.notebook` widgets
  stayed frozen at `0frame [00:00, ?frame/s]` on Jupyter4NFDI. The bar is
  closed before the HTML player so it is not printed a second time under
  Once / Loop / Reflect.

### Fixed

- Facsimile viewer payloads inlined into the viewer `<script>` element are now
  serialized with `json_for_script`, which escapes `<`, `>`, and `&`. MEI is
  untrusted input, and an `<annot>` containing `</script>` closed the element
  early: the remaining viewer JavaScript became page text and anything the
  annotation supplied ran instead. The wrapping iframe combines `srcdoc` with
  `allow-same-origin`, so that script had the notebook's own origin.
- Re-running the viewer launch cell no longer leaves the previous watchdog
  observer running. Watchers are tracked per resolved MEI path so a new viewer
  retires its predecessor, the event handler holds only a weak reference to the
  viewer, and a `weakref.finalize` stops the observer of a viewer that is
  discarded without `stop_watch`. Saving the MEI after N launches previously
  triggered N full Verovio re-renders, most of them into orphaned widgets.
- **Reload zones** / **Check facsimile** / **Reload score** now report failures
  in the status area. ipywidgets discards exceptions raised inside a click
  handler, so a single unresolved measure `facs` link made the button look
  inert instead of naming the bad link.
- An auto-watch reload that lands while the editor is still writing the MEI now
  retries instead of reporting a parse error. The save is briefly visible as
  truncated XML, and because no further filesystem event follows, the failure
  used to stay on screen until the next edit.
- Auto-watch no longer sleeps on the kernel's IO loop while waiting for a save
  to settle. The wait is scheduled on the loop instead, so widget comms, the
  heartbeat, and other cells' output are not stalled for its duration.
- `start_watch` now works on a viewer that has not called `display`. The watch
  code read `watch_toggle.value` unconditionally and raised `AttributeError` on
  a viewer with no toolbar; a missing toggle now simply means nothing has been
  switched off.
- Surfaces are now read from every `<facsimile>` element and from surfaces
  nested in `<surfaceGrp>`. MEI permits one `<facsimile>` per witness in
  `<sourceDesc>`, and reading only the first element's direct `<surface>`
  children turned zones that measures legitimately pointed at into "unresolved
  measure `facs`" errors. `format_facsimile_summary` reports when surfaces were
  merged from more than one `<facsimile>`, since that is never obvious.
- Measure `facs` is now read as the URI *list* MEI defines it to be. A measure
  broken across a system or page break carries one zone per fragment, and
  treating the whole attribute as a single id rejected the file outright. Each
  fragment gets its own highlight box, and fragments may sit on different
  surfaces. Model rows gained `zone_ids` and `zones`; `zone_id` and `zone` still
  hold the first fragment.
- An unresolved `facs` error now names the tokens that failed to resolve rather
  than the whole attribute value, which sent readers to the wrong reference when
  only one id in a multi-zone link was wrong.
- `read_facsimile_model` now reports every structural problem in one numbered
  report instead of raising on the first. Correcting a large edition one
  discovered problem per run was needlessly slow. Unresolved `facs` links that
  are merely a consequence of an earlier problem are counted rather than listed,
  so causes are not buried under their effects.
- Zone geometry is now validated. An inverted or zero-area zone (`lrx` at or
  before `ulx`), or one reaching outside its `<graphic>`, draws an overlay
  rectangle that is invisible or clipped, which reads as "the alignment is
  broken" rather than "this one zone is mis-encoded".
- Measure zones are matched on `type` case-insensitively and as the token list
  MEI defines it, so `type="Measure"` and `type="measure staff"` are recognized.
  An exact equality test dropped them and then reported the file as having no
  zones. When no measure zones are found, the message now distinguishes surfaces
  with no `<zone>` elements from zones that carry no `type` and zones typed
  something else, instead of reading as "there are no zones" in all three cases.
- Structural problems are no longer masked by the score-only fallback: a
  surface that had to be skipped is now reported rather than silently becoming
  "no facsimile surface with measure zones found".
- `make_viewer_html` raises `ValueError` for an empty `score_pages` list instead
  of `IndexError`. It is exported and documented, so it should fail with a
  sentence.
- An out-of-range `initial_page` no longer turns a live-edit reload into a
  failure banner. Deleting measures is a normal edit, and the page number was a
  launch-time preference rather than an assertion about the file's future. The
  interactive viewer clamps and says so in its status area; the direct
  `render_verovio_pages` and `build_facsimile_viewer` calls still raise unless
  passed `clamp_initial_page=True`.
- Linking width-capped IIIF URLs from the interactive viewer left the facsimile
  pane empty in Jupyter and VS Code/Cursor. A standalone browser can fetch those
  scans inside a sandboxed `srcdoc` iframe; notebook widget iframes cannot.
  `launch_interactive_facsimile_viewer` inlines the derivatives again. Pass
  `embed_remote_graphics=False` only for standalone HTML, which cuts a
  ten-surface edition from about 10.9 MB to 5.7 MB.
- Remote graphics are requested at a width derived from `max_zoom_percent`
  rather than a fixed twice the pane width, bounded by a new
  `MAX_FACSIMILE_REQUEST_WIDTH` of 2400. With the default 600 px pane and 300%
  zoom the request is now 1800 px wide instead of 1200, so zooming in to read an
  ambiguous accidental no longer runs past the resolution that was fetched.

## [0.2.3][0.2.3] - 2026-09-11

### Added

- Added `camat-fetch-tutorials` (`camat.notebook_workspace`) to copy only
  `notebooks/` and `test_corpus/` for cloud Jupyter. Workflow 1 and conversion
  notebooks install CAMAT and fetch that workspace when they are opened on
  their own. Documented Jupyter4NFDI and Colab in
  [Cloud notebooks](docs/cloud-notebooks.md). Packaged `camat/examples/` scores
  now resolve from an installed wheel without a source checkout.
- Added focused [Statistics](docs/guides/statistics.md),
  [Pattern search](docs/guides/pattern-search.md), and
  [Binary representations](docs/guides/binary-representations.md) guides,
  preserving the analysis examples and detailed method explanations.
- Added Mermaid diagrams for tracing analysis results back to the score and
  following the binary round trip through reconstruction and MEI highlighting,
  using the same style as the existing structure and conversion diagrams.

### Changed

- Reorganized the documentation around three workflows: editing music with
  the MEI data format (including conversion), parsing music into CAMAT
  representations, and analysing music with statistics and pattern search.
  Updated workflow names and numbering across navigation, guides, the README,
  and notebook descriptions.
- Integrated “What CAMAT is” into Home and moved workflow selection to
  [Getting started](docs/getting-started.md). The former overview page links
  to the new locations. Renamed the Reference navigation section to
  Documentation.
- Shortened the [analysis overview](docs/guides/analysis.md) to provide separate
  Statistics and Pattern search entry points, with technical details in the
  companion guides.
- Replaced the notebook roadmap's single numbered sequence with three
  independent learning tracks, including optional follow-ups and direct links
  between notebooks and their companion guides.
- Added external MEI corpus links to [Edition corpora](docs/guides/edition-corpora.md)
  and moved student-assistant credits to Project → About and citation.
- Updated the project credits: Martin Pfleiderer is principal investigator,
  and Pia Steuck is research assistant.
- Import `tqdm.notebook` in the convolution-explainer setup cell so JupyterLab
  and Jupyter4NFDI register the widget frontend before animation encoding.
  If notebook widgets are missing, encoding falls back to a stdout bar.
- Dropped the embedded sliding-window animation HTML from
  [`binary_convolution_explained.ipynb`](notebooks/binary_convolution_explained.ipynb)
  so the notebook stays under GitHub's size recommendation. Re-run that cell
  locally to regenerate the movies.

## [0.2.2][0.2.2] - 2026-09-11

### Added

- Added `camat.binary_roundtrip` helpers for occupancy-versus-note-event audits,
  resolution comparisons, pickup-aware timelines, aligned per-voice grids,
  kernel extraction with retained source coordinates, ranked candidate filtering,
  and cell-to-note provenance. Bundled `binary_roundtrip_voices.mei` provides a
  reproducible three-voice example with rests, unisons and repeated notes.
- Added `vrv_render_source_context`, exported from the package root, to highlight
  contributing source IDs on complete original score pages while retaining other
  notes, rests, signatures and voices and restoring the previous renderer score.
- Added `camat.binary_query` for independently defined MIDI and chroma queries:
  explicit semitone transpositions, octave-aware MIDI placement, circular
  12-class chroma transposition, event-based time scales, labeled score maps,
  ranked candidates and trace plots. Opposite row orders align automatically;
  incompatible resolutions/representations fail explicitly.
- Independent query search accepts `transpositions="all"` to scan every valid
  MIDI pitch/time placement, preserving voicing and reporting semitone shifts,
  or to test all twelve circular chroma transpositions. Query heatmaps can mark
  every shortlisted hit and show a labeled maximum over pitch shifts by scale.
- Query results retain all finite `placements` before thresholding and top-N
  selection, with shared/required/missing-cell counts and occupancy loss for
  every scoring metric. `rank_query_matches` re-filters this pool without
  rescoring and accepts uncapped results; `plot_query_loss_examples` compares
  actual windows at a fixed query variant as missing requirements increase.
- Added `plot_matched_sources` for filled, rank-colored piano-roll windows for
  all returned hits, with distinct shared-note coloring. Source-context Verovio
  rendering accepts per-ID `highlight_colors`, scoped per output, so complete
  score pages can show multiple candidates without losing notation context.
- Added `binary_score_details` and `plot_binary_score_explanation` to
  `camat.binary_convolution` for shared/extra/missing-cell diagrams and the
  intermediate arithmetic behind overlap, covariance and correlation.
- Added `plot_matched_source` and optional filled note highlights to the
  roundtrip plotting helpers. Chroma matches shade a time interval across the
  source register rather than inventing a MIDI band from pitch-class rows.
- Added `notebooks/chord_progression_search.ipynb`, a task-driven D–A–D
  progression search defined independently of the source, comparing MIDI and
  chroma through score maps, binary windows, piano rolls and source notation.
- Kernel augmentation now has independent pitch policies (`fixed`, `intervals`,
  `stretch`), binary event-boundary time scaling, area sampling, and selectable
  interval/event rounding. Search exposes the same controls and identifies
  nondefault policies in variant keys. `plot_kernel_augmentations` compares
  named recipes; the search tutorials select pitch/time policies explicitly,
  keeping one-row notes where intended and geometric options for experiments.
- Added `convolution_map`, `score_kernel_at`, and `kernel_placement_starts` to
  pattern search, plus `camat.binary_convolution` teaching plots and the toy
  kernel catalog used by the convolution explainer notebook.
- Credited Egor Polyakov (research and development) and Martin Pfleiderer
  (supervision), documented the 2021–2022 MusicXML tool as CAMAT's predecessor,
  and recorded that CAMAT stands for Computer-Assisted Music Analysis Toolbox.
- Credited Pia Steuck as CAMAT's student assistant and the six student
  assistants supporting its edition corpora.
- Added an offline getting-started guide, Jupyter setup, contribution guidance,
  citation metadata, and archive/provenance notes.
- Bundled the MEI schema's ECL-2.0 license and third-party notices in package
  distributions, and added a JupyterLab `notebooks` installation extra.
- Release checks now validate dated notes before publication, mark GitHub
  prereleases explicitly, and retain tested dependency versions as CI artifacts.

### Changed

- Built documentation now opens external links, including notebook and other
  repository files rewritten to GitHub, in a new browser tab.
- Expanded the roundtrip notebook around source-event loss, aligned voice grids,
  preserved pickups and complete source-score highlights. The pattern-search
  notebook is now a methods compendium with worked scoring arithmetic, voice
  comparisons, augmentation recipes, source-passage exclusion (including held
  note continuations), duplicate-window filtering and reusable result tracing.
- Documented the new binary helpers and separated task-driven search tutorials
  from the representation and search-method references in the notebook roadmap.
- Expanded the chord progression study to compare fixed MIDI, original-key
  chroma and MIDI moving over the entire host matrix, with controlled
  transposition/revoicing examples, comparable search-space summaries, complete
  top-hit piano-roll and score views, shared-note membership, and inspection of
  any selected near hit's missing requirements.
- The chord study now distinguishes its one-hit, per-chord audit from counts
  over all placements, includes threshold/loss curves and uncapped candidate
  browsing beyond rank five, and names transposed query chords (e.g. C–G–C
  at −2 semitones) without treating partial T–D–T template overlap as a verified
  harmonic-function analysis.
- Moved convolution-explainer helpers out of
  `notebooks/binary_convolution_explained.ipynb` into the package. The toy
  padding section reuses the host generated in the first teaching cell. The
  Bach section now states how pitch/time resolution is chosen; stride is
  explained as a search filter on onset and transposition grids; animation
  encoding shows a `tqdm.notebook` bar. Kernel scaling now covers time, pitch,
  and both (factors through ×2), with separate checks for exact cell repetition
  and a planted doubled copy; the redundant filmstrip cell is gone.
- Binary kernel resizing now defaults to nearest-cell sampling, preserving
  exact integer enlargement. Legacy interpolation remains available through
  `resize_kernel(..., method="bilinear")` and
  `run_pattern_search(..., kernel_resize_method="bilinear")`. Fractional scales,
  pitch-row enlargement, and containment scores are explained in the search
  tutorials and the analysis guide.
- Simplified the README, documentation home, and API index; linked the README
  and package metadata to the deployed Read the Docs site, with stable and
  development documentation distinguished explicitly.
- Updated notebook link labels and stale fixture/viewer descriptions while
  preserving all saved notebook outputs.
- Excluded the incomplete test subset from source distributions; contributors
  run tests from a Git checkout with its fixtures and archived probes.

### Fixed

- The Verovio parser now resolves pitches implied by common-notation key
  signatures (`keysig`, legacy `key.sig`, and `keySig`) instead of treating
  unmarked F/C as naturals in sharp keys. Written accidentals carry within
  their staff and octave until the barline, including across layers; explicit
  gestural accidentals, staff-specific keys, key changes and tied continuations
  retain their meanings. MIDI values and enharmonic pitch names use the same
  resolved alteration. This corrects downstream piano rolls and binary/chroma
  searches on MEI sources that omit explicit `accid.ges` values.
- Binary grids now end at the latest sounding note end, snap near-integer time
  boundaries before rasterization, clip notes crossing time zero, and avoid
  adding cells for zero-duration notes. Invalid resolutions, nonfinite note
  data and negative durations fail explicitly.
- Binary bundles honor explicit measure offsets, and slices report their actual
  clipped row/column bounds even for empty or out-of-range selections. MIDI and
  Bokeh binary plots center rows and highlight bounds on the correct pitches.
- Binary decoding rejects octave-ambiguous chroma reconstruction. Roundtrip
  checks compare note-event content independently of source-only attributes.
- The MusicXML-to-Verovio rendering bridge explicitly selects MusicXML input
  and raises on failed import or empty output instead of returning a silent
  incomplete render.
- Binary search applies stride before scoring and contracts overlap without
  allocating a full placement-by-kernel product, using shared overlap code for
  teaching maps and search. Invalid resize factors now fail explicitly.
- Verovio subprocess checks now spawn the environment's real Python interpreter
  when a host tool rewrites `sys.executable` to a non-Python binary.

## [0.2.1][0.2.1] - 2026-09-07

### Added

- Added full checkout regression tests and a strict documentation build to CI,
  including beta branch pushes and the existing tag-to-PyPI release gate.
- Documentation now displays the checkout's package version and resolves
  repository links against the build commit, with checked relative links that
  also work when reading the Markdown on GitHub.
- Added Workflow 4 notebook `notebooks/binary_convolution_explained.ipynb`:
  toy host/kernel placements, then a Bach sliding-window convolution explainer
  with animation, stride / padding (`valid` vs `same`), and kernel time-scale
  demos. Cross-linked from `binary_pattern_search` and the analysis guide.
- Added Workflow 4 binary notebooks `notebooks/binary_roundtrip.ipynb` (MEI →
  `df_pitch` / piano roll → binary → reconstruct → MEI highlight) and
  `notebooks/binary_pattern_search.ipynb` (Bach motif / chord / texture kernels
  with scaled-window normalised-overlap search). Docs: home Workflow 4,
  notebook roadmap, and [Analyse representations](docs/guides/analysis.md).
- Added Workflow 4 tutorial notebook `notebooks/df_statistics.ipynb` (CMN):
  self-contained parse of the Bach *Ein feste Burg* sample to `df_pitch` /
  `df_events`, then pitch, duration, pitch-class, transition, interval, and
  onset-position distributions. Docs: home Workflow 4 section, notebook
  roadmap, and [Analyse representations](docs/guides/analysis.md).
  `display_successive_pitch_transition_heatmaps` is exported from the package
  root alongside the other distribution helpers.
- Added Workflow 3 tutorial notebooks `notebooks/mei_parse_tables.ipynb` (parse
  one CMN MEI file to `df_pitch` / `df_events` and a filtered piano roll) and
  `notebooks/mei_annotate_selection.ipynb` (multi-voice selection, `plist` /
  `tstamp` annotations, and optional saved selection MEI). Docs: home Workflow 3
  section, notebook roadmap, and
  [Parse and represent MEI](docs/guides/parsing-representations.md).
- Added `launch_interactive_mei_renderer` with on-screen score zoom controls
  for the paste-and-render notebook. The renderer uses an A4-like Verovio page
  so the staff stays readable; CSS zoom then enlarges the notation rather than
  stretching a very wide, short page.
- Added packaged helpers for a single-file IIIF job: `parse_bsb_viewer_url`,
  `resolve_iiif_image_url`, `download_facsimile_image`, and `stage_mei_copy`.
  `detect_and_integrate_mei` now accepts an explicit `graphic_target` so the
  IIIF link does not have to come from the MEI filename.
- Added `camat.iiif_page` (`plan_iiif_pages`, `integrate_iiif_pages`) and
  `notebooks/mei_batch_iiif_integration.ipynb` for the same IIIF job over a
  list of files. Extra Buxtehude example pages live in `test_corpus/`.
- Added `prepare_pages_for_combine` and `run_editorial_checks` so the
  combine-and-check notebook can run the corrected-full-MEI suite without
  defining helpers. Example pages are in `test_corpus/buxtehude_pages/`.
- Added beginner notebooks `notebooks/mei_combine_pages.ipynb` (join page
  files into one score) and `notebooks/mei_check_report.ipynb` (editorial
  checks and a CSV report). `notebooks/mei_consistency_checks.ipynb` remains
  the full combine/check toolkit.

### Changed

- Dropped the extra `requirements-test.txt` and `requirements-release.txt`
  files. Pytest is the package `test` extra; the release runner installs
  `build` and `twine` directly.
- Convolution explainer notebook: denser toy host/kernel catalog, nonempty
  random windows, a labelled overlap heatmap, and valid vs same padding on
  those same toy placements before the Bach demos. Large animation outputs
  are no longer stored in the notebook file.
- `run_pattern_search(..., padding="valid"|"same")` exposes the convolution
  boundary mode used in the explainer (`valid` remains the default).
- `resolve_mei_source` / `resolve_mei_source_info` accept `fetch=False` (return
  ``None`` for an uncached remote URL instead of downloading) and
  `shared_cache=True` (use the same download cache as `parse_files`). Workflow 3
  notebooks call the packaged helper instead of defining a local copy.
- The facsimile notebook viewer now lives in a single widget iframe instead of
  an ``Output`` HTML display. That stops Cursor/VS Code from drawing a second
  stacked copy, while zone hovers still run on the first render.
- The single-file IIIF notebook uses `test_corpus/Buxtehude-Anhang-S._185_musicxml_verovio.mei`,
  no longer depends on `camat_corpus`, and can take a pasted IIIF image URL.
  The batch notebook uses the same helpers for several pages.
- The combine-and-check notebook no longer depends on `camat_corpus`.
- The MkDocs home page is now a starting map for all four workflows. Test
  sources sit under Convert to MEI. The conversion guide title is Convert to MEI.
- Docs now point at the work-in-progress edition repositories
  ([DdT vol. 11](https://github.com/egorpol/DdT_1_vol_11),
  [DdT vol. 29/30](https://github.com/egorpol/DdT_1_vol_29_30)) via
  [Edition corpora](docs/guides/edition-corpora.md) instead of a
  `camat_corpus` repository.
- The overview mermaid chart is top-to-bottom with a larger font so it stays
  readable in the docs content column. The Convert to MEI route diagram uses
  the same layout instead of a wide SVG.
- Documented that common-notation MEI (MEI 5.1 CMN) is the supported schema.
  Mensural and timeline/rap backends are experimental and not thoroughly tested.
- The home page and README record DFG funding for the whole CAMAT project
  (LIS, grant PF 669/18-1), not only the edition corpora.

### Fixed

- Restored offline defaults in the facsimile viewer and consistency-check
  tutorials, cleared saved outputs, and moved report output back into the
  checkout's ignored directory. Updated tests and documentation links for
  maintainer notebooks moved into `CAMAT_old/`.
- `compute_top_matches_df` no longer passes `dropna=` to `DataFrame.stack()`,
  which pandas 2.2+/3 rejects. NA scores are dropped after stacking instead.
- Bokeh piano-roll hover no longer lists fields that are missing from the
  note table (for example `Pitch Enharmonic` when `parse_enharmonic` is
  off), which previously showed as `???`.
- `combine_meis` no longer drops later pages' opening `<scoreDef>` (staff list
  and meter). Those headers sit beside `<section>`, so a section-only join lost
  mid-piece meter and scoring changes. The join now copies a later page's
  opening `<scoreDef>` into the combined section when staffing, meter, key, or
  clefs differ. Identical page headers are omitted.
  `CombineResult.inserted_page_score_defs` reports how many were copied; the
  consistency notebook prints that count. Pass `include_page_score_defs=False`
  to restore the old join.

## [0.2.1b1] - 2026-08-29

### Added

- Integrated Workflow 1 MEI consistency, cleanup, figured-bass anchor,
  page-break/facsimile, RELAX NG, and Verovio checks into the installable
  `camat` package. Added the packaged MEI 5.1 CMN schema, three CLI entry
  points, and a read-only-by-default corrected-full-MEI maintainer notebook.
- Migrated the remaining `camat_corpus` IIIF acquisition, measure-detection,
  annotation-integration, page-coverage, validation, metadata, cleanup, and
  batch-pipeline helpers into `camat`, together with opt-in single-file and
  batch Workflow 1 maintainer notebooks.

### Changed

- MIDI score conversion now infers common finer binary and triplet grids from
  exact raw note-on ticks before music21 chord grouping. Explicit
  `quarter_length_divisors` still override inference, and conversion reports
  include the evidence and effective grid. This preserves the 64th-note run in
  Beethoven Op. 13/i, measure 9, instead of collapsing adjacent notes into
  chords.
- Documented the MIDI → music21 → MusicXML → Verovio route as experimental and
  added a versioned known-limitations page plus GitHub bug/feature templates.
- Simplified the facsimile notebook to one local-path-or-URL `MEI_SOURCE`, with
  a public CAMAT corpus edition as its default. Source resolution (GitHub
  `blob` pages, remote download, and checkout-relative paths) now lives in
  `camat.facsimile_viewer.resolve_mei_source`, so the notebook no longer
  defines helper functions. Verovio layout warnings such as
  "Justification is highly compressed" are hidden unless
  `SHOW_VEROVIO_WARNINGS` is True. Viewer instances now use unique DOM ids and defer
  JavaScript initialization until notebook output is attached, so score-page
  controls work on the initial render.
- Added multi-surface facsimile navigation: changing the rendered Verovio page
  now switches to the surface referenced by that page's measures, while direct
  measure interaction selects the exact linked surface. Facsimile frames reserve
  image dimensions and scrollbar space so selection does not resize the pane.
- Added independent client-side score and facsimile zoom controls, configurable
  initial percentages, step, and range, and documented Verovio's non-visual
  handling of `@plist`- and `@tstamp`-anchored `<annot>` text.

## [0.2.0][0.2.0] - 2026-08-17

### Added

- Integrated the read-only MEI facsimile viewer from `camat_corpus` as
  `camat.facsimile_viewer`, including top-level parsing, cached Verovio
  rendering, interactive measure-zone linking, local-image embedding, optional
  file watching, tests, API guidance, and a workflow-one notebook.
- Added configurable score-oriented MIDI import through `MidiImportOptions`
  and `--midi-grid`, including explicit 64th/higher-resolution and unusual
  tuplet-grid support, quantization-error diagnostics, and per-conversion
  voice/gap-rest controls. The optional `voice_layout="separate_staves"` /
  `--midi-voices-to-staves` diagnostic layout expands inferred local voice
  slots to separate staves while explicitly recording that MIDI provides no
  persistent notated-voice identity.
- Added `read_midi_timing(...)` for performance-oriented MIDI analysis without
  score quantization or chord grouping. It preserves raw note-on/off ticks and
  exposes exact PPQ quarter-length fractions, tempo-aware seconds, and the
  tempo map as DataFrames.
- Added safe batch resumption with provenance sidecars. Outputs are skipped
  only when source and output hashes, route, normalized options, report schema,
  and relevant tool versions are unchanged.
- Added streaming download limits and content-type checks, resolved-URL and
  tool-version provenance, stage timings, stable failure stage/code fields,
  and an explicit validation progression from download through editorial
  inspection.
- Expanded `test_corpus/mei_test_copora_links.txt` with complete-work MEI from
  CRIM, TROMPA encodings, Measuring Polyphony, The Beggar's Opera, and iFolk,
  and added a MkDocs [Test sources](docs/guides/sources.md) page that documents
  every corpus.
- Added an optional `highlight_style="mei-friend"` treatment to Verovio
  annotation rendering, using mei-friend's familiar blue selection color and
  short pulse animation. The pulse color can be customized with `pulse_color`.
- Added `vrv_crop_svg_to_ids(...)` and `vrv_crop_svgs_to_ids(...)` for visual
  Verovio excerpts that can start or end within a measure while retaining the
  selected staves and omitting pages without selected elements.
- Added `vrv_mask_mei_to_ids(...)` and `vrv_render_selection_excerpt(...)` for
  rendering selected source notes on otherwise blank staves. Unselected events
  become duration-preserving MEI spaces, partial beams are safely unwrapped,
  and the previously loaded Verovio score is restored after rendering.
- Added `vrv_render_symbolic_selection(...)`, which accepts a `df_pitch`
  selection directly, uses its `xml_id` values to retain source-MEI notation,
  and keeps the selected staff's clef, key signature, and meter in the rendered
  excerpt. Inline clef/key/meter changes active at the selection are promoted
  into its opening context, and the helper can also return the generated
  standalone excerpt MEI.

### Changed

- Reorganized the MkDocs site around CAMAT's four MEI-centered workflows,
  clarified the boundary with `camat_corpus`, and added workflow, notebook,
  source-corpus, parsing/representation, and analysis guidance.
- Expanded the file-format and batch-conversion notebooks with real MuseScore
  and MIDI examples from the non-MEI test manifest, configurable MIDI-grid and
  raw-timing inspection, resumable runs, and report-backed validation stages;
  added a focused MIDI → music21 → Verovio regression notebook for inspecting
  quantization, voice reconstruction, and alternative staff layouts.
- Promoted mixed-format conversion from the repository test script to the
  supported `camat.conversion` package API. `convert_sources(...)` is now
  importable directly from `camat`, and installed environments provide the
  `camat-convert` command; the former script path remains a compatibility
  entry point.
- Renamed `test_corpus/test_corpus_links.txt` to
  `test_corpus/non_mei_test_copora_links.txt` and dropped the overlapping MEI
  sample-encoding URLs already covered by `mei_test_copora_links.txt`.
- Cleared checked-in scores from `test_corpus/`. That directory now holds URL
  manifests only.
- Added CC0 OpenScore and official MuseScore demo files to
  `test_corpus/non_mei_test_copora_links.txt` for the MuseScore conversion
  path.
- Added quantized score MIDI from ASAP and complete Playford dances from
  the Nottingham Music Database to
  `test_corpus/non_mei_test_copora_links.txt` for the music21 conversion
  path.

### Removed

- Removed local MusicXML, MuseScore, MIDI, and MEI files from `test_corpus/`,
  plus `small_corpus.txt` and `verovio_only_regression_sources.txt`.

### Fixed

- Resynchronized the packaged duration-semantics MEI with its canonical test
  fixture so installed-wheel release checks and the documented expressive-note
  example use identical data.
- Made the MEI facsimile notebook and interactive API accept scores without
  facsimile records. They now render a full-width score-only view, retain
  strict parsing for editorial validation, and can switch to the linked view
  after facsimile records are added without rerendering unchanged notation.
- Expanded music21 MIDI post-quantization through straight 32nd notes while
  retaining triplet grids. Sequential ornaments such as the G4/F4 figures in
  the BWV 846 Fugue no longer collapse into simultaneous 16th-note chords.
- Reconstructed staggered MIDI overlaps as music21 voices with visible gap
  rests before MusicXML export. This preserves delayed voices such as the BWV
  846 Prelude's lower-staff sixteenth rest followed by E4 when Verovio creates
  MEI.
- Made batch-conversion output names source-unique so same-basename inputs such
  as ASAP's `midi_score.mid` files cannot overwrite one another, and added
  source/output SHA-256 plus byte-size provenance to conversion reports.
- Scoped annotation highlight CSS to a unique attribute on each rendered SVG,
  preventing repeated MEI/SVG ids from applying one notebook cell's selection
  highlights to other cell outputs. High-level annotation helpers no longer
  persist their highlight rules in the shared Verovio toolkit, and the
  annotation notebook now reloads the source score at the start of each
  independent render cell to avoid carrying annotations between cells.

## [0.1.13][0.1.13] - 2026-08-11

### Added

- Exposed the backend-dispatching `parse_files(...)` function directly from
  `camat`, while retaining `camat.parser_registry.parse_files` as the original
  import path.
- Bundled the duration-semantics MEI example as package data so
  `duration_semantics_examples.ipynb` can run from a fresh wheel installation
  without relying on the repository's `tests/fixtures` directory.
- Added explicit `Logical Duration` and nullable `Performed Duration` columns
  to Verovio-backed `df_pitch` output. `Logical Duration` is recorded once per
  logical note and sums every segment in a tie chain exactly once, while
  `Performed Duration` remains unset until a separate empirical or rule-based
  performance model supplies it.
- Added `duration_semantics_examples.ipynb`, an offline tutorial showing how to
  render the local example score, parse metric segments with
  `collapse_tied_pitch_events=False`, parse logical notes with
  `collapse_tied_pitch_events=True`, inspect duration-neutral note metadata,
  attach optional performed durations, and build distributions for an
  explicitly selected duration concept.
- Added an offline duration-semantics MEI fixture, focused pytest coverage, and
  `scripts/diagnose_duration_semantics.py` for dotted notes, container and span
  tuplets, grace notes, explicit and attribute-encoded tie chains, attachment
  metadata, and collapsed/uncollapsed duration invariants.

### Changed

- Defined Verovio `df_pitch.Duration` consistently as the metric duration of
  the represented encoded segment, including dots and tuplet ratios. Collapsing
  tied pitch events now removes continuation rows without overwriting the chain
  head's segment duration; the complete tie-chain value is available separately
  in `Logical Duration`.
- Added an explicit `duration_column` selector to `build_duration_counts(...)`
  and `display_duration_distribution(...)`, and exposed logical/performed
  duration fields in piano-roll hover data.
- Expanded MEI note-attachment extraction so compact note/chord `@tie`
  encodings populate `tied`, and every note covered by a `tupletSpan` is marked
  as `start`, `member`, or `stop` rather than only marking its endpoints.

### Fixed

- Fixed Verovio grace-note timing so grace notes have zero metric duration and
  do not advance the encoded layer cursor.
- Fixed `tupletSpan` timing so `num`/`numbase` ratios are included in metric
  duration, while avoiding a second ratio application when notes are already
  inside an equivalent `<tuplet>` container.
- Fixed collapsed multi-segment and compact `@tie` chains so continuation
  durations are summed exactly once and uncollapsed rows retain their original
  segment durations.

## [0.1.12][0.1.12] - 2026-08-09

### Added

- Added an installed-wheel release test pipeline for Python 3.11 through 3.14,
  including fresh local virtual environments, offline package smoke fixtures,
  a GitHub Actions compatibility matrix, and a publishing gate that requires
  all supported Python versions to pass before a tagged release is built.
- Raised the minimum supported Python version to 3.11 so every supported
  interpreter can install a current Verovio wheel.
- Added a Verovio-backed common-notation MEI parser via `parse_files(..., parsing_backend="verovio")` and the `"vrv"` alias. It preserves CAMAT's `df_pitch` / `df_events` result shape for MEI sources, keeps Partitura as the parity reference, and includes `scripts/test_verovio_common_parser.py` as its structural comparison harness.

### Changed

- Made the Verovio MEI parser the registry default. Partitura remains the
  ground-truth backend for parity testing, while non-MEI analysis sources are
  expected to be converted to MEI first.
- Generalized the converter's music21 bridge from MIDI-only input to any format
  music21 can read: unsupported source -> MusicXML -> Verovio -> MEI. Verovio
  still performs the final conversion, and conversion reports now record the
  selected route.
- Normalized `df_pitch.Measure` and `df_pitch.Local Onset` against CAMAT's shared `measure_offsets` grid after parsing, so Partitura and Verovio outputs use the same encoded-measure ordinal and right-aligned initial-pickup convention instead of leaking backend-specific measure labels.
- Replaced the ambiguous `strip_ties` parser option with `collapse_tied_pitch_events`, which controls only whether tied continuations are collapsed in `df_pitch`; MEI tie rows remain part of the complete `df_events` event parse. The deprecated `strip_ties` keyword is still accepted as a compatibility alias.
- Made Partitura parsing honor `collapse_tied_pitch_events=False` by building `df_pitch` from source note segments instead of Partitura's tied-note `note_array()` view, allowing untied Verovio/Partitura comparisons to align.
- Aligned the Verovio backend's collapsed tied-note handling with Partitura for note-level MEI tie continuations (`tie="m"` / `tie="t"`), including orphan continuation rows without explicit `<tie startid="..." endid="...">` links.
- Corrected common-notation MEI note timing in the Partitura backend from source symbolic durations when Partitura's importer drifts, fixing the Mozart fugue double-dotted duration at `d1e26843` and the resulting one-quarter onset shift.

## [0.1.11][0.1.11] - 2026-07-07

### Added

- Added MuseScore-native `.mscz` / `.mscx` support to the Verovio conversion workflow via an optional MuseScore Studio/CLI export step: MuseScore sources are converted to intermediate MusicXML, then passed through the existing Verovio-to-MEI pipeline. The conversion report now records the intermediate MusicXML path and emits a clear optional-dependency message when MuseScore is unavailable.

### Fixed

- Restored the NumPy `row_stack` alias before importing Partitura so Partitura 1.9.0 can run under newer NumPy builds that no longer expose `np.row_stack`.

## [0.1.10][0.1.10] - 2026-06-07

### Added

- Added the timeline/rap Humdrum parser as a first-class parser backend via `parse_files(..., parsing_backend="timeline")`, with `rap` and `humdrum-rap` aliases, top-level exports, and stable `df_timeline` result entries.
- Added timeline-native rhythm analysis helpers: `build_timeline_duration_counts(...)`, `build_timeline_onset_position_counts(...)`, and `add_timeline_rhythm_analysis(...)`. The timeline schema now reserves duration/onset distribution columns so rhythm-only analyses can be carried into MEI lyric/annotation views without requiring pitch data.
- Added `scripts/test_timeline_backend.py`, an offline py310 smoke test covering timeline parsing, rhythm-schema enrichment, MEI generation, duplicate `xml:id` checks, and Verovio loading.
- Added timeline backend API docs and tutorial/reference guidance for parsing MCFlow-style rap Humdrum sources.

### Changed

- Refreshed `testing_timeline.ipynb` so the timeline workflow computes duration and onset-position summaries from `df_timeline`, enriches `df_timeline_rhythm`, and renders rhythm-share fields through configurable lyric-info lines.
- Added an `ACTIVE_SOURCE` selector to `testing_timeline.ipynb` so different MCFlow timeline sources can drive the same MEI export and statistics cells without rewriting downstream code.
- Reworked the timeline onset-position notebook plot to reuse `display_onset_position_histogram(...)` with timeline-derived measure offsets instead of a separate custom plotting path.
- Added automatic timeline onset binning via `bin_size="auto"` / `onset_bin_size="auto"`, which uses the smallest positive timeline duration and avoids manually hard-coding grids such as `0.125`.
- Updated the timeline Verovio notebook settings to encode four measures per system and use a wider page, preventing every measure from being forced onto its own line and reducing distorted pickup/final-measure spacing.
- Added `lyric_info_value_formats` and `lyric_info_max_value_chars` to timeline MEI export so analysis values such as duration share (`D`) and onset-position share (`O`) can be rendered as compact percentages instead of long raw floats.
- Exposed existing duration-distribution helpers (`build_duration_counts`, `plot_duration_distribution`, `display_duration_distribution`) from the top-level `camat` package.
- Preserved source order for `parse_files_partitura(..., n_jobs > 1)` results instead of returning entries in worker completion order.

### Fixed

- Fixed timeline onset-position grouping so rest-filtered histograms infer measure/meter spans from the full timeline context instead of creating spurious `3.75` / `4.25` meter groups in otherwise `4/4` sources.
- Fixed MEI note-attachment extraction after common-notation MEI sanitization/conversion so `df_pitch` attachment columns such as `fermata`, `slurred`, `articulations`, and `ornaments` are populated from the persistent source MEI when temporary parser files have already been cleaned up.
- Fixed `scripts/test_mei_coverage.py` so it resolves CAMAT's hashed remote-download cache filenames, allowing the coverage test to run after normal cached parsing.

## [0.1.9][0.1.9] - 2026-05-05

### Added

- Added MEI measure metadata extraction to `df_events`, including dedicated `type == "measure"` rows and `measure_type`, `measure_metcon`, `measure_join`, and `measure_n` columns for measure-aware analysis.
- Added `build_onset_position_counts(...)` and `display_onset_position_histogram(...)` in `camat.analysis_utils` (re-exported from the top-level `camat` package), with combined multi-source plotting, time-signature/span summaries, bin-size warnings, per-measure debug output, and metadata-aware pickup/incomplete-measure handling through `edge_measure_mode='merge_to_regular' | 'split_by_span'`. Auto-resolves per-source `reference_df` / `events_df` / `measure_offsets` from the notebook's `dfs_by_name`, `results`, `selection`, and full-source DataFrame when not passed explicitly.
- Added an onset-position beat histogram cell to `testing_annot_stats.ipynb` that drives the new helper with `ONSET_BIN_SIZE`, `ONSET_NORMALIZE`, `ONSET_EDGE_MEASURE_MODE`, `ONSET_USE_MEASURE_METADATA`, `ONSET_SHOW_MEASURE_DEBUG`, `ONSET_BAR_COLOR`, and `ONSET_FLOAT_FORMAT`.
- Added a Verovio-to-MEI conversion pipeline in `testing_verovio_conversion.ipynb` backed by `scripts/test_verovio_conversion.py`, with conversion reports, downloaded-source caching, XML ID / note / measure sanity checks, optional first-page SVG smoke tests, and subprocess isolation around native Verovio imports.
- Added support for converting plain MusicXML (`.xml`, `.musicxml`), compressed MusicXML (`.mxl`), Humdrum/Kern (`.krn`, `.kern`, `.hum`), and existing MEI sources into MEI for downstream parser analysis.
- Added an opt-in MIDI import path for `.mid` / `.midi` sources through `music21 -> MusicXML -> Verovio`, recording the intermediate MusicXML file in the conversion report so lossy notation inference can be inspected.
- Added compressed MusicXML loading to the shared Verovio helpers in `camat.verovio_render`, so `.mxl` files are auto-detected and handled by `vrv_load_from_file(...)`, `vrv_load_from_url(...)`, and `vrv_convert_to_mei(...)`.
- Added TXT source-list expansion to the Verovio conversion workflow, reusing `camat.parser_utils.expand_file_sources(...)` so `testing_verovio_conversion.ipynb` and `scripts/test_verovio_conversion.py --source test_corpus/test_corpus_links.txt` can convert newline-separated corpora directly.

### Fixed

- Fixed the onset-position histogram producing a separate plot per inferred measure span when `edge_measure_mode='merge_to_regular'` and the source contained internal MEI barline splits (e.g. a 4/4 piece with a 3+1 split mid-piece). Runs of consecutive short internal measures whose spans sum to the regular meter span are now packed into a single virtual regular-sized measure (the second in the run is offset by the first's span), so the combined plot stays unified. With `edge_measure_mode='split_by_span'` the legacy per-span plots are preserved.

## [0.1.8][0.1.8] - 2026-04-17

### Added

- Added `n_jobs`, `use_remote_cache`, and `remote_cache_dir` parameters to `parse_files_partitura` / `parse_files_mensural` so multi-file runs can parse in a thread pool and reuse downloaded URL sources from `~/.cache/camat/downloads` (overridable via `CAMAT_DOWNLOAD_CACHE_DIR`). Plot and DataFrame display remain serialized to keep notebook output deterministic.
- Added `get_download_cache_dir(...)` and `is_cached_download(...)` helpers plus a `use_cache=True` option on `camat.music_utils.get_file_path`.
- Added a `PARALLEL_N_JOBS` / `USE_REMOTE_CACHE` / `REMOTE_CACHE_DIR` parameter block to `testing_annot_stats.ipynb` so the demo cell exposes the new options directly.
- Extended the partitura backend's MEI event extractor to cover ornaments (`trill`, `mordent`, `turn`, `ornam`, `bTrem`, `fTrem`), articulations / fingering / bend (`artic`, `fing`, `bend`), continuous markings (`pedal`, `octave`, `ending`, `beamSpan`, `tupletSpan`), mid-piece definition changes (`clef`, `keySig`, `meterSig` — tagged as `scope="setup"` vs `scope="change"` depending on whether they sit inside `scoreDef`/`staffDef`), whole-measure and invisible rests (`mRest`, `multiRest`, `space`), `custos`, and standalone `accid`. Note-internal `<accid>` children are explicitly suppressed since the pitch row already carries the accidental.
- Added `include_note_attachments` (default `True`) to `parse_files_partitura` / `partitura_score_to_dataframe`. When enabled on MEI sources, `df_pitch` gains `grace`, `tied`, `slurred`, `tuplet`, `fermata`, `articulations`, `ornaments`, and `technical` columns joined on `xml_id`. The attachments are sourced by walking the MEI XML directly (via the new `_extract_mei_note_attachments` helper) because partitura 1.8's MEI importer does not currently hydrate `slur_starts` / `fermata` / `articulations` onto its `Note` objects.
- Added `scripts/test_mei_coverage.py`, an autotest that parses the 3 MEI examples now active in `testing_annot_stats.ipynb` and cross-checks every music-relevant MEI element against `df_events.type` counts and every note-attachment column against the raw XML. The test fails loudly if any music-relevant element is silently dropped.
- Added the Beethoven Op.31 No.3 MEI (trompa HenleUrtext) to `FILE_SOURCES` in `testing_annot_stats.ipynb` so the common-notation notebook exercises all 3 MEI test examples end-to-end.

### Changed

- Vectorized the partitura note-array → DataFrame conversion (`_part_to_dataframe`) using NumPy column extraction, a MIDI→pitch-name LUT, and unique-onset measure anchoring, removing the per-note Python hot path inside `partitura_score_to_dataframe`.
- Switched enharmonic spelling to partitura's `include_pitch_spelling=True` note-array output when available, keeping the legacy `part.notes` traversal as a fallback.
- Cached MEI event extraction by `(path, mtime, size)` and precomputed per-layer subtree indexes so repeated `_extract_mei_events` calls on the same file reuse the result and barline anchoring no longer re-walks sibling subtrees per barline.
- Simplified `filter_and_adjust_durations` to avoid the unconditional deep-copy and to round the three onset/duration columns in a single operation; dropped the redundant second sort after filtering in `parse_files_partitura`.

### Fixed

- Fixed `n_jobs > 1` parsing failing with "Bravura font could not be loaded" / "Document is empty" for every MEI source. Verovio loads its font resources at `verovio.toolkit(...)` construction time via code that is not thread-safe; constructing a toolkit from any non-main thread permanently breaks the global C++ font tables for the whole process, and serialising construction with a mutex is not enough. partitura's own MEI importer unconditionally creates a fresh toolkit on every `load_score(...)`, which is the call that was breaking under the thread pool. The partitura backend now builds a single Verovio toolkit on the main thread at import time and monkey-patches `verovio.toolkit` to hand that singleton out instead, so partitura (and our own `_convert_mei_with_verovio_for_partitura`) reuse the healthy main-thread instance from every worker. `_VEROVIO_LOCK` serializes actual `setOptions`/`loadData`/`getMEI` use of that shared toolkit, and `_load_partitura_score` additionally acquires it for `.mei` inputs so partitura's internal Verovio transaction is held as a single critical section. `suppress_native_output` and `_suppress_partitura_dependency_output` serialize fd-level and `sys.stdout` / `sys.stderr` redirection through a shared `threading.RLock` so the Verovio C++ logs no longer clobber each other.
- Added `scripts/test_parallel_parse.py` as a runnable autotest that exercises the parser at `n_jobs=1` and `n_jobs=2` against a fixed set of remote MEI sources, records per-thread timings for `partitura.load_score`, and asserts that no two threads are simultaneously inside the partitura/Verovio critical sections.
- Separated `testing_annot_stats.ipynb` from the mensural code paths: added a scope comment, removed the commented-out Dufay mensural URL from `FILE_SOURCES`, and explicitly passes `normalize_mensural_durations=False`, `inject_missing_meter_signature=False`, `prefer_verovio_for_mensural=False`, and `use_verovio_mensural_timing=False` to `parse_files(...)` so the partitura backend stays on the common-notation fast path regardless of its defaults. Added `scripts/test_common_notation_only.py` as a matching autotest that runs the same kwargs and asserts the parser log contains no mensural lines.

## [0.1.7][0.1.7] - 2026-03-15

### Added

- Added mensural rest timing extraction as `rest` rows in `df_events`, with a staff/layer-local symbolic-duration fallback for cases where Verovio does not expose rest timings directly.
- Added a repository-level `mkdocs.yml` plus Markdown-based docs pages so the project docs now build through MkDocs Material with `mkdocstrings`.
- Added common-notation parser guidance to the docs, making `partitura` the recommended primary backend and documenting `music21` as the legacy-compatible alternative.
- Added binary-matrix provenance and coordinate helpers in `camat.music_utils`, including per-cell / per-window source-row lookup, raw row/column mapping helpers, and slice decoding that preserves original matrix coordinates.
- Added notebook-facing binary refactor helpers in `camat.music_utils`, including `create_binary_matrix_bundle(...)`, `BinaryMatrixBundle.slice(...)`, and `BinaryMatrixSliceBundle`, so binary exploration cells can stay declarative while reusing shared summary, slice-table, highlight, and plotting logic.

### Changed

- Migrated the documentation toolchain away from Sphinx to MkDocs, updated `docs/requirements.txt` to the verified MkDocs package versions, and pointed `.readthedocs.yaml` at the MkDocs build on Python 3.10.
- Removed the legacy Sphinx config and generated `.rst` API pages from `docs/`, and refreshed the README / project metadata so MkDocs + Read the Docs is the documented default.
- Updated the `music21` backend to expose `df_pitch` / `df_events`, parse note ids into `xml_id`, emit rest events, and reuse the MEI event extraction path for common-notation files when available.
- Removed the legacy `display_preview` alias from the parser backends in favor of the explicit `display_preview_df_pitch` and `display_preview_df_events` controls.
- Expanded `plot_binary_matrix(...)` with shared parser-style plotting controls, optional highlight overlays, sectioned binary/selected-area/source-data hover tooltips, configurable hover cell scope (`active`, `active_or_highlighted`, `all`), and matching `plt`/`bokeh` show-return behavior.
- Refreshed `testing_binary_representations.ipynb` so the binary showcase uses raw matrix row/column semantics explicitly, provenance-aware slice decoding, and the same binary plotting backend configuration as the main parse/plot workflow.
- Further simplified `testing_binary_representations.ipynb` so its binary setup and showcase cells are now mostly parameter blocks plus high-level bundle calls, with repetitive summary printing, hover normalization, slice bookkeeping, and highlight-window assembly moved into shared `camat.music_utils` helpers.

### Fixed

- Fixed mensural barline anchoring after nested containers such as `<ligature>` and after trailing rest sequences, so direct mensural parsing now stays aligned with the corresponding Verovio score render.
- Fixed the `partitura` fallback-to-`music21` path so it preserves the fallback backend's `df_events` output instead of replacing it with an empty event dataframe.
- Fixed binary slice reconstruction for row-sliced matrix windows so decoded pitch/time spans stay aligned with the original raw matrix coordinates instead of being reinterpreted as if the slice started at row 0.

## [0.1.6][0.1.6] - 2026-03-08

### Added

- Added `camat.verovio_guard.guarded_load_into_verovio_toolkit(...)` to probe Verovio loads in a subprocess before touching the in-process toolkit, so native Verovio crashes during MEI import surface as normal Python errors instead of killing the notebook kernel.
- Added a dedicated `mensural` parser backend and public `parse_files_mensural(...)` wrapper so render-aligned mensural parsing no longer depends on the common `partitura` path.

### Changed

- Updated the mensural backend to load MEI timing data through the new Verovio guard path, including targeted recovery for files that crash Verovio when `<custos>` elements are present.
- Updated Verovio score loading helpers (`vrv_load_data(...)`, `vrv_load_from_file(...)`, `vrv_load_from_url(...)`) to use the same guarded load path and emit explicit warnings when a sanitized retry is used.
- Refreshed `testing_parser_mensural.ipynb` so follow-up cells resolve the active `dfs_by_name` pitch/event keys dynamically instead of relying on stale hard-coded dataframe names from an older example.
- Split direct mensural parsing into `camat.mensural_backend`, while keeping `parse_files_partitura(..., use_verovio_mensural_timing=True)` as a backward-compatible delegation path instead of a second embedded implementation.
- Registered the dedicated mensural backend in `parser_registry` (`parsing_backend='mensural'`, plus the `mens` synonym) and exported `parse_files_mensural(...)` at the package top level.
- Added an explicit parser warning when the common `partitura` path detects mensural MEI, steering users toward the dedicated mensural commands for Verovio-render-aligned results.
- Simplified the notebook entry cells so `testing_parser_mensural.ipynb` is mensural-only and `testing_events_parse.ipynb` no longer carries mensural-only parser knobs.

### Fixed

- Fixed a reproducible native Verovio segfault on certain mensural MEI files during `loadFile(...)` / `loadData(...)` by retrying after stripping `<custos>` elements when that specific crash signature is detected.
- Prevented `testing_parser_mensural.ipynb` from failing after a successful parse due to outdated hard-coded dataframe names in the preview and filtered piano-roll cells.
- Fixed mensural note/event alignment drift against the original Verovio render by keeping dedicated mensural parsing on the source-MEI timeline instead of mixing source barlines with CMN-converted note timing.
- Fixed collapsing of distinct mensural barlines that lacked `xml:id` by using a stronger MEI event merge key with per-staff ordering and neighboring note anchors.
- Filled inferred `Measure` / `Local Onset` values for parsed barline events when a usable measure grid exists, improving event dataframe consistency in the common parser path.

## [0.1.5][0.1.5] - 2026-03-04

### Fixed

- Fixed GitHub release-note extraction in `.github/workflows/release.yml` so tagged releases correctly capture the body of the matching changelog section instead of treating it as empty.

## [0.1.4][0.1.4] - 2026-03-04

### Added

- Added a repository-level `.readthedocs.yaml` so Read the Docs can build the bundled project docs without extra project-specific setup.
- Added `check_monophonic_input(...)` in `camat.analysis_utils` for reusable monophony validation, including per-voice checks when a voice column is available.
- Added `melodic_interval_distribution(...)` in `camat.analysis_utils` for successive melodic interval analysis, with optional per-voice pooling and the same monophony safety checks used by the successive pitch bigram utilities.
- Added `display_melodic_interval_distribution(...)` in `camat.analysis_utils` as a notebook-facing wrapper for interval distribution tables and bar plots, with multi-source support, optional normalization, and display-only float formatting.

### Changed

- Added project URL metadata in `pyproject.toml` to improve the PyPI project sidebar links.
- Refreshed the README header and docs section with badges, corrected Python support wording, and updated local documentation preview instructions.
- Expanded `camat.analysis_utils` notebook plotting helpers:
  `display_pitch_distribution(...)`, `display_duration_distribution(...)`, and `display_pitch_class_distributions(...)` now support per-source normalization, explicit normalized plot titles, and configurable display-only float formatting for tables and plot labels/hover values.
- Updated pitch-class distribution helpers to accept `pitch_axis` / `order_axis_by` controls and improved octave-less pitch-class sorting so chromatic ordering via MIDI semantics works for labels such as `C#`, `Db`, and similar spellings.
- Updated `display_successive_pitch_transition_heatmaps(...)` so `normalize` is the primary normalization control (`False`/`'count'`, `'row'`, `'column'`, `'all'`), added display-only float formatting, and made monophony validation enabled by default via `require_monophonic=True`.

### Fixed

- Removed a pandas future warning in successive-pitch heatmap row normalization by avoiding object-dtype `fillna(...)` during matrix division.

## [0.1.3][0.1.3] - 2026-03-03

### Added

- Expanded partitura MEI event extraction beyond barlines to include annotations, lyrics, slurs, ties, fermatas, and additional semantic event tags such as `tempo`, `reh`, `harm`, `phrase`, `repeatMark`, `breath`, `caesura`, `gliss`, `arpeg`, and `harpPedal`.
- Lyric (`<syl>`) extraction as `lyric` events anchored to their parent note/chord, including dedicated lyric metadata fields.
- Added quiet helpers for noisy native output: `vrv_quiet(...)` for Verovio rendering calls and `parse_files_quiet(...)` / `quiet_native_warnings=True` for the partitura parser path.

### Changed

- Reworked `df_events` into an event-only schema with normalized columns such as `subtype`, `text_role`, `staff_raw`, `layer_raw`, `tstamp_raw`, `tstamp2_raw`, `verse_n`, `wordpos`, `con`, `mm`, `mm_unit`, `mm_dots`, and `extra`.
- Removed note-specific columns (`Pitch`, `Pitch Enharmonic`, `MIDI`) from `df_events`.
- Stopped overloading `form` for lyric metadata; `form` now preserves actual MEI `@form` values while lyric- and tag-specific metadata are stored in dedicated columns.
- Added a `dedupe_weaker_text_events` option to the partitura parser so weak duplicate text events can be dropped by default or preserved for raw inspection.
- Limited measure-spacing diagnostics to mensural MEI parsing, so common-notation files no longer emit irrelevant grid messages.
- Tightened event dataframe assembly to avoid pandas concat deprecation warnings when one event frame is empty.
- Deferred `requests` imports used for URL loading and suppressed dependency warnings during `requests` / `music21` import so normal local-file workflows no longer emit environment-level `RequestsDependencyWarning` noise.
- Improved Verovio plist highlighting so selected beamed notes also color their beam shapes, while preserving note-local targeting for the rest of the SVG.

### Fixed

- Preserved source-file MEI events when Verovio conversion strips unsupported `<annot>` elements, preventing annotation text from disappearing from `df_events`.
- Extended `quiet_native_warnings=True` to suppress partitura import `UserWarning`s in addition to native Verovio/partitura stdout/stderr noise.
- Avoided redundant page-1 Verovio renders during annotation processing, which previously duplicated parser/layout warnings in notebook output.
- Stopped emitting Verovio `Unsupported option 'svgAdditionalCSS'` errors on builds that do not expose that option by falling back to inline SVG highlight CSS only.
- Made `vrv_process_annotations(...)` assign stable internal annotation ids when `xml_id` is omitted, preventing repeated notebook runs from stacking duplicate tstamp-based annotations.

## [0.1.2][0.1.2] - 2025-03-02

### Added

- Read the Docs template integration.
- Diagnostics for effective post-parse measure spacing (in quarter units), including warnings when injected meter (e.g., `4/4`) diverges from observed spacing (e.g., ternary-expanded `6`-quarter spans).
- MEI barline event extraction in the partitura backend, including barline `form` (e.g., `dashed`), onset mapping, and staff/layer context.
- Event-to-pitch voice alignment for barline events so event `Voice` labels match parsed `df_pitch` voice labels.
- Split parse outputs for partitura: `df_pitch` and `df_events`, with auto-named entries in `dfs_by_name` as `..._pitch` and `..._events` (`df` remains a compatibility alias to `df_pitch`).
- Dedicated preview controls: `display_preview_df_pitch` and `display_preview_df_events` (legacy `display_preview` is still supported for compatibility).
- Optional piano-roll overlay of parsed barlines with voice-based coloring via `plot_parsed_barlines_with_voice_coloring`.

### Changed

- Improved parser printout readability (summary now consistently separated from parser logs by a blank line).
- Clarified mensural + partitura behavior when Verovio-first conversion is enabled: mensural preprocessing (including optional meter injection) is still applied for sources detected as mensural, even if converted MEI no longer exposes explicit mensural markers.
- Updated `display_filtered_piano_roll` to accept/resolve `events_df` and render parsed barline overlays in filtered views, including voice and onset-window filtering.
- Updated filtered plotting to prefer parsed barline onsets for guide lines when barline overlays are enabled, avoiding mixed inferred-vs-parsed grid artifacts.
- Improved barline onset anchoring for mensural MEI by using staff/layer-local context and neighboring timed elements before fallback heuristics.

### Fixed

- Voice color consistency between full and filtered plots by preserving a global voice-to-color mapping order (`preserve_voice_color_mapping`).

## [0.1.1][0.1.1] - 2025-02-01

### Added

- Verovio mensural options passthrough in partitura backend: `verovio_duration_equivalence` and `verovio_mensural_score_up`.

### Changed

- Mensural parsing flow now prefers Verovio-first conversion when mensural MEI markers are detected.
- Kept regex duration normalization and default meter injection as fallback compatibility steps after conversion.

## [0.1.0][0.1.0] - 2025-01-01

### Added

- Packaging metadata via `pyproject.toml` and `MANIFEST.in`.
- Mensural MEI preprocessing helpers and a dedicated script (`scripts/normalize_mensural_mei.py`) for partitura compatibility, including optional default meter injection for files missing time signatures.
- Partitura-first retry path that converts unsupported MEI structures through Verovio before parsing (reducing reliance on the legacy music21 fallback).

### Changed

- Refactor for PyPI release (`pip install camat`).
- Copied package modules from `CAMAT_revamped/py_scripts` to `camat/`.
- Updated internal package references from `py_scripts.*` to `camat.*` / relative imports.
- Aligned `requirements.txt` with imports used by `camat/*.py`.
- Reformatted `README.md` for PyPI project page readability.

---

[Unreleased]: https://github.com/egorpol/camat_v2/compare/v0.2.14...HEAD
[0.2.14]: https://github.com/egorpol/camat_v2/compare/v0.2.13...v0.2.14
[0.2.13]: https://github.com/egorpol/camat_v2/compare/v0.2.12...v0.2.13
[0.2.12]: https://github.com/egorpol/camat_v2/compare/v0.2.11...v0.2.12
[0.2.11]: https://github.com/egorpol/camat_v2/compare/v0.2.10...v0.2.11
[0.2.10]: https://github.com/egorpol/camat_v2/compare/v0.2.9...v0.2.10
[0.2.9]: https://github.com/egorpol/camat_v2/compare/v0.2.8...v0.2.9
[0.2.8]: https://github.com/egorpol/camat_v2/compare/v0.2.7...v0.2.8
[0.2.7]: https://github.com/egorpol/camat_v2/compare/v0.2.6...v0.2.7
[0.2.6]: https://github.com/egorpol/camat_v2/compare/v0.2.5...v0.2.6
[0.2.5]: https://github.com/egorpol/camat_v2/compare/v0.2.4...v0.2.5
[0.2.4]: https://github.com/egorpol/camat_v2/compare/v0.2.3...v0.2.4
[0.2.3]: https://github.com/egorpol/camat_v2/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/egorpol/camat_v2/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/egorpol/camat_v2/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/egorpol/camat_v2/compare/v0.1.13...v0.2.0
[0.1.13]: https://github.com/egorpol/camat_v2/compare/v0.1.12...v0.1.13
[0.1.12]: https://github.com/egorpol/camat_v2/compare/v0.1.11...v0.1.12
[0.1.11]: https://github.com/egorpol/camat_v2/compare/v0.1.10...v0.1.11
[0.1.10]: https://github.com/egorpol/camat_v2/compare/v0.1.9...v0.1.10
[0.1.9]: https://github.com/egorpol/camat_v2/compare/v0.1.8...v0.1.9
[0.1.8]: https://github.com/egorpol/camat_v2/compare/v0.1.7...v0.1.8
[0.1.7]: https://github.com/egorpol/camat_v2/compare/v0.1.6...v0.1.7
[0.1.6]: https://github.com/egorpol/camat_v2/compare/v0.1.5...v0.1.6
[0.1.5]: https://github.com/egorpol/camat_v2/compare/v0.1.4...v0.1.5
[0.1.4]: https://github.com/egorpol/camat_v2/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/egorpol/camat_v2/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/egorpol/camat_v2/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/egorpol/camat_v2/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/egorpol/camat_v2/releases/tag/v0.1.0
