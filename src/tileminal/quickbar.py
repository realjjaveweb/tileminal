"""The quick buttons bar at the bottom of a terminal, and the dialog to set the buttons up."""

from __future__ import annotations

import logging
from collections.abc import Callable

from tileminal._gi import Gtk
from tileminal.i18n import _
from tileminal.quick_buttons import QuickButton, parse, to_config

logger = logging.getLogger(__name__)


class QuickBar(Gtk.Box):
    """A row of quick buttons; hidden while there are none."""

    def __init__(self, on_click: Callable[[QuickButton], object]) -> None:
        super().__init__(spacing=2, no_show_all=True)
        self.get_style_context().add_class('tileminal-quick-bar')
        self.on_click = on_click
        self.buttons: list[QuickButton] = []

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
            button.show()
            self.pack_start(button, False, False, 0)
        self.set_visible(bool(self.buttons))


class ButtonRow(Gtk.Box):
    """One button in the setup dialog: emoji, label, text and whether to press Enter."""

    def __init__(self, button: QuickButton, on_move: Callable[[ButtonRow, int], object]) -> None:
        super().__init__(spacing=6, margin=6)
        box = self
        # The entry's own emoji button opens GTK's emoji chooser, so no icon files are needed
        self.icon = Gtk.Entry(text=button.icon, width_chars=6, xalign=0.5, show_emoji_icon=True, name='quick-icon')
        self.icon.set_placeholder_text('🙂')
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
    """Sets up the quick buttons; saving writes them to the config file, where they can also be edited."""

    def __init__(
        self, parent: Gtk.Window | None, buttons: list[QuickButton], on_save: Callable[[list[QuickButton]], str | None]
    ) -> None:
        super().__init__(title=_('Quick Buttons'), transient_for=parent, modal=True, use_header_bar=True)
        self.on_save = on_save
        self.set_default_size(760, 420)
        self.add_button(_('_Cancel'), Gtk.ResponseType.CANCEL)
        save = self.add_button(_('_Save'), Gtk.ResponseType.OK)
        save.get_style_context().add_class('suggested-action')
        self.set_default_response(Gtk.ResponseType.OK)

        content = self.get_content_area()
        content.set_spacing(8)
        content.set_border_width(12)
        intro = Gtk.Label(
            label=_(
                'Buttons at the bottom of every terminal that send prewritten text to it, e.g. a prompt to an '
                'agent session. Each needs an emoji or a label, and the text to send.'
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
        add = Gtk.Button(label=_('_Add Button'), use_underline=True, halign=Gtk.Align.START, name='quick-add')
        add.connect('clicked', lambda _button: self.add_row(QuickButton(icon='', text=''), focus=True))
        self.error = Gtk.Label(xalign=0, wrap=True, no_show_all=True)
        self.error.get_style_context().add_class('error')
        for widget, expand in ((intro, False), (scroller, True), (add, False), (self.error, False)):
            content.pack_start(widget, expand, expand, 0)
        for button in buttons:
            self.add_row(button)
        content.show_all()
        self.update_empty()
        self.connect('response', self.on_response)

    def row_list(self) -> list[ButtonRow]:
        return [row for row in self.rows.get_children() if isinstance(row, ButtonRow)]

    def add_row(self, button: QuickButton, focus: bool = False) -> None:
        row = ButtonRow(button, self.move)
        self.rows.pack_start(row, False, False, 0)
        row.show_all()
        self.update_empty()
        if focus:
            row.icon.grab_focus()

    def move(self, row: ButtonRow, step: int) -> None:
        if step == 0:
            row.destroy()
            self.update_empty()
            return
        index = self.row_list().index(row) + step
        if 0 <= index < len(self.row_list()):
            self.rows.reorder_child(row, index)

    def update_empty(self) -> None:
        self.empty.set_visible(not self.row_list())

    def buttons(self) -> list[QuickButton]:
        """The usable buttons, in order; rows still missing their text, or both emoji and label, are left out."""
        return parse(to_config([row.value() for row in self.row_list()]))

    def on_response(self, _dialog: Gtk.Dialog, response: int) -> None:
        if response == Gtk.ResponseType.OK:
            problem = self.on_save(self.buttons())
            if problem:
                self.error.set_text(problem)
                self.error.show()
                return
        self.destroy()
