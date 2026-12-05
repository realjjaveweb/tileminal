"""The search bar of a terminal: searches the visible screen and the scrollback as you type."""

from __future__ import annotations

import re
from typing import Any

from tileminal._gi import Gdk, GLib, Gtk, Pango, Vte
from tileminal.i18n import _, ngettext
from tileminal.widgets import icon_button

PCRE2_CASELESS = 0x00000008
# VTE refuses a search expression compiled without it
PCRE2_MULTILINE = 0x00000400
ENTER_KEYS = ('return', 'kp_enter', 'iso_enter')


def toggle_button(markup: str, tooltip: str) -> Gtk.ToggleButton:
    """A small toggle with a short text on it, like the options of a code editor's search bar."""
    button = Gtk.ToggleButton(tooltip_text=tooltip, focus_on_click=False)
    button.add(Gtk.Label(label=markup, use_markup=True))
    return button


class SearchBar(Gtk.Box):
    """Search as you type. Enter and F3 go down to the next match, Shift+Enter and Shift+F3 up to the previous
    one. At the last match the bar asks in a dialog whether to continue from the other end. Escape or the search
    button of the terminal closes the bar.

    While closed the bar is hidden, not just collapsed: a hidden widget does not count towards the minimum width
    of its pane, so panes can be as narrow as without a search bar.
    """

    def __init__(self, term: Vte.Terminal) -> None:
        super().__init__(spacing=6)
        self.term = term
        # Wrapping is only switched on for one search at a time, once the user agreed to it
        self.term.search_set_wrap_around(False)
        self.get_style_context().add_class('tileminal-search-bar')
        # Skipped by show_all of the pane; shown by open()
        self.set_no_show_all(True)
        # The direction in which the last step ran out of matches. The terminal drops its selection then, so
        # without this the next step would silently start from the other end.
        self.stopped: bool | None = None
        # The open question about continuing from the other end, if any
        self.dialog: Gtk.MessageDialog | None = None
        # Position of the selected match among all matches, oldest first
        self.index: int | None = None

        self.entry = Gtk.SearchEntry(width_chars=4, placeholder_text=_('Search'))
        self.status = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, xalign=1)
        self.status.get_style_context().add_class('dim-label')
        self.case_button = toggle_button('Aa', _('Match case'))
        self.word_button = toggle_button('<u>ab</u>', _('Match whole word'))
        self.regex_button = toggle_button('.*', _('Regular expression'))
        self.pack_start(self.entry, True, True, 0)
        self.pack_start(self.status, False, False, 0)
        self.pack_start(
            icon_button('tileminal-search-up-symbolic', _('Previous match (Shift+Enter)'), self.find_older),
            False,
            False,
            0,
        )
        self.pack_start(
            icon_button('tileminal-search-down-symbolic', _('Next match (Enter)'), self.find_newer),
            False,
            False,
            0,
        )
        for button in (self.case_button, self.word_button, self.regex_button):
            self.pack_start(button, False, False, 0)
        for child in self.get_children():
            child.show_all()

        # Set while restoring a saved state, which must not start a search
        self.restoring = False
        self.entry.connect('search-changed', lambda _entry: self.search_again())
        self.entry.connect('stop-search', lambda _entry: self.close())
        self.entry.connect('key-press-event', self.on_key_press)
        for button in (self.case_button, self.word_button, self.regex_button):
            button.connect('toggled', lambda _button: self.search_again())

    def is_open(self) -> bool:
        return bool(self.get_visible())

    def open(self) -> None:
        self.show()
        self.entry.grab_focus()

    def close(self) -> None:
        self.hide()
        self.term.search_set_regex(None, 0)
        self.set_error(False)
        self.show_status('')
        self.term.grab_focus()

    def set_error(self, error: bool) -> None:
        style = self.entry.get_style_context()
        if error:
            style.add_class('error')
        else:
            style.remove_class('error')

    def show_status(self, text: str) -> None:
        """The text next to the entry."""
        self.status.set_text(text)
        self.status.set_tooltip_text(text or None)

    def pattern(self) -> tuple[str, bool] | None:
        """The expression for the typed text, and whether it ignores case. None when there is no text."""
        text = self.entry.get_text()
        if not text:
            return None
        pattern = text if self.regex_button.get_active() else GLib.regex_escape_string(text, -1)
        if self.word_button.get_active():
            # Not next to a letter, digit or underscore; unlike \b this also works for text such as "-v"
            pattern = rf'(?<!\w)(?:{pattern})(?!\w)'
        return pattern, not self.case_button.get_active()

    def compile(self) -> bool:
        """Hand the typed text to the terminal. False when there is nothing to search for or the regular
        expression is invalid."""
        found = self.pattern()
        if found is None:
            self.term.search_set_regex(None, 0)
            self.set_error(False)
            self.show_status('')
            return False
        pattern, ignore_case = found
        flags = PCRE2_MULTILINE | (PCRE2_CASELESS if ignore_case else 0)
        try:
            regex = Vte.Regex.new_for_search(pattern, -1, flags)
        except GLib.Error:
            self.term.search_set_regex(None, 0)
            self.set_error(True)
            self.show_status('')
            return False
        self.term.search_set_regex(regex, 0)
        return True

    def matches(self) -> list[str] | None:
        """The text of every match in the scrollback and on the screen, oldest first. The terminal can only
        select one match at a time and does not count them, so they are counted here. None when the
        expression is not one Python reads the same way."""
        found = self.pattern()
        adjustment = self.term.get_vadjustment()
        if found is None or adjustment is None:
            return None
        pattern, ignore_case = found
        try:
            regex = re.compile(pattern, re.MULTILINE | (re.IGNORECASE if ignore_case else 0))
        except re.error:
            return None
        first, last = int(adjustment.get_lower()), int(adjustment.get_upper()) - 1
        text, _length = self.term.get_text_range_format(Vte.Format.TEXT, first, 0, last, -1)
        return [match.group() for match in regex.finditer(text or '') if match.group()]

    def show_position(self, direction: int) -> None:
        """Say which match is selected, for example "3 of 12". ``direction`` is the way the last step went:
        -1 older, 1 newer, 0 a new search."""
        found = self.matches()
        if found is None:
            self.index = None
            self.show_status('')
            return
        total = len(found)
        selected = str(self.term.get_text_selected(Vte.Format.TEXT)) if self.term.get_has_selection() else None
        candidates = [i for i, text in enumerate(found) if text == selected]
        if not candidates:
            self.index = None
            self.show_status(ngettext('%d result', '%d results', total) % total if total else _('No results'))
            return
        # A match with the same text as others is told apart by where the last step should have led
        expected = (self.index + direction) % total if self.index is not None and direction else total - 1
        self.index = min(candidates, key=lambda i: min((i - expected) % total, (expected - i) % total))
        self.show_status(_('%(current)d of %(total)d') % {'current': self.index + 1, 'total': total})

    def get_state(self) -> dict[str, Any]:
        """What to remember about this bar: nothing while it is untouched."""
        state: dict[str, Any] = {
            'text': self.entry.get_text(),
            'matchCase': self.case_button.get_active(),
            'wholeWord': self.word_button.get_active(),
            'regex': self.regex_button.get_active(),
        }
        return state if any(state.values()) else {}

    def set_state(self, state: Any) -> None:
        if not isinstance(state, dict):
            return
        text = state.get('text')
        self.restoring = True
        self.entry.set_text(text if isinstance(text, str) else '')
        self.case_button.set_active(state.get('matchCase') is True)
        self.word_button.set_active(state.get('wholeWord') is True)
        self.regex_button.set_active(state.get('regex') is True)
        self.restoring = False

    def search_again(self) -> None:
        """A new search: starts at the newest match, and wraps around without asking."""
        if self.restoring:
            return
        self.term.unselect_all()
        self.index = None
        self.stopped = None
        self.show_status('')
        if not self.compile():
            return
        self.term.search_set_wrap_around(True)
        found = self.term.search_find_previous()
        self.term.search_set_wrap_around(False)
        self.set_error(not found)
        self.show_position(0)

    def at_end(self, older: bool) -> bool:
        """Whether the selected match is the oldest or the newest one. Asking before searching keeps it selected:
        a search that runs out of matches would drop the selection."""
        found = self.matches() if self.index is not None and self.term.get_has_selection() else None
        if not found or self.index is None:
            return False
        return self.index == 0 if older else self.index == len(found) - 1

    def step(self, older: bool, wrap: bool = False) -> None:
        """Go to the next older or newer match. After the last one, ask before starting from the other end."""
        if not self.compile():
            return
        self.show_status('')
        if not wrap and (self.stopped is older or self.at_end(older)):
            self.stopped = older
            self.ask_to_wrap(older)
            return
        self.term.search_set_wrap_around(wrap)
        found = self.term.search_find_previous() if older else self.term.search_find_next()
        self.term.search_set_wrap_around(False)
        self.stopped = None
        if found:
            self.set_error(False)
            self.show_position(-1 if older else 1)
        elif wrap or self.matches() == []:
            self.set_error(True)
            self.show_status(_('No results'))
        else:
            self.set_error(False)
            self.stopped = older
            self.ask_to_wrap(older)

    def ask_to_wrap(self, older: bool) -> None:
        """Ask in a dialog, like a browser does, whether to carry on from the other end."""
        if self.dialog is not None:
            return
        window = self.get_toplevel()
        dialog = Gtk.MessageDialog(
            transient_for=window if isinstance(window, Gtk.Window) else None,
            modal=True,
            message_type=Gtk.MessageType.QUESTION,
            text=_('Reached the top') if older else _('Reached the bottom'),
            secondary_text=_('Continue from the bottom?') if older else _('Continue from the top?'),
        )
        dialog.add_buttons(_('Cancel'), Gtk.ResponseType.CANCEL, _('Continue'), Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)
        dialog.connect('response', self.on_wrap_answer, older)
        self.dialog = dialog
        dialog.show()

    def on_wrap_answer(self, dialog: Gtk.MessageDialog, response: int, older: bool) -> None:
        dialog.destroy()
        self.dialog = None
        if response == Gtk.ResponseType.OK:
            self.step(older, wrap=True)
        # Selecting the entry's text would take the selection away from the match that was just found
        self.entry.grab_focus_without_selecting()

    def find_older(self) -> None:
        self.step(True)

    def find_newer(self) -> None:
        self.step(False)

    def on_key_press(self, _entry: Gtk.Entry, event: Gdk.EventKey) -> bool:
        if (Gdk.keyval_name(event.keyval) or '').lower() not in ENTER_KEYS:
            return False
        # Like F3: Enter goes down to the next match, Shift+Enter up to the previous one
        self.step(bool(event.state & Gdk.ModifierType.SHIFT_MASK))
        return True
