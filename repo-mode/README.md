# Local Memory Bridge — repo mode (prototype)

A memory file that lives **inside your project repo**
(`.lmb/memory.md`), so it travels with the code and stays reachable from
cloud environments (Claude Code web, Codex cloud) where the encrypted
Local Memory Bridge vault cannot go. Finish your Claude limit, switch to
Codex anywhere, and it already knows the project's decisions — including
what was rejected and why.

Design rationale, privacy warning, and honest limits: [DESIGN.md](DESIGN.md).
Filled example: [example/.lmb/memory.md](example/.lmb/memory.md).

Stdlib-only Python 3.10+. No install, no account, no server. Git is the sync.

## Run it

From this folder, against any project folder:

```bash
# 1. Create the memory file + pointer line in AGENTS.md so cloud tools find it
python3 lmb_repo.py --project-dir /path/to/project init --pointer

# 2. Record a decision (rejections require a revisit condition)
python3 lmb_repo.py --project-dir /path/to/project add \
  --kind decision --client claude \
  --title "Session caching: SQLite chosen, Redis rejected" \
  --body "Single server; caching stays in SQLite." \
  --rejected Redis \
  --revisit-when "session volume outgrows single-node SQLite" \
  --option "Redis — extra service to deploy/monitor/back up/secure" \
  --option "SQLite — single-node ceiling, zero new infra"

# 3. Record a rejection / note / handoff
python3 lmb_repo.py --project-dir /path/to/project add \
  --kind rejected --client codex \
  --title "Rejected: native mobile app for v1" \
  --body "Web-first; patients book from phone browsers." \
  --revisit-when "repeat-booking rate justifies an app"

# 4. Session-start brief for a fresh AI tool
python3 lmb_repo.py --project-dir /path/to/project brief

# 5. Search (Arabic-aware; superseded hits labelled, never shown alone)
python3 lmb_repo.py --project-dir /path/to/project search "session cache"
python3 lmb_repo.py --project-dir /path/to/project search "المدرسه"

# 6. List active / rejected / superseded
python3 lmb_repo.py --project-dir /path/to/project list
```

On Windows, replace `python3` with `py -3`. `--project-dir` defaults to
the current folder, so inside a project you can drop it.

If records supersede the same record with different outcomes, `brief`
tracks their current descendants and labels every remaining leaf
`CONFLICTING SUCCESSORS`, excluding them from active instructions and
derived non-goals. Replacing only one branch leaves the conflict unresolved,
even if the replacement appears earlier in the file. Identical direct outcomes do not conflict;
IDs, dates and clients are ignored when comparing outcomes. Conflict entries
and superseded history are ordered by ID.

Resolve a conflict by adding a record that supersedes every remaining leaf:

```bash
python3 lmb_repo.py add --kind decision --title "Use files after review" \
  --supersedes "dec:20260101-aaaaaa, dec:20260101-bbbbbb"
```

Use the actual IDs from your file. The `supersedes` metadata field accepts
the same comma-separated format; a single ID still works. `add` validates
every target before writing.

Then commit `.lmb/memory.md` (and `AGENTS.md`) with your code change —
that commit is what carries the memory to the next tool.

## Try the example

```bash
python3 lmb_repo.py --project-dir example brief
python3 lmb_repo.py --project-dir example search "session cache"
```

## Optional MCP server

`lmb_repo_mcp.py` exposes `.lmb/memory.md` over stdio MCP. The adapter uses
FastMCP and the protocol tests use the 1.x client timeout API. Both changed
in MCP 2.x. The CLI in `lmb_repo.py` still needs only the standard library.

For a fresh setup, run these commands from the repository root with Python
3.12 or newer. Skip the first command if you already have a `.venv`.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install "mcp>=1.30,<2"
.venv/bin/python -m unittest discover -s repo-mode/tests -v
```

On Windows, use `py -3.12` and `.venv\Scripts\python.exe` in place of
`python3.12` and `.venv/bin/python`. The protocol tests start a temporary
server. Check that they run without skips.

To serve an initialized project from the same repository root:

```bash
.venv/bin/python repo-mode/lmb_repo_mcp.py --project-dir /path/to/project --client claude
```

Example MCP client config (synthetic path; use `--client codex` or `--client antigravity` for other clients):

```json
{
  "mcpServers": {
    "lmb-repo": {
      "command": "/path/to/local-memory-bridge/.venv/bin/python",
      "args": [
        "/path/to/local-memory-bridge/repo-mode/lmb_repo_mcp.py",
        "--project-dir", "/path/to/project",
        "--client", "claude"
      ]
    }
  }
}
```

Tools exposed (fixed to the startup `--project-dir`, no caller-chosen paths):

- `repo_memory_brief` — read-only session-start brief rendering Active decisions, Rejected (do not revive), Non-goals, Latest handoff, Recent notes, and Superseded sections via `MemoryFile.brief()`.
- `repo_memory_save` — appends a record to `.lmb/memory.md` via `MemoryFile.add_record()`. For `kind="decision"`, requires the merged-format fields (`options`, `rejected`, `non_goals`, `revisit_when`); for `kind="rejected"`, requires `revisit_when`. `supersedes` accepts one existing record ID or comma-separated IDs (matching the CLI `--supersedes` format, validating every target before writing) to resolve conflicting successors. Enforces the secret tripwire with no `--force` bypass.

MCP limitations:

- Requires `.lmb/memory.md` to be initialized first with `lmb_repo.py init` (explicit opt-in; MCP tools never silently create `.lmb/`).
- Refuses symlinked project directories, `.lmb` directories, and `.lmb/memory.md` files, and never writes outside the fixed startup directory.
- Same plaintext-in-git and append-only limits as the CLI; does not mirror into the encrypted vault.

## Tests

From `repo-mode/`, run the standard library tests (MCP tests skip when `mcp` is absent):

```bash
python3 -m unittest discover -s tests -v
```

For the full suite including stdio MCP and CLI interop, follow the
[optional MCP setup](#optional-mcp-server) from the repository root.

Covers init/overwrite refusal, add/parse roundtrip, append-only byte stability,
merged-format & revisit-when enforcement, secret tripwire (including metadata),
metadata/header injection and symlink refusal, active/superseded/rejected
partition, superseded labelling + superseder co-return, cache~caching relaxed
fallback, Arabic folding, brief sections, example fixture compatibility, and
live stdio MCP protocol roundtrips (including multi-ID `supersedes` conflict
resolution and atomic validation). Conflict tests cover both file orders,
partial and full resolution, independent groups, identical direct outcomes,
and ordinary replacement chains.

## Warning

`.lmb/memory.md` is **plaintext in git history**. Never put secrets,
credentials, personal data, or customer data in it — that belongs in the
encrypted vault. `add` refuses obvious credential patterns unless
`--force`. For a sensitive repo, `init --private` gitignores `.lmb/`
(memory then stays local and will not reach cloud environments).
