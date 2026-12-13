from tileminal.quick_buttons import QuickButton, parse, resolve, to_config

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
