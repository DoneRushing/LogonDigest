# Changelog

## 0.3.0 · 2026-12-31

### Offline reports and decisions

- Switch between Executive Summary, Technical Review and Remediation Tracker in a single offline report. Show audit provenance, trends for pairs, local deadlines and dated decision history. Support tracking on individual complete v2 audits.
- Bind private decisions to the identity space, source, settings and snapshot pair. Keep the previous status when an entry returns and flag a repeated transition in a later pair as `needs_review`. Count pending and overdue reviews outside the current scope separately.
- Distinguish shared IDs from evidence available in both audits. Classify repeated inconclusive results as `persistent_unknown`. Keep `unchanged` for matching assessed findings.
- Reapply the displayed filters after Back, Forward and reload. Keep the selected view and theme across local page jumps.
- Display the intersection and union of audit IDs, warn about disjoint scopes and record source context in new local v2 audits. Separate ambiguous object records from verified duplicates and exclude them from coverage.
- Keep the 10,000-row boundary. Larger reports receive a unique export reference, numbered pages, a global search index and an unencrypted ZIP. Invalid destinations fail cleanly at either size.
- Add offline search, direct page entry, selectable IDs and owner, status and deadline filters. One hash-authorized local script enhances the native HTML. The numbered index remains usable without JavaScript.
- Require 100% combined Python line and branch coverage in local verification. Add optional, offline Playwright checks and refresh the screenshots.

### File compatibility

- Read v1 and v2 audits, including optional `context` and `ambiguous_records` fields rejected by 0.2.0. Validate a contextual audit with the installed wheel during local verification.
- Write `logondigest.comparison/2` with snapshot IDs and assessment counts. Update downstream parsers for the new format and `persistent_unknown` change code.
- Read tracking v1–v3 and write `logondigest.tracking/3`. Real registers without source provenance cannot transfer private notes. [Start a new register](docs/comparison.md#upgrading-an-existing-register) and review previous decisions manually.

## 0.2.0 · 2026-12-31

### Offline reviews

- Compare complete v2 audits with `logondigest compare`. Classify corrections to confirm, unavailable evidence, scope changes, new resources, changed findings and unchanged results.
- Keep review decisions in separate tracking files. `logondigest track` updates an owner, status, justification or next review date without changing the audit. No finding is automatically resolved.
- Keep a single HTML file through 10,000 rows. Larger reviews have a summary, local reason filters and private pages with up to 250 rows. Larger comparisons group detail pages by change.
- Add a second fictional snapshot, a tracking example and an English comparison screenshot. Generate the pair with `demo --json` and `--after-json`.

### Security and compatibility

- Require confirmed collection completion. Stop on interrupted, refused or ambiguous source responses. Display imported partial audits with an explicit warning and status 1. V1 reports retain unknown collection status.
- Remove password, hash and token arguments and the external fallback requiring temporary credentials. Use masked prompts. API token input uses `--prompt-token`.
- Requesting `--audit` alone now produces only the pseudonymous audit. Add `--out` explicitly if a separate graph is required. Protect the local identity key between reviews.

- Remove unauthenticated network streaming and listening. Existing calls using the retired flags now fail argument parsing.
- Require certificate verification and LDAPS. Reject plaintext HTTP, automatic redirects, directory referrals and transport downgrade. The old LDAPS flag is accepted for compatibility.
- Exclude all SMB file and policy reads in LDAP-only or object-only scope.
- Create outputs exclusively with owner-only permissions on POSIX. Select a fresh file name on repeat runs.
- Stop after failed schema installation. Treat failed, canceled, partial, missing, malformed or timed-out jobs as errors. A local export can survive a failed submission.
- Require Python 3.10 or later. The pipx distribution contains the offline CLI. The original source entry point remains in the repository.

### Evidence

- Correct the Windows inherited flag and distinguish propagation to children from inherited permissions.
- Use three confidence levels and separate a verified absence from an unverified result. Record the reason when an ACL is skipped, unavailable or ambiguous.
- Add a dedicated [audit JSON schema](schema/audit.schema.json) and stable keyed resource IDs. The reader rejects incompatible scope and reason combinations, ambiguous labels, duplicate keys and duplicate IDs. Apply the same 16 MiB UTF-8 limit to compact audit exports and imports.
- Count repeated object records once. Report disagreements as incomplete evidence. Show 1,999 of 2,000 as 99.95% and reserve 100% for full coverage.
- Omit raw ACL errors, attack labels and old `writable_by` and `writable_sids` claims from OpenGraph. `observed_allow_count` counts distinct principals only where an assessment is possible.
- Change the LogonPath schema to **v1.1.0**. Its five relationships describe evidence and no longer participate in automatic pathfinding. Review saved queries and previous extension installations before adoption. Existing stored data is not migrated automatically.

### Distribution and documentation

- Add an offline report CLI with English and French HTML output, synthetic data and a screenshot of the BloodHound CE frontend using simulated API responses.
- Show coverage for paths and directory objects separately. Single-file reports support dark mode, confidence and resource filters, expandable review steps and printing every observation on a light background.
- Run `python tools/verify.py` to check linting, formatting, types, tests, coverage, builds and the wheel in a fresh environment. Include a dependency review template and a manual release checklist.
