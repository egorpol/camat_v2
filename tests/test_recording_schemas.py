"""Draft-07 contract tests for the two v1 recording manifest schemas."""
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft7Validator
import pytest


SCHEMA_DIR = Path(__file__).resolve().parents[1] / "camat" / "schemas"
SCHEMAS = {
    name: json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))
    for name in ("recording-index", "recording")
}
INDEX = Draft7Validator(SCHEMAS["recording-index"])
RECORDING = Draft7Validator(SCHEMAS["recording"])
SHA256 = "0123456789abcdef" * 4


@pytest.mark.parametrize("name", SCHEMAS)
def test_schema_is_valid_draft_07(name):
    schema = SCHEMAS[name]
    assert schema["$schema"] == Draft7Validator.META_SCHEMA["$id"]
    Draft7Validator.check_schema(schema)


def test_empty_catalog():
    INDEX.validate({"schemaVersion": 1, "recordings": []})


def test_single_work_with_three_movements():
    catalog = {
        "schemaVersion": 1,
        "recordings": [
            {"id": "loriod-1961", "label": "Yvonne Loriod 1961",
             "file": "loriod-1961.json", "units": ["I", "II", "III"]},
        ],
    }
    recording = {
        "schemaVersion": 1,
        "recording": {"performer": "Yvonne Loriod", "year": 1961},
        "reference": {
            "sha256": SHA256, "decoder": "ffmpeg", "note": "Local reference copy",
            "units": {"I": [0.0, 93.86], "II": [93.86, 133.86], "III": [133.86, 317.31]},
        },
        "units": {
            "I": {
                "anchors": [{"measure": "ue1937-I-m001", "pass": 1, "t": -0.311, "how": "dtw"}],
                "sources": [{"type": "youtube", "id": "6vQ5n_rNEDk", "offset": 0.0, "rate": 1.0}],
            },
            "II": {
                "anchors": [{"measure": "ue1937-II-m000", "pass": 1, "t": 3.094}],
                "sources": [{"type": "youtube", "id": "Dij7ORQwTGg", "offset": -3.194, "rate": 1.0}],
            },
            "III": {
                "anchors": [
                    {"measure": "m1", "pass": 1, "t": 1.826, "how": "dtw"},
                    {"measure": "m1", "pass": 2, "t": 40.1, "how": "interpolated"},
                ],
                "sources": [{"type": "youtube", "id": "hApUUtoMggM", "offset": -2.076, "rate": 1.0}],
            },
        },
    }
    INDEX.validate(catalog)
    RECORDING.validate(recording)


@pytest.fixture
def anthology_catalog():
    return {
        "$schema": "../../schemas/recording-index.schema.json",
        "schemaVersion": 1,
        "license": "CC-BY-4.0",
        "attribution": "Timing data by the edition team",
        "recordings": [
            {
                "id": "example-1988", "label": "Example Ensemble 1988–1989",
                "file": "op1/example-1988.json", "units": ["op1_01", "app_03"],
                "license": "CC0-1.0", "attribution": "Alignment by A. Example",
            }
        ],
    }


