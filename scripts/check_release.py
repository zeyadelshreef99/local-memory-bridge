"""Check the two built archives and hash the exact files intended for release."""

import argparse
from email.parser import Parser
import hashlib
from pathlib import Path
import sys
import tarfile
import tomllib
import zipfile

PROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    wheels = list(args.directory.glob("*.whl"))
    sources = list(args.directory.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sources) != 1:
        raise SystemExit("Expected exactly one wheel and one source distribution")
    version = tomllib.loads(PROJECT.read_text(encoding="utf-8"))["project"]["version"]
    with zipfile.ZipFile(wheels[0]) as archive:
        names = archive.namelist()
        metadata_name = next(name for name in names if name.endswith(".dist-info/METADATA"))
        metadata = Parser().parsestr(archive.read(metadata_name).decode("utf-8"))
        if metadata["License-Expression"] != "MIT" or metadata["Version"] != version:
            raise SystemExit("Unexpected package license or version")
        if "local_memory_bridge/demo.py" not in names:
            raise SystemExit("Demo is missing from wheel")
        if not any(name.endswith(".dist-info/licenses/LICENSE") for name in names):
            raise SystemExit("MIT license file is missing from wheel")
    with tarfile.open(sources[0], "r:gz") as archive:
        source_names = archive.getnames()
    required_source_files = ("tests/mcp_fixture.py", "scripts/bootstrap.py", "docs/WINDOWS_TRIAL.md")
    if any(
        not any(name.endswith("/" + required) for name in source_names) for required in required_source_files
    ):
        raise SystemExit("Source distribution is missing a test fixture or first-use file")
    for name in [*names, *source_names]:
        parts = Path(name).parts
        if Path(name).is_absolute() or ".." in parts or any(p in {"private", ".venv", ".git"} for p in parts):
            raise SystemExit("Unexpected private or unsafe archive path")
        if name.endswith((".db", ".key", ".backup", ".lmb", ".jsonl", ".jsonl.zst")):
            raise SystemExit("Unexpected runtime data in archive")
    artifacts = sorted([wheels[0], sources[0]])
    lines = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}" for path in artifacts]
    (args.directory / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    print(f"Archive metadata verified; hashes written for {len(artifacts)} assets")
    print(f"Validation runtime: Python {sys.version.split()[0]}")


if __name__ == "__main__":
    main()
