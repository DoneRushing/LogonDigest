![LogonDigest · Active Directory access reviews](docs/assets/banner.svg)

[![Python 3.10 to 3.14](https://img.shields.io/badge/Python-3.10–3.14-235d52)](#compatibility)
[![Python coverage target 100%](https://img.shields.io/badge/Python_coverage_target-100%25-197555)](docs/development.md#verification)
[![MIT license](https://img.shields.io/badge/license-MIT-334956)](LICENSE)

LogonDigest reads Active Directory object ACLs and path attributes over LDAPS. It uses SMB to check permissions on **logon scripts, home directories, profile folders and Group Policy startup scripts**. Compare JSON audits and track changes in offline HTML reports.

[HTML demo](examples/review.html) · [Data sources](#data-sources) · [Quick start](#try-it-with-fictional-data) · [Compare audits](#compare-audits) · [Large reports](#large-reports) · [Limitations](docs/evidence.md) · [Releases](https://github.com/DoneRushing/LogonDigest/releases) · [French guide](docs/fr.md)

> **For education and authorized assessments only.** Read the [usage and liability notice](#intended-use-and-responsibility).

## Report preview

In this fictional review, **Studio operations** closed a finding on **Studio shared folder**. The next audit found a matching allow entry again. LogonDigest flags the finding as **Needs review** and keeps the previous **Resolved** decision and overdue date visible.

<picture>
  <source media="(max-width: 560px)" srcset="docs/assets/revalidation-mobile.png">
  <img src="docs/assets/revalidation-dark.png" alt="Studio shared folder needs review after an allow entry returned. One of 13 resources is overdue.">
</picture>

[Full size](docs/assets/revalidation-dark.png) · [Light view](docs/assets/revalidation.png) · [Mobile view](docs/assets/revalidation-mobile.png) · [Reproduce this example](docs/comparison.md#when-a-permission-returns)

To try it offline, open the [follow-up report](examples/review.html) on GitHub, choose **Download raw file** and open the saved file in your browser. Select **Needs review** and **Overdue**, then expand **Studio shared folder**.

### Three views in one report

| View | What you can check |
| --- | --- |
| [Executive Summary](docs/assets/executive-summary.png) | How much evidence was available, how the counts changed between audits and how many reviews are due |
| [Technical Review](docs/assets/comparison.png) | The finding for each resource, what the ACL can establish and what still needs verification |
| [Remediation Tracker](docs/assets/remediation-tracker.png) | Who owns the decision, why it was made, when it changed and when to review it again |

<a href="docs/assets/executive-summary.png"><img src="docs/assets/executive-summary.png" width="49%" alt="Executive Summary showing 11 shared resources, seven assessed in both audits and one overdue decision"></a>
<a href="docs/assets/remediation-tracker.png"><img src="docs/assets/remediation-tracker.png" width="49%" alt="Remediation Tracker showing Studio operations, three dated decisions and the January review deadline"></a>

The report opens in **Technical Review**. The summary covers the whole audit regardless of filters. For a single audit it shows the current evidence. Compare two audits for trends. Attach a [review register](docs/comparison.md#keep-a-review-register) for deadlines and decision history.

**Keep tracked HTML private.** Switching views leaves the underlying data in the file. To share totals, print **Executive Summary** and inspect the output before sending it.

## Data sources

The collector in the source checkout reads configured paths and access control lists (ACLs). These records alone cannot establish who signed in, whether a script ran or who has effective access.

| Source | What the collector reads |
| --- | --- |
| Active Directory over LDAPS | Account names, distinguished names, security identifiers and security descriptors for users, groups and computers |
| AD path attributes | Logon scripts (`scriptPath`), home directories (`homeDirectory`), profiles (`profilePath`) and Remote Desktop Services paths (`msTSHomeDirectory`, `msTSProfilePath`) |
| Group Policy over SMB | User logon and computer startup script references in `scripts.ini` and `psscripts.ini` |
| Files and folders over SMB | Write-related ACL entries on the referenced network files and directories |

With `--audit`, the collector writes a [pseudonymous JSON audit](docs/evidence.md#local-input-format). Each observation has a stable `id`, a pseudonymous `label`, a `scope` (`path` or `object`) and a `reason` such as `allow_observed` or `unreadable`. The audit omits account names, full paths and raw ACLs. The detailed BloodHound graph is a [separate export](SECURITY.md#handling-data).

The **offline CLI** installed with pipx reads [one audit JSON file](examples/audit.json) for `report` or [two complete v2 audits](docs/comparison.md#read-the-scope-first) from the same identity space for `compare`. An optional [tracking file](examples/tracking.json) supplies owners, decisions, justifications and review dates.

## Try it with fictional data

The [single-audit report](examples/report.html) covers six AD objects and six paths. LogonDigest could assess all six objects and three paths. **75% coverage** describes the share of checks with enough evidence. It does not measure directory security.

[![Desktop report showing all twelve findings, coverage by resource type and the review step for Studio shared folder](docs/assets/report.png)](docs/assets/report.png)

<details>
<summary>Explore dark mode and mobile filters</summary>

<p align="center">
  <a href="docs/assets/report-dark.png"><img src="docs/assets/report-dark.png" width="74%" alt="Dark mode showing three indeterminate paths and review steps for Studio profile and Finance records"></a>
  <a href="docs/assets/report-mobile.png"><img src="docs/assets/report-mobile.png" width="24%" alt="Mobile view of two potential AD object permissions with the Printing service review step expanded"></a>
</p>

Select a screenshot to enlarge it. The moon icon switches the [sample report](examples/report.html) to dark mode.

- **[Dark mode](docs/assets/report-dark.png)** · Choose **Paths → Indeterminate**. Open **Studio profile** to see what to request when the access control list (ACL) is unavailable.
- **[Mobile](docs/assets/report-mobile.png)** · Choose **AD objects → Potential**. Open **Printing service** to see what the owner should verify.

</details>

To generate the report and both fictional audits locally, install the reporting CLI with [pipx](https://pipx.pypa.io/) from this checkout.

```sh
pipx install .
mkdir -p exports
logondigest demo --json exports/audit.json --after-json exports/audit-after.json --html exports/report.html
```

```text
12 observations | 6 confirmed | 3 potential | 3 indeterminate
Coverage 9/12 (75.0%)
```

Use **Search** to find a resource by name or ID. Open a row to copy its ID. The type and confidence filters narrow the list while coverage stays tied to the whole audit.

Reports work offline. A small embedded script handles search, copying and page jumps. With JavaScript disabled you can still open each row, select its ID, use the audit filters and browse numbered pages. There are no remote assets, API calls or analytics. Use a private directory and fresh file names for every export.

To validate an existing [audit file](examples/audit.json) and generate an English report, run the following command.

```sh
logondigest report exports/audit.json --html exports/access-review.html
```

English is the default. Add `--lang fr` for a [French report](examples/report-fr.html). Imported resource names stay exactly as supplied.

## Compare audits

The [second fictional audit](examples/audit-after.json) reverses the order of the [first audit](examples/audit.json), introduces a new resource and changes three findings. Compare the two files from the demo and start a local review register.

```sh
logondigest compare exports/audit.json exports/audit-after.json \
  --html exports/comparison.html --json exports/comparison.json \
  --save-tracking exports/tracking.json
```

[![Comparison of two fictional audits with the review owner, justification and next review date](docs/assets/comparison.png)](docs/assets/comparison.png)

**Studio shared folder** needs confirmation because its matching allow entry disappeared. **Printing service** is unverifiable because its ACL became unreadable. **Editorial team** is missing from the later audit, so the review scope needs checking. Six assessed findings stayed the same. Two resources remain indeterminate.

The two audits share **11 of 13 distinct resources (84.6% overlap)**. Only **7 of those 11 (63.6%)** have enough evidence for an assessment on both dates. If 100 ACLs are unreadable twice, overlap is 100%, joint coverage is 0% and all 100 results remain indeterminate. Check the source, settings and dates before interpreting a change.

The [comparison report](examples/comparison.html) uses [sample decisions](examples/tracking.json). Use [`logondigest track`](docs/comparison.md) to record the owner, decision and next review. Filter by owner, status or deadline. If a permission [returns after closure](#report-preview), **Needs review** preserves the previous decision and its justification. **Overdue** uses the local date at export or a specific `--as-of YYYY-MM-DD`. Save the updated register with `--save-tracking` to carry flags forward.

## Large reports

Up to and including **10,000 observations**, you get one HTML file. Printing **Technical Review** includes all findings, even when the screen is filtered. Comparisons count distinct IDs across both audits.

Above that limit, `--html review.html` creates three outputs.

| Output | How to use it |
| --- | --- |
| `review.html` | Open the summary and select a reason or a change type |
| `review.html.pages/` | Keep this folder beside the summary. Each page contains up to 250 rows |
| `review.html.zip` | Transfer this archive and extract all files before opening `review.html` |

Each export has a unique reference so identically named reports cannot silently load one another’s pages. Printing includes only the current page. The ZIP is **unencrypted** and includes the search index. Protect it like the original review. See [security and data handling](SECURITY.md).

### Search across all pages

Choose **Search all resources** to search every page. In this fictional comparison, searching for `Studio shared` and filtering by **Studio operations**, **Needs review** and **Overdue** narrows 10,001 resources to **90 matches**. Select a result to open the corresponding row.

[![Offline search across 10,001 fictional resources with local status and deadline filters](docs/assets/search.png)](docs/assets/search.png)

### Jump to a page

This separate audit contains **100,000 fictional paths** with the same finding. Enter `200` in **Go to page** to reach observations 49,751 through 50,000. With JavaScript disabled, choose **All pages** and select the page number.

[![Page 200 of 400 with Studio archive 049751 expanded to show the review step and Copy ID button](docs/assets/page-jump.png)](docs/assets/page-jump.png)

## Reading a result

| Confidence | Evidence in the reviewed ACL | What to do |
| --- | --- | --- |
| **Confirmed** | No matching allow entry in the ACL that was read and parsed | Keep the conclusion scoped to this check |
| **Potential** | A matching allow entry was observed | Ask the owner to verify effective access and business need |
| **Indeterminate** | Evidence was unavailable, incomplete, conflicting or out of scope | Document the gap and request owner verification |

A warning identifies conflicting source records excluded from coverage. Confirmed duplicates are counted separately. A configuration reference is a separate confirmed fact. It does not prove execution. The [evidence guide](docs/evidence.md) covers missing descriptors, inheritance, mixed entries and false positives.

## BloodHound CE view

![BloodHound CE Explore view with Studio profile and Studio shared folder linked to five fictional users](docs/assets/bloodhound.png)

*BloodHound CE 9.11.2 frontend with [mock API data](examples/graph-view.json). Two fictional paths and five fictional users give seven nodes and six declared references. No domain or ingestion service was used for this screenshot.*

The [LogonPath schema](schema/schema.json) marks all five relationship kinds as non-traversable. A displayed relationship describes evidence for review. Automatic pathfinding through these relationships is intentionally disabled. Review [compatibility changes](CHANGELOG.md) before replacing an older schema.

## Compatibility

Use **v0.3.0 or later** to read audits containing `context` or `ambiguous_records`. The v0.2.0 reader rejects those fields. Upgrade the reader and keep the original audit intact.

| Component | Support or verification |
| --- | --- |
| Reporting CLI | Python 3.10–3.14 on Linux. No third-party runtime packages |
| Browser | Chromium, Firefox and WebKit with and without JavaScript. The single-file type filter uses CSS `:has()` |
| [Audit JSON](schema/audit.schema.json) | UTF-8, up to 16 MiB on import and export. Read v1 and v2, compare only complete v2 pairs |
| [Follow-up](docs/comparison.md) | Read tracking v1–v3 and write `logondigest.tracking/3`. Reusing real decisions requires matching source metadata. `logondigest.comparison/2` omits decisions and their history |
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

## Intended use and responsibility

> [!IMPORTANT]
> LogonDigest is intended solely for educational purposes and authorized security assessments. Only assess systems you own or have explicit permission to test. You are responsible for how you use this tool, the data you collect, and compliance with applicable laws.
>
> LogonDigest is provided “as is” without warranty. To the fullest extent permitted by applicable law, the author and contributors are not liable for any claims, losses, or damages arising from the use or misuse of this software. See the [MIT License](LICENSE).

## License

[MIT](LICENSE) © DoneRushing. BloodHound is a trademark of SpecterOps. This project is independent. See [third-party credits](docs/assets/NOTICE.md) for the UI screenshot.
