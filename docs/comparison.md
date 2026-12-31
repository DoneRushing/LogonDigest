# Compare two access reviews

[Overview](../README.md) · [Example comparison](../examples/comparison.html) · [Evidence guide](evidence.md) · [Security](../SECURITY.md)

## Reproduce the sample

Use a fresh private directory. These commands create two fictional audits, initialize a local tracking file and record one review decision. The final HTML matches the [screenshot](assets/comparison.png). The example review date is fictional.

```sh
mkdir -p exports
logondigest demo --json exports/audit.json --after-json exports/audit-after.json
logondigest compare exports/audit.json exports/audit-after.json \
  --save-tracking exports/tracking.json

logondigest track exports/tracking.json \
  --id 00000000000000000000000000000001 \
  --owner "Studio operations" --status in_review \
  --justification "The allow entry is gone. Check effective access with the folder owner." \
  --next-review 2027-01-15 --out exports/tracking-reviewed.json

logondigest compare exports/audit.json exports/audit-after.json \
  --tracking exports/tracking-reviewed.json --as-of 2026-12-31 \
  --html exports/comparison-reviewed.html --json exports/comparison-reviewed.json
```

You can also compare the checked-in examples directly in a fresh checkout.

```sh
logondigest compare examples/audit.json examples/audit-after.json \
  --tracking examples/tracking.json --as-of 2026-12-31 --html comparison.html
```

Without output options, `compare` prints a local summary, overlap and warnings. Add `--lang fr` for French headings. The CLI preserves labels supplied by the audit.

## Read the scope first

Overlap counts IDs present in both audits divided by distinct IDs across the pair. In the example, both audits contain 12 resources, 11 are shared and 13 are distinct. The overlap is **11/13 (84.6%)**. A zero intersection raises a scope warning. If both audits are empty, there is no percentage and the JSON ratio is `null`. A warning leaves the comparison available for review.

The `overlap` object contains `before`, `after`, `shared`, `union`, `ratio` and `no_shared_resources`. The ratio is a fraction between 0 and 1. `ambiguous_records` reports excluded source rows for each input. A missing resource may reflect an identity conflict. Investigate these counts before accepting any apparent correction.

New source audits include a local observation date, collection settings and a pseudonymous reference to the set of source domains. The comparison warns on different references, different settings, reversed dates or context missing from just one side. Older audits and the fictional pair have no context. When both sides omit it, verify the source and chronology yourself.

## How a change is classified

Pass the earlier audit first. Each ID appears once in the union. A current label takes precedence when present. Row order and label changes alone do not affect the result.

| Earlier audit | Later audit | Change code | Interpretation |
| --- | --- | --- | --- |
| Matching allow | No matching allow | `correction_to_confirm` | Verify effective access before considering closure |
| Matching allow | Unreadable ACL | `verification_impossible` | Request evidence and leave the outcome open |
| Present | Missing resource | `scope_to_review` | Check coverage and review boundaries |
| Missing resource | Present | `new_resource` | Check whether the scope expanded |
| Any reason | Same reason | `unchanged` | Repeated unknowns remain unknown |
| Other changed evidence | Unknown permission | `verification_impossible` | The current evidence cannot support an assessment |
| Other changed evidence | Assessed permission | `evidence_changed` | Review the new evidence with the owner |

A change describes the per-resource **reason** only. The audits omit principals, raw entries, individual rights and effective access. Two ACLs can differ while producing the same reason. Check that the review scope, sources and collection settings match. A path rename, a changed identity or a changed scope can appear as a disappearance and an addition.

Both inputs must be complete `logondigest.audit/2` files from the same identity space and with the same `synthetic` flag. A reused ID with a different resource type fails validation. Partial, legacy or mismatched inputs produce an error before any comparison output. The file format cannot prove the identity of its author.

## Keep a review register

