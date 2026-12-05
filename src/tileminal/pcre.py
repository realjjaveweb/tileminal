"""Counting matches with PCRE2, the engine the terminal searches with.

The terminal finds one match at a time and cannot count them, so the search bar counts them itself. Doing that
with the same engine means the count agrees with what the terminal selects, and PCRE2's work limits keep an
expression that backtracks without end from freezing the app (Python's ``re`` has no such limit).
"""

from __future__ import annotations

import ctypes
import time

PCRE2_CASELESS = 0x00000008
PCRE2_MULTILINE = 0x00000400
PCRE2_NO_START_OPTIMIZE = 0x00010000
PCRE2_UCP = 0x00020000
PCRE2_UTF = 0x00080000
PCRE2_NO_UTF_CHECK = 0x40000000
PCRE2_ERROR_NOMATCH = -1
# Match, depth and heap limit reached
LIMIT_ERRORS = (-47, -53, -63)
# Work allowed for one match attempt, and for counting all of them
MATCH_LIMIT = 1_000_000
TIME_LIMIT = 0.25

_size = ctypes.c_size_t
_pointer = ctypes.c_void_p


def _load() -> ctypes.CDLL | None:
    try:
        # The terminal library already loaded it, so this finds the same copy
        lib = ctypes.CDLL('libpcre2-8.so.0')
    except OSError:
        return None
    lib.pcre2_compile_8.restype = _pointer
    lib.pcre2_compile_8.argtypes = [
        ctypes.c_char_p,
        _size,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_int),
        ctypes.POINTER(_size),
        _pointer,
    ]
    lib.pcre2_code_free_8.argtypes = [_pointer]
    lib.pcre2_match_data_create_from_pattern_8.restype = _pointer
    lib.pcre2_match_data_create_from_pattern_8.argtypes = [_pointer, _pointer]
    lib.pcre2_match_data_free_8.argtypes = [_pointer]
    lib.pcre2_match_context_create_8.restype = _pointer
    lib.pcre2_match_context_create_8.argtypes = [_pointer]
    lib.pcre2_match_context_free_8.argtypes = [_pointer]
    lib.pcre2_set_match_limit_8.argtypes = [_pointer, ctypes.c_uint32]
    lib.pcre2_match_8.restype = ctypes.c_int
    lib.pcre2_match_8.argtypes = [_pointer, ctypes.c_char_p, _size, _size, ctypes.c_uint32, _pointer, _pointer]
    lib.pcre2_get_ovector_pointer_8.restype = ctypes.POINTER(_size)
    lib.pcre2_get_ovector_pointer_8.argtypes = [_pointer]
    return lib


_lib = _load()


class TooComplex(Exception):
    """The expression needs more work than the limits allow, usually because it backtracks without end."""


def find_all(pattern: str, text: str, ignore_case: bool) -> list[str] | None:
    """The text of every non-empty match, in order. None when there is no PCRE2 library or it rejects the
    expression. Raises ``TooComplex`` when counting needs more work than the limits allow."""
    if _lib is None:
        return None
    # Without the start-of-match shortcuts: they look ahead through the rest of the text on every call, which
    # makes counting many matches take quadratic time
    options = PCRE2_UTF | PCRE2_UCP | PCRE2_MULTILINE | PCRE2_NO_START_OPTIMIZE
    if ignore_case:
        options |= PCRE2_CASELESS
    error, offset = ctypes.c_int(), _size()
    encoded = pattern.encode()
    code = _lib.pcre2_compile_8(encoded, len(encoded), options, ctypes.byref(error), ctypes.byref(offset), None)
    if not code:
        return None
    data = _lib.pcre2_match_data_create_from_pattern_8(code, None)
    context = _lib.pcre2_match_context_create_8(None)
    try:
        _lib.pcre2_set_match_limit_8(context, MATCH_LIMIT)
        subject = text.encode()
        found: list[str] = []
        start, deadline = 0, time.monotonic() + TIME_LIMIT
        # The text is checked for valid UTF-8 once; checking it again for every match would make counting
        # slower the more matches there are
        check = 0
        while start <= len(subject):
            result = _lib.pcre2_match_8(code, subject, len(subject), start, check, data, context)
            check = PCRE2_NO_UTF_CHECK
            if result == PCRE2_ERROR_NOMATCH:
                break
            if result in LIMIT_ERRORS or time.monotonic() > deadline:
                raise TooComplex
            if result < 0:
                return None
            vector = _lib.pcre2_get_ovector_pointer_8(data)
            begin, end = vector[0], vector[1]
            if end > begin:
                found.append(subject[begin:end].decode(errors='replace'))
                start = end
            else:
                # An empty match: move on by one whole character
                start = end + 1
                while start < len(subject) and subject[start] & 0xC0 == 0x80:
                    start += 1
        return found
    finally:
        _lib.pcre2_match_context_free_8(context)
        _lib.pcre2_match_data_free_8(data)
        _lib.pcre2_code_free_8(code)
