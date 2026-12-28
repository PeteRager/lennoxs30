# ruff: noqa: INP001 - standalone CI helper, not an importable package
"""Print the pytest-homeassistant .0 releases to test as a JSON list.

The floor is the "homeassistant" key in hacs.json. Every published YYYY.M.0 release of
pytest-homeassistant at or above the floor is included, up to the latest release.
"""

import json
from pathlib import Path
import re
import sys
import urllib.request

RELEASE_PATTERN = re.compile(r"\d{4}\.\d{1,2}\.0")
PYPI_URL = "https://pypi.org/pypi/pytest-homeassistant/json"


def parse(version: str) -> tuple[int, ...]:
    """Convert a dotted version string into a tuple of ints for ordering."""
    return tuple(int(part) for part in version.split("."))


def main() -> None:
    """Write the JSON list of matching versions to stdout."""
    floor = json.loads(Path("hacs.json").read_text(encoding="utf-8"))["homeassistant"]
    with urllib.request.urlopen(PYPI_URL, timeout=30) as response:
        releases = json.load(response)["releases"]

    versions = sorted(
        (
            version
            for version, files in releases.items()
            if RELEASE_PATTERN.fullmatch(version) and files and not all(file["yanked"] for file in files) and parse(version) >= parse(floor)
        ),
        key=parse,
    )
    if floor not in versions:
        sys.stderr.write(f"Warning: no pytest-homeassistant .0 release for the hacs.json floor {floor}\n")
    if not versions:
        sys.exit(f"No pytest-homeassistant .0 releases at or above {floor}")
    sys.stdout.write(json.dumps(versions) + "\n")


if __name__ == "__main__":
    main()
