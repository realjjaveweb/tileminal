"""Runs Tileminal with a scripted scenario; started by test_ui.py on a headless display.

    python3 driver.py SCENARIO [TILEMINAL ARGUMENTS...]

A scenario is a generator: it does something, then yields a ``Wait`` for what has to happen
before it continues. There are no fixed sleeps: every wait names its condition and fails with
that name when it takes too long. Results are printed as ``RESULT {json}`` lines.
"""

from __future__ import annotations

import json
import os
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))

from tileminal._gi import Gdk, Gio, GLib, Gtk, Vte  # noqa: E402
from tileminal.app import Application  # noqa: E402
from tileminal.layout import Split, Tab, build_tree  # noqa: E402
from tileminal.pane import Pane  # noqa: E402
from tileminal.quick_buttons import QuickButton  # noqa: E402
from tileminal.quickbar import QuickButtonsDialog  # noqa: E402
from tileminal.session_files import load_session_file  # noqa: E402
from tileminal.window import TerminalWindow  # noqa: E402

POLL_MS = 50
TIMEOUT_SECONDS = 15.0
# GLib's "call me again" / "stop calling me" for timeouts, as plain booleans mypy can check
KEEP_POLLING, STOP_POLLING = True, False


@dataclass
class Wait:
    """Continue once ``condition`` holds; fail the scenario after ``timeout`` seconds."""

    what: str
    condition: Callable[[], bool]
    timeout: float = TIMEOUT_SECONDS
    started: float = field(default_factory=time.monotonic)


Scenario = Callable[[Application], Iterator[Wait]]
SCENARIOS: dict[str, Scenario] = {}
# Synthetic events must stay alive while GTK uses them
_events: list[Gdk.Event] = []


def scenario(function: Scenario) -> Scenario:
    SCENARIOS[function.__name__] = function
    return function


def report(**values: Any) -> None:
    print('RESULT ' + json.dumps(values), flush=True)


# --- what the app looks like


def tree(node: dict[str, Any]) -> Any:
    """A saved layout reduced to what the tests compare: pane ids, orientations and ratios."""
    if node['type'] == 'Terminal':
        return node['uuid']
    return [node['orientation'], round(node['ratio'], 2), tree(node['child1']), tree(node['child2'])]


def layouts(app: Application) -> list[list[Any]]:
    """Every window's tabs, as trees; windows sorted so their order does not matter."""
    windows = [[tree(tab['child']) for tab in window['tabs']] for window in app.serialize()['windows']]
    return sorted(windows, key=json.dumps)


def closed(app: Application) -> list[str]:
    return [entry['kind'] for entry in app.closed]


def first(app: Application) -> TerminalWindow:
    return app.windows()[0]


def panes(window: TerminalWindow) -> list[Pane]:
    tab = window.current_tab()
    assert tab is not None
    return tab.panes()


def splits(widget: Gtk.Widget | None) -> list[Split]:
    if not isinstance(widget, Split):
        return []
    return [widget, *splits(widget.get_child1()), *splits(widget.get_child2())]


def settled(app: Application) -> bool:
    """Every shell is running, and the visible tabs are laid out with their split ratios applied."""
    for window in app.windows():
        for tab in window.tabs():
            if any(pane.child_pid is None for pane in tab.panes()):
                return False
        current = window.current_tab()
        if current is None or any(not pane.get_mapped() for pane in current.panes()):
            return False
        if any(split.pending_ratio is not None for split in splits(current.root)):
            return False
    return bool(app.windows())


def until_settled(app: Application) -> Wait:
    return Wait('the shells to start and the panes to be laid out', lambda: settled(app))


def three_panes(window: TerminalWindow) -> None:
    """One pane on the left, two stacked on the right."""
    window.split(window.active_pane(), Gtk.Orientation.HORIZONTAL)
    window.split(window.active_pane(), Gtk.Orientation.VERTICAL)


def logout(app: Application) -> None:
    """What happens when the desktop session ends."""
    app.on_signal()


# --- restore


@scenario
def restore_save(app: Application) -> Iterator[Wait]:
    window = first(app)
    three_panes(window)
    window.add_tab(cwd='/usr')
    window.notebook.set_current_page(0)
    yield until_settled(app)

    pane = panes(window)[0]
    pane.term.feed_child(b'cd /tmp\n')
    root = window.tabs()[0].root
    assert isinstance(root, Split)
    root.set_position(round(root.span() * 0.3))
    yield Wait('the shell to change to /tmp', lambda: pane.cwd() == '/tmp')

    app.save_now()
    report(layouts=layouts(app), directories=[each.cwd() for each in panes(window)])
    logout(app)


@scenario
def restore_load(app: Application) -> Iterator[Wait]:
    window = first(app)
    report(layouts=layouts(app), directories=[pane.cwd() for pane in panes(window)])
    count = len(panes(window))
    panes(window)[-1].term.feed_child(b'exit\n')
    yield Wait('the pane of the exited shell to close', lambda: len(panes(window)) == count - 1)
    report(after_exit=layouts(app))
    logout(app)


# --- closing


@scenario
def close_pane_then_window(app: Application) -> Iterator[Wait]:
    window = first(app)
    three_panes(window)
    yield until_settled(app)
    window.close_pane(panes(window)[2])
    report(layouts=layouts(app), closed=closed(app))
    # The last window still has a split: quitting this way keeps it
    window.close()


@scenario
def close_plain_window(app: Application) -> Iterator[Wait]:
    window = first(app)
    for pane in panes(window)[1:]:
        window.close_pane(pane)
    report(panes_left=len(panes(window)))
    window.close()
    yield from ()


def right_click(pane: Pane, shift: bool = False) -> None:
    """A right button press and release in the middle of the terminal, as the window system sends them."""
    term = pane.term
    for kind in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
        event = Gdk.Event.new(kind)
        _events.append(event)
        event.button.window = term.get_window()
        event.button.send_event = 1
        event.button.time = Gtk.get_current_event_time()
        event.button.x = term.get_allocated_width() / 2
        event.button.y = term.get_allocated_height() / 2
        event.button.button = 3
        event.button.state = Gdk.ModifierType.SHIFT_MASK if shift else 0
        event.button.set_device(Gdk.Display.get_default().get_default_seat().get_pointer())
        term.event(event)


