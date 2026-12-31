![LogonDigest · Active Directory access reviews](docs/assets/banner.svg)

[![CI](https://github.com/DoneRushing/LogonDigest/actions/workflows/ci.yml/badge.svg)](https://github.com/DoneRushing/LogonDigest/actions/workflows/ci.yml)
[![Python 3.10 to 3.14](https://img.shields.io/badge/Python-3.10–3.14-235d52)](#compatibility)
[![Package coverage gate 95%](https://img.shields.io/badge/offline_coverage_gate-95%25-197555)](.github/workflows/ci.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-334956)](LICENSE)

[Guide en français](docs/fr.md) · [Local report](examples/report.html) · [Evidence and limitations](docs/evidence.md) · [Changes](CHANGELOG.md)

**LogonDigest** helps administrators review permissions on Active Directory objects and paths referenced at sign-in. It distinguishes an observed allow entry from an incomplete check. Reports work offline in a browser and include a suggested review step for each observation.

## Try it with fictional data

From this checkout, install the reporting CLI with [pipx](https://pipx.pypa.io/).

```sh
pipx install .
logondigest demo --json audit-demo.json --html report-demo.html
```

Open `report-demo.html` locally. Filter by confidence and expand a row to see the recommended check. The report has no scripts, telemetry, external fonts or API calls. Choose fresh file names for each export.

```text
12 observations | 6 confirmed | 3 potential | 3 indeterminate
Coverage 9/12 (75.0%)
```

![Offline report with coverage, evidence and a review step](docs/assets/report.png)

The demo checks six paths and six objects. Three of the paths have insufficient evidence. The 75% figure measures how much of this sample could be assessed. It says nothing about the percentage of secure accounts.

To validate an existing [audit file](examples/audit.json) and render it in French, run the following command.

```sh
logondigest report examples/audit.json --lang fr --html report-fr.html
```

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
| Browser | Standalone HTML in current browsers. Filters and disclosures tested in Chromium with JavaScript disabled |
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
python -m pytest --cov --cov-report=term-missing
python -m coverage report --include='src/logondigest/*' --fail-under=95
python -m build
```

[CI](.github/workflows/ci.yml) checks Python 3.10–3.14, measures branch coverage, tests the installed wheel and compares both demo files with the committed examples. The package coverage gate is 95%. The full suite, including legacy adapters, has a separate 60% gate. See the [release checklist](docs/development.md).

## License

[MIT](LICENSE) © DoneRushing. BloodHound is a trademark of SpecterOps. This project is independent. See [third-party credits](docs/assets/NOTICE.md) for the UI screenshot.
