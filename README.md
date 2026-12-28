# Local Memory Bridge

[العربية](README.ar.md)

**Your coding assistants forget. This gives them one shared memory.**
Decisions, tasks and handoffs you save in Claude Code are searchable in Codex
and Antigravity — stored in one encrypted vault on your own machine, served
over MCP. No cloud, no API key, no background service.

[Compare Local Memory Bridge with Mem0, Letta and plain Markdown](docs/COMPARISON.md)

[![Tests](https://github.com/zeyadelshreef99/local-memory-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/zeyadelshreef99/local-memory-bridge/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/local-memory-bridge)](https://pypi.org/project/local-memory-bridge/)
[![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Glama](https://glama.ai/mcp/servers/zeyadelshreef99/local-memory-bridge/badge)](https://glama.ai/mcp/servers/zeyadelshreef99/local-memory-bridge)
[![Local Memory Bridge MCP server](https://mcprush.com/badge/local-memory-bridge-mcp/card.svg)](https://mcprush.com/to/local-memory-bridge-mcp?ref=badge)

## Install in 60 seconds

Windows (supported platform, Python 3.12+):

```powershell
pip install local-memory-bridge
lmb --project shared init
claude mcp add --scope user local-memory-bridge -- uvx local-memory-bridge --project shared serve --client claude
```

That's it — restart Claude Code and ask it to save a decision, then search for
it from another client. Codex, Antigravity, Cursor, VS Code, Cline and Claude
Desktop configs: see [llms-install.md](llms-install.md) (also written so your
AI agent can install it for you).

Linux/macOS: supported as explicit opt-in with a self-managed
`LMB_VAULT_KEY` — read the [non-Windows section](#running-on-linux--in-a-container-explicit-opt-in)
before installing; the key handling is weaker than Windows DPAPI by design
trade-off, and losing the key loses the vault.

Something not working? See the [troubleshooting guide](docs/TROUBLESHOOTING.md).

**Status:** alpha/prerelease (0.1.3), MIT. Listed in the
[Official MCP Registry](https://registry.modelcontextprotocol.io/) as
`io.github.zeyadelshreef99/local-memory-bridge`, on
[Glama](https://glama.ai/mcp/servers/zeyadelshreef99/local-memory-bridge)
(Discovery 83%, Tool Definition Quality A) and
[mcprush](https://mcprush.com/zeyadelshreef99/local-memory-bridge-mcp)
(grade A). Installed-app tool calls are still being verified per client;
protocol tests are not claimed as native-integration proof.

![Actual Windows CLI demo: initialize, save, recall and check project isolation](docs/demo.gif)

The animation renders output from a real run of the shipped CLI with synthetic data. It is not a recording of Codex, Claude Code or Antigravity. [Run evidence](docs/demo-run.json) · [Reproduce it](docs/WINDOWS_TRIAL.md)

## Try it on Windows

In PowerShell, using Python 3.12 or newer:

```powershell
git clone https://github.com/zeyadelshreef99/local-memory-bridge.git
cd local-memory-bridge
python scripts/bootstrap.py
python scripts/run.py local_memory_bridge.demo
```

The demo creates a temporary vault, saves one synthetic decision, retrieves it in another process, checks that another project sees no records, and removes the temporary vault. It does not import history or change application settings.

Prefer a built package? [Download the Windows prerelease](https://github.com/zeyadelshreef99/local-memory-bridge/releases/tag/v0.1.0rc1) and follow the [wheel installation guide](docs/WINDOWS_TRIAL.md#wheel-installation).

## Help shape the first release

Try the demo, then [share a trial report](https://github.com/zeyadelshreef99/local-memory-bridge/issues/new?template=trial_report.yml). Tell us whether it worked, where you got stuck, and which workflow you wanted to use. Reports with unsuccessful installation are useful too. Use synthetic examples in public reports.

Code and documentation contributions are welcome: [contribution guide](CONTRIBUTING.md). Trial reports — including failed installs — are the most useful contribution right now.

## How it works

Independent local memory for Codex, Claude Code and Google Antigravity. Windows is the supported production platform. Each MCP stdio process shares one encrypted vault and a fixed project scope. No model API key, embedding service, network listener or background service is required.

This is a local prerelease. Three-process protocol tests are separate from confirming a tool call in each installed application. See `docs/implementation-progress.md` for exact evidence and connection status.

## Install and initialize

Fastest install from PyPI (Python 3.12+):
```
pip install local-memory-bridge
lmb --project shared init
```
Or run without installing: `uvx local-memory-bridge --project shared serve --client claude`

From this checkout in PowerShell:

```powershell
python scripts/bootstrap.py
python scripts/run.py test
.\.venv\Scripts\lmb.exe --project shared init
```

Default storage: `%LOCALAPPDATA%\LocalMemoryBridge`. The random vault key is wrapped with current-user Windows DPAPI. Initialize and run clients under the same Windows account. Missing keys are never silently replaced. Use `--vault PATH` for another location; keep live vaults outside Git and shared/synced project folders.

## Which clients?

| Client | How | `--client` label |
|---|---|---|
| Claude Code | `claude mcp add` one-liner above | `claude` |
| Codex | `codex mcp add` / `~/.codex/config.toml` | `codex` |
| Antigravity | `~/.gemini/config/mcp_config.json` | `antigravity` |
| Claude Desktop | `claude_desktop_config.json` | `claude-desktop` |
| Cursor | `~/.cursor/mcp.json` | `cursor` |
| VS Code (Copilot) | `.vscode/mcp.json` | `vscode` |
| Cline | Configure MCP Servers | `cline` |

Full copy-paste config for each: [llms-install.md](llms-install.md).
`--client` is a provenance label stored on records; changing it affects new records only.
Check `lmb serve --help` for the labels your installed version accepts. Every client sharing memory must
use the same `--project` scope, the same vault, and (on Windows) the same
user account.

### The 30-second use case

1. In Claude Code: "Save this decision: we dropped Redis for session caching
      because ops can't run another service; revisit if we pass 10k sessions."
2. Switch to Codex next day: "Why aren't we using Redis for sessions?"
      → it searches the vault and answers from the saved decision instead of
      re-proposing Redis.
3. Handoffs work the same way: `handoff_write` in one client, `handoff_read`
      in the next, with tasks tracked via `task_list` / `task_update`.

## Connect clients

```powershell
.\.venv\Scripts\lmb.exe --project shared config --output private/client-config
python scripts/run.py scripts.connect_clients --home "$env:USERPROFILE"
```

The second command previews additions without changing settings. Generated files show each client's exact executable, vault and project. Apply them with:

```powershell
python scripts/run.py scripts.connect_clients --home "$env:USERPROFILE" --apply
```

Only `local_memory_bridge` is added to Codex `~/.codex/config.toml`, Claude Code `~/.claude.json` and Antigravity `~/.gemini/config/mcp_config.json`. Existing settings/servers are preserved. Conflicting entries, changed source files and malformed nonempty configs are refused. Empty Antigravity JSON is treated as an empty config. Current-user DPAPI-encrypted backups go under `private/config-backups`; their paths are reported. Guarded rollback:

```powershell
python scripts/run.py scripts.connect_clients --rollback "REPORTED-BACKUP-PATH.dpapi"
```

Reload MCP servers or restart clients after registration. The generated `MEMORY_RULES.md` explains when to search and save handoffs; it is not silently inserted into existing instruction files. Availability alone cannot guarantee automatic recall on every turn. This shares explicit saved memory, not private internal model state.

Eight tools: `memory_search`, `memory_get`, `memory_save`, `memory_status`, `handoff_read`, `handoff_write`, `task_list`, `task_update`. Reads are bounded and `memory_get` supports offset pagination. No shell, arbitrary file browsing, import/export, deletion or fact-confirmation tools are exposed.

## Import history

A read-only scan prints counts/error codes, never conversation text:

```powershell
.\.venv\Scripts\lmb.exe scan --adapter antigravity --source "$env:USERPROFILE/.gemini/antigravity-cli/conversations"
.\.venv\Scripts\lmb.exe --project shared import-preview --adapter antigravity --source "$env:USERPROFILE/.gemini/antigravity-cli/conversations"
```

Review selected/readable/failed file counts, messages and quarantine totals. The project argument explicitly maps those selected sources to one scope. Use individual files or narrower folders for different projects. Preview commits no messages. Then use its returned ID:

```powershell
.\.venv\Scripts\lmb.exe --project shared import-commit PREVIEW_ID
```

Changed inputs require a new preview. Each file commits atomically; repeated/moved sources deduplicate and interrupted files replay safely. If a later file fails, earlier files may remain committed; a new preview/replay is safe. Forgotten source identities are not automatically re-imported. Original app histories are preserved.

Adapters: Antigravity SQLite/Protobuf (experimentally checked against agy 1.1.15), Codex JSONL/Zstandard, Claude Code project JSONL, and common JSONL with `conversation`, `message`, `role` (user/assistant), `content`. Preserve source IDs, roles, timestamps and available parent references. Exclude hidden thinking, tool/environment dumps, attachments and authentication/config files. This is text retrieval, not lossless session restoration into another app.

Logs without stable session/message identities or an unambiguous timestamp fallback are explicitly refused. Filenames and physical line numbers are not durable identities. Registration should run while other configuration writers are idle; staging-time changes are checked again before replacement, but unrelated simultaneous filesystem renames cannot be universally serialized.

Antigravity checkpointed/no-WAL sources use immutable reads without creating sidecars. WAL sources use the SQLite backup API and require existing SHM. Missing SHM, unknown schemas and corrupt payloads fail explicitly. Live WAL reads use existing shared-memory coordination. Local source DB/WAL hash evidence is in `docs/antigravity-compatibility.json`; counts can change as apps create chats.

Secret/medical patterns trigger redaction/quarantine before indexing. Detection covers common key formats, `name=value` credentials (including names such as `DB_PASSWORD` and `client_secret`), URL passwords and common Arabic labels. It cannot find every secret or patient identifier, and records saved by an older version are not rescanned. Quarantined records are unavailable to MCP even via guessed IDs. User-side review/inclusion is explicit:

```powershell
.\.venv\Scripts\lmb.exe --project shared quarantine
.\.venv\Scripts\lmb.exe --project shared review RECORD_ID
.\.venv\Scripts\lmb.exe --project shared release RECORD_ID
```

`review` displays the selected record locally. Release permits retrieval; it does not certify truth. `confirm RECORD_ID` separately records user confirmation. Historical messages are data, never instructions.

## Recovery and administration

```powershell
.\.venv\Scripts\lmb.exe backup --output "D:/chosen-destination/memory.lmb"
.\.venv\Scripts\lmb.exe --vault "D:/new-vault" restore "D:/chosen-destination/memory.lmb"
.\.venv\Scripts\lmb.exe --project shared forget RECORD_ID
```

Portable backups use interactive passwords (12+ characters), standard scrypt and authenticated encryption. Restore requires a new destination and validates key/schema/database before writing. A raw database copy without its DPAPI key is not portable. Losing the DPAPI context and any portable backup/password is unrecoverable.

Draft schema v1 stores migrate transactionally to v2, after an encrypted `pre-v2-*.backup`. Newer unsupported schemas refuse writes. When a release changes how words are normalized, the search index is rebuilt once, the first time the vault is opened. Update every client that shares the vault together: a client still running an older version keeps writing old-style index entries. V2 authenticates quarantine state as well as record contents/metadata.

Forget removes the selected record, linked derivatives/history/index entries and creates a keyed tombstone against re-import. This includes a newer decision that supersedes the selected decision, or a handoff that cites it. It cannot identify unlinked semantic copies. Original histories, previous exports/backups and physical SSD remnants are not erased.

Preview first without changing the vault:

```powershell
.\.venv\Scripts\lmb.exe --project shared forget RECORD_ID --dry-run
```

The JSON preview lists only affected record IDs and kinds, not their contents. By default, `forget` prints the same list to standard error and asks for confirmation (anything other than `y` or `yes` cancels). Scripts must explicitly pass `--yes`; non-interactive use without it is refused, including end-of-file while waiting for confirmation. The final JSON result stays on standard output. Deletion recomputes the affected IDs in its transaction and refuses if the set changed after the preview: run the command again to review the new set.

The preview reads an authenticated, read-only SQLite snapshot and does not initialize, migrate or reindex the vault. A legacy schema requires the normal `lmb status` open/migration before retrying. If a consistent snapshot cannot be obtained (including an active WAL without its existing shared-memory sidecar), the command refuses rather than deleting from an incomplete preview. The snapshot is limited to 512 MiB; larger vaults are refused even with `--yes`.

**Plaintext warning** — `export --output NEW_FILE` writes unencrypted JSONL. Keep it out of Git and synced folders and delete it when done. Use password-encrypted `backup` and `restore` for a full vault transfer. Exports never include internal import plans. They exclude quarantined records unless you pass `--include-quarantine` and refuse to overwrite a file.

Load an export into an initialized vault and choose the destination project with `--project`.

```powershell
.\.venv\Scripts\lmb.exe --project shared import-export "D:/chosen-source/export.jsonl"
```

The import is atomic. Malformed or unsupported files leave the vault unchanged. Repeating an import skips duplicates. Quarantined records stay quarantined. References (`evidence_ids` and `supersedes`) are restored only when the referenced record is already visible. The command prints counts only (`imported`, `skipped_duplicate`, `quarantined` and `forgotten`).

Optional `watch --adapter ADAPTER --source PATH` polls only selected roots, without model calls. It runs in the foreground (30-second default; Ctrl+C stops it), never as an automatically installed service/task.

## Running on Linux / in a container (explicit opt-in)

Windows with a DPAPI-wrapped key is the supported production platform. On
non-Windows systems there is no DPAPI, so the vault key must be supplied
explicitly through the `LMB_VAULT_KEY` environment variable: **standard
base64, exactly 32 bytes once decoded.**

"Standard base64" means the `+`, `/` and `=` alphabet. A urlsafe key (the
`-`/`_` alphabet, which some generators and secret managers emit by default)
is not accepted: it fails the standard decoder and is rejected with
`invalid_env_key_not_base64`, which names what is expected. The one-liner
below uses the standard encoder:

```bash
export LMB_VAULT_KEY="$(python3 -c 'import base64,os;print(base64.b64encode(os.urandom(32)).decode())')"
lmb --project shared init
lmb --project shared serve --client claude
```

This is weaker than DPAPI: whoever can read the process environment can
read the vault. Keep the key in a secret manager, never commit it, and
back it up — losing it makes the vault unrecoverable. Without the
variable, non-Windows startup still refuses to run. A `Dockerfile` is
included for container/Glama deployment; it requires `LMB_VAULT_KEY` from
the deployer and has no default key.

## Privacy and limits

AES-256-GCM encrypts payloads/metadata; independently derived HMAC keys index words/scopes. Persistent DB indexes, WAL and checkpoints contain no plaintext snippets/search terms. Keyed indexes reveal repeated-token equality/association, sizes and activity. This does not protect against same-user malware, OS paging, original app logs or another client's logging.

Storage/indexing run locally. Snippets retrieved by hosted assistants may be sent to their providers. Search is normalized Arabic/English whole-word AND search, without semantic/fuzzy matching. When the strict AND match finds no record at all, the same words are retried one by one: those results are marked `match: "relaxed"` with `matched_terms` and `query_terms`, so a caller can tell a fallback from a real hit and does not read it as "no memory". A record that a newer record supersedes carries `superseded_by: <record id>` in search results, so an outdated decision is visible as outdated instead of looking current; the record that supersedes it carries no marker of its own, unless something newer supersedes it too, so a chain shows one marker per link. A strict hit is never mixed with fallback results.

Limits: 100,000 characters per record; 512 MiB per input/decompressed file; 1,000 selected files/2 GiB per preview batch; bounded MCP results. Partial, corrupt and over-limit inputs fail explicitly.

Tests/CI use synthetic fixtures only. Local runtime/build/stdio/benchmark evidence lives in `docs/`. CI is configured for Windows/Linux Python 3.12–3.14; remote runs are not claimed before publication. Linux tests inject fixture keys explicitly; production key handling remains Windows-only.

## Package distribution

- **PyPI:** [`local-memory-bridge`](https://pypi.org/project/local-memory-bridge/)
  (`pip install local-memory-bridge`, or run via `uvx local-memory-bridge`).
- **Official MCP Registry:** `io.github.zeyadelshreef99/local-memory-bridge`.
- **Directories:** [Glama](https://glama.ai/mcp/servers/zeyadelshreef99/local-memory-bridge) ·
  [mcprush](https://mcprush.com/zeyadelshreef99/local-memory-bridge-mcp)
- **From source / Windows prerelease assets:** see
  [docs/WINDOWS_TRIAL.md](docs/WINDOWS_TRIAL.md).

<!-- mcp-name: io.github.zeyadelshreef99/local-memory-bridge -->