@scenario
def right_click_menu(app: Application) -> Iterator[Wait]:
    """The menu opens in a shell; a program that uses the mouse gets the right-click instead."""
    pane = panes(first(app))[0]
    menus: list[list[str]] = []

    def record_menu(event: Gdk.EventButton) -> None:
        menu = pane.build_context_menu(None)
        menus.append([item.get_label() for item in menu.get_children() if isinstance(item, Gtk.MenuItem)])

    pane.context_menu = record_menu  # type: ignore[method-assign]
    right_click(pane)
    report(shell=menus[:])
    # The program turns on mouse reporting and shows what it receives, made visible by cat -v
    pane.term.feed_child(b"printf '\\033[?1000h'; echo READ''Y; cat -v\n")

    def lines() -> list[str]:
        return [line.strip() for line in pane.term.get_text_format(Vte.Format.TEXT).splitlines()]

    yield Wait('the program to start', lambda: 'READY' in lines())
    menus.clear()
    right_click(pane)
    pane.term.feed_child(b'\n')
    yield Wait('the click to reach the program', lambda: '^[[M' in pane.term.get_text_format(Vte.Format.TEXT))
    report(program=menus[:])
    right_click(pane, shift=True)
    report(program_shift=menus[:])
    logout(app)


class Dropped:
    """Stands in for the selection data of a drop from another app."""

    def __init__(self, uris: list[str] | None = None, text: str | None = None) -> None:
        self.uris, self.text = uris, text

    def get_uris(self) -> list[str] | None:
        return self.uris

    def get_text(self) -> str | None:
        return self.text


@scenario
def drop_files(app: Application) -> Iterator[Wait]:
    """Terminals accept files dropped from other apps, and paste their quoted paths."""
    pane = panes(first(app))[0]
    targets = pane.term.drag_dest_get_target_list()
    accepts = [
        kind for kind in ('text/uri-list', 'text/plain') if targets and targets.find(Gdk.Atom.intern(kind, False))[0]
    ]
    # The program turns on bracketed paste and shows what it receives, made visible by cat -v
    pane.term.feed_child(b"printf '\\033[?2004h'; echo READ''Y; cat -v\n")

    def text() -> str:
        return str(pane.term.get_text_format(Vte.Format.TEXT))

    yield Wait('the program to start', lambda: 'READY' in text())
    pane.on_drag_data_received(pane.term, None, 0, 0, Dropped(uris=['file:///tmp/a%20b.png']), 0, 0)
    pane.on_drag_data_received(pane.term, None, 0, 0, Dropped(text='plain words'), 0, 0)
    pane.term.feed_child(b'\n')
    yield Wait('the drops to reach the program', lambda: 'plain words' in text())
    report(
        accepts=accepts,
        received=[line.strip() for line in text().splitlines() if 'b.png' in line and 'READY' not in line],
    )
    logout(app)


def quick_dialog() -> QuickButtonsDialog | None:
    return next((each for each in Gtk.Window.list_toplevels() if isinstance(each, QuickButtonsDialog)), None)


@scenario
def quick_button_drafts(app: Application) -> Iterator[Wait]:
    """Edits are kept as a draft; Save shows only finished buttons and keeps the unfinished ones."""
    window = first(app)
    pane = panes(window)[0]
    app.activate_action('quick-buttons', None)
    dialog = quick_dialog()
    assert dialog is not None
    dialog.add_row(QuickButton(icon='▶️', text='go on', enter=True))
    dialog.add_row(QuickButton(icon='🧪', text=''))  # only an emoji so far
    dialog.response(Gtk.ResponseType.OK)
    results: dict[str, Any] = {
        'open_after_save': quick_dialog() is dialog,
        'message': dialog.message.get_text(),
        'marked': [row.text_frame.get_style_context().has_class('tileminal-missing') for row in dialog.row_list()],
        'bar': [button.get_label() for button in pane.quick_bar.button_widgets()],
    }
    # Closing keeps the unfinished button for next time
    dialog.response(Gtk.ResponseType.CLOSE)
    app.activate_action('quick-buttons', None)
    dialog = quick_dialog()
    assert dialog is not None
    results['reopened'] = [row.value().icon for row in dialog.row_list()]
    results['can_discard'] = dialog.discard.get_sensitive()
    # Finished and saved: the dialog closes and the draft is gone
    dialog.row_list()[1].text.get_buffer().set_text('run the tests')
    dialog.response(Gtk.ResponseType.OK)
    results['closed_when_done'] = quick_dialog() is None
    results['bar_done'] = [button.get_label() for button in pane.quick_bar.button_widgets()]
    results['draft_left'] = app.quick_draft_path().exists()
    # Edits closed without saving come back; Discard Changes goes back to what the terminals show
    app.activate_action('quick-buttons', None)
    dialog = quick_dialog()
    assert dialog is not None
    dialog.add_row(QuickButton(icon='🔍', text='look'))
    dialog.response(Gtk.ResponseType.CLOSE)
    app.activate_action('quick-buttons', None)
    dialog = quick_dialog()
    assert dialog is not None
    results['unsaved_kept'] = [row.value().icon for row in dialog.row_list()]
    dialog.discard_changes()
    results['discarded'] = [row.value().icon for row in dialog.row_list()]
    dialog.response(Gtk.ResponseType.CLOSE)
    results['draft_after_discard'] = app.quick_draft_path().exists()
    report(**results)
    yield from ()
    logout(app)


def answer_question(response: Gtk.ResponseType) -> dict[str, Any] | None:
    """Answer the open question dialog, if any; what it asked."""
    dialogs = [
        each for each in Gtk.Window.list_toplevels() if isinstance(each, Gtk.MessageDialog) and each.get_visible()
    ]
    if not dialogs:
        return None
    dialog = dialogs[0]
    asked = {'text': dialog.props.text, 'detail': dialog.props.secondary_text}
    dialog.response(response)
    return asked


