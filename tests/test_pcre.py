import time

import pytest

from tileminal import pcre

pytestmark = pytest.mark.skipif(pcre._lib is None, reason='PCRE2 library not installed')


def test_finds_every_match_in_order() -> None:
    assert pcre.find_all(r'needle \d', 'needle 1\nhay\nNeedle 2\nneedle 3', True) == [
        'needle 1',
        'Needle 2',
        'needle 3',
    ]
    assert pcre.find_all(r'needle \d', 'needle 1\nNeedle 2', False) == ['needle 1']


def test_words_beyond_english() -> None:
    assert pcre.find_all(r'(?<!\w)(?:caf)(?!\w)', 'café caf čaj', True) == ['caf']


def test_empty_matches_are_skipped() -> None:
    assert pcre.find_all(r'x*', 'čxč', False) == ['x']


def test_invalid_expression() -> None:
    assert pcre.find_all('(', 'a', False) is None


def test_runaway_expression_gives_up_quickly() -> None:
    start = time.monotonic()
    with pytest.raises(pcre.TooComplex):
        pcre.find_all(r'(a|aa)+$', ('a' * 40 + '!\n') * 200, False)
    assert time.monotonic() - start < 1


def test_many_matches_are_all_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    # The time limit depends on the machine; this is about every match being found
    monkeypatch.setattr(pcre, 'TIME_LIMIT', 60)
    text = ('a b ' * 30 + '\n') * 5000
    assert len(pcre.find_all('a', text, True) or []) == 150_000