@pytest.fixture
def anthology_recording():
    return {
        "$schema": "../../../schemas/recording.schema.json",
        "schemaVersion": 1,
        "license": "CC0-1.0",
        "attribution": "Alignment by A. Example",
        "recording": {
            "ensemble": "Example Ensemble", "conductor": "A. Example", "year": "1988–1989",
            "label": "Example Records", "catalogNumber": "EX 1",
            "url": "https://example.org/releases/ex1", "notes": "",
        },
        "units": {
            "op1_01": {
                "reference": {
                    "sha256": SHA256, "span": [0.0, 62.0],
                    "decoder": "ffmpeg", "note": "Local reference copy",
                },
                "anchors": [
                    {"measure": "m1", "pass": 1, "t": -0.05, "how": "interpolated"},
                    {"measure": "m2", "pass": 1, "t": 4.0, "how": "corrected"},
                    {"measure": "m1", "pass": 2, "t": 7.6, "how": "tapped"},
                ],
                "sources": [
                    {
                        "type": "youtube", "id": "abc_DEF-123", "label": "Bundled recording",
                        "offset": 128.0, "rate": 1.0, "mediaSpan": [128.0, 190.0],
                        "fit": {
                            "method": "audio-xcorr", "n": 8, "activeWindows": 10, "inlierRatio": 0.8,
                            "rmsResidual": 0.012, "maxResidual": 0.024, "meanCorrelation": 0.91,
                            "coarseScore": 0.87, "medianPsr": 6.4, "rateStdErr": 0.0001,
                            "fixedRate1Offset": 128.0, "fixedRate1RmsResidual": 0.012,
                            "windowSeconds": 6.0,
                        },
                    },
                    {
                        "type": "audio", "url": "https://example.org/anthology.ogg",
                        "offset": 128.0, "rate": 1.0, "mediaSpan": [128.0, 190.0], "label": "Hosted audio",
                        "fit": {
                            "method": "checkpoints", "n": 2, "maxResidual": 0.01,
                            "rmsResidual": 0.01, "residuals": [-0.01, 0.01],
                            "checkpoints": [
                                {"measure": "m1", "pass": 1, "offset": 128.01, "rate": 1.0, "mediaTime": 127.96},
                                {"measure": "m2", "pass": 1, "offset": 127.99, "rate": 1.0, "mediaTime": 131.99},
                            ],
                        },
                    },
                    {
                        "type": "audio", "file": "audio/track.ogg", "offset": 0.2, "rate": 1.0,
                        "fit": {
                            "method": "taps", "n": 2, "maxResidual": 0.0,
                            "taps": [
                                {"measure": "m1", "pass": 1, "mediaTime": 0.15},
                                {"measure": "m2", "pass": 1, "mediaTime": 4.2},
                            ],
                        },
                    },
                ],
                "onsets": [
                    {"id": "n1", "pass": 1, "t": 0.2, "measure": "m1", "how": "cqt", "pitch": 60},
                    {"id": "n2", "pass": 1, "t": 0.2, "pitch": 64, "confidence": 0.95, "voice": 2},
                ],
            },
            "app_03": {
                "anchors": [{"measure": "app-m1", "pass": 1, "t": 1.03}],
                "sources": [
                    {"type": "youtube", "id": "abc_DEF-123", "offset": 200.0, "rate": 1.0,
                     "fit": {"method": "manual-nudge"}},
                ],
            },
        },
    }


def test_anthology_with_partial_coverage(anthology_catalog, anthology_recording):
    edition_units = {"op1_01", "op1_02", "app_03"}
    assert set(anthology_catalog["recordings"][0]["units"]) == set(anthology_recording["units"]) < edition_units
    INDEX.validate(anthology_catalog)
    RECORDING.validate(anthology_recording)


@pytest.mark.parametrize(("field", "value"), [
    ("performer", "A. Example"), ("ensemble", "Example Ensemble"),
    ("conductor", "A. Example"), ("label", "Example Records"),
])
@pytest.mark.parametrize("year", [1850, 2100, "1988", "1988-1989", "1988–1989"])
def test_any_recording_identity_field_suffices(anthology_recording, field, value, year):
    anthology_recording["recording"] = {field: value, "year": year}
    RECORDING.validate(anthology_recording)


def test_future_fit_method(anthology_recording):
    anthology_recording["units"]["app_03"]["sources"][0]["fit"] = {
        "method": "future-method", "n": 1, "diagnostics": {"windowSeconds": 6.0},
    }
    RECORDING.validate(anthology_recording)


