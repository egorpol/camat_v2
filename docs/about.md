---
title: About CAMAT
---

# About CAMAT

## Authors

- **Egor Polyakov** — research and development.
- **Martin Pfleiderer** — principal investigator.
- **Pia Steuck** — research assistant.

## Student assistants

The following student assistants contribute to CAMAT's
[edition corpora](guides/edition-corpora.md):

- Francy Häring
- Jan-Raphael Kemnitzer
- Jingyu Tu
- Lea Meret Beck
- Ragna Conrads
- You Zhou

## Origins

CAMAT stands for Computer-Assisted Music Analysis Toolbox. The acronym was
chosen in 2021–2022 for a basic MusicXML parsing tool, the predecessor of
the current package. Its teaching materials are available on the
[Computergestützte Musikanalyse website](https://analyse.hfm-weimar.de/doku.php?id=en:noten).

The current CAMAT is a new implementation with its own codebase and a broader,
MEI-centred scope. The earlier project provides historical context; its
tutorials describe the predecessor. For the current toolbox, use
[these documentation workflows](getting-started.md#choose-a-workflow) and the
[notebook roadmap](notebooks.md).

The current editorial tools grew out of work on the
[edition corpora](guides/edition-corpora.md).

## Organization and teaching

The [analyse-hfm-weimar GitHub organization](https://github.com/analyse-hfm-weimar)
is the institutional hub. The [HfM Weimar analysis wiki](https://analyse.hfm-weimar.de/)
hosts teaching resources on computer-assisted music analysis. The WS 2026/27
seminar *Von der digitalen Edition zur computergestützten Musikanalyse* has
its own materials at [`camat_lectures`](https://egorpol.github.io/camat_lectures/).

## Funding

CAMAT is funded by the German Research Foundation (DFG), programme
Library and Information Services — E-Research Technologies (LIS), grant
PF 669/18-1.

## Citation

If you use CAMAT in research, cite the software and state the version used.
[CITATION.cff](../CITATION.cff) supplies machine-readable citation metadata;
GitHub exposes it through **Cite this repository**. Published versions and
their dates are listed in [the releases](https://github.com/egorpol/camat_v2/releases).

## Talks and posters

Conference materials live under [`presentations/`](../presentations/) in the
repository (outside the installable package). The current entry is the
[ICCCM 2026 poster](../presentations/2026-icccm/)
(*CAMAT_v2: Cloud-Based Tools for Symbolic Music Analysis*).

## Licenses and source material

CAMAT's own code is available under the [MIT license](../LICENSE).
The bundled MEI schema uses the Educational Community License 2.0; see
[third-party notices](../THIRD_PARTY_NOTICES.md) and
[the license text](../LICENSES/ECL-2.0.txt).

Score encodings, source images, and downloaded corpora have their own reuse
terms. CAMAT's code license does not assign rights to those materials.
See [Test sources](guides/sources.md) for the corpus manifests and local
fixture inventory.
