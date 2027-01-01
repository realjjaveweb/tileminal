# Tileminal

## Do you like Tileminal?

Star it, watch it, follow it, Share it with a friend! :-) If we can gather sufficient user base,
<br>we may actually get to release this as a **snap package**! :-)

Tileminal is made by an indie developer, in spare time. If it makes your days a little easier, please consider
[supporting it on Ko-fi](https://ko-fi.com/javeweb): a small monthly support is what lets me keep working on it
in the long run. A one-time coffee (or a car, or a house :-)) is very welcome too. Thank you! :-)

[![Support me on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/javeweb)

---


A terminal for Linux with tabs, splits, and a memory: close it, reboot, open it again,
and your windows, tabs, splits and folders are all where you left them.

![Tileminal with two tabs, the first one split into three terminals, searching a log in one of them](docs/screenshot.png)

## Install

On a standard Ubuntu desktop (24.04 and newer) everything it needs is already installed:

```sh
git clone https://github.com/realjjaveweb/tileminal.git
cd tileminal
sh install.sh
```

It asks whether to pin Tileminal to the dock; after that it's in the app grid like any other app, and
`tileminal` works in a terminal.

`install.sh` only creates the `tileminal` command, the menu entry and the icon; the app itself runs from the
folder you cloned, so `git pull` updates it. `sh install.sh --uninstall` removes it again. You can also skip
installing and just run `python3 tileminal` from the folder.

If something is missing, the installer tells you. On Debian and Ubuntu that's:

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-vte-2.91
```

## How to use it

- **Split** a terminal with the two buttons at the top left, or Ctrl+Shift+E (right) and Ctrl+Shift+O (down).
  Each split terminal gets a small title bar with its own split, maximize and close buttons.
- **Rearrange** by dragging a terminal's title bar onto another terminal. Drop it on an edge to put it on that
  side, or in the middle to swap the two. Drop it on another tab's label to move it to that tab.
- **Move to another tab** with Move to Tab in the little ⌄ menu of a terminal (that terminal) or of a tab (all
  its terminals, after asking when there are several). They go to the right of the other tab's terminals, or
  below them when the window is too narrow for that, and keep running; a tab left without terminals closes.
- **Rename** a tab or a terminal with the little ⌄ next to its title. Leave the name empty to go back to the
  terminal's own title.
- **Search** text in a terminal with Ctrl+Shift+F or the magnifier button (in the window title bar, and in each
  terminal's own title bar when it is split): it searches the screen and the scrollback as you type, with
  toggles for matching case, whole words and regular expressions. It shows which match you are on, for example
  "3 of 12", and asks in a dialog before continuing from the other end after the last one. Each terminal
  remembers its last search, even after a restart.
- **Zoom** the terminal you are in with Ctrl+Plus and Ctrl+Minus, and go back to normal size with Ctrl+0 (also in
  the menu). Every terminal keeps its own zoom.
- **Reopen** something you closed by accident with the clock button, or Ctrl+Shift+Z for the last one.
- **Quit All** (in the menu, or *Quit* on the dock icon) closes everything and brings all of it back next time.
- **Closing asks first** when a program other than the shell still runs in the terminal, tab or window (or
  anywhere, for Quit All), and names it, e.g. "claude"; an idle shell closes right away.
- **Save a tab** to a file, or open one as a new tab, from the menu - handy for layouts you set up often.
- **Quick buttons** at the bottom of every terminal send prewritten text to it with one click, e.g. a prompt you
  often give an agent session. Set them up with *Quick Buttons…* in the menu: an emoji (from the emoji picker)
  or a label, the text, and whether to press Enter after it. Edits are kept as a draft until *Save* shows them
  in the terminals, so closing the dialog loses nothing.
- **About Tileminal** in the menu shows the version and build, and system details to copy into a bug report.

### Shortcuts

| Keys | |
| --- | --- |
| Ctrl+Shift+E / Ctrl+Shift+O | Split right / down |
| Ctrl+Shift+W | Close terminal |
| Alt+arrows | Move between terminals |
| Ctrl+Shift+T | New tab |
| Ctrl+PgUp / Ctrl+PgDn | Previous / next tab |
| Ctrl+Shift+PgUp / Ctrl+Shift+PgDn | Move tab left / right |
| Alt+1 … Alt+9 | Jump to tab |
| Ctrl+Shift+N | New window |
| Ctrl+Shift+Q | Close window |
| Ctrl+Shift+Z | Reopen the last closed terminal, tab or window |
| Ctrl+Shift+C / Ctrl+Shift+V | Copy / paste |
| Ctrl+Shift+F | Search in the terminal: Enter or F3 for the next match down, Shift+Enter or Shift+F3 for the previous one up, Esc to close, or use the search button |
| Ctrl+Plus / Ctrl+Minus / Ctrl+0 | Zoom in / zoom out / normal size |

Ctrl+click opens links. Double-click a tab to rename it, middle-click to close it.

Right-click opens the terminal's menu. Programs that use the mouse themselves (full-screen apps such as Claude
Code, mc or vim with mouse support) get the right-click instead, the same as in other terminals: there,
right-click text the program selected to copy it, and Shift+right-click opens the menu.

Dropping files on a terminal, e.g. from the file manager, pastes their paths, quoted for the shell; so you can
drop an image into an agent session the same way as in other terminals.

## What comes back

| You... | Next start |
| --- | --- |
| log out, reboot, crash, or use Quit All | everything |
| close the last window and it has splits or tabs | that window |
| close the last window and it's a single terminal | a fresh window |
| close a terminal, a tab or one of several windows | nothing - it's in the closed list |

The session is saved to `~/.local/state/tileminal/session.json` whenever something changes. A new version only
replaces the old one after it has been written and read back successfully, and the last 10 versions are kept
in `history/` next to it, so a crash or a full disk can't wipe your layout.

## Settings

`~/.config/tileminal/config.json`, created on the first start. Open it from the menu and use *Reload Config*
after editing.

| Setting | Default | |
| --- | --- | --- |
| `font` | `null` | e.g. `"Monospace 12"`; `null` follows the desktop's monospace font |
| `color_scheme` | `"dark"` | `"dark"`, `"light"`, or your own `{"foreground", "background", "palette"}` |
| `cursor_shape` | `"block"` | `"block"`, `"ibeam"` or `"underline"` |
| `scrollback_lines` | `10000` | |
| `pane_headers` | `"splits"` | title bars only on split terminals, or `"always"` |
| `quick_buttons` | `[]` | `[{"icon", "label", "text", "enter"}]`, set up from the menu with *Quick Buttons…* |
| `closed_history` | `20` | how many closed things to remember |
| `session_history` | `10` | how many old session versions to keep |
| `autosave_interval` | `5` | seconds |

## Command line

```
tileminal                    restore the last session
tileminal --fresh            start empty
tileminal -w DIR             open a window in DIR
tileminal --session FILE     open a saved session file as a tab
tileminal -w DIR -- CMD ...  run a command in a new terminal in DIR; its shell stays open afterwards
```

The new terminal is split off the current tab of the last used window, to the right of its bottom right
terminal, so it comes last in reading order; when no window is open, it gets a window of its own. The command
runs in your interactive shell, so it sees the same environment as one typed at the prompt;
Ctrl+C stops just the command. It is never run again when the session is restored. This also makes Tileminal
usable as the default terminal for `xdg-terminal-exec`, and for "open in terminal" launchers of file managers.

Each shell gets a `TERMINAL_PANE_ID` environment variable that stays the same across restarts, handy for
per-terminal history files or scripts.

## Contributing

Setup, the checks to run, tests, code layout and translations are in [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
