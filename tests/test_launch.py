import shutil
import subprocess
from pathlib import Path

import pytest

from tileminal.launch import run_then_shell

TRICKY = ['printf', '%s|', 'arg with spaces', '$HOME', "it's", '"quoted"', '*', '--flag']


def run(argv: list[str], cwd: Path) -> str:
    # No terminal and an empty input: the interactive shell that takes over afterwards ends at once
    result = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    return result.stdout


def test_the_command_gets_its_arguments_exactly_as_given(tmp_path: Path) -> None:
    (tmp_path / 'file').touch()
    assert run(run_then_shell('/bin/sh', TRICKY), tmp_path) == "arg with spaces|$HOME|it's|\"quoted\"|*|--flag|"


def test_the_shell_takes_over_when_the_command_ends(tmp_path: Path) -> None:
    shell = tmp_path / 'my shell'
    shell.write_text('#!/bin/sh\necho shell took over\n')
    shell.chmod(0o755)
    argv = run_then_shell(str(shell), ['echo', 'command ran'])
    # An unknown shell name: the command runs with sh, then the shell replaces it
    assert argv[0] == '/bin/sh'
    assert run(argv, tmp_path) == 'command ran\nshell took over\n'


def test_the_shell_takes_over_even_when_the_command_fails(tmp_path: Path) -> None:
    shell = tmp_path / 'bash'
    shell.write_text('#!/bin/sh\necho shell took over\n')
    shell.chmod(0o755)
    assert run(run_then_shell(str(shell), ['false']), tmp_path).endswith('shell took over\n')


def test_posix_shells_run_the_command_interactively() -> None:
    argv = run_then_shell('/usr/bin/zsh', ['htop'])
    assert argv[:3] == ['/usr/bin/zsh', '-i', '-c']
    assert argv[-1] == 'htop'


@pytest.mark.skipif(not shutil.which('fish'), reason='needs fish')
def test_fish(tmp_path: Path) -> None:
    fish = shutil.which('fish')
    assert fish
    output = run(run_then_shell(fish, ['printf', '%s|', 'arg with spaces', '$HOME']), tmp_path)
    assert output.startswith('arg with spaces|$HOME|')
