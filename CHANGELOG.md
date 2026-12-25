# Changelog

## Unreleased

### Fixed

- Search ranks every matching record before applying the limit. When more than 200 records matched, it could miss a decision, an older note or a better partial match ([#72](https://github.com/zeyadelshreef99/local-memory-bridge/pull/72), thanks to @Lazorisnotgood).

## 0.1.3

**Upgrading:** update every client that shares a vault together. `uvx` can keep using a cached older version; run `uvx local-memory-bridge@latest --version` once to refresh it, and `pip install --upgrade local-memory-bridge` for pip installs. The first time a vault is opened, its search index is rebuilt once.

### Fixed

- Credentials with prefixed or camelCase names (`DB_PASSWORD`, `client_secret`, `dbPassword`), passwords in URLs and common Arabic labels are now redacted before storage. Records saved by an older version are not rescanned: if one contains a credential, change that credential and remove the record with `lmb forget` ([#68](https://github.com/zeyadelshreef99/local-memory-bridge/pull/68)).
- Records written by an older version stay searchable after Arabic spelling rules change ([#68](https://github.com/zeyadelshreef99/local-memory-bridge/pull/68)).
- `lmb --version` reports the installed version. Releases 0.1.1 and 0.1.2 reported `0.1.0rc1`.
- An invalid `LMB_VAULT_KEY` error now says that standard base64 is expected ([#33](https://github.com/zeyadelshreef99/local-memory-bridge/pull/33)).

### Added

- Arabic search matches ة/ه, ى/ي and the hamza forms of alef ([#32](https://github.com/zeyadelshreef99/local-memory-bridge/pull/32)).
- When no record contains every search word, `memory_search` retries the words one by one ([#34](https://github.com/zeyadelshreef99/local-memory-bridge/pull/34)). These results carry `match: "relaxed"`, `matched_terms` and `query_terms` ([#69](https://github.com/zeyadelshreef99/local-memory-bridge/pull/69)).
- `lmb import-export` loads a plaintext export into a chosen project ([#57](https://github.com/zeyadelshreef99/local-memory-bridge/pull/57)).
- `--client` accepts `cursor`, `vscode`, `cline` and `claude-desktop` ([#58](https://github.com/zeyadelshreef99/local-memory-bridge/pull/58)).
- Troubleshooting guide ([#55](https://github.com/zeyadelshreef99/local-memory-bridge/pull/55)), installed-client verification notes ([#19](https://github.com/zeyadelshreef99/local-memory-bridge/pull/19)), and contribution templates ([#31](https://github.com/zeyadelshreef99/local-memory-bridge/pull/31)).

Thanks to @tejavision, @Pybsama, @Sabdikay, @sapeya-dev, @flaviomartil, @pawanshrivas7 and @Lazorisnotgood for their contributions.

## 0.1.0rc1 — Windows public trial

- Added a reproducible synthetic CLI demo with temporary DPAPI-backed storage, cross-process retrieval and project-isolation checks.
- Added a first-trial guide, package installation instructions, contribution guide and a structured trial-report form.
- Removed the machine-specific Python path from bootstrap and added public package metadata and the `lmb-demo` entry point.
- Prepared GitHub prerelease artifacts and the remaining PyPI/MCP Registry publication checklist. Installed-app verification remains separate from protocol and CLI tests.

The entries below describe earlier local checkpoints, not the current publication or test status.

## 0.1.0 — historical local checkpoint, not published

- Encrypted shared vault, DPAPI key lifecycle, Arabic/English keyed search and transactional v1→v2 migration with backup.
- Preview/commit history import with redaction/quarantine, fingerprints, deduplication and interrupted-file rollback.
- Eight scoped MCP tools, revision-safe handoffs/tasks, paginated reads and bounded output.
- Portable encrypted recovery, user review/release/confirmation/deletion, plaintext export and optional foreground watch.
- Client configuration preview/install/guarded rollback with encrypted backups and preservation of existing settings.
- 70 synthetic tests passing locally after the independent review fix pass; Windows/Linux CI configured, wheel built and package stdio smoke passed, 10,000-record local benchmark recorded.
- Registered all three client commands with encrypted backups, verified unchanged unrelated settings, and read the shared setup handoff through each registered command. Native app reload/tool calls and historical import rollout remain pending.

## Historical implementation checkpoint

- Added descriptor-verified, read-only Antigravity SQLite/Protobuf text reader and counts-only scan command.
- Added strict protobuf validation, committed-WAL snapshot tests, source non-modification checks, synthetic fixtures, and Codex/Claude/common JSONL readers.
- Drafted DPAPI key lifecycle, encrypted store, keyed search, revision/conflict and deletion tests. Crypto/store tests are blocked by dependency downloads and have not passed.
- No persistent import, MCP connection, background service, live client configuration change, or package release yet.
