"""Asking before closing terminals that still run a program, as other terminals do, and before moving a whole
tab of terminals."""

from __future__ import annotations

from collections.abc import Callable

from tileminal._gi import Gtk
from tileminal.i18n import _, ngettext
from tileminal.running import describe


def confirm_close(
    parent: Gtk.Window | None, question: str, programs: list[str], button: str, on_confirm: Callable[[], object]
) -> None:
    """Run ``on_confirm`` right away when no program runs; otherwise only once the user agrees."""
    if not programs:
        on_confirm()
        return
    detail = ngettext(
        'Still running: {programs}. Closing stops it.',
        'Still running: {programs}. Closing stops them.',
        len(set(programs)),
    ).format(programs=describe(programs))
    ask(parent, question, detail, button, on_confirm, destructive=True)


def ask(
    parent: Gtk.Window | None,
    question: str,
    detail: str,
    button: str,
    on_confirm: Callable[[], object],
    destructive: bool = False,
) -> None:
    """A question with Cancel (the default) and ``button``; ``on_confirm`` runs only once the user agrees."""
    dialog = Gtk.MessageDialog(
        transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION, text=question, secondary_text=detail
    )
    dialog.add_button(_('_Cancel'), Gtk.ResponseType.CANCEL)
    accept = dialog.add_button(button, Gtk.ResponseType.ACCEPT)
    accept.get_style_context().add_class('destructive-action' if destructive else 'suggested-action')
    dialog.set_default_response(Gtk.ResponseType.CANCEL)

    def answered(_dialog: Gtk.Dialog, response: int) -> None:
        dialog.destroy()
        if response == Gtk.ResponseType.ACCEPT:
            on_confirm()

    dialog.connect('response', answered)
    dialog.show()
