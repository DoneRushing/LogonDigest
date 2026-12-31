![LogonDigest · Active Directory access reviews](docs/assets/banner.svg)

[![Python 3.10 to 3.14](https://img.shields.io/badge/Python-3.10–3.14-235d52)](#compatibility)
[![Offline package coverage target 95%](https://img.shields.io/badge/offline_coverage_target-95%25-197555)](docs/development.md#verification)
[![MIT license](https://img.shields.io/badge/license-MIT-334956)](LICENSE)

[Report preview](#report-preview) · [Compare audits](#compare-audits) · [Evidence and limitations](docs/evidence.md) · [Releases](https://github.com/DoneRushing/LogonDigest/releases) · [French guide](docs/fr.md)

Review Active Directory permissions and sign-in paths in offline HTML reports. Explore fictional examples and see which findings need further verification.

> [!IMPORTANT]
> **Intended use and responsibility**
>
> LogonDigest is intended solely for educational purposes and authorized security assessments. Only assess systems you own or have explicit permission to test. You are responsible for how you use this tool, the data you collect, and compliance with applicable laws.
>
> LogonDigest is provided “as is” without warranty. To the fullest extent permitted by applicable law, the author and contributors are not liable for any claims, losses, or damages arising from the use or misuse of this software. See the [MIT License](LICENSE).

## Report preview

In this [fictional audit](examples/audit.json), LogonDigest could assess all six AD objects and three of the six paths. **75% coverage** describes the share of checks with enough evidence. It does not measure directory security.

[![Desktop report showing all twelve findings, coverage by resource type and the review step for Studio shared folder](docs/assets/report.png)](docs/assets/report.png)

<p align="center">
  <a href="docs/assets/report-dark.png"><img src="docs/assets/report-dark.png" width="74%" alt="Dark mode showing three indeterminate paths and review steps for Studio profile and Finance records"></a>
  <a href="docs/assets/report-mobile.png"><img src="docs/assets/report-mobile.png" width="24%" alt="Mobile view of two potential AD object permissions with the Printing service review step expanded"></a>
</p>

Select any screenshot to enlarge it, or try these filters in the [sample report](examples/report.html).

- **[Dark mode](docs/assets/report-dark.png)** · Choose **Paths → Indeterminate**. Open **Studio profile** to see what to request when the access control list (ACL) is unavailable.
- **[Mobile](docs/assets/report-mobile.png)** · Choose **AD objects → Potential**. Open **Printing service** to see what the owner should verify.

## Try it with fictional data

Open the [sample HTML report](examples/report.html) on GitHub, choose **Download raw file** and open the saved file in your browser. The moon icon switches to dark mode. To generate the same report locally, install the reporting CLI with [pipx](https://pipx.pypa.io/) from this checkout.

```sh
pipx install .
mkdir -p exports
logondigest demo --json exports/audit.json --after-json exports/audit-after.json --html exports/report.html
```

```text
12 observations | 6 confirmed | 3 potential | 3 indeterminate
Coverage 9/12 (75.0%)
```

The HTML contains no scripts, telemetry, external fonts or API calls. Filter counts reflect the selected resource type. Coverage always applies to the whole audit. Choose a trusted private directory and fresh file names for each export.

To validate an existing [audit file](examples/audit.json) and generate an English report, run the following command.

```sh
logondigest report exports/audit.json --html exports/access-review.html
```

English is the default. Add `--lang fr` for a [French report](examples/report-fr.html). Imported resource names stay exactly as supplied.

## Compare audits

The [second fictional audit](examples/audit-after.json) reverses the order, introduces a new resource and changes three findings. Compare the two files from the demo and start a local review register.

```sh
logondigest compare exports/audit.json exports/audit-after.json \
  --html exports/comparison.html --json exports/comparison.json \
  --save-tracking exports/tracking.json
```

[![Comparison of two fictional audits with the review owner, justification and next review date](docs/assets/comparison.png)](examples/comparison.html)

**Studio shared folder** needs confirmation because its matching allow entry disappeared. **Printing service** is unverifiable because its ACL became unreadable. **Editorial team** is missing from the later audit, so the review scope needs checking. Eight resources have unchanged evidence.

The screenshot uses the [sample decisions](examples/tracking.json). Use [`logondigest track`](docs/comparison.md) to assign an owner, record a decision and schedule the next review. Decisions never change the evidence. Comparison requires complete v2 audits created with the same identity key. Legacy reports remain readable.

## Large reports

Through **10,000 observations**, a report stays in a single HTML file. The standard audit prints every finding, even when filtered. Above that threshold, open the summary and select a reason to browse up to 250 findings per detail page. Copy the HTML file and its `.pages/` folder together, keeping both names unchanged. Printing covers the current page only.

Comparisons use the same threshold on the union of resource IDs and group the pages by change. Everything works offline. Treat the entire export, including the detail pages and tracking files, as sensitive.

## Reading a result

| Confidence | Evidence in the reviewed ACL | What to do |
| --- | --- | --- |
| **Confirmed** | No matching allow entry in the ACL that was read and parsed | Keep the conclusion scoped to this check |
| **Potential** | A matching allow entry was observed | Ask the owner to verify effective access and business need |
| **Indeterminate** | Evidence was unavailable, incomplete, conflicting or out of scope | Document the gap and request owner verification |

A configuration reference is a separate confirmed fact. It does not prove execution. The [evidence guide](docs/evidence.md) covers missing descriptors, inheritance, mixed entries and false positives.

## BloodHound CE view

![BloodHound CE Explore view with Studio profile and Studio shared folder linked to five fictional users](docs/assets/bloodhound.png)

*BloodHound CE 9.11.2 frontend with [mock API data](examples/graph-view.json). Two fictional paths and five fictional users give seven nodes and six declared references. No domain or ingestion service was used for this screenshot.*

The [LogonPath schema](schema/schema.json) marks all five relationship kinds as non-traversable. A displayed relationship describes evidence for review. Automatic pathfinding through these relationships is intentionally disabled. Review [compatibility changes](CHANGELOG.md) before replacing an older schema.

## Compatibility

| Component | Support or verification |
| --- | --- |
| Reporting CLI | Python 3.10–3.14 on Linux. No third-party runtime packages |
| Browser | Chromium, Firefox and WebKit with JavaScript disabled. The single-file type filter uses CSS `:has()` |
| [Audit JSON](schema/audit.schema.json) | UTF-8, up to 16 MiB on import and export. Read v1 and v2, compare only complete v2 pairs |
| [Follow-up](docs/comparison.md) | `logondigest.tracking/1` stores decisions separately. `logondigest.comparison/1` contains evidence changes only |
| Source checkout | `logondigest.py` delegates to `adapters/`. The original directory and file integrations remain source-only |
| Directory transport | Verified LDAPS only, no automatic downgrade or referral chasing |
| Optional API | Verified HTTPS only, no redirects. Response handling tested with mocks |
| BloodHound | CE 9.11.2 frontend rendering verified with fictional fixtures. Live ingestion and directory compatibility remain unverified |

The wheel installs `demo`, `report`, `compare` and `track`. With the source adapter, `--audit FILE` alone writes a pseudonymous audit. A separate graph then requires explicit `--out`. Credentials use masked prompts. The `--no-acl` boundary excludes SMB, including policy script reads. Directory operations can still occur. See [security and data handling](SECURITY.md) before handling real data.

## Development

```sh
python -m pip install ".[dev]"
python tools/verify.py
```

Install the development dependencies once in a virtual environment. `python tools/verify.py` runs linting, formatting, type checks, tests, coverage gates, the package build and a clean installation check locally. See the [release checklist](docs/development.md).

## License

[MIT](LICENSE) © DoneRushing. BloodHound is a trademark of SpecterOps. This project is independent. See [third-party credits](docs/assets/NOTICE.md) for the UI screenshot.
