"""The quick buttons bar at the bottom of a terminal, and the dialog to set the buttons up."""

from __future__ import annotations

import logging
from collections.abc import Callable

from tileminal._gi import GLib, Gtk
from tileminal.i18n import _, ngettext
from tileminal.quick_buttons import QuickButton, is_blank, is_ready

logger = logging.getLogger(__name__)


class QuickBar(Gtk.FlowBox):
    """A row of quick buttons; hidden while there are none.

    The buttons wrap onto more lines when the terminal is too narrow for them in one, so every button
    stays visible and the terminal never has to be wider than its widest button.
    """

    def __init__(self, on_click: Callable[[QuickButton], object]) -> None:
        super().__init__(
            selection_mode=Gtk.SelectionMode.NONE,
            homogeneous=False,
            min_children_per_line=1,
            max_children_per_line=1000,
            column_spacing=2,
            row_spacing=0,
            no_show_all=True,
        )
        self.get_style_context().add_class('tileminal-quick-bar')
        self.on_click = on_click
        self.buttons: list[QuickButton] = []

    def button_widgets(self) -> list[Gtk.Button]:
        return [child.get_child() for child in self.get_children()]

    def set_buttons(self, buttons: list[QuickButton]) -> None:
        if buttons == self.buttons and self.get_children():
            return
        self.buttons = list(buttons)
        for child in self.get_children():
            child.destroy()
        for each in self.buttons:
            text = ' '.join(part for part in (each.icon, each.label) if part)
            button = Gtk.Button(label=text, relief=Gtk.ReliefStyle.NONE, focus_on_click=False)
            button.set_tooltip_text(each.tooltip())
            button.connect('clicked', lambda _button, quick=each: self.on_click(quick))
            # The flow box's own cell would otherwise take keyboard focus and a highlight of its own
            child = Gtk.FlowBoxChild(can_focus=False)
            child.add(button)
            child.show_all()
            self.add(child)
        self.set_visible(bool(self.buttons))


class ButtonRow(Gtk.Box):
    """One button in the setup dialog: emoji, label, text and whether to press Enter."""

    def __init__(
        self, button: QuickButton, on_move: Callable[[ButtonRow, int], object], on_change: Callable[[], object]
    ) -> None:
        super().__init__(spacing=6, margin=6)
        box = self
        # The entry's own emoji button opens GTK's emoji chooser, so no icon files are needed
        self.icon = Gtk.Entry(text=button.icon, width_chars=6, xalign=0.5, show_emoji_icon=True, name='quick-icon')
        self.icon.set_tooltip_text(_('Emoji'))
        self.label = Gtk.Entry(text=button.label, width_chars=15, name='quick-label')
        self.label.set_placeholder_text(_('Label (optional)'))
        self.text = Gtk.TextView(
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            accepts_tab=False,
            name='quick-text',
            left_margin=6,
            right_margin=6,
            top_margin=4,
            bottom_margin=4,
        )
        self.text.get_buffer().set_text(button.text)
        self.text.set_tooltip_text(_('The text the button sends to the terminal'))
        scroller = Gtk.ScrolledWindow(hexpand=True, min_content_height=48, shadow_type=Gtk.ShadowType.IN)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(self.text)
        self.text_frame = scroller
        self.enter = Gtk.CheckButton(label=_('Press Enter'), active=button.enter, name='quick-enter')
        self.enter.set_tooltip_text(_('Send it right away, as if Enter was pressed after the text'))
        box.pack_start(self.icon, False, False, 0)
        box.pack_start(self.label, False, False, 0)
        box.pack_start(scroller, True, True, 0)
        box.pack_start(self.enter, False, False, 0)
        for symbol, tooltip, step in (('↑', _('Move up'), -1), ('↓', _('Move down'), 1), ('✕', _('Remove'), 0)):
            action = Gtk.Button(label=symbol, relief=Gtk.ReliefStyle.NONE, valign=Gtk.Align.CENTER)
            action.set_tooltip_text(tooltip)
            action.connect('clicked', lambda _button, step=step: on_move(self, step))
            box.pack_start(action, False, False, 0)

        def changed(*_args: object) -> None:
            self.mark_missing(False)
            on_change()

        self.icon.connect('changed', changed)
        self.label.connect('changed', changed)
        self.text.get_buffer().connect('changed', changed)
        self.enter.connect('toggled', changed)

    def mark_missing(self, mark: bool = True) -> None:
        """Mark what this button still needs before it can be shown: an emoji or a label, and its text."""
        button = self.value()
        needs_text = mark and not button.text
        needs_face = mark and not (button.icon or button.label)
        for widget, missing in ((self.text_frame, needs_text), (self.icon, needs_face), (self.label, needs_face)):
            context = widget.get_style_context()
            if missing:
                context.add_class('tileminal-missing')
            else:
                context.remove_class('tileminal-missing')

    def value(self) -> QuickButton:
        buffer = self.text.get_buffer()
        text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)
        return QuickButton(
            icon=self.icon.get_text().strip(),
            text=text,
            label=self.label.get_text().strip(),
            enter=self.enter.get_active(),
        )