MISSING = object()
ENTRY = ("recordings", 0)
METADATA = ("recording",)
UNIT = ("units", "op1_01")
UNIT_REFERENCE = (*UNIT, "reference")
ANCHOR = (*UNIT, "anchors", 0)
YOUTUBE = (*UNIT, "sources", 0)
AUDIO_URL = (*UNIT, "sources", 1)
AUDIO_FILE = (*UNIT, "sources", 2)
ONSET = (*UNIT, "onsets", 0)
XCORR_FIT = (*YOUTUBE, "fit")
CHECKPOINT_FIT = (*AUDIO_URL, "fit")
TAP_FIT = (*AUDIO_FILE, "fit")
CHECKPOINT = (*CHECKPOINT_FIT, "checkpoints", 0)
TAP = (*TAP_FIT, "taps", 0)
MANUAL = ("units", "app_03", "sources", 0, "fit")

UNSAFE_PATHS = (
    "", " folder/track.json", "/track.json", "../track.json", "./track.json",
    "folder/../track.json", "folder/./track.json", "folder//track.json",
    "folder\\track.json", "C:/track.json", "https://example.org/track.json",
    "folder/%2e%2e/track.json", "track.json\n", "track.json?x=1", "track.json#part",
)
INVALID_IDS = ("", "_unit", ".unit", "-unit", "two units", "two/units", "é", "unit\n")
INVALID_URLS = ("", "https://", "ftp://example.org/audio.ogg", "//example.org/audio.ogg",
                "https://example.org/a b.ogg", "https://example.org/track.ogg\n")
INVALID_SPANS = (None, {}, [0.0], [0.0, 1.0, 2.0], [-1, 2], [0, -2], [0, "2"])


def invalid_values(cases):
    for path, values in cases.items():
        name = ".".join(map(str, path)) or "root"
        for value in values:
            label = "missing" if value is MISSING else repr(value)
            yield pytest.param(path, value, id=f"{name}={label}")


def required_fields(objects):
    for path, keys in objects.items():
        for key in keys:
            name = ".".join(map(str, (*path, key)))
            yield pytest.param((*path, key), MISSING, id=f"{name}=missing")


def unexpected_fields(*paths):
    for path in paths:
        name = ".".join(map(str, path)) or "root"
        yield pytest.param((*path, "unexpected"), True, id=f"{name}=extra-key")


def replace(document, path, value):
    if not path:
        return value
    parent = document
    for key in path[:-1]:
        parent = parent[key]
    if value is MISSING:
        del parent[path[-1]]
    else:
        parent[path[-1]] = value
    return document


@pytest.mark.parametrize(("path", "value"), [
    *required_fields({(): ("schemaVersion", "recordings"), ENTRY: ("id", "label", "file", "units")}),
    *unexpected_fields((), ENTRY),
    *invalid_values({
        (): ([],),
        ("$schema",): (3,),
        ("schemaVersion",): (0, 2, "1", True),
        ("license",): ("", " \t", None),
        ("attribution",): (" \t", None),
        ("recordings",): ({},),
        ENTRY: ([],),
        (*ENTRY, "id"): (*INVALID_IDS, None, "midi", "midi\n"),
        (*ENTRY, "label"): (" \t", 3),
        (*ENTRY, "file"): (*UNSAFE_PATHS, 3, "track", "track.mp3", "track.JSON", ".json"),
        (*ENTRY, "units"): ({}, [], ["I", "I"], [1], *([unit_id] for unit_id in INVALID_IDS)),
        (*ENTRY, "license"): (" \t", None),
        (*ENTRY, "attribution"): (" \t", None),
    }),
])
def test_rejects_invalid_catalog(anthology_catalog, path, value):
    assert not INDEX.is_valid(replace(anthology_catalog, path, value))


