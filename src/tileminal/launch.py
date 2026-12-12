"""Running a command given on the command line (``tileminal -- CMD ARGS``) in a new pane.

The command runs inside the user's interactive shell, so it sees the same environment as one typed at
the prompt, and the shell takes over the pane when the command ends. Ctrl+C stops only the command.
"""

from __future__ import annotations

import os
import shlex

# Shells that take "sh -c SCRIPT NAME ARGS..." and expand "$@" to ARGS
POSIX_SHELLS = frozenset({'sh', 'bash', 'zsh', 'dash', 'ksh', 'mksh', 'ash', 'yash'})
# What the shells see as their own name ($0) while running the command
NAME = 'tileminal'


def run_then_shell(shell: str, command: list[str]) -> list[str]:
    """The argv that runs ``command`` and then leaves an interactive ``shell`` in the pane."""
    then = 'exec ' + shlex.quote(shell)
    name = os.path.basename(shell)
    if name == 'fish':
        # fish puts the arguments after -c SCRIPT into $argv and can run a variable as a command
        return [shell, '-i', '-c', f'$argv; {then}', *command]
    # The trap keeps the shell alive when Ctrl+C stops the command; exec resets it for the next shell
    script = f'trap : INT; "$@"; {then}'
    if name in POSIX_SHELLS:
        return [shell, '-i', '-c', script, NAME, *command]
    # A shell with its own syntax (e.g. nushell): run the command with sh, then hand over to that shell
    return ['/bin/sh', '-c', script, NAME, *command]