class QuickButtonsDialog(Gtk.Dialog):
    """Sets up the quick buttons. Every edit is kept as a draft right away, so closing loses nothing; Save
    shows the finished buttons in the terminals (and writes them to the config file, where they can also be
    edited)."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        published: list[QuickButton],
        draft: list[QuickButton] | None,
        on_save: Callable[[list[QuickButton]], str | None],
        on_draft: Callable[[list[QuickButton]], object],
    ) -> None:
        super().__init__(title=_('Quick Buttons'), transient_for=parent, modal=True, use_header_bar=True)
        self.published = list(published)
        self.on_save = on_save
        self.on_draft = on_draft
        self.draft_timer = 0
        self.set_default_size(760, 420)
        # A cancel response puts it at the start of the header, away from Save
        self.add_button(_('_Close'), Gtk.ResponseType.CANCEL)
        save = self.add_button(_('_Save'), Gtk.ResponseType.OK)
        save.set_tooltip_text(_('Show the finished buttons in the terminals'))
        save.get_style_context().add_class('suggested-action')
        self.set_default_response(Gtk.ResponseType.OK)

        content = self.get_content_area()
        content.set_spacing(8)
        content.set_border_width(12)
        intro = Gtk.Label(
            label=_(
                'Buttons at the bottom of every terminal that send prewritten text to it, e.g. a prompt to an '
                'agent session. Each needs an emoji or a label, and the text to send. Your edits are kept until '
                'you save them to the terminals.'
            ),
            wrap=True,
            xalign=0,
            max_width_chars=90,
        )
        # A plain box, not a list: a list takes the focus for its row when clicked, away from the text boxes
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.empty = Gtk.Label(label=_('No buttons yet'), margin=24, no_show_all=True)
        self.empty.get_style_context().add_class('dim-label')
        lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        lines.pack_start(self.empty, False, False, 0)
        lines.pack_start(self.rows, False, False, 0)
        scroller = Gtk.ScrolledWindow(vexpand=True, shadow_type=Gtk.ShadowType.IN)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.add(lines)
        add = Gtk.Button(label=_('_Add Button'), use_underline=True, name='quick-add')
        add.connect('clicked', lambda _button: self.add_row(QuickButton(icon='', text=''), focus=True))
        self.discard = Gtk.Button(label=_('_Discard Changes'), use_underline=True, name='quick-discard')
        self.discard.set_tooltip_text(_('Go back to the buttons the terminals show'))
        self.discard.connect('clicked', lambda _button: self.discard_changes())
        actions = Gtk.Box(spacing=6)
        actions.pack_start(add, False, False, 0)
        actions.pack_end(self.discard, False, False, 0)
        self.message = Gtk.Label(xalign=0, wrap=True, no_show_all=True, name='quick-message')
        for widget, expand in ((intro, False), (scroller, True), (actions, False), (self.message, False)):
            content.pack_start(widget, expand, expand, 0)
        for button in draft if draft is not None else published:
            self.add_row(button)
        content.show_all()
        self.update_state()
        self.connect('response', self.on_response)
        self.connect('destroy', lambda _dialog: self.store_draft())

    def row_list(self) -> list[ButtonRow]:
        return [row for row in self.rows.get_children() if isinstance(row, ButtonRow)]

    def values(self) -> list[QuickButton]:
        """Every row, finished or not, in order; empty rows left out."""
        return [button for button in (row.value() for row in self.row_list()) if not is_blank(button)]

    def buttons(self) -> list[QuickButton]:
        """The finished buttons, in order: the ones Save shows in the terminals."""
        return [button for button in self.values() if is_ready(button)]

    def add_row(self, button: QuickButton, focus: bool = False) -> None:
        row = ButtonRow(button, self.move, self.changed)
        self.rows.pack_start(row, False, False, 0)
        row.show_all()
        self.changed()
        if focus:
            row.icon.grab_focus()

    def move(self, row: ButtonRow, step: int) -> None:
        if step == 0:
            row.destroy()
        else:
            index = self.row_list().index(row) + step
            if 0 <= index < len(self.row_list()):
                self.rows.reorder_child(row, index)
        self.changed()

    def changed(self) -> None:
        self.update_state()
        # Typing changes a lot in a row: the draft is written once it pauses
        if self.draft_timer:
            GLib.source_remove(self.draft_timer)
        self.draft_timer = GLib.timeout_add(300, self.store_draft)

    def store_draft(self) -> bool:
        if self.draft_timer:
            GLib.source_remove(self.draft_timer)
            self.draft_timer = 0
        self.on_draft(self.values())
        return GLib.SOURCE_REMOVE

    def update_state(self) -> None:
        self.empty.set_visible(not self.row_list())
        self.discard.set_sensitive(self.values() != self.published)

    def discard_changes(self) -> None:
        for row in self.row_list():
            row.destroy()
        for button in self.published:
            self.add_row(button)
        self.message.hide()
        self.store_draft()

    def show_message(self, text: str, error: bool) -> None:
        context = self.message.get_style_context()
        if error:
            context.add_class('error')
        else:
            context.remove_class('error')
        self.message.set_text(text)
        self.message.show()

    def on_response(self, _dialog: Gtk.Dialog, response: int) -> None:
        if response != Gtk.ResponseType.OK:
            self.destroy()
            return
        buttons = self.buttons()
        problem = self.on_save(buttons)
        if problem:
            self.show_message(problem, error=True)
            return
        self.published = buttons
        self.store_draft()
        self.update_state()
        unfinished = [row for row in self.row_list() if not is_ready(row.value()) and not is_blank(row.value())]
        if not unfinished:
            self.destroy()
            return
        # The finished buttons are in the terminals now; the unfinished ones stay here, marked
        for row in unfinished:
            row.mark_missing()
        self.show_message(
            ngettext(
                'Saved. The button marked in red stays a draft here until it has an emoji or a label, and its ' 'text.',
                'Saved. The buttons marked in red stay drafts here until they have an emoji or a label, and '
                'their text.',
                len(unfinished),
            ),
            error=False,
        )
