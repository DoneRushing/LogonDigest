# Development and release checklist

## Components

| Directory | Responsibility |
| --- | --- |
| `src/logondigest/` | Offline CLI, scope validation, evidence model and errors |
| `src/logondigest/reporting/` | Private file creation, HTML renderer, labels and local assets |
| `src/logondigest/comparison/` | Coverage totals for paths and objects within a report |
| `adapters/` | Source-only directory, graph, legacy file, transport and API integration code |
| `schema/` | Independently versioned LogonPath extension |
| `tests/unit/` | Offline package and input contract tests |
| `tests/adapters/` | Mocked failure handling, scope boundaries and example consistency |

## Verification

Run the [development commands](../README.md#development) in a virtual environment. The test suite blocks socket connections, binding and DNS resolution. It does not require credentials, a directory, file server or BloodHound deployment.

The local commands check a 60% aggregate line and branch coverage target and 95% for the offline package. Coverage of the original network adapters is limited. The [BloodHound status definitions](https://github.com/SpecterOps/BloodHound/blob/v9.11.2/packages/javascript/bh-shared-ui/src/utils/jobs.ts#L62-L73) distinguish completed, canceled and partially completed jobs.

To refresh demo artifacts, render them into an empty output directory, review the differences and then update the checked-in copies. The CLI intentionally refuses overwrites.

```sh
logondigest demo --json audit-demo.json --html report-demo.html
logondigest demo --lang fr --html report-fr.html
```

Compare these exports with `examples/audit.json`, `examples/report.html` and `examples/report-fr.html`. The French demo uses localized fictional names. The `report` command preserves the labels in its input.

With JavaScript disabled, select **Indeterminate**. Switching from **Paths** to **AD objects** should change the count from three to zero without changing the coverage. Toggle dark mode using the keyboard. Check both themes on narrow and wide screens. Print the filtered demo in Chromium and verify that the printout has a light background and includes all twelve observations and review steps.

### README screenshots

Capture the [English demo](../examples/report.html) in Chromium with the network and JavaScript disabled. Start each view from the top of a freshly opened report. The dimensions below are in CSS pixels.

| Screenshot | Viewport | Scale | Filters and expanded rows |
| --- | --- | --- | --- |
| [Desktop](assets/report.png) | 1220 × 927 | 1.5× | Leave the default view open with all twelve findings visible |
| [Dark mode](assets/report-dark.png) | 1200 × 736 | 1.5× | Switch to dark mode. Select **Paths** and **Indeterminate**. Expand **Studio profile** and **Finance records** |
| [Mobile](assets/report-mobile.png) | 390 × 736 | 2× | Select **AD objects** and **Potential**. Expand **Printing service** |

Check that the filtered views show three paths and two AD objects respectively. All three views should still show 9/12 assessed.

## Dependency review

Review Python dependencies locally with `python -m pip list --outdated`. The [Dependabot example](dependabot.yml.example) documents the Python dependency group and stays inactive.

## Versioning

1. Set the package version in `src/logondigest/__init__.py` and update `CHANGELOG.md`. Replace the unreleased marker with the release date when preparing the tag. The schema follows its own version.
2. Regenerate the examples and review the HTML in both languages on narrow and wide screens. Confirm that only fictional data appears in the screenshots.
3. Build the wheel and source archive. Install the wheel with pipx in a fresh directory, check `logondigest --version` and compare the demo files byte for byte with the examples.
4. After review and merge, a maintainer can push a matching semantic version tag. For example, package version `0.2.0` maps to `v0.2.0`.
5. Manually verify the version, compute SHA-256 checksums for both distributions and attach the archives and checksums to a release draft. Include the matching changelog entry and review the draft before publishing.
