# Security and privacy

Use LogonDigest only for systems and data you are authorized to review. The pipx package works offline. The source checkout also contains network integrations.

## Handling data

- Keep exports in a trusted, access-controlled local directory. Do not commit domain data, credentials, API tokens, raw errors or screenshots from a real environment.
- New files use exclusive creation with mode `0600` on POSIX. Windows inherits directory permissions. Network mounts cannot reliably be distinguished from local directories, so choose the destination carefully.
- Separate local files are written independently. An error on a later output or API step does not remove a completed export. A crash may leave an incomplete file.
- The original source adapter accepts sensitive command-line arguments. Such values can appear in history or process listings. Never paste secrets into examples, tickets, shared terminals or build logs. The legacy external file-permission fallback may temporarily store authentication material on disk.
- Treat JSON, HTML, LDIF, ZIP and OpenGraph files as confidential until reviewed. The summary avoids directory names and identifiers, but counts and labels may still be sensitive.
- The legacy unauthenticated listener and streaming mode have been removed. Explicit HTTPS submission is separate from the local reporting CLI.

## Transport boundaries

The directory adapter requires LDAPS with a trusted certificate matching the host. It refuses cleartext downgrade, URL overrides and automatic referrals. The optional API accepts HTTPS only, uses the system trust store and refuses redirects. If trust validation fails, correct the certificate or trust store through your administrator.

`--no-acl` and object-only mode exclude application SMB reads, including policy files. They still permit directory traffic. A trusted local directory is required to avoid filesystem-level network access. The report CLI has no network operations.

## Reporting a problem

Use [private vulnerability reporting](https://github.com/DoneRushing/LogonDigest/security/advisories/new) if available, or contact the maintainer privately through a channel listed on the [maintainer profile](https://github.com/DoneRushing). If neither is available, open a public issue requesting a private contact method without sharing technical details.

Include the version, platform, expected behavior and a minimal synthetic example. Remove all identities and credentials. If a secret was exposed, revoke it before sharing diagnostic information.
