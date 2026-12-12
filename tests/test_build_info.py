import json
from pathlib import Path

from tileminal import build_info

ROOT = Path(__file__).resolve().parent.parent


def test_a_ci_build_shows_its_run_and_commit(tmp_path: Path) -> None:
    path = tmp_path / 'build.json'
    path.write_text(json.dumps({'run': '57', 'commit': 'a779662b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6f'}))
    assert build_info.build(path) == 'build 57 (a779662)'


def test_nothing_shown_without_a_ci_build(tmp_path: Path) -> None:
    assert build_info.build(tmp_path / 'build.json') == ''


def test_a_broken_build_file_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / 'build.json'
    for content in ('not json', '[]', '{"run": "57"}', '{"run": "", "commit": ""}'):
        path.write_text(content)
        assert build_info.build(path) == ''


def test_the_build_file_is_never_committed() -> None:
    gitignore = (ROOT / '.gitignore').read_text().splitlines()
    assert str(build_info.BUILD_FILE.relative_to(ROOT)) in gitignore
