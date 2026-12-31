# Changelog

## 0.2.0 (unreleased)

### Security and compatibility

- Remove unauthenticated network streaming and listening. Existing calls using the retired flags now fail argument parsing.
- Require certificate verification and LDAPS. Reject plaintext HTTP, automatic redirects, directory referrals and transport downgrade. The old LDAPS flag is accepted for compatibility.
- Exclude all SMB file and policy reads in LDAP-only or object-only scope.
- Create outputs exclusively with owner-only permissions on POSIX. Select a fresh file name on repeat runs.
- Stop after failed schema installation. Treat failed, canceled, partial, missing, malformed or timed-out jobs as errors. A local export can survive a failed submission.
- Require Python 3.10 or later. The pipx distribution contains the offline CLI. The original source entry point remains in the repository.

### Evidence

- Correct the Windows inherited flag and distinguish propagation to children from inherited permissions.
- Use three confidence levels and separate a verified absence from an unverified result. Record the reason when an ACL is skipped, unavailable or ambiguous.
- Add an optional local `--audit` summary using numbered labels. The OpenGraph output omits raw ACL errors, attack labels and the old `writable_by` and `writable_sids` claims. `observed_allow_count` counts distinct principals only where an assessment is possible.
- Change the LogonPath schema to **v1.1.0**. Its five relationships describe evidence and no longer participate in automatic pathfinding. Review saved queries and previous extension installations before adoption. Existing stored data is not migrated automatically.

### Distribution and documentation

- Add an offline report CLI with English and French HTML output, synthetic data and a screenshot of the BloodHound CE frontend using simulated API responses.
- Show coverage for paths and directory objects separately. The English report includes an optional dark mode, filters for confidence and resource type, and expandable review steps. Both themes print all observations on a light background.
- Add local pytest, Ruff, mypy and branch coverage checks, a Python dependency review template and a manual release checklist.
