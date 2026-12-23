---
title: API reference
---

# API reference

Start with the [top-level API](api/camat.md) for common entry points available
through `import camat`. The pages below contain the full module documentation.
Use the [CLI reference](cli.md) for installed commands and their options.

## Set up the tutorials

- [Notebook workspace](api/notebook_workspace.md): fetch and locate tutorials
  and activate a workspace for the notebook session.

## Handle and inspect MEI

- [Edition and IIIF pipeline](api/edition_pipeline.md): facsimile integration and edition preparation.
- [Collation](api/collation.md): prepare facsimile and score comparisons, review
  proposed edits, and apply editorial decisions.
- [MEI consistency and cleanup](api/mei_consistency.md): general validation,
  Schematron, resources, execution records and legacy maintenance helpers.
  Start with the [validation guide](guides/mei-validation.md) for setup and results.
- [Facsimile viewer](api/facsimile_viewer.md): linked score and image inspection.
- [Facsimile columns](api/facsimile_table.md): page, image and zone columns for a note or event table.
- [Verovio rendering](api/verovio_render.md): SVG scores, annotations, and highlights.

## Convert and parse

- [Conversion](api/conversion.md): individual files and mixed corpora.
- [MIDI timing](api/midi_timing.md): raw performance timing without notation quantization.
- [Parser registry](api/parser_registry.md) and [parser utilities](api/parser_utils.md): backend selection, source expansion, and summaries.
- [Verovio backend](api/verovio_backend.md): the default for common-notation MEI.
- [Partitura backend](api/partitura_backend.md): reference backend for parity tests.
- [Music21 backend](api/music21_backend.md) and [rendering](api/music21_render.md): compatibility helpers.

Convert non-MEI sources before using the default parser; see
[Convert to MEI](guides/formats.md).

## Analyse music: statistics and pattern search

For guided use, start with [Statistics](guides/statistics.md),
[Pattern search](guides/pattern-search.md), or
[Binary representations](guides/binary-representations.md).

- [Analysis utilities](api/analysis_utils.md): distributions, intervals, and piano rolls.
- [Binary matrix designer](api/binary_matrix_designer.md): pitch/time representations.
- [Binary convolution](api/binary_convolution.md): example-pattern catalog and explainer plots.
- [Independent binary queries](api/binary_query.md): metadata-aware MIDI/chroma searches with explicit tempo scales and transpositions.
- [Binary roundtrip](api/binary_roundtrip.md): representation audits, voice grids, source provenance and filled match highlights.
- [Pattern search](api/pattern_search.md): kernels, placements, and similarity.
- [Overlays](api/overlay.md): connect matches to source notes.
- [Music utilities](api/music_utils.md): shared musical helpers.

## Experimental notation paths

- [Mensural utilities](api/mensural_utils.md).
- [Timeline backend](api/timeline_backend.md): rap-Humdrum parsing and `df_timeline`.

These paths have a different scope from common-notation MEI. Read the
[known limitations](known-limitations.md) before using them.
