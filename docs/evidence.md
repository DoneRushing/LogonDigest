# Evidence and limits

## What the numbers mean

An observation describes one reviewed path or directory object. The source adapter counts each identified object once across overlapping inputs. When repeated descriptors disagree, the observation remains indeterminate. Shared path references can appear many times in the graph while contributing one path to coverage. A local path belongs to its source context. A declared reference confirms configuration only.

The audit checks for matching allow entries in the ACL under review. It does not evaluate effective access, exercise permissions or establish an attack path. The file and directory checks have different scopes. File observations cover write-related entries, and the directory observations also include delegation and control rights.

| Reason | Permission | Confidence | Meaning |
| --- | --- | --- | --- |
| `allow_observed` | `present` | `potential` | A matching allow entry was observed. Its effect still needs review. |
| `no_matching_allow` | `absent` | `confirmed` | The reviewed ACL had no matching allow entry. This includes a verified empty ACL. |
| `not_requested` | `unknown` | `indeterminate` | The read was excluded by configuration. |
| `local_only` | `unknown` | `indeterminate` | A local path needs an endpoint review. |
| `unreadable` | `unknown` | `indeterminate` | The adapter did not return verifiable evidence. |
| `missing_descriptor` | `unknown` | `indeterminate` | The directory record had no descriptor. |
| `invalid_descriptor` | `unknown` | `indeterminate` | The descriptor could not be verified or included an unsupported entry. |
| `incomplete_evidence` | `unknown` | `indeterminate` | The entry or its scope could not be established. |
| `conflicting_entries` | `unknown` | `indeterminate` | Both matching allow and deny entries require manual review. |

**Coverage** equals (confirmed + potential) divided by all observations. Empty input shows N/A. Identified but unassessed observations stay in the denominator. The display reserves 100% for fully assessed input. For example, 1,999 of 2,000 checks show 99.95%. Totals apply only to the supplied observations and cannot establish the size of the environment.

**Identity conflicts** are separate from unreadable ACLs. Repeated rows with the same SID and consistent identifiers count once. Conflicting descriptors for that ID yield one indeterminate observation. A single fallback name without a SID also remains indeterminate. If a distinguished name is repeated with different or missing SIDs, or one SID appears under different names or source domains, all affected object rows are excluded from coverage. The audit reports their raw count as `ambiguous_records`. They do not also count as `duplicates`. If every row is excluded, coverage is unavailable. Investigate identity warnings before interpreting the remaining percentage.

**Collection state** describes whether the requested sources finished. A failed or unconfirmed directory response or interrupted policy read aborts the source export. A single ACL that cannot be assessed has an explicit reason and still counts toward coverage. On import, `partial` is visible in the terminal, HTML and print view. The `report` command can render it but exits with status 1. Legacy v1 audits show unknown completeness. Neither can be compared.

## How to avoid false positives

- Verify restrictions, group membership and share permissions with the resource owner before making changes.
- A mixed ACL is treated conservatively. Even if an allow and a deny affect unrelated principals, the report leaves the result indeterminate. This can hide legitimate findings.
- The [Windows inheritance flag](https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-ace_header) describes how an entry arrived. `INHERITED_ACE` differs from a flag permitting propagation to child containers. Neither establishes effective access.
- A missing or null descriptor is never a verified empty ACL. An absent permission is narrowly defined by the matching entries checked here.
- The graph stores declared references and potential permissions separately. Missing endpoints, schema incompatibilities or incomplete data can omit relationships. The graph alone cannot establish that an object is safe.
- A successful ingestion status reflects the outcome reported by the API. It does not independently verify every node or relationship.

## Local input format

The [audit schema](../schema/audit.schema.json) covers v1 and v2. Both versions use UTF-8 JSON with a limit of 16 MiB (16,777,216 bytes). The same limit applies before export. Compact JSON leaves room for 100,000 typical pseudonymous observations. The byte limit still applies to long or multibyte labels.

The [v2 fixture](../examples/audit.json) contains `format`, `synthetic`, `items`, `identity_space`, `collection` and `duplicates`. The last field counts repeated object records excluded from coverage. Each observation contains a unique 32-character lowercase hexadecimal `id`, a printable `label` of up to 140 characters, a `path` or `object` scope and a compatible `reason`. Permission and confidence are derived from that reason. V1 instead embeds both verdicts and the reader checks them against the same table.

Source-produced v2 audits may include `ambiguous_records` and `context`. The latter records `observed_on` (local date), `mode`, `file_acls`, `policies` and `source_id`. The reference covers the normalized set of source domains under the local key. Reordering replicas has no effect. Equal source references cannot establish equivalent credentials, effective access, results or completeness. The HTML shows the supplied date, scope, options and source reference. Path-only collections cannot report duplicate or ambiguous directory objects.

Upgrade readers to **v0.3.0 or later** before opening audits containing these fields. Version 0.2.0 rejects them. The current reader also opens older v2 files without context. Real audits require context to [carry decisions](comparison.md#keep-a-review-register).

Unknown fields, duplicate keys and contradictory scope or evidence combinations fail validation. The CLI also compares labels within each scope after trimming, Unicode NFC normalization and case folding. It preserves the original label for display and reports the location of invalid fields without echoing their contents. A schema validator alone cannot check resource identity, normalized-label uniqueness, duplicate JSON keys or file size. Use trusted sources.

The source adapter derives stable pseudonyms with a local key. Directory identities use the SID where available. A fallback distinguished name leaves the record indeterminate. Paths use a normalized reference, with the source context included for local paths. The shortened display label is only a visual aid. [Comparison](comparison.md) uses the entire ID. A changed identity can appear as a loss and an addition. Labels are escaped for display, but their contents remain visible. Review [key handling and privacy](../SECURITY.md).

The [UI fixture](../examples/graph-view.json) is a fictional graph response used for a screenshot. It has a different format from both the audit JSON and a file for ingestion.
