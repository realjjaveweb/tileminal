from tileminal.dropping import dropped_text, uri_to_path


def test_file_uris_become_local_paths() -> None:
    assert uri_to_path('file:///home/me/a%20b.png') == '/home/me/a b.png'
    assert uri_to_path('file://localhost/tmp/x') == '/tmp/x'


def test_other_uris_stay_as_they_are() -> None:
    assert uri_to_path('https://example.com/a.png') == 'https://example.com/a.png'
    assert uri_to_path('file://otherhost/x') == 'file://otherhost/x'


def test_dropped_files_are_quoted_and_followed_by_a_space() -> None:
    assert dropped_text(['file:///tmp/plain.png']) == '/tmp/plain.png '
    assert dropped_text(['file:///tmp/a%20b.png', 'file:///tmp/it%27s.txt']) == "'/tmp/a b.png' '/tmp/it'\"'\"'s.txt' "


def test_nothing_dropped_types_nothing() -> None:
    assert dropped_text([]) == ''
    assert dropped_text(['']) == ''
