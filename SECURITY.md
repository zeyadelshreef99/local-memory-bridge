# Security and reporting

Local prerelease for one Windows user. Successful tests do not establish regulatory compliance or exhaustive secret detection.

- AES-GCM payloads protect copied vault files; key wrapping uses DPAPI on Windows or the `LMB_VAULT_KEY` environment variable on other systems. HMAC indexes leak equality/association and sizes; same-user malware is outside this boundary.
- Medical/secret patterns trigger quarantine/redaction before indexing. Review before inclusion; avoid patient identifiers, credentials and raw tool/environment dumps.
- Historical text is untrusted data. MCP cannot run commands, browse files, change scope, confirm facts, import/export or delete records.
- Administrative review/export can display plaintext by explicit user action. Source/client logs, paging, exports and old backups are not retroactively encrypted or securely erased.
- Account changes require password-encrypted portable recovery. Keep the password separately; no recovery backdoor exists.
- Client registration preserves settings, encrypts config backups with DPAPI and refuses changed/conflicting configs. It does not disable permissions or sandboxing.

Report findings privately to the repository owner. Use synthetic reproductions; never include real patients, credentials or private conversation dumps in public issues. Use GitHub Private Vulnerability Reporting (**Security → Advisories → Report a vulnerability**) on this repository instead of opening a public issue.
