import json
from pathlib import Path

from tileminal import about


def test_a_ci_build_shows_its_run_and_commit(tmp_path: Path) -> None:
    path = tmp_path / 'build.json'
    path.write_text(json.dumps({'run': '57', 'commit': 'a779662b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f'}))
    assert about.build(path) == 'build 57 (a779662)'


def test_nothing_shown_without_a_ci_build(tmp_path: Path) -> None:
    assert about.build(tmp_path / 'build.json') == ''


def test_a_broken_build_file_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / 'build.json'
    for content in ('not json', '[]', '{"run": "57"}', '{"run": "", "commit": ""}'):
        path.write_text(content)
        assert about.build(path) == ''


def test_the_build_file_is_never_committed() -> None:
    gitignore = (about.SOURCE / '.gitignore').read_text().splitlines()
    assert str(about.BUILD_FILE.relative_to(about.SOURCE)) in gitignore
