---
title: Recording manifests
---
# Recording manifests

Recording manifests align the bars of a CAMAT [web edition](web-edition.md)
with recorded performances. The v1 format uses two files under the edition
root. Both require `"schemaVersion": 1`.

| File | Contents | Packaged Draft-07 schema |
| --- | --- | --- |
| `recordings/index.json` | Catalog entries with `id`, `label`, `file` and `units`. An edition can publish an empty `recordings` list. | `recording-index.schema.json` |
| `recordings/<id>.json` | One performance's `recording` metadata and `units`, with reference provenance where available. | `recording.schema.json` |

In Python, locate either schema with
`importlib.resources.files("camat").joinpath("schemas", name)`, using the
name in the last column. A manifest can include an optional `$schema` string
pointing to the schema for editor completion and validation.

## Units and file paths

Each unit corresponds to one MEI file. Use the same ID as `works[].id` in
the site config (`site.schema.json`), matching
`^[A-Za-z0-9][A-Za-z0-9_.-]*$`. A single composition can have several
movement units (`I`, `II`, `III`). An anthology can use one unit per work
(`op1_01`, `part1_01`, `pisendel`). A recording can cover any subset of an
edition's units. The index's `recordings[].units` lets the viewer filter the
recording menu for the selected work before fetching any recording manifest.
The catalog ID `midi` is reserved for built-in MIDI playback.

A recording identifies the performance with at least one of `performer`,
`ensemble`, `conductor` or `label`. Each unit needs at least one bar in
`anchors` and at least one playback option in `sources`.

Resolve `recordings[].file` relative to the directory of `recordings/index.json`.
For example, `op1/mak-1981.json` resolves to `recordings/op1/mak-1981.json`.
Resolve an audio source's `file` relative to its own recording JSON. In that
manifest, `audio/track.ogg` resolves to `recordings/op1/audio/track.ogg`.
Each relative path must stay inside the directory it is resolved against. Use
forward slashes and segments beginning with an ASCII letter or digit.
Absolute paths, `.` and `..` segments, and URL schemes are forbidden in
`file`. An audio source takes exactly one locator, a relative `file` or an
HTTP(S) `url`. A YouTube source uses the bare video ID.

## Timelines and playback bounds

