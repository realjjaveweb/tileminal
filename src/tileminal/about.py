"""The About dialog: which version and build is running, and the system it runs on (for bug reports)."""

from __future__ import annotations

import json
import os
import platform
from collections.abc import Mapping
from pathlib import Path

from tileminal import APP_ID, APP_NAME, __version__
from tileminal._gi import Gdk, GdkPixbuf, GLib, Gtk, Vte
from tileminal.i18n import _

WEBSITE = 'https://realjjaveweb.github.io/tileminal/'
DONATION = 'https://ko-fi.com/javeweb'
# The folder the app runs from, with the app icon in data/; the snap contains the same tree
SOURCE = Path(__file__).resolve().parents[2]
# Written by the CI snap build (never committed): the GitHub Actions run number and the commit it built
BUILD_FILE = Path(__file__).with_name('build.json')


def build(path: Path = BUILD_FILE) -> str:
    """The CI build this copy comes from, e.g. "build 57 (a779662)"; empty for anything not built by CI."""
    try:
        data = json.loads(path.read_text())
        run, commit = str(data['run']), str(data['commit'])
    except (OSError, ValueError, KeyError, TypeError):
        return ''
    return f'build {run} ({commit[:7]})' if run and commit else ''


def system_information(environ: Mapping[str, str] = os.environ) -> str:
    """The versions that matter when something behaves differently on another system."""
    display = Gdk.Display.get_default()
    # e.g. GdkWaylandDisplay
    backend = type(display).__name__.removeprefix('Gdk').removesuffix('Display') if display is not None else '-'
    gtk = f'{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}'
    vte = f'{Vte.get_major_version()}.{Vte.get_minor_version()}.{Vte.get_micro_version()}'
    built = build()
    lines = [
        f'{APP_NAME} {__version__}' + (f', {built}' if built else ''),
        f'GTK {gtk}, VTE {vte}, Python {platform.python_version()}',
        f'{backend}, {environ.get("XDG_CURRENT_DESKTOP") or "-"}',
    ]
    return '\n'.join(lines)


def system_details() -> Gtk.Frame:
    """The system information in a titled frame, folded away by default, with a button to copy it into a bug
    report. The title folds it out; the folded content keeps its width, so unfolding only adds height."""
    text = system_information()
    label = Gtk.Label(label=text, selectable=True, justify=Gtk.Justification.CENTER, name='system-information')
    copy = Gtk.Button(label=_('Copy'), halign=Gtk.Align.CENTER)
    copy.connect('clicked', lambda _button: Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1))
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=10)
    box.pack_start(label, False, False, 0)
    box.pack_start(copy, False, False, 0)
    # Sliding keeps the folded content's width reserved; with no duration it opens and closes at once
    revealer = Gtk.Revealer(
        transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, transition_duration=0, reveal_child=False
    )
    revealer.add(box)
    toggle = Gtk.Expander(label=_('System details'), name='system-details-toggle')
    frame = Gtk.Frame(label_widget=toggle, label_xalign=0.5, margin_start=24, margin_end=24, margin_bottom=12)
    frame.add(revealer)

    def on_toggled(*_args: object) -> None:
        expanded = toggle.get_expanded()
        revealer.set_reveal_child(expanded)
        # A folded frame would be a flat empty box under its title
        frame.set_shadow_type(Gtk.ShadowType.ETCHED_IN if expanded else Gtk.ShadowType.NONE)

    toggle.connect('notify::expanded', on_toggled)
    on_toggled()
    return frame


def set_logo(dialog: Gtk.AboutDialog) -> None:
    """The app icon from the source tree: the icon theme only has it once installed, and never in the snap."""
    try:
        dialog.set_logo(GdkPixbuf.Pixbuf.new_from_file_at_size(str(SOURCE / 'data' / f'{APP_ID}.svg'), 96, 96))
    except GLib.Error:
        dialog.set_logo_icon_name(APP_ID)


def about_dialog(parent: Gtk.Window | None) -> Gtk.AboutDialog:
    built = build()
    # No authors or other credits: GTK would add a Credits page just for them
    dialog = Gtk.AboutDialog(
        transient_for=parent,
        modal=True,
        program_name=APP_NAME,
        version=f'{__version__}\n{built}' if built else __version__,
        comments=_('Terminal with tabs, splits and a session that survives restarts'),
        website=WEBSITE,
        website_label=_('Website'),
        license_type=Gtk.License.MIT_X11,
        copyright='© 2026 Tileminal authors',
    )
    set_logo(dialog)
    content = dialog.get_content_area()
    support = Gtk.Button(label=_('Support Tileminal on Ko-fi ☕'), halign=Gtk.Align.CENTER, margin_bottom=6)
    # The highlighted button of the dialog, so it is not overlooked
    support.get_style_context().add_class('suggested-action')
    support.connect('clicked', lambda _button: Gtk.show_uri_on_window(dialog, DONATION, Gtk.get_current_event_time()))
    details = system_details()
    # Only these: the content area also holds the dialog's own hidden pages, e.g. the empty Credits page
    for widget in (support, details):
        content.pack_start(widget, False, False, 0)
        widget.show_all()
    header = dialog.get_header_bar()
    if header is not None:
        # Without credits the page switcher in the title is hidden but still takes the title's place
        header.set_custom_title(None)
    # The dialog would focus the first button, which draws a focus frame around it; nothing needs the focus here
    dialog.connect('map', lambda each: GLib.idle_add(each.set_focus, None))
    dialog.connect('response', lambda each, _response: each.destroy())
    return dialog
