![LogonDigest · Active Directory access reviews](docs/assets/banner.svg)

[![Python 3.10 to 3.14](https://img.shields.io/badge/Python-3.10–3.14-235d52)](#compatibility)
[![Offline package coverage target 95%](https://img.shields.io/badge/offline_coverage_target-95%25-197555)](docs/development.md#verification)
[![MIT license](https://img.shields.io/badge/license-MIT-334956)](LICENSE)

[Report preview](#report-preview) · [Sample HTML](examples/report.html) · [Evidence and limitations](docs/evidence.md) · [Changes](CHANGELOG.md) · [French guide](docs/fr.md)

**LogonDigest** helps administrators review permissions on Active Directory objects and paths referenced at sign-in. It distinguishes an observed allow entry from an incomplete check. Reports work offline in a browser and include a suggested review step for each observation.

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
logondigest demo --json audit-demo.json --html report-demo.html
```

```text
12 observations | 6 confirmed | 3 potential | 3 indeterminate
Coverage 9/12 (75.0%)
```

The HTML contains no scripts, telemetry, external fonts or API calls. Filter counts reflect the selected resource type. Coverage and printed reports always include all observations. Treat the entire file as sensitive when working with real data and choose fresh file names for each export.

To validate an existing [audit file](examples/audit.json) and generate an English report, run the following command.

```sh
logondigest report examples/audit.json --html access-review.html
```

English is the default. Add `--lang fr` for a [French report](examples/report-fr.html). Imported resource names stay exactly as supplied.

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
| Browser | Standalone HTML tested in Chromium, Firefox and WebKit with JavaScript disabled. The type filter uses CSS `:has()`. Older browsers retain confidence filters |
| Report input | `logondigest.audit/1` UTF-8 JSON, up to 16 MiB. OpenGraph and LDIF are separate formats |
| Source checkout | `logondigest.py` delegates to `adapters/`. The original directory and file integrations remain source-only |
| Directory transport | Verified LDAPS only, no automatic downgrade or referral chasing |
| Optional API | Verified HTTPS only, no redirects. Response handling tested with mocks |
| BloodHound | CE 9.11.2 frontend rendering verified with fictional fixtures. Live ingestion and directory compatibility remain unverified |

The wheel installs `demo` and `report`. The source adapter's optional `--audit FILE` writes the local input for `report` alongside its separate OpenGraph export. The `--no-acl` boundary excludes SMB, including policy script reads. Directory operations can still occur. See [security and data handling](SECURITY.md) before handling real data.

## Development

```sh
python -m pip install ".[dev]"
ruff check .
ruff format --check .
mypy
python -m pytest --cov --cov-report=term-missing --cov-fail-under=60
python -m coverage report --include='src/logondigest/*' --fail-under=95
python -m build
```

Run these checks locally. The first coverage threshold covers the package and source adapters. The second covers only the offline package. See the [release checklist](docs/development.md).

## License

[MIT](LICENSE) © DoneRushing. BloodHound is a trademark of SpecterOps. This project is independent. See [third-party credits](docs/assets/NOTICE.md) for the UI screenshot.
