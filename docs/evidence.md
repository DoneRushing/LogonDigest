# Evidence and limits

## What the numbers mean

An observation describes one reviewed path or directory object record. The report counts rows. Directory records can repeat when their source overlaps, so totals do not establish the size of an environment. A declared reference in the graph confirms configuration only. A shared folder or profile reference does not imply code execution.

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

**Coverage** equals (confirmed + potential) divided by all observations. Empty input shows N/A. Rows outside the review scope remain in the denominator when their reference is known. Missing objects, undiscovered references and unread policies cannot be counted. Coverage applies only to the supplied rows.

## How to avoid false positives

- Verify restrictions, group membership and share permissions with the resource owner before making changes.
- A mixed ACL is treated conservatively. Even if an allow and a deny affect unrelated principals, the report leaves the result indeterminate. This can hide legitimate findings.
- The [Windows inheritance flag](https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-ace_header) describes how an entry arrived. `INHERITED_ACE` differs from a flag permitting propagation to child containers. Neither establishes effective access.
- A missing or null descriptor is never a verified empty ACL. An absent permission is narrowly defined by the matching entries checked here.
- The graph stores declared references and potential permissions separately. Missing endpoints, schema incompatibilities or incomplete data can omit relationships. The graph alone cannot establish that an object is safe.
- A successful ingestion status reflects the outcome reported by the API. It does not independently verify every node or relationship.

## Local input format

The [sample file](../examples/audit.json) contains `format`, `synthetic` and `items`. Each row has a printable label of up to 140 characters, a `path` or `object` scope, a reason and the corresponding permission and confidence. Labels must be unique within a scope. Unknown fields, duplicate keys and contradictory claims fail validation. Validation checks consistency, not provenance. Use trusted sources.

The source adapter's `--audit` file uses numbered labels to omit raw identifiers. Numbers are assigned within a run and must not be used to correlate identities across runs. The graph, LDIF and ZIP exports remain sensitive. A user-supplied label in a report is escaped for display, but its content is still visible.

The [UI fixture](../examples/graph-view.json) is a fictional graph response used for a screenshot. It has a different format from both the audit JSON and a file for ingestion.
