# Distribution and registry checklist

## GitHub prerelease

The first public release is `v0.1.0rc1`, marked as a prerelease. Publish only tested build artifacts: wheel, source distribution, and a SHA-256 manifest. The GitHub-generated source archives include tracked project files only. Do not attach a vault, history file, key, configuration backup, local environment or private evidence.

Build from the release commit:

```powershell
python scripts/run.py test
python scripts/run.py ruff check src tests scripts
python scripts/run.py ruff format --check src tests scripts
python scripts/run.py build
```

Install the resulting wheel into a fresh environment outside the source tree and run `python -m local_memory_bridge.demo` on Windows before uploading. Confirm that the version matches `pyproject.toml`, the MIT license in wheel metadata, and successful temporary-vault cleanup. Hash the exact assets that are uploaded.

## PyPI: account setup is still required

No PyPI publication is claimed by adding package metadata or a GitHub release. The package must be uploaded by an authorized PyPI owner. Do not put a PyPI token in an issue, repository file or chat transcript.

Preferred next step: the owner creates a PyPI account with two-factor authentication, then configures a pending GitHub Actions Trusted Publisher for a new project. A publishing workflow should be reviewed and added after those settings are known; no automatic PyPI-upload workflow is enabled in this prerelease.

Intended values, subject to package-name availability and the owner's confirmation on PyPI:

- Project: `local-memory-bridge`
- GitHub owner: `zeyadelshreef99`
- Repository: `local-memory-bridge`
- Workflow filename to configure and then implement: `publish-pypi.yml`
- Recommended GitHub environment: `pypi`

References: [Creating a PyPI project with a Trusted Publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/), [Publishing packages](https://packaging.python.org/en/latest/tutorials/packaging-projects/#uploading-the-distribution-archives).

## Official MCP Registry: after package publication

The Registry stores metadata and expects the local server package to be available from a supported public registry, such as PyPI. A GitHub checkout alone does not publish this local server in the official Registry.

The README includes the ownership marker for the intended namespace:

```text
mcp-name: io.github.zeyadelshreef99/local-memory-bridge
```

After the PyPI upload, generate and validate `server.json` with the official publisher CLI. Verify the namespace, exact published package version, and execution of the `lmb` console command with `--project shared serve --client claude`. A plain `uvx local-memory-bridge` is not assumed to work: the package's console command is named `lmb`.

Authenticate the publisher with the owning GitHub account, publish, and read the resulting Registry entry back before adding any "official registry" badge or installation link. Keep the vault local; a public remote endpoint is not needed for this project.

References: [Registry quickstart](https://modelcontextprotocol.io/registry/quickstart), [PyPI verification](https://modelcontextprotocol.io/registry/package-types#pypi-packages).