An anchor gives the start of a played bar in reference seconds. Its `measure`
is the base MEI `<measure xml:id>`, and `pass` distinguishes repeated visits.
The optional `how` records how the time was established. Use this timeline
alongside the [score's playback data](playback.md).

- **Reference time.** `t` is measured from the reference slice start,
  `reference.units[u][0]` for a shared reference file or
  `units[u].reference.span[0]` for a per-unit file. Use one provenance form for
  a given unit. A per-unit reference with no `span` uses `[0.0, duration]`.
  The default start is `0.0`. An extrapolated opening rest can give a
  negative `t`, such as −0.311 s for the first bar of Webern Op. 27 I.
- **Media time.** `mediaTime = offset + rate * t` gives absolute seconds in
  the chosen video or audio file. `offset` can be negative and `rate` must be
  positive. Each unit's `sources` list gives alternatives in priority order,
  with one media file or video per source. Splitting a single MEI unit across
  videos is deferred to a future `source.type` such as `"sequence"`.
- **Playback bounds.** For a bundled upload, `mediaSpan: [start, end]` gives
  the unit's bounds in absolute media seconds. Viewers clamp seeks and loops to
  `[start, end]` and treat `mediaTime >= end` as the end of the unit. The
  semantic validator applies a documented small tolerance before `start` for
  an extrapolated opening-rest anchor at bar 1.

Optional source `fit` metadata records how `offset` and `rate` were determined.
The schema checks the diagnostics for `checkpoints`, `taps`, `audio-xcorr`,
and `manual-nudge`. Omit `fit` when there are no diagnostics to record. The
`fit` object allows extra diagnostic keys.

## Validation

Stage 1 defines the JSON Schemas. Stage 2 implements checks that need the
edition files, the playback timeline, or comparisons within or between
manifests.

| Responsibility | Layer 1 (JSON Schema) | Layer 2 (semantic + Verovio/MEI validator, Stage 2) |
| --- | --- | --- |
| Structure | Types, required keys, and closed records (`additionalProperties: false`), with `fit` and onset items open for extensions. | Strict JSON and finite numbers, rejecting `NaN` and `Infinity`. |
| Catalog and paths | ID, path, SHA-256 and YouTube ID patterns. Unique IDs in each entry's `units` list. | Unique catalog IDs and resolved targets. Resolved files stay inside `recordings/`. Each entry's units equal the units in its manifest (`set(index_entry.units) == set(rec.units)`). |
| References and sources | Non-negative two-element spans. `oneOf` for source types and the audio locator. Typed `fit` methods and diagnostics. | A unit has at most one of `reference.units[u]` and `units[u].reference`. Reference spans and `mediaSpan` must have `start < end`. Transformed anchors must fall within `mediaSpan` when given, with the opening-rest tolerance described above. |
| Bar anchors | Measure ID, pass number, time and optional method. | Each `measure` exists in the MEI as a `<measure xml:id>`. Resolve each `(measure, pass)` to Verovio's repeat-expanded `measureOn` using the bare ID for pass 1 and `<id>-rendN` for pass N ≥ 2. Pairs are unique and cover every played bar. Both `t` and Verovio's `qstamp` increase strictly through the anchors. |
| Event onsets | Base event ID, pass and time, with optional measure and method. | If `onsets` is present, its times are non-decreasing. |

## Licensing and provenance

`license` and `attribution` cover the timing-data JSON only. Use an SPDX
identifier such as `CC-BY-4.0` or a license notice. An index entry can
override the catalog's timing-data license. These fields grant no rights in
the sound recording. Publish or link to audio only as its rights permit.
Keep local reference copies private and cite them by SHA-256. The `reference`
object can describe the decoder and slices without publishing the copy or
its path. `recording.url` points to a discography or release information
page. Gate YouTube embeds on visitor consent and use `youtube-nocookie.com`.

## Reserved event onsets

`onsets[]` is optional and reserved for Option 2 note- or event-level
synchronization. V1 bar-sync viewers ignore it. Each event gives the base MEI
event `xml:id` in `id`, the repeat `pass`, and time `t` on the same reference
timeline as the anchors. Put events in non-decreasing time order so notes
in a chord can share the same `t`. Optional `measure` and `how` identify the
bar and alignment method. Additional fields can carry pitch, confidence or
voice metadata.

## Single composition with several movements

The catalog lists the movements available for Loriod's recording of Webern
Op. 27.

```json
{
  "schemaVersion": 1,
  "recordings": [
    {"id": "loriod-1961", "label": "Yvonne Loriod 1961", "file": "loriod-1961.json", "units": ["I", "II", "III"]}
  ]
}
```

This excerpt of `recordings/loriod-1961.json` shows the shared reference
slices and the first bar of each movement. An edition supplies anchors for
all played bars.

```json
{
  "schemaVersion": 1,
  "recording": {"performer": "Yvonne Loriod", "year": 1961, "label": "Véga C 30 A 309"},
  "reference": {
    "sha256": "30a5873008c3af53cd2fb2ec8c45c4e4eebbefc782aa1841e57492cc4ff9a1e8",
    "units": {"I": [0.0, 93.86], "II": [93.86, 133.86], "III": [133.86, 317.31]}
  },
  "units": {
    "I": {
      "anchors": [{"measure": "ue1937-I-m001", "pass": 1, "t": -0.311, "how": "dtw"}],
      "sources": [{"type": "youtube", "id": "6vQ5n_rNEDk", "offset": 0.0, "rate": 1.0}]
    },
    "II": {
      "anchors": [{"measure": "ue1937-II-m000", "pass": 1, "t": 3.094}],
      "sources": [{"type": "youtube", "id": "Dij7ORQwTGg", "offset": -3.194, "rate": 1.0}]
    },
    "III": {
      "anchors": [{"measure": "ue1937-III-m001", "pass": 1, "t": 1.826}],
      "sources": [{"type": "youtube", "id": "hApUUtoMggM", "offset": -2.076, "rate": 1.0}]
    }
  }
}
```

## Anthology with a bundled recording

In this illustrative anthology, the edition also contains `op1_02`. The
catalog entry's unit list is `["op1_01"]`, so this recording appears only for
`op1_01`. Its local reference starts at 0.0 s, and the work begins at 128 s
in the published audio.

```json
{
  "schemaVersion": 1,
  "license": "CC-BY-4.0",
  "attribution": "Timing data by the edition team",
  "recording": {"ensemble": "Example Ensemble", "conductor": "A. Example", "year": "1988–1989"},
  "units": {
    "op1_01": {
      "reference": {
        "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        "span": [0.0, 62.0]
      },
      "anchors": [{"measure": "m1", "pass": 1, "t": 0.0}],
      "sources": [
        {
          "type": "audio", "url": "https://example.org/anthology.ogg",
          "offset": 128.0, "rate": 1.0, "mediaSpan": [128.0, 190.0],
          "fit": {
            "method": "audio-xcorr", "n": 8, "activeWindows": 10, "inlierRatio": 0.8,
            "rmsResidual": 0.012, "maxResidual": 0.024, "meanCorrelation": 0.91,
            "coarseScore": 0.87, "medianPsr": 6.4, "rateStdErr": 0.0001,
            "fixedRate1Offset": 128.0, "fixedRate1RmsResidual": 0.012
          }
        }
      ],
      "onsets": [
        {"id": "n1", "measure": "m1", "pass": 1, "t": 0.0, "how": "cqt", "pitch": 60},
        {"id": "n2", "measure": "m1", "pass": 1, "t": 0.0, "how": "cqt", "pitch": 64}
      ]
    }
  }
}
```

## Migrate v0 manifests and calibration exports

For `webern_op27`, add `"schemaVersion": 1` to both manifest files. Rename
`movements` to `units` at the recording root and inside `reference`. In
each index entry, add `units` with the recording's unit IDs and shorten
`recordings/loriod-1961.json` to `loriod-1961.json`.

When updating `tools/calibrate.js`, export tap-based fits with
`fit.method` set to `"taps"` and rename `taps[].ytTime` to `mediaTime`.
For a legacy checkpoint whose `mediaTime` is missing or `null`, write the
value the calibrator would derive from that checkpoint's `offset`, `rate` and
matching anchor `t`. Omit `fit` when it would have been `null`.