@scenario
def confirm_close(app: Application) -> Iterator[Wait]:
    """Closing asks first only when a program other than the shell still runs."""
    window = first(app)
    window.split(panes(window)[0], Gtk.Orientation.HORIZONTAL)
    window.split(panes(window)[1], Gtk.Orientation.VERTICAL)
    busy, idle, _other = panes(window)
    yield Wait('the shells to start', lambda: all(pane.child_pid for pane in panes(window)))
    busy.term.feed_child(b'sleep 300\n')
    yield Wait('the program to run', lambda: busy.running_program() == 'sleep')
    cancel, accept = Gtk.ResponseType.CANCEL, Gtk.ResponseType.ACCEPT
    results: dict[str, Any] = {'idle_program': idle.running_program()}
    window.request_close_pane(idle)
    results['idle_asked'] = answer_question(cancel)
    results['idle_closed'] = idle not in panes(window)
    window.request_close_pane(busy)
    results['pane_asked'] = answer_question(cancel)
    tab = window.current_tab()
    assert tab is not None
    window.request_close_tab(tab)
    results['tab_asked'] = answer_question(cancel)
    window.close()
    # The window system's close request arrives a moment later
    yield Wait('the question', lambda: any(isinstance(each, Gtk.MessageDialog) for each in Gtk.Window.list_toplevels()))
    results['window_asked'] = answer_question(cancel)
    app.quit_all()
    results['quit_asked'] = answer_question(cancel)
    results['still_open'] = [len(app.windows()), len(panes(window))]
    window.request_close_pane(busy)
    results['agreed'] = answer_question(accept) is not None
    results['busy_closed'] = busy not in panes(window)
    report(**results)
    logout(app)


@scenario
def quick_buttons(app: Application) -> Iterator[Wait]:
    """Quick buttons set up in their dialog show in every terminal and send their text."""
    window = first(app)
    window.split(panes(window)[0], Gtk.Orientation.HORIZONTAL)
    pane = panes(window)[0]
    hidden_at_first = [each.quick_bar.get_visible() for each in panes(window)]
    app.activate_action('quick-buttons', None)
    dialog = next(each for each in Gtk.Window.list_toplevels() if isinstance(each, QuickButtonsDialog))
    dialog.add_row(QuickButton(icon='▶️', text='go on', enter=True))
    dialog.add_row(QuickButton(icon='', text=''))  # left empty: not saved
    dialog.add_row(QuickButton(icon='🔍', text='look', label='Look'))
    dialog.move(dialog.row_list()[2], -1)
    dialog.response(Gtk.ResponseType.OK)
    report(
        in_menu='app.quick-buttons' in menu_actions(window),
        hidden_at_first=hidden_at_first,
        dialog_closed=dialog not in Gtk.Window.list_toplevels(),
        stored=json.loads(app.config.path.read_text())['quick_buttons'],
        bars=[[button.get_label() for button in each.quick_bar.button_widgets()] for each in panes(window)],
        shown=[each.quick_bar.get_visible() for each in panes(window)],
    )
    # The program turns on bracketed paste and shows what it receives, made visible by cat -v; it only
    # prints a line once Enter is pressed
    pane.term.feed_child(b"printf '\\033[?2004h'; echo READ''Y; cat -v\n")

    def text() -> str:
        return str(pane.term.get_text_format(Vte.Format.TEXT))

    yield Wait('the program to start', lambda: 'READY' in text())
    pane.quick_bar.button_widgets()[0].clicked()
    yield Wait('the text and Enter to reach the program', lambda: text().count('go on') >= 2)
    report(received=[line.strip() for line in text().splitlines() if 'go on' in line])
    logout(app)


@scenario
def narrow_panes(app: Application) -> Iterator[Wait]:
    """Many quick buttons do not make a terminal, or a row of terminals, any wider."""
    window = first(app)
    buttons = [{'icon': '🚀', 'label': f'A long label {n}', 'text': 'x'} for n in range(8)]
    app.config.save_value('quick_buttons', buttons)
    app.reload_config()
    for _ in range(2):
        window.split(panes(window)[-1], Gtk.Orientation.HORIZONTAL)
    yield Wait('the bars to show', lambda: all(each.quick_bar.get_visible() for each in panes(window)))
    report(
        buttons=[len(each.quick_bar.button_widgets()) for each in panes(window)],
        pane_min=[each.get_preferred_width().minimum_width for each in panes(window)],
        buttons_width=sum(
            button.get_preferred_width().natural_width for button in panes(window)[0].quick_bar.button_widgets()
        ),
        # Every button stays visible: a narrow bar takes more lines instead
        lines_wide=panes(window)[0].quick_bar.get_preferred_height_for_width(2000).natural_height,
        lines_narrow=panes(window)[0].quick_bar.get_preferred_height_for_width(250).natural_height,
    )
    logout(app)


def menu_actions(window: TerminalWindow) -> list[str]:
    """The actions of the main menu, in order."""
    button = next(each for each in window.header.get_children() if isinstance(each, Gtk.MenuButton))
    model = button.get_menu_model()
    actions = []
    for i in range(model.get_n_items()):
        section = model.get_item_link(i, 'section')
        for j in range(section.get_n_items()):
            actions.append(section.get_item_attribute_value(j, 'action', None).unpack())
    return actions


def find_named(widget: Gtk.Widget, name: str) -> Gtk.Widget | None:
    """The widget called ``name`` (its widget name, or its id in a GTK template) in ``widget``, or ``widget``."""
    if name in (widget.get_name(), Gtk.Buildable.get_name(widget)):
        return widget
    for child in widget.get_children() if isinstance(widget, Gtk.Container) else []:
        found = find_named(child, name)
        if found is not None:
            return found
    return None


