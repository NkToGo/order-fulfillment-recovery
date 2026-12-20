"""Install the offline planner in a new folder or build a portable ZIP."""

import argparse
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
# Only named application files and published examples belong in a distribution.
FILES = {
    "recovery": (
        "__init__.py", "__main__.py", "agent.py", "decisions.py", "investigate.py",
        "investigation.py", "orders.py", "planner.py", "receipts.py",
    ),
    "cases/string-lights": ("README.md",),
    "docs": ("installation.md", "decisions.md", "investigation.md", "planner.md"),
    "scripts": ("__init__.py", "published.py", "verify_case.py"),
    "tests": ("test_planner.py",),
    "evaluation": ("__init__.py", "compare.py", "protocol.md", "results.md"),
    "evaluation/holdout": (
        "__init__.py", "__main__.py", "protocol.md", "results.md", "score.py",
    ),
    "": ("walkthrough.html", "run.py"),  # Write the launcher last.
}


def package() -> dict[Path, bytes]:
    """Read all inputs before creating a destination."""
    from scripts.published import published_inputs

    files = published_inputs()
    for folder, names in FILES.items():
        for name in names:
            relative = Path(folder) / name
            source = ROOT / relative
            if source.resolve(strict=True) != source or not source.is_file():
                raise ValueError(f"expected a regular file at {relative}")
            files[relative] = source.read_bytes()
    return files


def write_zip(target: Path, files: dict[Path, bytes]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "x") as archive:
        for relative, content in files.items():
            # Use fixed metadata, independent of the build machine and file times.
            entry = zipfile.ZipInfo(f"dispatch/{relative.as_posix()}")
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content)


def main() -> None:
    sys.dont_write_bytecode = True
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("destination", type=Path, help="new application folder or ZIP file")
    parser.add_argument("--zip", action="store_true", help="create a ZIP containing dispatch/")
    args = parser.parse_args()
    target = args.destination
    try:
        files = package()
        if args.zip:
            write_zip(target, files)
            print(f"Created {target}. Extract into an empty folder and run "
                  "python dispatch/run.py demo.")
        else:
            target.mkdir(parents=True, exist_ok=False)
            for relative, content in files.items():
                path = target / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as output:
                    output.write(content)
            print(f'Installed. Try python "{target / "run.py"}" demo')
    except FileExistsError:
        parser.exit(1, f"Choose a new destination. A path already exists at {target}.\n")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Installation failed: {exc}\n")


if __name__ == "__main__":
    main()
