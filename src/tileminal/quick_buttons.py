"""Quick buttons: an emoji (and an optional label) that sends prewritten text to a terminal.

They are kept in the ``quick_buttons`` setting as a list of ``{"icon", "label", "text", "enter"}``. Every
terminal shows the same buttons for now; ``resolve`` already takes an override, so buttons of a single tab or
terminal can later extend or replace these defaults without changing the format."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

KEY = 'quick_buttons'


@dataclass(frozen=True)
class QuickButton:
    icon: str
    text: str
    label: str = ''
    enter: bool = False  # press Enter after the text, e.g. to send a prompt right away

    def to_config(self) -> dict[str, Any]:
        return {'icon': self.icon, 'label': self.label, 'text': self.text, 'enter': self.enter}

    def tooltip(self, limit: int = 300) -> str:
        """The text it sends, shortened when long, and whether it presses Enter."""
        text = self.text if len(self.text) <= limit else self.text[: limit - 1] + '…'
        return text + (' ⏎' if self.enter else '')


def parse(value: Any) -> list[QuickButton]:
    """The buttons of a setting value; anything that is not a usable button is skipped."""
    if not isinstance(value, list):
        return []
    buttons = []
    for item in value:
        if not isinstance(item, Mapping):
            continue
        icon, text, label = item.get('icon'), item.get('text'), item.get('label', '')
        if not isinstance(text, str) or not text:
            continue
        icon = icon.strip() if isinstance(icon, str) else ''
        label = label.strip() if isinstance(label, str) else ''
        if not icon and not label:
            continue
        buttons.append(QuickButton(icon=icon, text=text, label=label, enter=item.get('enter') is True))
    return buttons


def to_config(buttons: list[QuickButton]) -> list[dict[str, Any]]:
    return [button.to_config() for button in buttons]


def resolve(defaults: list[QuickButton], override: Mapping[str, Any] | None = None) -> list[QuickButton]:
    """The buttons a terminal shows: the defaults, or with an override ``{"mode", "buttons"}`` the
    defaults followed by its buttons ("extend") or only its buttons ("replace")."""
    if not override:
        return list(defaults)
    own = parse(override.get('buttons'))
    return own if override.get('mode') == 'replace' else list(defaults) + own