@scenario
def about(app: Application) -> Iterator[Wait]:
    """About, from the main menu: once, and again while it is open."""

    def dialogs() -> list[Gtk.AboutDialog]:
        return [
            each for each in Gtk.Window.list_toplevels() if isinstance(each, Gtk.AboutDialog) and each.get_visible()
        ]

    window = first(app)
    app.activate_action('about', None)
    yield Wait('the About dialog', lambda: len(dialogs()) == 1)
    app.activate_action('about', None)
    dialog = dialogs()[0]
    report(
        menu=menu_actions(window)[-2:],
        dialogs=len(dialogs()),
        version=dialog.get_version(),
        system=label.get_text() if isinstance(label := find_named(dialog, 'system-information'), Gtk.Label) else '',
        parent=dialog.get_transient_for() is window,
        credits=bool((page := find_named(dialog, 'credits_page')) and page.get_visible()),
    )
    toggle = find_named(dialog, 'system-details-toggle')
    assert isinstance(toggle, Gtk.Expander)
    revealer = toggle.get_parent().get_child()
    assert isinstance(revealer, Gtk.Revealer)
    folded = revealer.get_reveal_child()
    width = dialog.get_allocated_width()
    toggle.set_expanded(True)
    yield Wait('the system details to unfold', lambda: revealer.get_child_revealed())
    report(
        details_folded_at_first=not folded,
        details_unfold=revealer.get_reveal_child(),
        width_kept=dialog.get_allocated_width() == width,
    )
    dialog.response(Gtk.ResponseType.DELETE_EVENT)
    yield Wait('the dialog to close', lambda: not dialogs() and app.about is None)
    logout(app)


@scenario
def run_command(app: Application) -> Iterator[Wait]:
    """Started with ``-w DIR -- COMMAND``, where the command writes a line to DIR/marker; the command runs in
    the last terminal of the current tab."""
    window = first(app)
    pane = panes(window)[-1]
    marker = Path(pane.cwd()) / 'marker'
    yield Wait('the command to write its marker', lambda: marker.exists() and marker.read_text().endswith('\n'))

    def shell_argv() -> list[str]:
        return Path(f'/proc/{pane.child_pid}/cmdline').read_bytes().decode().split('\0')[:-1]

    yield Wait('the interactive shell to take over', lambda: shell_argv() == ['/bin/bash'])
    report(
        windows=len(app.windows()),
        panes=len(panes(window)),
        cwd=pane.cwd(),
        marker=marker.read_text(),
        layouts=layouts(app),
        command_pane=pane.uuid,
    )
    logout(app)


@scenario
def report_state(app: Application) -> Iterator[Wait]:
    report(layouts=layouts(app), closed=closed(app))
    logout(app)
    yield from ()


@scenario
def reopen(app: Application) -> Iterator[Wait]:
    window = first(app)
    window.add_tab(cwd='/usr')
    three_panes(window)
    yield until_settled(app)
    before = layouts(app)
    tab = window.current_tab()
    assert tab is not None
    window.close_tab(tab)
    report(before=before, after_close=layouts(app), closed=closed(app))
    app.reopen()
    report(after_reopen=layouts(app), closed=closed(app))
    logout(app)


# --- quitting


@scenario
def quit_all(app: Application) -> Iterator[Wait]:
    three_panes(first(app))
    app.new_window(cwd='/usr')
    yield until_settled(app)
    report(layouts=layouts(app))
    app.activate_action('quit', None)


@scenario
def dock_quit(app: Application) -> Iterator[Wait]:
    three_panes(first(app))
    app.new_window(cwd='/usr')
    app.new_window(cwd='/etc')
    yield until_settled(app)
    report(layouts=layouts(app))
    # The dock's "Quit" closes the windows one after another
    for window in list(app.windows()):
        window.close()


# --- rearranging


def button_event(kind: Gdk.EventType, widget: Gtk.Widget, window: TerminalWindow, x: int, y: int) -> Any:
    event = Gdk.Event.new(kind)
    _events.append(event)
    detail = event.motion if kind == Gdk.EventType.MOTION_NOTIFY else event.button
    local_x, local_y = window.translate_coordinates(widget, x, y)
    _, origin_x, origin_y = widget.get_window().get_origin()
    detail.type = kind
    detail.x, detail.y = float(local_x), float(local_y)
    detail.x_root, detail.y_root = float(origin_x + local_x), float(origin_y + local_y)
    if kind != Gdk.EventType.MOTION_NOTIFY:
        detail.button = 1
    return detail


def drag(window: TerminalWindow, source: Pane, target: Pane, fraction_x: float, fraction_y: float) -> None:
    """Press on the source's title row, move over the target, release - like a user would."""
    left, top = target.body.translate_coordinates(window, 0, 0)
    x = int(left + target.body.get_allocated_width() * fraction_x)
    y = int(top + target.body.get_allocated_height() * fraction_y)
    drag_to(window, source, x, y)


