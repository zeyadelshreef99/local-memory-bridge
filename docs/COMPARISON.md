# Choosing where to keep project memory

Suppose one assistant records a decision and another needs it tomorrow.
How will the second assistant find it?

- **A Markdown file** works when everyone knows which file to open and you want to review edits as ordinary text.
- **[Local Memory Bridge](../README.md#how-it-works)** fits a Windows project where several MCP clients need to save and look up decisions by their words.
- **[Mem0][mem-search]** fits an app that should extract facts from messages and retrieve them even when the wording changes.
- **[Letta Code][letta-dream]** fits a persistent agent that should maintain its own working notes across conversations.

## Saving and finding a decision

| Option | Who writes? | How do you find it? | How is it shared? |
| --- | --- | --- | --- |
| Plain Markdown | You or a tool edits the file. | Read it or use your editor's text search. | Give each client access to the same file or sync copies yourself. |
| [Local Memory Bridge](../README.md#privacy-and-limits) | A client explicitly saves a record. History import is a separate step. | Normalized whole-word AND search, then a marked fallback. No semantic matching. | [Clients](../README.md#which-clients) use the same vault and project scope. |
| Mem0 | Mem0 [extracts facts][mem-search] by default when your app adds messages. Use `infer=False` for raw input. | [Semantic and keyword retrieval][mem-search]. | [Integrations][mem-platform] need access to the same store and matching scope, such as a user ID. |
| Letta Code | The agent edits files. Optional [dreaming][letta-dream] reviews conversations for lessons. | [MemFS][letta-files] uses file search by default. Semantic search requires an optional mod and QMD. | [Cloud clients][letta-repo] can resume the same agent. Separate cloud agents can share a [memory repository][letta-files]. |

For example, save only **We dropped redis caching** in a fresh Local Memory Bridge project.
Searching for `redis caching` matches both words. Searching for `redis sessions caching`
finds no record containing all three, so the [search tool](../tests/test_server.py#L96-L111)
returns the same note with `match: "relaxed"`, `matched_terms: 2` and `query_terms: 3`.
That result says nothing about sessions. A strict hit suppresses the fallback.

## Storage and deployment

| Option | Location and credentials | Encryption at rest | Release and license |
| --- | --- | --- | --- |
| Plain Markdown | A local file needs no service or API key. | Plaintext unless you add protection such as disk encryption. | No software release or license implied by the format. |
| Local Memory Bridge | Local vault. No model key or hosted service required. Windows is the [supported production platform](../README.md#how-it-works). | [Encrypted records](../README.md#privacy-and-limits). Windows DPAPI protects the vault key. [Non-Windows use](../README.md#running-on-linux--in-a-container-explicit-opt-in) requires a self-managed key. | [Alpha](../pyproject.toml), [MIT](../LICENSE). |
| Mem0 | [Managed API with a key][mem-platform] or [self-hosted server or library][mem-deploy]. The [default embedding model][mem-repo] uses OpenAI. | [Mem0 reports encryption at rest][mem-security] for its cloud service. Self-hosted defaults not verified. | [TypeScript SDK 3.3.1][mem-release]. [Open-source code][mem-repo] under Apache-2.0. |
| Letta Code | Sign in for [Cloud][letta-repo]. The [local runtime][letta-local] needs no Letta account and can use a local model or provider credentials. | Not verified for agent memory in either deployment. | [Pre-1.0 (0.34.125)][letta-release]. [Code][letta-repo] under Apache-2.0. |

**Local storage and local inference are separate choices.** A [hosted assistant](../README.md#privacy-and-limits)
may send retrieved snippets to its provider. Check where the model runs before sharing a note.

Sources linked above were checked on 27 December 2026. Release examples describe the
open-source packages. Check hosted service terms separately.
“Not verified” means the cited materials did not establish a guarantee.

[mem-deploy]: https://docs.mem0.ai/open-source/overview
[mem-platform]: https://docs.mem0.ai/platform/quickstart
[mem-search]: https://docs.mem0.ai/core-concepts/how-it-works
[mem-security]: https://mem0.ai/library/ai-agent-security/ai-memory-security-best-practices
[mem-repo]: https://github.com/mem0ai/mem0
[mem-release]: https://github.com/mem0ai/mem0/releases/tag/ts-v3.3.1
[letta-repo]: https://github.com/letta-ai/letta-code
[letta-release]: https://github.com/letta-ai/letta-code/releases/tag/v0.34.125
[letta-local]: https://docs.letta.com/self-hosting
[letta-files]: https://docs.letta.com/concepts/memfs
[letta-dream]: https://docs.letta.com/configuration/memory