- Open a comparison row to copy its full ID. `--save-tracking FILE` initializes every resource in the pair as `open`. Supply a prior file with `--tracking FILE` to keep existing decisions. Use both flags to add new resources to a fresh copy. Historical entries remain in the register even when absent from both inputs.
- `track` edits only the supplied fields and requires a **new** `--out` file. Allowed statuses are `open`, `in_review`, `resolved` and `accepted`. Resolving or accepting requires both an owner and a justification. An owner can contain up to 120 printable characters, a justification up to 1,000. Use an ISO date such as `2027-01-15` or pass an empty string to clear a review date.
- When new evidence contradicts a `resolved` or `accepted` decision, its effective status becomes `needs_review`. The register keeps the previous status, owner, justification and review date. The tool never closes a finding automatically. Changing an owner or a date alone does not clear a flag.
- `compare` uses the local calendar date at export. Set `--as-of YYYY-MM-DD` for a reproducible snapshot. Past dates are **Overdue**, today's are **Due today**, later dates are **Upcoming** and empty dates are **No date**. Overdue entries absent from both current audits have a separate count. Open an existing report for its original snapshot or regenerate it to refresh the alerts. No reminder is sent.
- The example uses fictional team names. Review arguments may be visible in shell history. Keep private details out of arguments. For sensitive notes, edit a private copy of the tracking JSON locally and validate it with `compare --tracking`. Never include credentials in notes.

## When a permission returns

Open the [follow-up report](../examples/review.html) offline or reproduce it in a checkout with a fresh `exports` directory. This fictional scenario reuses the first snapshot as a third audit. The owner has confirmed the earlier correction. The allow entry reappears one day after the scheduled review.

```sh
logondigest track examples/tracking.json \
  --id 00000000000000000000000000000001 --status resolved \
  --justification "The owner confirmed the change." --out exports/closed.json

logondigest compare examples/audit-after.json examples/audit.json \
  --tracking exports/closed.json --save-tracking exports/next.json \
  --as-of 2027-01-16 --html exports/review.html
```

Choose **Needs review** and **Overdue**, then open **Studio shared folder**. The previous status is **Resolved**. Use **Copy ID** for the next `track` command. Use `exports/next.json` for subsequent comparisons. A fourth, unchanged observation retains the flag until you explicitly assign a status with `track --status`.

[![The owner and prior resolution remain visible when the matching entry returns](assets/revalidation.png)](assets/revalidation.png)

Tracking v2 stores the most recent pair of reason codes in `compared_from` and `evidence`. A missing resource uses `outside_audit`. Repeating the same comparison after an explicit review preserves that decision. V1 registers have no evidence history. The first comparison uses the earlier audit as the baseline. Keep the saved v2 file because past transitions cannot be reconstructed from unrelated snapshots. Changes that leave the same finding code cannot be detected from these inputs.

## Files and limits

| Format | Contents | Use |
| --- | --- | --- |
| [`logondigest.audit/2`](../schema/audit.schema.json) | Evidence for one review, identity space and collection state | `report` and `compare` input, up to 16 MiB per file |
| `logondigest.comparison/1` | Context, overlap, ambiguity counts and rows with `id`, `scope`, `label`, `before`, `after`, `change` | Output only. A missing resource has a null reason on the missing side. Manual decisions stay out of this JSON |
| [`logondigest.tracking/2`](../examples/tracking.json) | Last evidence pair and decisions keyed by resource ID and type | `track` and `compare --tracking` input, up to 64 MiB per file |

The HTML includes manual decisions when tracking is enabled. Keep the report private. Above 10,000 distinct resources, the CLI creates a summary, a `.pages` directory and a ZIP beside them. Copy the ZIP and extract it in full. Use **Search all resources** for filters across all pages. Search results show up to 50 matches per page and link to the exact observation. The index omits free-form justifications. For more than 500 distinct owner values, the owner selector becomes a text search. Without JavaScript, choose **All pages** for direct numbered links. Printing includes only the current page in a paginated report.
