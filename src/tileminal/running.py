"""Which program, other than the shell, is running in a terminal: closing it would stop that program."""

from __future__ import annotations

import os


def foreground_program(pty_fd: int, shell_pid: int) -> str | None:
    """The name of the program in the foreground of a terminal, or None when only the shell is there."""
    try:
        group = os.tcgetpgrp(pty_fd)
    except OSError:
        return None
    if group <= 0 or group == shell_pid:
        return None
    return program_name(group)


def program_name(pid: int) -> str:
    """A short name for a process, e.g. "claude" or "npm": its command, or its process name."""
    try:
        with open(f'/proc/{pid}/cmdline', 'rb') as file:
            args = [arg.decode(errors='replace') for arg in file.read().split(b'\0') if arg]
    except OSError:
        args = []
    # Scripts started by an interpreter, e.g. "node /usr/bin/npm": the script is the program
    interpreters = ('node', 'python', 'python3', 'ruby', 'perl', 'bash', 'sh')
    if len(args) > 1 and os.path.basename(args[0]) in interpreters and not args[1].startswith('-'):
        return os.path.basename(args[1])
    if args:
        return os.path.basename(args[0])
    try:
        with open(f'/proc/{pid}/comm', encoding='utf-8', errors='replace') as file:
            return file.read().strip() or str(pid)
    except OSError:
        return str(pid)


def describe(programs: list[str]) -> str:
    """Programs for a sentence, each once, in order: "claude", "claude, npm"."""
    return ', '.join(dict.fromkeys(programs))