@pytest.mark.parametrize(("path", "value"), [
    *required_fields({
        (): ("schemaVersion", "recording", "units"),
        UNIT: ("anchors", "sources"),
        UNIT_REFERENCE: ("sha256",),
        ANCHOR: ("measure", "pass", "t"),
        YOUTUBE: ("type", "id", "offset", "rate"),
        AUDIO_URL: ("type", "offset", "rate", "url"),
        AUDIO_FILE: ("file",),
        ONSET: ("id", "pass", "t"),
    }),
    *unexpected_fields((), METADATA, UNIT, UNIT_REFERENCE, ANCHOR, YOUTUBE, AUDIO_URL),
    *invalid_values({
        (): ([],),
        ("$schema",): (3,),
        ("schemaVersion",): (0, 2, "1", True),
        ("license",): (" \t", None),
        ("attribution",): (" \t", None),
        METADATA: ([], {}, {"year": 1988, "catalogNumber": "EX 1"}),
        **{(*METADATA, key): (" \t", None)
           for key in ("performer", "ensemble", "conductor", "label", "catalogNumber")},
        (*METADATA, "year"): (1849, 2101, 1988.5, "88", "1988/1989", "1988—1989", "1988\n", None),
        (*METADATA, "url"): (*INVALID_URLS, 42),
        (*METADATA, "notes"): (None,),
        ("units",): ([], {}),
        UNIT: ([],),
        UNIT_REFERENCE: ([],),
        (*UNIT_REFERENCE, "sha256"): (SHA256.upper(), SHA256[:-1], SHA256 + "a", SHA256 + "\n", None),
        (*UNIT_REFERENCE, "span"): INVALID_SPANS,
        (*UNIT_REFERENCE, "decoder"): (" \t", None),
        (*UNIT_REFERENCE, "note"): (None,),
        (*UNIT, "anchors"): ({}, []),
        ANCHOR: ([],),
        (*ANCHOR, "measure"): ("", "m 1", "m1\n", 1),
        (*ANCHOR, "pass"): (0, 1.5, True),
        (*ANCHOR, "t"): ("-0.05", False),
        (*ANCHOR, "how"): ("cqt", None),
        (*UNIT, "sources"): ({}, []),
        YOUTUBE: ([],),
        (*YOUTUBE, "type"): ("sequence", "audio"),
        (*YOUTUBE, "id"): ("https://youtu.be/abc_DEF-123", "abc.DEF-123", "abc_DEF-12", "abc_DEF-1234", "abc_DEF-123\n", 123),
        (*YOUTUBE, "offset"): ("128.0",),
        (*YOUTUBE, "rate"): (0, -1, "1"),
        (*YOUTUBE, "mediaSpan"): INVALID_SPANS,
        (*YOUTUBE, "label"): (" \t", 3),
        (*YOUTUBE, "url"): ("https://example.org/track.ogg",),
        (*YOUTUBE, "fit"): (None, []),
        (*AUDIO_URL, "type"): ("youtube",),
        (*AUDIO_URL, "url"): (*INVALID_URLS, 42),
        (*AUDIO_URL, "file"): ("audio/track.ogg",),
        (*AUDIO_URL, "offset"): ("128.0",),
        (*AUDIO_URL, "rate"): (0, -1, "1"),
        (*AUDIO_URL, "mediaSpan"): INVALID_SPANS,
        (*AUDIO_URL, "label"): (" \t", 3),
        (*AUDIO_URL, "fit"): (None, []),
        (*AUDIO_FILE, "file"): (*UNSAFE_PATHS, 42),
        (*UNIT, "onsets"): ({},),
        ONSET: ([],),
        (*ONSET, "id"): ("", "n 1", "n1\n", 3),
        (*ONSET, "pass"): (0, 1.5, True),
        (*ONSET, "t"): ("0.2",),
        (*ONSET, "measure"): ("", "m 1", 3),
        (*ONSET, "how"): ("audio-xcorr", None),
    }),
])
def test_rejects_invalid_recording(anthology_recording, path, value):
    assert not RECORDING.is_valid(replace(anthology_recording, path, value))


@pytest.mark.parametrize("unit_id", INVALID_IDS)
def test_rejects_invalid_unit_key(anthology_recording, unit_id):
    anthology_recording["units"][unit_id] = anthology_recording["units"].pop("op1_01")
    assert not RECORDING.is_valid(anthology_recording)


