"""What dropping files on a terminal types: their paths, quoted for the shell, as other terminals do."""

from __future__ import annotations

import shlex
from urllib.parse import unquote, urlsplit


def uri_to_path(uri: str) -> str:
    """The local path of a ``file://`` URI; any other URI stays as it is."""
    parts = urlsplit(uri)
    if parts.scheme == 'file' and parts.netloc in ('', 'localhost'):
        return unquote(parts.path)
    return uri


def dropped_text(uris: list[str]) -> str:
    """The text pasted for dropped files, e.g. ``'/home/me/a b.png' ``: each path quoted, each followed by a
    space, so several files can be dropped in a row and the command line goes on after them."""
    return ''.join(shlex.quote(uri_to_path(uri)) + ' ' for uri in uris if uri)