def drag_to(window: TerminalWindow, source: Pane, x: int, y: int, while_over: Callable[[], Any] = lambda: None) -> Any:
    """Drag the source's title row to a window point; what ``while_over`` sees just before the release."""
    header = source.header
    start_x, start_y = header.translate_coordinates(window, 20, 5)
    header.on_press(header, button_event(Gdk.EventType.BUTTON_PRESS, header, window, start_x, start_y))
    header.on_motion(header, button_event(Gdk.EventType.MOTION_NOTIFY, header, window, (start_x + x) // 2, y))
    header.on_motion(header, button_event(Gdk.EventType.MOTION_NOTIFY, header, window, x, y))
    seen = while_over()
    header.on_release(header, button_event(Gdk.EventType.BUTTON_RELEASE, header, window, x, y))
    return seen


@scenario
def drag_panes(app: Application) -> Iterator[Wait]:
    window = first(app)
    three_panes(window)
    yield until_settled(app)
    report(start=layouts(app))
    left, top_right, bottom_right = panes(window)

    drag(window, top_right, bottom_right, 0.5, 0.5)
    report(swapped=layouts(app))
    # Each drag needs the panes where the previous one put them
    yield until_settled(app)
    drag(window, bottom_right, top_right, 0.9, 0.5)
    report(side_by_side=layouts(app))
    yield until_settled(app)
    drag(window, left, top_right, 0.5, 0.95)
    report(below=layouts(app))
    yield until_settled(app)

    header = panes(window)[0].header
    x, y = header.translate_coordinates(window, 20, 5)
    header.on_press(header, button_event(Gdk.EventType.BUTTON_PRESS, header, window, x, y))
    header.on_release(header, button_event(Gdk.EventType.BUTTON_RELEASE, header, window, x, y))
    tab = window.current_tab()
    assert tab is not None
    report(title_click_focuses=tab.active_pane is panes(window)[0])
    logout(app)


# --- moving to another tab


def two_tabs(window: TerminalWindow) -> tuple[Tab, Tab]:
    """A first tab split in two, and a second one with a single pane; the first one shown."""
    window.split(window.active_pane(), Gtk.Orientation.HORIZONTAL)
    window.add_tab(cwd='/usr')
    window.notebook.set_current_page(0)
    first_tab, second_tab = window.tabs()
    return first_tab, second_tab


def pane_counts(window: TerminalWindow) -> list[int]:
    return [len(tab.panes()) for tab in window.tabs()]


def move_targets(section: Gio.Menu) -> list[str]:
    """The tab ids a "Move to Tab" section of a menu offers; empty when it is not there."""
    if not section.get_n_items():
        return []
    assert section.get_item_attribute_value(0, 'label', None).unpack() == 'Move to Tab'
    submenu = section.get_item_link(0, 'submenu')
    return [str(submenu.get_item_attribute_value(i, 'target', None).unpack()) for i in range(submenu.get_n_items())]


def open_menu(arrow: Gtk.MenuButton) -> None:
    """Open a ⌄ menu, as a click does, and close it again; the menu is filled as it opens."""
    arrow.set_active(True)
    arrow.set_active(False)


def tab_label(window: TerminalWindow, tab: Tab) -> Gtk.Widget:
    return window.notebook.get_tab_label(tab)


def ids(panes_: list[Pane]) -> list[str]:
    return [pane.uuid for pane in panes_]


@scenario
def move_pane_to_tab(app: Application) -> Iterator[Wait]:
    """A terminal moves to another tab with "Move to Tab" in its title row's menu, its shell still running."""
    window = first(app)
    first_tab, second_tab = two_tabs(window)
    yield until_settled(app)
    left, right = first_tab.panes()
    (other,) = second_tab.panes()
    pid = right.child_pid
    open_menu(right.header.arrow)
    results: dict[str, Any] = {'offered': move_targets(right.header.move_menu) == [second_tab.uuid]}
    right.get_action_group('pane').activate_action('move-to-tab', GLib.Variant('s', second_tab.uuid))
    results['counts'] = pane_counts(window)
    results['order'] = ids(second_tab.panes()) == ids([other, right])
    results['same_shell'] = right.child_pid == pid and right.term.get_pty() is not None
    results['shown'] = [window.current_tab() is second_tab, window.active_pane() is right]
    yield until_settled(app)
    # The last terminal of a tab: the tab closes
    open_menu(left.header.arrow)
    left.get_action_group('pane').activate_action('move-to-tab', GLib.Variant('s', second_tab.uuid))
    results['last_moved'] = [window.tabs() == [second_tab], ids(second_tab.panes()) == ids([other, right, left])]
    # With a single tab, there is nowhere to move to
    open_menu(left.header.arrow)
    results['single_tab_offers'] = move_targets(left.header.move_menu)
    yield until_settled(app)
    results['shells'] = [pane.child_pid is not None for pane in second_tab.panes()]
    results['closed'] = closed(app)
    report(**results)
    logout(app)


@scenario
def move_wide_tab(app: Application) -> Iterator[Wait]:
    """Terminals moved where side by side would not fit go below instead: the window stays as wide."""
    window = first(app)
    window.resize(700, 500)
    for _ in range(2):
        window.split(window.active_pane(), Gtk.Orientation.HORIZONTAL)
    window.add_tab(cwd='/usr')
    for _ in range(2):
        window.split(window.active_pane(), Gtk.Orientation.HORIZONTAL)
    yield until_settled(app)
    width = window.get_allocated_width()
    target, source = window.tabs()
    window.move_tab_to_tab(source, target)
    yield until_settled(app)
    root = target.root
    report(
        counts=pane_counts(window),
        vertical=isinstance(root, Split) and root.get_orientation() == Gtk.Orientation.VERTICAL,
        wider=window.get_allocated_width() > width,
    )
    logout(app)


@scenario
def move_tab_to_tab(app: Application) -> Iterator[Wait]:
    """A whole tab moves with "Move to Tab" in the tab's menu; with several terminals only once agreed."""
    window = first(app)
    single = window.current_tab()
    assert single is not None
    window.add_tab(cwd='/usr')
    window.split(window.active_pane(), Gtk.Orientation.HORIZONTAL)
    window.add_tab(cwd='/etc')
    single, several, target = window.tabs()
    # Named, so the question does not depend on the shell's title
    target.name = 'Target'
    window.update_titles()
    window.notebook.set_current_page(1)
    yield until_settled(app)
    root = several.root
    assert isinstance(root, Split)
    # Not too far off the middle: half as wide, each side still has to fit its title row
    root.set_position(round(root.span() * 0.45))
    yield Wait('the split to be at 45 %', lambda: round(root.ratio(), 2) == 0.45)
    window.notebook.set_current_page(0)
    yield until_settled(app)
    pids = [pane.child_pid or 0 for tab in window.tabs() for pane in tab.panes()]
    cancel, accept = Gtk.ResponseType.CANCEL, Gtk.ResponseType.ACCEPT

    def tab_action(tab: Tab, target_tab: Tab) -> None:
        open_menu(tab.arrow)
        tab_label(window, tab).get_action_group('tab').activate_action(
            'move-to-tab', GLib.Variant('s', target_tab.uuid)
        )

    open_menu(single.arrow)
    assert single.move_menu is not None
    results: dict[str, Any] = {'offered': move_targets(single.move_menu) == [several.uuid, target.uuid]}
    # A single terminal moves right away
    tab_action(single, target)
    results['single_asked'] = answer_question(cancel)
    results['single_moved'] = [window.tabs() == [several, target], pane_counts(window)]
    yield until_settled(app)
    # Several: asked first; Cancel keeps everything
    tab_action(several, target)
    results['several_asked'] = answer_question(cancel)
    results['cancelled'] = [window.tabs() == [several, target], pane_counts(window)]
    tab_action(several, target)
    results['agreed'] = answer_question(accept) is not None
    results['several_moved'] = [window.tabs() == [target], pane_counts(window), window.current_tab() is target]
    yield until_settled(app)
    results['same_shells'] = sorted(pane.child_pid or 0 for pane in target.panes()) == sorted(pids)
    results['layouts'] = layouts(app)
    report(**results)
    logout(app)


@scenario
def drag_pane_to_tab(app: Application) -> Iterator[Wait]:
    """Dragging a terminal's title row onto another tab's label moves it there; its own tab's label does nothing."""
    window = first(app)
    first_tab, second_tab = two_tabs(window)
    yield until_settled(app)
    left, right = first_tab.panes()
    pid = right.child_pid

    def centre(tab: Tab) -> tuple[int, int]:
        label = tab_label(window, tab)
        x, y = label.translate_coordinates(window, 0, 0)
        return x + label.get_allocated_width() // 2, y + label.get_allocated_height() // 2

    def highlighted() -> list[bool]:
        return [
            tab_label(window, tab).get_child().get_style_context().has_class('tileminal-tab-drop')
            for tab in window.tabs()
        ]

    before = layouts(app)
    results: dict[str, Any] = {'own_tab_highlight': drag_to(window, right, *centre(first_tab), highlighted)}
    results['own_tab_unchanged'] = layouts(app) == before
    yield until_settled(app)
    results['highlight'] = drag_to(window, right, *centre(second_tab), highlighted)
    results['after'] = highlighted()
    results['counts'] = pane_counts(window)
    results['moved'] = [right in second_tab.panes(), right.child_pid == pid, window.current_tab() is second_tab]
    results['left_stays'] = left in first_tab.panes()
    report(**results)
    yield until_settled(app)
    logout(app)


def press_keys(window: TerminalWindow, name: str, modifiers: Gdk.ModifierType) -> bool:
    event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
    _events.append(event)
    event.keyval = Gdk.keyval_from_name(name)
    event.state = modifiers
    return bool(window.on_key_press(window, event))


@scenario
def shortcuts(app: Application) -> Iterator[Wait]:
    window = first(app)
    ctrl, shift, alt = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK, Gdk.ModifierType.MOD1_MASK

    def counts() -> list[int]:
        return [len(tab.panes()) for tab in window.tabs()]

    results: dict[str, Any] = {}
    results['split'] = [press_keys(window, 'E', ctrl | shift), press_keys(window, 'O', ctrl | shift), counts()]
    # Moving focus by direction needs the panes laid out
    yield until_settled(app)
    focused = window.active_pane()
    press_keys(window, 'Left', alt)
    results['alt_left_moves'] = window.active_pane() is not focused
    results['new_tab'] = [press_keys(window, 'T', ctrl | shift), counts()]
    results['previous_tab'] = [press_keys(window, 'Page_Up', ctrl), window.notebook.get_current_page()]
    results['close'] = [press_keys(window, 'W', ctrl | shift), counts()]
    pane = window.active_pane()
    assert pane is not None
    press_keys(window, 'plus', ctrl)
    results['zoom'] = round(pane.font_scale, 2)
    press_keys(window, '0', ctrl)
    results['zoom_reset'] = pane.font_scale
    results['typing_passes_through'] = press_keys(window, 'e', Gdk.ModifierType(0))
    report(**results)
    logout(app)


# --- search


def all_buttons(widget: Gtk.Widget) -> Iterator[Gtk.Button]:
    if isinstance(widget, Gtk.Button):
        yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from all_buttons(child)


@scenario
def search(app: Application) -> Iterator[Wait]:
    window = first(app)
    ctrl, shift = Gdk.ModifierType.CONTROL_MASK, Gdk.ModifierType.SHIFT_MASK
    yield until_settled(app)
    pane = window.active_pane()
    assert pane is not None
    bar = pane.search_bar
    # More lines than the screen shows, so the matches are spread over the scrollback too
    pane.term.feed(b'needle 1\r\nhay\r\nNeedle 2\r\nhay\r\nneedle 3\r\n' + b'filler\r\n' * 40)

    def selected() -> str | None:
        return str(pane.term.get_text_selected(Vte.Format.TEXT)) if pane.term.get_has_selection() else None

    def flagged() -> bool:
        return bool(bar.entry.get_style_context().has_class('error'))

    results: dict[str, Any] = {}
    results['opens'] = [press_keys(window, 'F', ctrl | shift), bar.is_open()]
    # The window's header button opens it too, also with a single terminal and so no pane header
    bar.close()
    button = next(b for b in all_buttons(window.header) if b.get_action_name() == 'win.toggle-search')
    button.clicked()
    results['header_button'] = [bar.is_open(), pane.header.get_visible(), button.get_visible()]
    button.clicked()
    results['header_button_again'] = bar.is_open()
    button.clicked()
    # The magnifier in the pane header toggles it the same way
    pane_button = next(b for b in all_buttons(pane.header) if b.get_tooltip_text() == 'Search (Ctrl+Shift+F)')
    pane_button.clicked()
    closed_by_pane_button = bar.is_open()
    pane_button.clicked()
    results['pane_button'] = [closed_by_pane_button, bar.is_open()]
    # The menu entry and the shortcut only open it: using them again keeps it open
    menu_entries = [
        (
            str(section.get_item_attribute_value(i, 'label').unpack()),
            str(section.get_item_attribute_value(i, 'action').unpack()),
        )
        for menu_button in all_buttons(window.header)
        if isinstance(menu_button, Gtk.MenuButton)
        for model in [menu_button.get_menu_model()]
        for n in range(model.get_n_items())
        for section in [model.get_item_link(n, 'section')]
        if section is not None
        for i in range(section.get_n_items())
    ]
    window.lookup_action('search').activate(None)
    press_keys(window, 'F', ctrl | shift)
    results['menu'] = [('Search…', 'win.search') in menu_entries, bar.is_open()]
    # The terminal's context menu opens it too
    bar.close()
    # Kept in a variable: a menu that is let go of takes its items with it
    context_menu = pane.build_context_menu(None)
    context_item = next(
        i
        for i in context_menu.get_children()
        if isinstance(i.get_child(), Gtk.Label) and i.get_child().get_label() == '_Search…'
    )
    context_item.activate()
    results['context_menu'] = bar.is_open()
    # No close button of its own: it would sit right below the pane's close button
    results['own_close_button'] = any(
        isinstance(b.get_image(), Gtk.Image) and b.get_image().get_icon_name()[0] == 'tileminal-close-symbolic'
        for b in all_buttons(bar)
    )
    bar.regex_button.set_active(True)
    bar.entry.set_text(r'needle \d')
    yield Wait('the newest match to be selected', lambda: selected() == 'needle 3')
    results['newest'] = selected()

    results['count_first'] = bar.status.get_text()
    older = []
    for _step in range(2):
        bar.find_older()
        older.append(selected())
    results['older'] = older
    results['count_older'] = bar.status.get_text()

    # At the oldest match a dialog asks before starting again from the newest
    def answer(response: Gtk.ResponseType) -> None:
        assert bar.dialog is not None, 'no question to answer'
        bar.dialog.response(response)

    bar.find_older()
    dialog = bar.dialog
    assert dialog is not None, 'no question at the oldest match'
    results['asked_top'] = [selected(), dialog.get_property('text'), dialog.get_property('secondary-text')]
    # A real modal dialog on top of the window, like a browser's confirm
    results['dialog_modal'] = [dialog.get_modal(), dialog.get_transient_for() is window]
    answer(Gtk.ResponseType.CANCEL)
    results['cancelled'] = [selected(), bar.dialog is None]
    # Asking again, not silently going on from the other end
    bar.find_older()
    results['asks_again'] = [selected(), bar.dialog is not None]
    answer(Gtk.ResponseType.OK)
    results['wrapped_top'] = [selected(), bar.status.get_text(), bar.dialog is None]
    # Ctrl+G is not a search shortcut
    before = selected()
    results['ctrl_g'] = [press_keys(window, 'g', ctrl), selected() == before]
    # Shift+F3 goes up to the previous (older) match, F3 down to the next (newer) one
    bar.case_button.set_active(False)
    bar.entry.set_text(r'needle \d')
    yield Wait('the newest match', lambda: selected() == 'needle 3')
    results['shift_f3'] = [press_keys(window, 'F3', shift), selected()]
    results['f3'] = [press_keys(window, 'F3', Gdk.ModifierType(0)), selected()]

    def press_enter(modifiers: Gdk.ModifierType) -> bool:
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = Gdk.keyval_from_name('Return')
        event.state = modifiers
        return bool(bar.on_key_press(bar.entry, event))

    # Enter and Shift+Enter work like F3 and Shift+F3
    results['shift_enter'] = [press_enter(shift), selected()]
    results['enter'] = [press_enter(Gdk.ModifierType(0)), selected()]
    bar.find_newer()
    assert bar.dialog is not None, 'no question at the newest match'
    results['asked_bottom'] = [bar.dialog.get_property('text'), bar.dialog.get_property('secondary-text')]
    answer(Gtk.ResponseType.OK)
    results['newer_wraps'] = [selected(), bar.status.get_text()]

    bar.case_button.set_active(True)
    match_case = [selected()]
    bar.find_older()
    match_case.append(selected())
    results['match_case'] = match_case

    bar.entry.set_text('zzz')
    yield Wait('the missing text to be flagged', flagged)
    style = bar.entry.get_style_context()

    def error_color() -> Gdk.RGBA:
        return style.get_color(style.get_state())

    # Clearly red, not a dim mix with the text colour. The theme fades colours in, so wait for it.
    yield Wait(
        'the error colour to be red', lambda: error_color().red - max(error_color().green, error_color().blue) > 0.4
    )
    bar.entry.set_text(r'needle \d')
    yield Wait('the flag to go away once there is a match', lambda: not flagged() and selected() == 'needle 3')
    bar.entry.set_text('(')
    yield Wait('the invalid expression to be flagged', flagged)

    # Whole words: the capitalised match is part of a longer word, so only the plain one is left
    pane.term.feed(b'cat\r\nCATalog\r\n' + b'filler\r\n' * 40)
    bar.regex_button.set_active(False)
    bar.case_button.set_active(False)
    bar.entry.set_text('cat')
    yield Wait('the newest match of the plain text', lambda: selected() == 'CAT')
    bar.word_button.set_active(True)
    results['whole_word'] = ['CAT', selected()]

    bar.close()
    results['closed'] = [bar.is_open(), pane.term.search_get_regex() is None, flagged()]
    # With the bar closed, F3 belongs to the programs in the terminal (mc, htop)
    results['f3_closed'] = [press_keys(window, 'F3', Gdk.ModifierType(0)), bar.is_open()]

    # The text and the toggles are saved with the terminal and come back without starting a search
    node = pane.to_node()
    restored = build_tree(app, node)
    assert isinstance(restored, Pane)
    results['saved'] = node.get('search')
    results['restored'] = [
        restored.search_bar.entry.get_text(),
        restored.search_bar.word_button.get_active(),
        restored.search_bar.is_open(),
    ]
    # The entry reports the restored text a moment later; that must not start a search either
    restored_bar = restored.search_bar
    reported: list[bool] = []
    restored_bar.entry.connect('search-changed', lambda _entry: reported.append(True))
    yield Wait('the entry to report the restored text', lambda: bool(reported))
    results['restore_searched'] = [
        restored.term.search_get_regex() is not None,
        restored_bar.entry.get_style_context().has_class('error'),
    ]
    # A question left open goes away with its terminal
    restored_bar.ask_to_wrap(True)
    question = restored_bar.dialog
    assert question is not None, 'no question asked'
    restored.closing = True
    restored.destroy()
    results['question_gone'] = [restored_bar.dialog is None, question.get_visible()]
    bar.entry.set_text('')
    bar.word_button.set_active(False)
    results['untouched'] = pane.to_node().get('search')

    # A match on the bottom row, where the prompt is, is counted too
    bar.open()

    def bottom_row() -> str:
        adjustment = pane.term.get_vadjustment()
        last = int(adjustment.get_upper()) - 1
        text, _length = pane.term.get_text_range_format(Vte.Format.TEXT, last, 0, last, pane.term.get_column_count())
        return str(text or '').strip()

    yield Wait('the prompt on the bottom row', lambda: bottom_row() != '')
    prompt = bottom_row()
    bar.entry.set_text(prompt)
    yield Wait('the prompt to be selected', lambda: selected() == prompt)
    # The newest match is the last one, as in "3 of 3", and the count includes the bottom row
    adjustment = pane.term.get_vadjustment()
    everything = pane.term.get_text_range_format(
        Vte.Format.TEXT, int(adjustment.get_lower()), 0, int(adjustment.get_upper()) - 1, pane.term.get_column_count()
    )[0]
    total = str(everything).lower().count(prompt.lower())
    results['bottom_row'] = [bar.status.get_text(), total]
    # Whole words know letters beyond English: "caf" is not a word in "café"
    pane.term.feed('\r\ncafé\r\n'.encode())
    bar.word_button.set_active(True)
    bar.entry.set_text('caf')
    yield Wait('no whole-word match inside café', flagged)
    results['unicode_word'] = [selected(), bar.status.get_text()]

    # An expression that backtracks without end: a notice says the matches are not counted, once
    pane.term.feed(('a' * 40 + '!\r\n').encode() * 50)
    bar.word_button.set_active(False)
    bar.regex_button.set_active(True)
    bar.entry.set_text(r'(a|aa)+$')
    yield Wait('the notice about counting', lambda: bar.notice is not None)
    notice = bar.notice
    assert notice is not None
    results['notice'] = [notice.get_title(), bar.status.get_text(), notice.get_header_bar() is not None]
    notice.response(Gtk.ResponseType.OK)
    bar.find_older()
    results['notice_once'] = [bar.notice is None]

    # Plain text is counted even with a huge number of matches
    pane.term.feed((('zq ' * 40) + '\r\n').encode() * 12000)
    bar.regex_button.set_active(False)
    bar.entry.set_text('zq')
    yield Wait('the newest of many matches', lambda: selected() == 'zq' and bar.status.get_text() != '')
    results['many'] = [bar.status.get_text(), bar.notice is None]

    # After clearing the scrollback (as `clear` does) only what came since is counted, also when far more
    # lines were shown before than the scrollback keeps
    pane.term.feed(b'\x1b[H\x1b[2J\x1b[3J' + b'zw\r\n' * 100)
    yield Wait('the cleared output', lambda: bar.matches() is not None)
    # Scrolled up, a new search still starts from the newest match at the bottom
    adjustment = pane.term.get_vadjustment()
    adjustment.set_value(adjustment.get_lower())
    bar.entry.set_text('zw')
    yield Wait('the newest match after clearing', lambda: selected() == 'zw' and bar.status.get_text() != '')
    results['after_clear'] = bar.status.get_text()
    results['at_bottom'] = adjustment.get_value() == adjustment.get_upper() - adjustment.get_page_size()
    report(**results)
    logout(app)


# --- session files


@scenario
def session_file(app: Application) -> Iterator[Wait]:
    window = first(app)
    three_panes(window)
    tab = window.current_tab()
    assert tab is not None
    path = Path(os.environ['XDG_STATE_HOME']) / 'tab.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tab.to_data(with_size=True)))
    load_session_file(window, str(path))
    saved, loaded = layouts(app)[0]
    report(tabs=len(window.tabs()), same_shape=json.dumps(shape(saved)) == json.dumps(shape(loaded)))
    # Quitting while shells are still starting is not what this test is about
    yield until_settled(app)
    logout(app)


def shape(node: Any) -> Any:
    """A tree without pane ids, which are new for every loaded file."""
    return [node[0], node[1], shape(node[2]), shape(node[3])] if isinstance(node, list) else 'pane'


# --- running


def run(app: Application, steps: Iterator[Wait]) -> None:
    """Advance the scenario whenever the condition it waits for holds."""
    waiting: list[Wait] = []

    def fail(message: str) -> bool:
        report(error=message)
        app.on_signal()
        return STOP_POLLING

    def poll() -> bool:
        try:
            while True:
                if waiting:
                    wait = waiting[0]
                    if not wait.condition():
                        if time.monotonic() - wait.started > wait.timeout:
                            return fail(f'timed out after {wait.timeout:.0f} s waiting for {wait.what}')
                        return KEEP_POLLING
                    waiting.clear()
                try:
                    waiting.append(next(steps))
                except StopIteration:
                    return STOP_POLLING
        except Exception as e:
            # A broken scenario ends the run right away instead of leaving the app open
            return fail(f'{type(e).__name__}: {e}')

    GLib.timeout_add(POLL_MS, poll)


def describe(app: Application) -> str:
    """What the app looks like, for a failure message."""
    windows = app.windows()
    all_panes = [pane for window in windows for tab in window.tabs() for pane in tab.panes()]
    running = sum(pane.child_pid is not None for pane in all_panes)
    return f'{len(windows)} windows, {len(all_panes)} panes, {running} shells running'


def main() -> int:
    app = Application()
    steps = SCENARIOS[sys.argv[1]]
    started = False
    last_seen = 'nothing yet'

    def start() -> bool:
        nonlocal started, last_seen
        last_seen = describe(app)
        if not settled(app):
            return KEEP_POLLING
        started = True
        run(app, steps(app))
        return STOP_POLLING

    def on_shutdown(_app: Application) -> None:
        if not started:
            report(error=f'the app ended before the scenario started; it had {last_seen}')

    # Every scenario starts with the restored (or new) windows ready
    GLib.timeout_add(POLL_MS, start)
    app.connect('shutdown', on_shutdown)
    return int(app.run(sys.argv[:1] + sys.argv[2:]))


if __name__ == '__main__':
    sys.exit(main())
