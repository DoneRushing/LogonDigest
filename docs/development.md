# Development and release checklist

## Components

| Directory | Responsibility |
| --- | --- |
| `src/logondigest/` | Offline CLI, scope validation, evidence model and errors |
| `src/logondigest/reporting/` | Private file creation, HTML renderer, labels and local assets |
| `src/logondigest/comparison/` | Unique-resource coverage, evidence transitions and private review decisions |
| `adapters/` | Source-only directory, graph, legacy file, transport and API integration code |
| `schema/` | Audit JSON contract and independently versioned LogonPath extension |
| `tools/verify.py` | Local quality checks, build and clean wheel installation |
| `tests/unit/` | Offline package and input contract tests |
| `tests/adapters/` | Mocked failure handling, scope boundaries and example consistency |
| `tests/browser/check_reports.py` | Optional browser interaction checks on synthetic reports |

## Verification

From a repository checkout, install the development extras once with `python -m pip install ".[dev]"` in a virtual environment with `venv` and `ensurepip` available. Run all checks with one command.

```sh
python tools/verify.py
```

The command runs Ruff lint and format checks, mypy, pytest with branch coverage, a build from the source distribution and a clean wheel installation. Tests block socket connections, binding and DNS resolution. No credentials, directory, file server or BloodHound deployment are required. The build reuses the installed development tools and the clean installation uses the local wheel with package indexes disabled.

The local check requires **100% Python line and branch coverage** across `src/logondigest` and `adapters`. It also checks the offline package and `adapters/legacy.py` individually. No application files or lines are excluded. This measures execution of Python code. Browser behavior, live service compatibility and correctness of every possible input require separate checks. Tests cover a 100,000-observation round trip, the exact 10,000-row boundary, comparison by stable ID, decision validation and failure handling. The [BloodHound status definitions](https://github.com/SpecterOps/BloodHound/blob/v9.11.2/packages/javascript/bh-shared-ui/src/utils/jobs.ts#L62-L73) distinguish completed, canceled and partially completed jobs.

To refresh demo artifacts, render them into an empty output directory, review the differences and then update the checked-in copies. The CLI intentionally refuses overwrites.

```sh
logondigest demo --json audit.json --after-json audit-after.json --html report.html
logondigest demo --lang fr --html report-fr.html
```

Follow the [comparison walkthrough](comparison.md) to generate the decision register and comparison. The verification command checks every generated audit, decision and HTML example byte for byte. It also checks that the installed reader opens a v2 audit with context and ambiguity metadata, loads its new tracking file and displays the collection date and source. The French demo uses localized fictional names. The `report` command preserves the labels in its input.

With JavaScript disabled, select **Indeterminate**. Switching from **Paths** to **AD objects** should change the count from three to zero without changing the coverage. Toggle dark mode using the keyboard. Check both themes on narrow and wide screens. Print the filtered demo in Chromium and verify that the printout has a light background and includes all twelve observations and review steps.

### Browser checks

The optional Playwright test starts from invented data and extracts the automatically generated ZIP. Install the project in editable mode in the test environment so changes are visible. Browser installation requires network access once. The test itself intercepts network requests and reads local files only.

```sh
python -m pip install -e ".[dev]" playwright
python -m playwright install chromium firefox webkit
python tests/browser/check_reports.py --browser chromium --rows 100000
python tests/browser/check_reports.py --browser firefox --file --rows 100000
python tests/browser/check_reports.py --browser webkit --file --rows 100000
```

The default is 10,001 rows. Use `--file` to exercise real file URLs on systems that permit them. Otherwise Playwright fulfills every report request from the temporary directory. The scenarios cover both JavaScript modes, mobile widths, direct access to page 200 of 400, searching for the last ID, reviewer filters, HTML escaping, clipboard denial and access to every page through native links. They also exercise Back, reload, filter restoration, theme and view changes, the decision history and aggregate-only printing from Executive Summary.

### README screenshots

Capture the [English demo](../examples/report.html) in Chromium with network access disabled and the bundled controls enabled. Start each view from the top of a freshly opened report. The dimensions below are in CSS pixels.

| Screenshot | Viewport | Scale | Filters and expanded rows |
| --- | --- | --- | --- |
| [Desktop](assets/report.png) | 1220 × 1135 | 1.5× | Leave the default view open with all twelve findings visible |
| [Dark mode](assets/report-dark.png) | 1200 × 875 | 1.5× | Switch to dark mode. Select **Paths** and **Indeterminate**. Expand **Studio profile** and **Finance records** |
| [Mobile](assets/report-mobile.png) | 390 × 945 | 2× | Select **AD objects** and **Potential**. Expand **Printing service** |
| [Comparison](assets/comparison.png) | 1366 × 1000 | 1× | Open [the comparison](../examples/comparison.html) with the first decision expanded |
| [Executive Summary](assets/executive-summary.png) | 1320 × 1000 | 1× | Switch the follow-up to **Executive Summary** |
| [Remediation Tracker](assets/remediation-tracker.png) | 1366 × 1166 | 1× | Select **Remediation Tracker**, **Needs review** and **Overdue**, then expand **Studio shared folder** |
| Follow-up in [light](assets/revalidation.png) and [dark](assets/revalidation-dark.png) modes | 1366 × 965 | 1× | Open [the follow-up report](../examples/review.html), filter to **Needs review** and **Overdue**, then expand **Studio shared folder**. Capture both themes |
| [Mobile follow-up](assets/revalidation-mobile.png) | 390 × 1450 | 1.5× | Use the same filters and expanded row in dark mode |
| [Global search](assets/search.png) | 1366 × 987 | 1× | On a fictional 10,001-resource comparison, filter to **Studio operations**, **Needs review**, **Overdue** and search for `Studio shared` |
| [Page navigation](assets/page-jump.png) | 1290 × 916 | 1× | On a fictional audit with 100,000 paths in **Allow entry found**, enter `200` in **Go to page** and expand the first row |

Check that the dark and mobile views show three paths and two AD objects respectively. All three audit views should still show 9/12 assessed.

For large files, open the summary, select a reason and check previous, next and return links with network access disabled. Verify that only the current page prints and that each resource appears on exactly one detail page. For the comparison example, verify 13 resources, three changed findings, two scope differences, six unchanged findings and two persistent unknowns. Verify that only 7 of the 11 shared resources could be assessed twice.

## Dependency review

Review Python dependencies locally with `python -m pip list --outdated`. The [Dependabot example](dependabot.yml.example) documents the Python dependency group and stays inactive.

## Versioning

1. Set the package version in `src/logondigest/__init__.py` and date the corresponding `CHANGELOG.md` entry. The audit format and the graph extension each have their own version.
2. Regenerate the examples and review the HTML in both languages on narrow and wide screens. Confirm that only fictional data appears in the screenshots.
3. Build the wheel and source archive. Install the wheel with pipx in a fresh directory, check `logondigest --version` and compare the demo files byte for byte with the examples.
4. After review and merge, a maintainer can push a matching semantic version tag. For example, package version `0.3.0` maps to `v0.3.0`.
5. Manually verify the version, compute SHA-256 checksums for both distributions and attach the archives and checksums to a release draft. Include the matching changelog entry and review the draft before publishing.
