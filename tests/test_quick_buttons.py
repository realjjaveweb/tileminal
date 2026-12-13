from pathlib import Path

from tileminal.quick_buttons import (
    QuickButton,
    is_ready,
    load_draft,
    parse,
    parse_draft,
    resolve,
    save_draft,
    to_config,
)

CONTINUE = QuickButton(icon='▶️', text='continue', enter=True)
REVIEW = QuickButton(icon='🔍', text='review the diff', label='Review')


def test_round_trip_through_the_config() -> None:
    assert parse(to_config([CONTINUE, REVIEW])) == [CONTINUE, REVIEW]


def test_unusable_entries_are_skipped() -> None:
    value = [
        'not a button',
        {'icon': '🙂'},  # nothing to send
        {'text': 'no icon, no label'},
        {'icon': '  ', 'label': ' ', 'text': 'blank'},
        {'icon': '✅', 'text': 'ok', 'enter': 'yes'},  # only true presses Enter
        {'label': 'Label only', 'text': 'fine'},
    ]
    assert parse(value) == [QuickButton(icon='✅', text='ok'), QuickButton(icon='', text='fine', label='Label only')]
    assert parse(None) == parse({'icon': '✅'}) == []


def test_multi_line_text_is_kept() -> None:
    assert parse([{'icon': '📝', 'text': 'first\nsecond\n'}])[0].text == 'first\nsecond\n'


def test_every_terminal_gets_the_defaults() -> None:
    assert resolve([CONTINUE]) == resolve([CONTINUE], {}) == [CONTINUE]


def test_an_override_extends_or_replaces_the_defaults() -> None:
    own = {'buttons': to_config([REVIEW])}
    assert resolve([CONTINUE], {'mode': 'extend', **own}) == [CONTINUE, REVIEW]
    assert resolve([CONTINUE], own) == [CONTINUE, REVIEW]
    assert resolve([CONTINUE], {'mode': 'replace', **own}) == [REVIEW]


def test_tooltip_shows_the_text_and_enter() -> None:
    assert CONTINUE.tooltip() == 'continue ⏎'
    assert REVIEW.tooltip() == 'review the diff'
    assert QuickButton(icon='x', text='a' * 400).tooltip(limit=10) == 'a' * 9 + '…'


def test_drafts_keep_unfinished_buttons(tmp_path: Path) -> None:
    path = tmp_path / 'draft.json'
    emoji_only = QuickButton(icon='🧪', text='')
    save_draft(path, [CONTINUE, emoji_only, QuickButton(icon='', text='')], published=[CONTINUE])
    assert load_draft(path, published=[CONTINUE]) == [CONTINUE, emoji_only]


def test_no_draft_when_nothing_changed(tmp_path: Path) -> None:
    path = tmp_path / 'draft.json'
    save_draft(path, [CONTINUE, REVIEW], published=[CONTINUE])
    assert path.exists()
    save_draft(path, [CONTINUE], published=[CONTINUE])
    assert not path.exists()
    assert load_draft(path, published=[CONTINUE]) is None


def test_a_draft_of_older_buttons_gives_way(tmp_path: Path) -> None:
    # The config file was edited by hand after the draft was started: the edit wins
    path = tmp_path / 'draft.json'
    save_draft(path, [CONTINUE, REVIEW], published=[CONTINUE])
    assert load_draft(path, published=[REVIEW]) is None
    assert not path.exists()


def test_a_broken_draft_is_dropped(tmp_path: Path) -> None:
    path = tmp_path / 'draft.json'
    path.write_text('{')
    assert load_draft(path, published=[]) is None
    assert not path.exists()


def test_ready_buttons() -> None:
    assert is_ready(CONTINUE) and is_ready(REVIEW)
    assert not is_ready(QuickButton(icon='🧪', text=''))
    assert not is_ready(QuickButton(icon='', text='no face'))
    assert parse_draft([{'icon': '🧪'}, {'text': 'x', 'enter': 1}, {}, 'junk']) == [
        QuickButton(icon='🧪', text=''),
        QuickButton(icon='', text='x'),
    ]