@pytest.mark.parametrize("reference", [
    [], {}, {"sha256": SHA256, "file": "private.wav"}, {"sha256": SHA256.upper()},
    {"sha256": SHA256, "decoder": " \t"}, {"sha256": SHA256, "note": 3},
    {"sha256": SHA256, "units": {}}, {"sha256": SHA256, "units": []},
    *({"sha256": SHA256, "units": {key: [0, 1]}} for key in INVALID_IDS),
    *({"sha256": SHA256, "units": {"op1_01": span}} for span in INVALID_SPANS),
])
def test_rejects_invalid_shared_reference(anthology_recording, reference):
    anthology_recording["reference"] = reference
    assert not RECORDING.is_valid(anthology_recording)


@pytest.mark.parametrize(("path", "value"), [
    *required_fields({
        MANUAL: ("method",),
        CHECKPOINT_FIT: ("n", "maxResidual", "rmsResidual", "residuals", "checkpoints"),
        TAP_FIT: ("n", "maxResidual", "taps"),
        XCORR_FIT: ("n", "activeWindows", "inlierRatio", "rmsResidual", "maxResidual",
                    "meanCorrelation", "coarseScore", "medianPsr", "rateStdErr",
                    "fixedRate1Offset", "fixedRate1RmsResidual"),
        CHECKPOINT: ("measure", "pass", "offset", "rate", "mediaTime"),
        TAP: ("measure", "pass", "mediaTime"),
    }),
    *unexpected_fields(CHECKPOINT, TAP),
    *invalid_values({
        (*MANUAL, "method"): ("", " \t", None),
        (*MANUAL, "n"): (0, 1.5, "2"),
        **{(*MANUAL, key): (-0.1, "0.1") for key in ("maxResidual", "rmsResidual")},
        (*MANUAL, "residuals"): ({}, ["0.0"]),
        (*MANUAL, "checkpoints"): ({}, [None], [{"measure": "m1"}]),
        (*MANUAL, "taps"): ({}, [None], [{"measure": "m1", "pass": 1, "ytTime": 0.2}]),
        (*MANUAL, "activeWindows"): (0, 1.5, "2"),
        (*MANUAL, "inlierRatio"): (-0.1, 1.1, "0.8"),
        **{(*MANUAL, key): ("0.1",) for key in ("meanCorrelation", "coarseScore", "fixedRate1Offset")},
        **{(*MANUAL, key): (-0.1, "0.1") for key in ("medianPsr", "rateStdErr", "fixedRate1RmsResidual")},
        (*CHECKPOINT_FIT, "n"): (1,),
        (*CHECKPOINT_FIT, "residuals"): ([0.0],),
        (*CHECKPOINT_FIT, "checkpoints"): (
            [{"measure": "m1", "pass": 1, "offset": 0, "rate": 1, "mediaTime": 2}],
        ),
        (*TAP_FIT, "n"): (1,),
        (*TAP_FIT, "taps"): ([{"measure": "m1", "pass": 1, "mediaTime": 2}],),
        (*XCORR_FIT, "n"): (1,),
        CHECKPOINT: ([],),
        (*CHECKPOINT, "measure"): ("", "m 1", 3),
        (*CHECKPOINT, "pass"): (0, 1.5, True),
        (*CHECKPOINT, "offset"): ("0.0",),
        (*CHECKPOINT, "rate"): (0, -1, "1"),
        (*CHECKPOINT, "mediaTime"): ("1.0",),
        TAP: ([],),
        (*TAP, "measure"): ("", "m 1", 3),
        (*TAP, "pass"): (0, 1.5, True),
        (*TAP, "mediaTime"): ("1.0",),
        (*TAP, "ytTime"): (0.15,),
    }),
])
def test_rejects_invalid_fit(anthology_recording, path, value):
    assert not RECORDING.is_valid(replace(anthology_recording, path, value))
