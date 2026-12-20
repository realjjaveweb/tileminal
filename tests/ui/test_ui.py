"""Tileminal itself, run on a headless GTK display (Broadway).

Each test starts the app once or several times with scenarios from driver.py, sharing one state
folder between the runs, the way a user would close and reopen it.

Tests run in parallel (``-n auto``) and never touch each other or the user's own setup: every test
has its own home, config, state, data and cache folders and a plain bash, every app start gets its
own D-Bus session, and every test its own display.
"""

from __future__ import annotations

import contextlib
import json
import os
import select
import shutil
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tileminal import __version__

DRIVER = Path(__file__).with_name('driver.py')

pytestmark = pytest.mark.skipif(
    not (shutil.which('broadwayd') and shutil.which('dbus-run-session')),
    reason='needs broadwayd (libgtk-3-bin) and dbus-run-session (dbus)',
)


# Each parallel worker (gw0, gw1, ...) takes display numbers from its own block, so two workers never try
# the same one at the same time
DISPLAYS_PER_WORKER = 4
FIRST_DISPLAY = 40


def display_in_use(number: int) -> bool:
    """Whether a display server answers on ``number``. A new server would take the number over
    instead of failing, so this has to be checked before starting one."""
    runtime = os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}'
    path = Path(runtime) / f'broadway{number + 1}.socket'
    if not path.exists():
        return False
    with contextlib.closing(socket.socket(socket.AF_UNIX)) as connection:
        try:
            connection.connect(str(path))
        except OSError:
            return False  # left over from a server that is gone
    return True


