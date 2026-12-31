# Security and privacy

Use LogonDigest only for systems and data you are authorized to review. The pipx package works offline. The source checkout also contains network integrations.

## Handling data

- Keep exports in a trusted, access-controlled local directory. Do not commit domain data, credentials, API tokens, raw errors or screenshots from a real environment.
- New files use exclusive creation with mode `0600` on POSIX. Windows inherits directory permissions. Network mounts cannot reliably be distinguished from local directories, so choose the destination carefully.
- Separate local files are written independently. An error on a later output or API step does not remove a completed export. A crash may leave an incomplete file.
- Passwords, hashes and API tokens are rejected as command-line options. The source adapter requires a masked password prompt and refuses input when echo suppression is unavailable. API login uses a separate masked password prompt or `--prompt-token`. The external fallback that wrote temporary credential files has been removed. Credentials still exist in process memory during use.
- Account names, endpoints and review arguments can be visible in process listings and shell history. Keep secrets out of all arguments, labels, notes, tickets and logs. Prefer a team alias and a reference to a private case for tracking.
- Treat JSON, HTML, LDIF, ZIP and OpenGraph files as confidential. `--audit FILE` alone omits the detailed graph. With `--audit`, graph-dependent exports require explicit `--out`. Without `--audit`, the source adapter retains its legacy detailed output. Do not share real graph or LDIF files as sample data.
- For paginated reports the adjacent `.pages` directory contains the details. Protect it together with the HTML file. The entry file is written last. Print and share only after checking which page is included. Tracking files and annotated comparisons can reveal owners, review dates and decisions.
- The legacy unauthenticated listener and streaming mode have been removed. Explicit HTTPS submission is separate from the local reporting CLI.

## Stable identity key

The source adapter creates a private random key at `~/.local/state/logondigest/identity.key` on the first explicit audit. It stores no login credentials there. On POSIX a new containing directory uses `0700` and the key uses `0600`. The adapter rejects a key directory owned by another user or writable by a group or the public. Windows uses the inherited directory ACL. The offline reporting commands never need the key.

The adapter derives pseudonyms and an identity-space marker using HMAC-SHA-256 truncated to 128 bits. The key stays outside the export. These values allow correlation across reviews and should be treated as confidential. They do not authenticate the file. Use trusted local input, restricted backups and a consistent review context. Deleting or rotating the key breaks comparisons with older audits. A damaged or insecure key should be restored from a trusted copy.

## Transport boundaries

The directory adapter requires LDAPS with a trusted certificate matching the host. It refuses cleartext downgrade, URL overrides and automatic referrals. The optional API accepts HTTPS only, uses the system trust store and refuses redirects. If trust validation fails, correct the certificate or trust store through your administrator.

`--no-acl` and object-only mode exclude application SMB reads, including policy files. They still permit directory traffic. A trusted local directory is required to avoid filesystem-level network access. The report CLI has no network operations.

## Reporting a problem

Use [private vulnerability reporting](https://github.com/DoneRushing/LogonDigest/security/advisories/new) if available, or contact the maintainer privately through a channel listed on the [maintainer profile](https://github.com/DoneRushing). If neither is available, open a public issue requesting a private contact method without sharing technical details.

Include the version, platform, expected behavior and a minimal synthetic example. Remove all identities and credentials. If a secret was exposed, revoke it before sharing diagnostic information.
