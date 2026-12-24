---
title: Edition corpora
---
# Edition corpora

CAMAT's MEI and editorial workflows were developed while encoding volumes of
*Denkmäler deutscher Tonkunst* and a Webern edition from a PDF scan, and
dealing with the problems that work raised: page-level OMR, IIIF and PDF
facsimiles with measure zones, assembly into work-level scores, publication
headers, correction in [mei-friend](https://mei-friend.mdw.ac.at/), automated
consistency checks, and web viewers.

The reusable tools are part of Workflow 1,
[Editing music with the MEI data format](edition-building.md). The active
edition repositories are hosted under `egorpol`. The
[`analyse-hfm-weimar` GitHub organization](https://github.com/analyse-hfm-weimar)
is the institutional hub and hosts several raw-OMR staging volumes.

Tutorial notebooks in this checkout use small portable examples under
`test_corpus/`. Point the same notebooks at a clone of an edition repository
when you are working on a volume.

## Editions in progress

### DdT 1, vol. 1 — Scheidt, *Tabulatura Nova*

Samuel Scheidt's *Tabulatura Nova*, edited by Max Seiffert (Leipzig,
Breitkopf & Härtel, 1892), is encoded in the
[`egorpol/DdT_1_vol_1` repository](https://github.com/egorpol/DdT_1_vol_1).
See the [web viewer](https://egorpol.github.io/DdT_1_vol_1/) and
[BSB digital facsimile `bsb00023110`](https://www.digitale-sammlungen.de/en/view/bsb00023110).

The edition has assembled 42 of 46 numbered items, covering 53 of 57 SSWV
works. The *Erster* and *Zweiter Theil* are complete, and the *Dritter Theil*
includes Nos. 1–16. Twelve works (SSWV 102–103, 108–110, 115–120, and 132)
have been human-verified (`corrected`). The remaining 41 are
`ai-audited-pending-human-review`. An AI-assisted closed-loop editorial
pipeline pairs deterministic validation with human review of the facsimile,
current MEI, and proposed MEI. See [Measure-by-measure collation](collation-workflow.md).

### DdT 1, vol. 11 — Buxtehude instrumental works

Repository: [`egorpol/DdT_1_vol_11`](https://github.com/egorpol/DdT_1_vol_11)

A work-in-progress scholarly MEI edition of *Dietrich Buxtehudes
Instrumentalwerke: Sonaten für Violine, Gambe und Cembalo*, edited by Carl
Stiehl (Leipzig: Breitkopf und Härtel, 1903). Fourteen sonatas in two opus
groups plus three appendix works. Encoding is MEI 5.1 CMN, one file per
complete sonata or appendix work, with IIIF-linked surfaces and measure
zones.

|                       |                                                                                                                                                                                                      |
| --------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Digital facsimile     | [BSB `bsb00023199`](https://digitale-sammlungen.de/en/view/bsb00023199)                                                                                                                             |
| Web viewer            | <https://egorpol.github.io/DdT_1_vol_11/>                                                                                                                                                            |
| Release               | [v0.14.0](https://github.com/egorpol/DdT_1_vol_11/releases/tag/v0.14.0) (pre-release, 2026-12-12) |
| Work-level MEI        | `11_buxtehude_sonatas_final/`                                                                                                                                                                      |
| Page-level OMR source | `11_buxtehude_dietrich_buxtehudes_instrumentalwerke_bsb00023199/`                                                                                                                                  |
| Editorial notes       | [editorial workflow](https://github.com/egorpol/DdT_1_vol_11/blob/main/docs/editorial-workflow.md), [encoding profile](https://github.com/egorpol/DdT_1_vol_11/blob/main/docs/mei-encoding-profile.md) |

In v0.14.0, all 17 works (14 sonatas in Op. I–II and three appendix works)
are **corrected**. Finalization is pending for all 17. The repository README
keeps the work-by-work table current.

### DdT 1, vol. 29/30 — Instrumentalkonzerte deutscher Meister

Repository: [`egorpol/DdT_1_vol_29_30`](https://github.com/egorpol/DdT_1_vol_29_30)

Work-in-progress MEI for *Instrumentalkonzerte deutscher Meister*, edited by
Arnold Schering (Leipzig, Breitkopf & Härtel, 1907). The corpus contains seven
concertos and 300 facsimile-linked page-level OMR files
(`bsb00023250_00031` through `00330`). The Pisendel and Hasse concertos are
**combined** and live in the web viewer. Page-level proofreading is under way
for C. P. E. Bach, Telemann, and Graupner. Stölzel and Hurlebusch are **pending**.

|                          |                                                                                                      |
| ------------------------ | ---------------------------------------------------------------------------------------------------- |
| Digital facsimile        | [BSB `bsb00023250`](https://www.digitale-sammlungen.de/en/view/bsb00023250)                         |
| Web viewer               | <https://egorpol.github.io/DdT_1_vol_29_30/> |
| Page-level MEI           | `29_30_instrumentalkonzerte_deutscher_meister_bsb00023250/`                                        |
| Work-level file plan     | [Repository README](https://github.com/egorpol/DdT_1_vol_29_30#planned-work-level-files) |

### Webern, *Variations for Piano*, Op. 27

Repository: [`egorpol/webern_op27`](https://github.com/egorpol/webern_op27)

An MEI 5.1 CMN encoding of Anton Webern's *Variations for Piano*, Op. 27,
after the Universal Edition print, plate U.E. 10881 (Vienna, 1937), in the
copy scanned as IMSLP file 28271. It aims to encode all printed detail and
links every bar to its region on the printed page, one MEI file per
movement. The facsimile is a PDF, linked with the
[PDF facsimile workflow](pdf-facsimiles.md), which was developed on this
edition.

|                   |                                                                                                    |
| ----------------- | -------------------------------------------------------------------------------------------------- |
| Facsimile source  | [IMSLP 28271](https://imslp.org/wiki/Special:ImagefromIndex/28271)                                 |
| MEI               | `mei/`, one file per movement                                                                      |
| Web viewer        | <https://egorpol.github.io/webern_op27/>                                                           |
| Release           | [v0.10.0](https://github.com/egorpol/webern_op27/releases/tag/v0.10.0) (pre-release, 2026-11-15) |

All three movements have been proofread system by system against UE 10881.
The 142 bars and pickup are linked to 143 measure zones across nine pages.
The viewer offers MIDI playback and consent-gated synchronization with Yvonne
Loriod's 1961 recording. The facsimile images are hosted separately in
[`egorpol/webern_op27-facsimile`](https://github.com/egorpol/webern_op27-facsimile).
The facsimile is in the public domain in the EU and protected in the US
through the end of 2032.

The [web-edition guide](web-edition.md) describes how to build a static viewer
from an MEI edition with CAMAT.

## Raw-OMR staging volumes

These staging repositories contain unproofread, page-level BSB OMR awaiting
assembly into work-level editions.

| DdT 1 volume | Composer and title | Staging repository | BSB facsimile |
| --- | --- | --- | --- |
| 2 | Hans Leo Hassler, *Cantiones sacrae* | [`analyse-hfm-weimar/DdT_1_vol_2`](https://github.com/analyse-hfm-weimar/DdT_1_vol_2) | [`bsb00023111`](https://www.digitale-sammlungen.de/en/view/bsb00023111) |
| 3 | Franz Tunder, *Gesangswerke* | [`analyse-hfm-weimar/DdT_1_vol_3`](https://github.com/analyse-hfm-weimar/DdT_1_vol_3) | [`bsb00023112`](https://www.digitale-sammlungen.de/en/view/bsb00023112) |
| 4 | Johann Kuhnau, *Klavierwerke* | [`analyse-hfm-weimar/DdT_1_vol_4`](https://github.com/analyse-hfm-weimar/DdT_1_vol_4) | [`bsb00023113`](https://www.digitale-sammlungen.de/en/view/bsb00023113) |
| 5 | Johann Rudolph Ahle, *Ausgewählte Gesangswerke* | [`analyse-hfm-weimar/DdT_1_vol_5`](https://github.com/analyse-hfm-weimar/DdT_1_vol_5) | [`bsb00023114`](https://www.digitale-sammlungen.de/en/view/bsb00023114) |
| 6 | Matthias Weckmann & Christoph Bernhard, *Solokantaten und Chorwerke mit Instrumentalbegleitung* | [`egorpol/DdT_1_vol_6`](https://github.com/egorpol/DdT_1_vol_6) | [`bsb00023115`](https://www.digitale-sammlungen.de/en/view/bsb00023115) |

## Planned *Denkmäler deutscher Tonkunst* (1. Folge) editions

The 12 planned single and double volumes are listed by volume number. The
edition schedule and priorities are open.

| Volume | Composer and title | Print year |
| --- | --- | --- |
| 6 | Matthias Weckmann & Christoph Bernhard, *Solokantaten und Chorwerke mit Instrumentalbegleitung* (raw OMR for [`bsb00023115`](https://www.digitale-sammlungen.de/en/view/bsb00023115) in [`egorpol/DdT_1_vol_6`](https://github.com/egorpol/DdT_1_vol_6)) | 1901 |
| 14 | Dietrich Buxtehude, *Abendmusiken und Kirchenkantaten* | 1903 |
| 15 | Carl Heinrich Graun, *Montezuma* | 1904 |
| 20 | Johann Adolph Hasse, *La conversione di Sant'Agostino* | 1905 |
| 37/38 | Reinhard Keiser, *Der hochmütige, gestürzte und wieder erhabene Croesus* | 1912 |
| 46/47 | Philipp Heinrich Erlebach, *Harmonische Freude musikalischer Freunde* | 1914 |
| 48 | Johann Ernst Bach, *Passionsoratorium* | 1914 |
| 49/50 | *Thüringische Motetten der ersten Hälfte des 18. Jahrhunderts* | 1915 |
| 56 | Johann Christoph Friedrich Bach, *Die Kindheit Jesu* / *Die Auferweckung Lazarus* | 1917 |
| 57 | Georg Philipp Telemann, *Vierundzwanzig Oden* / Johann Valentin Görner, *Sammlung neuer Oden und Lieder* | 1917 |
| 60 | Antonio Lotti, *Messen* | 1930 |
| 61/62 | Georg Philipp Telemann, *Tafelmusik* | 1927 |

## Other MEI corpora

Public MEI collections provide further material for editing, parsing, and
analysis:

- [MEI Sample Encodings](https://github.com/music-encoding/sample-encodings)
  — the Music Encoding Initiative's collection of example encodings.
- [Freischütz Digital](https://github.com/Freischuetz-Digital/data-music)
  — MEI music data for Weber's *Der Freischütz*.
- [CRIM](https://github.com/CRIM-Project/CRIM-online)
  — *Citations: The Renaissance Imitation Mass*, with MEI models and mass movements.

See [MEI encoding projects](sources.md#mei-encoding-projects) for the fuller
corpus list and the raw-file manifests used by CAMAT's notebooks and parser
tests. The [known limitations](../known-limitations.md) describe CAMAT's
notation support.

## Status terms

The DdT edition repositories use these terms for work-level progress.

| Status | Meaning |
| --- | --- |
| `pending` | Work-level MEI is awaiting assembly. |
| `combined` | Page files are joined and linked to facsimile surfaces. |
| `ai-audited-pending-human-review` | The work has been AI-audited and is under human review. |
| `corrected` | An editor has reviewed the musical text and facsimile references and completed local checks. |
| `finalized` | Metadata, editorial review, validation, and publication naming are complete. |

An empty consistency CSV means the automated checks found no encoded
inconsistency. It does not replace comparison with the source facsimile.

## How this relates to CAMAT

The editorial loop that these volumes use is the same path Workflow 1 teaches:
integrate facsimiles, combine pages, write a check report, correct in
mei-friend, inspect in the facsimile viewer, and re-check. Conversion is also
part of Workflow 1: it imports another encoding into MEI, after which the
score still needs editorial inspection.