def start_display() -> tuple[subprocess.Popen[str], str]:
    """A headless display on a free number; returns once it accepts connections."""
    worker = int(os.environ.get('PYTEST_XDIST_WORKER', 'gw0').removeprefix('gw') or 0)
    first = FIRST_DISPLAY + worker * DISPLAYS_PER_WORKER
    for number in range(first, first + DISPLAYS_PER_WORKER):
        if display_in_use(number):
            continue
        server = subprocess.Popen(
            ['broadwayd', f':{number}'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        assert server.stdout is not None
        # It prints "Listening on ..." once it is ready, or exits when it can't start (e.g. a port in use)
        ready, _, _ = select.select([server.stdout], [], [], 10)
        if ready and server.stdout.readline().startswith('Listening on'):
            return server, str(number)
        server.kill()
        server.wait()
    raise RuntimeError(f'no free Broadway display number between {first} and {first + DISPLAYS_PER_WORKER - 1}')


# One per test: the display server can crash when an app quits while it is still drawing a lot of terminal
# output, and that must not take the next test down with it
@pytest.fixture
def display() -> Iterator[str]:
    server, number = start_display()
    yield number
    server.terminate()
    server.wait()


@pytest.fixture
def run(display: str, tmp_path: Path) -> Any:
    """Run a scenario; returns its RESULT lines merged into one dict."""

    def run_scenario(name: str, *arguments: str) -> dict[str, Any]:
        home = tmp_path / 'home'
        home.mkdir(exist_ok=True)
        environment = dict(
            os.environ,
            GDK_BACKEND='broadway',
            BROADWAY_DISPLAY=f':{display}',
            # The shells in the test terminals must not read the user's shell setup or write to their history
            HOME=str(home),
            SHELL='/bin/bash',
            XDG_CONFIG_HOME=str(tmp_path / 'config'),
            XDG_STATE_HOME=str(tmp_path / 'state'),
            XDG_DATA_HOME=str(tmp_path / 'data'),
            XDG_CACHE_HOME=str(tmp_path / 'cache'),
        )
        result = subprocess.run(
            ['dbus-run-session', '--', sys.executable, str(DRIVER), name, *arguments],
            env=environment,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert 'Traceback' not in result.stderr, result.stderr
        values: dict[str, Any] = {}
        for line in result.stdout.splitlines():
            if line.startswith('RESULT '):
                values.update(json.loads(line[len('RESULT ') :]))
        assert 'error' not in values, f'{name}: {values["error"]}'
        # An app that ends before its scenario starts reports nothing; show how it ended instead
        assert values, f'{name}: no result, exit code {result.returncode}\n{result.stderr[-3000:]}'
        return values

    return run_scenario


def test_layout_and_directories_survive_a_logout(run: Any) -> None:
    saved = run('restore_save')
    restored = run('restore_load')
    assert restored['layouts'] == saved['layouts']
    assert restored['directories'] == saved['directories']
    assert '/tmp' in restored['directories']
    assert saved['layouts'][0][0][1] == 0.3
    # A shell that exits closes its pane
    assert len(json.dumps(restored['after_exit'])) < len(json.dumps(restored['layouts']))


def test_closing_rules(run: Any) -> None:
    closed_pane = run('close_pane_then_window')
    assert closed_pane['closed'] == ['pane']
    # Closing the last window with a split keeps it for the next start
    assert run('report_state')['layouts'] == closed_pane['layouts']
    # A last window with a single plain terminal starts fresh; it is in the closed list
    run('close_plain_window')
    fresh = run('report_state')
    assert len(fresh['layouts']) == 1
    assert isinstance(fresh['layouts'][0][0], str)
    assert fresh['closed'][0] == 'window'


def test_reopen_closed_tab(run: Any) -> None:
    result = run('reopen')
    assert result['closed'] == []
    assert len(result['after_close'][0]) == len(result['before'][0]) - 1
    assert result['after_reopen'] == result['before']


def test_quit_all_keeps_every_window(run: Any) -> None:
    quit_result = run('quit_all')
    assert run('report_state') == {'layouts': quit_result['layouts'], 'closed': []}


def test_dock_quit_keeps_every_window(run: Any) -> None:
    quit_result = run('dock_quit')
    assert len(quit_result['layouts']) == 3
    assert run('report_state') == {'layouts': quit_result['layouts'], 'closed': []}


def test_dragging_panes(run: Any) -> None:
    result = run('drag_panes')
    start: list[Any] = result['start'][0][0]
    left, (top_right, bottom_right) = start[2], start[3][2:]
    assert result['start'][0][0] == [0, 0.5, left, [1, 0.5, top_right, bottom_right]]
    assert result['swapped'][0][0] == [0, 0.5, left, [1, 0.5, bottom_right, top_right]]
    assert result['side_by_side'][0][0] == [0, 0.5, left, [0, 0.5, top_right, bottom_right]]
    # Taking the left pane out leaves the right column; it then goes below the top right pane
    assert result['below'][0][0] == [0, 0.5, [1, 0.5, top_right, left], bottom_right]
    assert result['title_click_focuses'] is True


def test_moving_a_terminal_to_another_tab(run: Any) -> None:
    result = run('move_pane_to_tab')
    assert result['offered']
    # Next to the other tab's terminal, on the right, with its shell still running; that tab is shown
    assert result['counts'] == [1, 2]
    assert result['order'] and result['same_shell']
    assert result['shown'] == [True, True]
    # Moving the last terminal of a tab closes the tab, without putting it in Recently Closed
    assert result['last_moved'] == [True, True]
    assert result['single_tab_offers'] == []
    assert result['shells'] == [True, True, True]
    assert result['closed'] == []


def test_moving_a_tab_into_another_tab(run: Any) -> None:
    result = run('move_tab_to_tab')
    assert result['offered']
    # A single terminal moves without asking
    assert result['single_asked'] is None
    assert result['single_moved'] == [True, [2, 2]]
    # Several are moved only once agreed
    assert result['several_asked'] == {
        'text': 'Move all 2 terminals to “Target”?',
        'detail': 'They keep running there, and this tab closes.',
    }
    assert result['cancelled'] == [True, [2, 2]]
    assert result['agreed']
    assert result['several_moved'] == [True, [4], True]
    assert result['same_shells']
    # Each moved tab goes to the right of the whole layout, keeping its own splits and their ratios
    (tab,) = result['layouts'][0]
    assert tab[:2] == [0, 0.5]
    assert tab[2][:2] == [0, 0.5] and isinstance(tab[2][2], str) and isinstance(tab[2][3], str)
    assert tab[3][:2] == [0, 0.45] and isinstance(tab[3][2], str) and isinstance(tab[3][3], str)


def test_dragging_a_terminal_onto_another_tab(run: Any) -> None:
    result = run('drag_pane_to_tab')
    # Its own tab's label is not a target
    assert result['own_tab_highlight'] == [False, False]
    assert result['own_tab_unchanged']
    # Over another tab's label, that label lights up; dropped there, the terminal moves with its shell
    assert result['highlight'] == [False, True]
    assert result['after'] == [False, False]
    assert result['counts'] == [1, 2]
    assert result['moved'] == [True, True, True]
    assert result['left_stays']


def test_shortcuts(run: Any) -> None:
    result = run('shortcuts')
    assert result['split'] == [True, True, [3]]
    assert result['alt_left_moves'] is True
    assert result['new_tab'] == [True, [3, 1]]
    assert result['previous_tab'] == [True, 0]
    assert result['close'] == [True, [2, 1]]
    assert result['zoom'] == 1.1
    assert result['zoom_reset'] == 1.0
    assert result['typing_passes_through'] is False


def test_search_in_terminal(run: Any) -> None:
    result = run('search')
    assert result['opens'] == [True, True]
    assert result['header_button'] == [True, False, True]
    # A second click closes it again
    assert result['header_button_again'] is False
    assert result['pane_button'] == [False, True]
    assert result['menu'] == [True, True]
    assert result['own_close_button'] is False
    assert result['context_menu'] is True
    assert result['dialog_modal'] == [True, True]
    assert result['ctrl_g'] == [False, True]
    assert result['newest'] == 'needle 3'
    assert result['count_first'] == '3 of 3'
    # Enter goes to older matches; at the oldest one the bar asks before continuing from the newest
    assert result['older'] == ['Needle 2', 'needle 1']
    assert result['count_older'] == '1 of 3'
    assert result['asked_top'] == ['needle 1', 'Reached the top', 'Continue from the bottom?']
    assert result['cancelled'] == ['needle 1', True]
    assert result['asks_again'] == ['needle 1', True]
    assert result['wrapped_top'] == ['needle 3', '3 of 3', True]
    assert result['shift_f3'] == [True, 'Needle 2']
    assert result['f3'] == [True, 'needle 3']
    assert result['shift_enter'] == [True, 'Needle 2']
    assert result['enter'] == [True, 'needle 3']
    assert result['asked_bottom'] == ['Reached the bottom', 'Continue from the top?']
    assert result['newer_wraps'] == ['needle 1', '1 of 3']
    # Matching case skips the capitalised match
    assert result['match_case'] == ['needle 3', 'needle 1']
    # Whole word only leaves the match that is not part of a longer word
    assert result['whole_word'] == ['CAT', 'cat']
    assert result['closed'] == [False, True, False]
    assert result['saved'] == {'text': 'cat', 'matchCase': False, 'wholeWord': True, 'regex': False}
    assert result['restored'] == ['cat', True, False]
    assert result['untouched'] is None
    assert result['f3_closed'] == [False, False]
    assert result['restore_searched'] == [False, False]
    assert result['question_gone'] == [True, False]
    status, total = result['bottom_row']
    assert status == f'{total} of {total}'
    assert result['unicode_word'] == [None, 'No results']
    # OK closes it, and the same search does not bring it back
    assert result['notice'] == ['Search', '', True]
    assert result['notice_once'] == [True]
    status, no_notice = result['many']
    current, _of, total = status.split(' ')
    assert [current == total, int(total) > 100_000, no_notice] == [True, True, True]
    assert result['after_clear'] == '100 of 100'
    assert result['at_bottom'] is True


def test_session_file_round_trip(run: Any) -> None:
    result = run('session_file')
    assert result == {'tabs': 2, 'same_shape': True}


def test_missing_desktop_schema_does_not_abort(tmp_path: Path) -> None:
    """GSettings aborts the whole process for an unknown schema instead of raising, so a system without the
    GNOME schemas (minimal installs, CI runners) must be handled before it is asked."""
    empty = tmp_path / 'empty'
    empty.mkdir()
    source = Path(__file__).resolve().parents[2] / 'src'
    code = (
        'import sys; sys.path.insert(0, sys.argv[1]); '
        'from tileminal.style import desktop_setting; '
        "print(desktop_setting('monospace-font-name'), desktop_setting('no-such-key'))"
    )
    result = subprocess.run(
        [sys.executable, '-c', code, str(source)],
        env=dict(os.environ, XDG_DATA_DIRS=str(empty), XDG_DATA_HOME=str(empty), GSETTINGS_SCHEMA_DIR=str(empty)),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == 'None None'


def test_right_click_goes_to_programs_that_use_the_mouse(run: Any) -> None:
    result = run('right_click_menu')
    # Nothing selected: Copy is off and says how to copy, also text selected by a program
    menu = ['To copy, select text, then right-click it', '_Paste', '_Search…']
    assert [labels[:3] for labels in result['shell']] == [menu]
    # A program that reports mouse clicks gets the right-click; Shift+right-click still opens the menu
    assert result['program'] == []
    assert [labels[:3] for labels in result['program_shift']] == [menu]


def test_dropped_files_are_pasted_as_quoted_paths(run: Any) -> None:
    result = run('drop_files')
    assert result['accepts'] == ['text/uri-list', 'text/plain']
    # Pasted (so programs see a paste), the path quoted and followed by a space; dropped text as it is
    # (the line shows twice: the terminal's echo, then what the program read)
    assert result['received'][-1:] == ["^[[200~'/tmp/a b.png' ^[[201~^[[200~plain words^[[201~"]


def test_quick_button_edits_are_kept_as_drafts(run: Any) -> None:
    result = run('quick_button_drafts')
    # Save with a button that only has an emoji: the finished one goes to the terminals, the other stays,
    # marked, and the dialog says why
    assert result['open_after_save']
    assert 'stays a draft' in result['message']
    assert result['marked'] == [False, True]
    assert result['bar'] == ['▶️']
    # It is still there after closing and opening again, and can be finished later
    assert result['reopened'] == ['▶️', '🧪']
    assert result['can_discard']
    assert result['closed_when_done']
    assert result['bar_done'] == ['▶️', '🧪']
    assert not result['draft_left']
    # Edits closed without saving come back; Discard Changes drops them
    assert result['unsaved_kept'] == ['▶️', '🧪', '🔍']
    assert result['discarded'] == ['▶️', '🧪']
    assert not result['draft_after_discard']


def test_closing_asks_first_only_when_a_program_runs(run: Any) -> None:
    result = run('confirm_close')
    # An idle shell closes right away
    assert result['idle_program'] is None
    assert result['idle_asked'] is None and result['idle_closed']
    # With a program running, closing its terminal, tab or window, or quitting, asks first and names it
    detail = 'Still running: sleep. Closing stops it.'
    assert result['pane_asked'] == {'text': 'Close this terminal?', 'detail': detail}
    assert result['tab_asked'] == {'text': 'Close this tab?', 'detail': detail}
    assert result['window_asked'] == {'text': 'Close this window?', 'detail': detail}
    assert result['quit_asked'] == {'text': 'Quit Tileminal?', 'detail': detail}
    # Cancel keeps everything; agreeing closes it
    assert result['still_open'] == [1, 2]
    assert result['agreed'] and result['busy_closed']


def test_quick_buttons_show_in_every_terminal_and_send_their_text(run: Any) -> None:
    result = run('quick_buttons')
    assert result['in_menu']
    # No buttons, no bar
    assert result['hidden_at_first'] == [False, False]
    # Saved in the dialog's order, the unfinished row left out, into the config file
    assert result['dialog_closed']
    assert result['stored'] == [
        {'icon': '▶️', 'label': '', 'text': 'go on', 'enter': True},
        {'icon': '🔍', 'label': 'Look', 'text': 'look', 'enter': False},
    ]
    assert result['bars'] == [['▶️', '🔍 Look'], ['▶️', '🔍 Look']]
    assert result['shown'] == [True, True]
    # Sent as a paste, then Enter: the program printed the line (after the terminal's echo of it)
    assert result['received'][-1:] == ['^[[200~go on^[[201~']
    assert len(result['received']) == 2


def test_about_shows_the_version_and_system(run: Any) -> None:
    result = run('about')
    assert result['menu'] == ['app.about', 'app.quit']
    # One dialog, over the window, however often it is opened
    assert result['dialogs'] == 1 and result['parent']
    # Nothing to credit: no Credits page
    assert not result['credits']
    # System details start folded and unfold without changing the dialog's width
    assert result['details_folded_at_first'] and result['details_unfold'] and result['width_kept']
    assert result['version'].split('\n')[0] == __version__
    assert result['system'].startswith(f'Tileminal {__version__}')
    assert 'GTK 3.' in result['system'] and 'VTE 0.' in result['system']


def test_a_command_runs_once_in_a_new_window(run: Any, tmp_path: Path) -> None:
    home = tmp_path / 'home'
    home.mkdir(exist_ok=True)
    (home / '.bashrc').write_text('export FROM_BASHRC=yes\n')
    folder = tmp_path / 'project folder'
    folder.mkdir()
    script = 'printf "%s|%s\\n" "$FROM_BASHRC" "$1" >> marker'
    result = run('run_command', '-w', str(folder), '--', 'sh', '-c', script, 'sh', 'arg with spaces')
    # In the given folder, with the interactive shell's environment and the arguments as given
    checked = {key: result[key] for key in ('windows', 'panes', 'cwd', 'marker')}
    # No window was open: the command gets one of its own
    assert checked == {'windows': 1, 'panes': 1, 'cwd': str(folder), 'marker': 'yes|arg with spaces\n'}
    # The restored pane is a plain shell: the command does not run again
    restored = run('report_state')['layouts']
    assert len(restored) == 1 and len(restored[0]) == 1 and isinstance(restored[0][0], str)
    assert (folder / 'marker').read_text() == 'yes|arg with spaces\n'


def test_a_command_joins_the_open_window_last_in_reading_order(run: Any, tmp_path: Path) -> None:
    saved = run('restore_save')
    start: list[Any] = saved['layouts'][0][0]
    left, (top_right, bottom_right) = start[2], start[3][2:]
    folder = tmp_path / 'project'
    folder.mkdir()
    result = run('run_command', '-w', str(folder), '--', 'sh', '-c', 'echo ran >> marker')
    assert (result['windows'], result['panes'], result['cwd'], result['marker']) == (1, 4, str(folder), 'ran\n')
    # Split off the bottom right terminal of the current tab, to its right; the other tab is unchanged
    tab, other_tab = result['layouts'][0]
    assert tab[:3] == saved['layouts'][0][0][:3] and tab[2] == left
    right = tab[3]
    assert right[:3] == [1, 0.5, top_right]
    assert right[3][0] == 0 and right[3][2:] == [bottom_right, result['command_pane']]
    assert other_tab == saved['layouts'][0][1]


def test_moved_terminals_go_below_when_side_by_side_does_not_fit(run: Any) -> None:
    result = run('move_wide_tab')
    assert result['counts'] == [6]
    assert result['vertical']
    assert not result['wider']


def test_quick_buttons_do_not_widen_the_terminals(run: Any) -> None:
    result = run('narrow_panes')
    assert result['buttons'] == [8, 8, 8]
    # The buttons together are far wider than a terminal has to be: they wrap instead
    assert result['buttons_width'] > 600
    assert result['lines_narrow'] > 2 * result['lines_wide']
    assert all(width < 250 for width in result['pane_min']), result['pane_min']
