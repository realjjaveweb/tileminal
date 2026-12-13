import os
import pty
import subprocess
import sys
import time

from tileminal.running import describe, foreground_program, program_name


def test_program_names() -> None:
    sleeper = subprocess.Popen(['sleep', '30'])
    try:
        assert program_name(sleeper.pid) == 'sleep'
    finally:
        sleeper.kill()
        sleeper.wait()
    # A script run by an interpreter is named after the script
    script = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
    try:
        assert program_name(script.pid) == os.path.basename(sys.executable)
    finally:
        script.kill()
        script.wait()


def test_described_once_each_in_order() -> None:
    assert describe(['claude']) == 'claude'
    assert describe(['claude', 'npm', 'claude']) == 'claude, npm'


def test_nothing_runs_without_a_terminal() -> None:
    assert foreground_program(-1, os.getpid()) is None


def test_the_foreground_program_of_a_terminal() -> None:
    # A shell in its own terminal: idle at first, then running sleep in the foreground
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp('sh', ['sh', '-i'])
    try:
        deadline = time.monotonic() + 5
        while foreground_program(fd, pid) is not None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert foreground_program(fd, pid) is None
        os.write(fd, b'sleep 30\n')
        while foreground_program(fd, pid) is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert foreground_program(fd, pid) == 'sleep'
    finally:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
        os.close(fd)
