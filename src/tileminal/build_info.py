"""Which CI build a copy of the app comes from; kept free of GTK so it can be tested without it."""

from __future__ import annotations

import json
from pathlib import Path

# Written by the CI snap build (never committed): the GitHub Actions run number and the commit it built
BUILD_FILE = Path(__file__).with_name('build.json')


def build(path: Path = BUILD_FILE) -> str:
    """The CI build this copy comes from, e.g. "build 57 (a779662)"; empty for anything not built by CI."""
    try:
        data = json.loads(path.read_text())
        run, commit = str(data['run']), str(data['commit'])
    except (OSError, ValueError, KeyError, TypeError):
        return ''
    return f'build {run} ({commit[:7]})' if run and commit else ''
