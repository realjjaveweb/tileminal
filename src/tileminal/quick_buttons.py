"""Quick buttons: an emoji (and an optional label) that sends prewritten text to a terminal.

They are kept in the ``quick_buttons`` setting as a list of ``{"icon", "label", "text", "enter"}``. Every
terminal shows the same buttons for now; ``resolve`` already takes an override, so buttons of a single tab or
terminal can later extend or replace these defaults without changing the format."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tileminal.files import replace_verified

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


# --- drafts: what the setup dialog holds, kept even when it is not saved yet

DRAFT_FILE = 'quick-buttons-draft.json'


def is_blank(button: QuickButton) -> bool:
    return not (button.icon or button.label or button.text)


def is_ready(button: QuickButton) -> bool:
    """Ready to be shown: something to show (an emoji or a label) and something to send."""
    return bool(button.text) and bool(button.icon or button.label)


def parse_draft(value: Any) -> list[QuickButton]:
    """Buttons of a draft, unfinished ones included; only completely empty ones are left out."""
    if not isinstance(value, list):
        return []
    buttons = []
    for item in value:
        if not isinstance(item, Mapping):
            continue
        fields = {name: item.get(name) for name in ('icon', 'label', 'text')}
        icon, label, text = (field if isinstance(field, str) else '' for field in fields.values())
        button = QuickButton(icon=icon.strip(), text=text, label=label.strip(), enter=item.get('enter') is True)
        if not is_blank(button):
            buttons.append(button)
    return buttons


def load_draft(path: Path, published: list[QuickButton]) -> list[QuickButton] | None:
    """The draft, or None when there is none. A draft started from other buttons than the ones shown now
    (e.g. the config file was edited since) is outdated: it is removed, so the newer buttons win."""
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        data = None
    if not isinstance(data, dict) or data.get('base') != to_config(published):
        path.unlink(missing_ok=True)
        return None
    return parse_draft(data.get('buttons'))


def save_draft(path: Path, rows: list[QuickButton], published: list[QuickButton]) -> None:
    """Keep the dialog's rows as a draft; when they are just what is shown already, there is no draft."""
    rows = [row for row in rows if not is_blank(row)]
    if rows == published:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {'base': to_config(published), 'buttons': to_config(rows)}
    replace_verified(path, json.dumps(data, indent=2, ensure_ascii=False) + '\n')
