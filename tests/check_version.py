"""Check that every version number agrees, and matches the tag if one is given.

Run with:  python tests/check_version.py [v1.2.3]
"""

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


versions = {
    "pyproject.toml": tomllib.loads(read("pyproject.toml"))["project"]["version"],
    "gui_app.py": re.search(r'^APP_VERSION = "(.+?)"', read("gui_app.py"), re.M).group(1),
    "manifest.json": json.loads(read("src/chrome-extension/manifest.json"))["version"],
}
if len(sys.argv) > 1:
    versions["tag"] = sys.argv[1].removeprefix("v")

print(versions)
if len(set(versions.values())) != 1:
    sys.exit("Version numbers do not match.")
