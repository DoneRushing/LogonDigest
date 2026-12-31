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
  --tracking exports/tracking-reviewed.json \
  --html exports/comparison-reviewed.html --json exports/comparison-reviewed.json
```

You can also compare the checked-in examples directly in a fresh checkout.

```sh
logondigest compare examples/audit.json examples/audit-after.json \
  --tracking examples/tracking.json --html comparison.html
```

Without output options, `compare` prints counts only. Add `--lang fr` for French headings. The CLI preserves labels supplied by the audit.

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
- Recheck earlier decisions when the evidence changes. No change automatically opens, closes or validates an existing decision. Dates are stored locally. The program sends no reminders or messages.
- The example uses fictional team names. Review arguments may be visible in shell history. Keep private details out of arguments. For sensitive notes, edit a private copy of the tracking JSON locally and validate it with `compare --tracking`. Never include credentials in notes.

## Files and limits

| Format | Contents | Use |
| --- | --- | --- |
| [`logondigest.audit/2`](../schema/audit.schema.json) | Evidence for one review, identity space and collection state | `report` and `compare` input, up to 16 MiB per file |
| `logondigest.comparison/1` | Source marker, counts and rows with `id`, `scope`, `label`, `before`, `after`, `change` | Output only. A missing resource has a null reason on the missing side. Manual decisions stay out of this JSON |
| [`logondigest.tracking/1`](../examples/tracking.json) | Source marker and decisions keyed by resource ID and type | `track` and `compare --tracking` input, up to 64 MiB per file |

The HTML includes manual decisions when tracking is enabled. Keep the report private. Above 10,000 distinct resources, copy the HTML entry and adjacent `.pages` directory together. The summary and each detail page have separate print views.
