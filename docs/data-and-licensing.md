# Data, software licensing and attribution

The ARSNT code is GPL-3.0-or-later, as declared in [pyproject.toml](../pyproject.toml) and the source headers;
the full GPL v3 text is in [LICENSE](../LICENSE). See the [GNU GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html)
for the distinction between private use/modification and distribution obligations. This page is a contributor
guide, not a legal opinion or a comprehensive dependency-license audit.

## Separate obligations

| Item | How to handle it |
| --- | --- |
| ARSNT software | Keep copyright/license notices and comply with GPL terms when conveying covered software. |
| Third-party libraries and tools | Retain the relevant notices and license terms for the actual versions you use or distribute. |
| Sample datasets | Follow their source-specific database/content licenses and attribution; GPL does not replace them. |
| Generated cases, figures and reports | Check input data permissions and attribution, including derived or reverse-engineered material. |
| AI services | Follow the provider terms and the organization's data policy; open-source ARSNT does not make a hosted AI service open source. |

## Supported sample datasets

The [sample catalog](../arsnt/samples/catalog.py) identifies source links, pinned revisions, checksums,
license labels and credits. Check source terms and file-level notices, rather than applying one license to all
third-party material.

| Dataset | Source and declared terms |
| --- | --- |
| SPE1, SPE3, SPE9, SPE10 Model 2 and Norne | [OPM opm-tests](https://github.com/OPM/opm-tests), pinned by the ARSNT catalog; ODbL and applicable file-level/content terms. SPE10 property data has its own public-domain attribution as recorded in the catalog; cite Christie and Blunt, SPE 72469. |
| Norne derived history and other prepared cases | Derived from cataloged inputs; retain input attribution and transformation lineage. |
| Volve deck and raw data | [Equinor Volve data sharing](https://www.equinor.com/energy/volve-data-sharing); separate Equinor terms, including attribution to Equinor and former license partners and the restriction on selling the data. Review the actual terms of your access. |

Download the data from its authorized source; the project does not vendor the benchmark library. Use
arsnt samples list -v for the installed catalog and arsnt samples verify for integrity checks. Case MANIFEST.csv
records original, derived, reverse-engineered and engineer-selected input provenance. Check redistribution
rights before publishing those folders or any visualizations.

## Before contributing or publishing

- Use synthetic data or a supported licensed sample. Do not add new datasets until source, rights, license,
  credits and checksum/provenance are documented. Do not post corporate field data, credentials or private exports.
- Verify that the upstream licenses and source offers/notice obligations for the actual distributed dependency
  versions are satisfied. Retain all required notices; do not assume an SPDX label alone certifies compatibility.
- Verify rights for public screenshots, demos, reports and images, including older assets. Troll West is not in
  the supported sample catalog; do not use its legacy imagery as a supported benchmark. Review the existing
  media's provenance before reuse or new publication.
- Do not imply affiliation or endorsement by OPM, Equinor, SLB or the AI providers.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for review and [reproducibility](reproducibility.md) for research evidence.
