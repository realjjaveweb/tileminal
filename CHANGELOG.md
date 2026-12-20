# Changelog

## 1.6.0 - 2026-12-19

- Move to Tab: move a terminal, or all terminals of a tab, into another tab from the ⌄ menu of the terminal or
  the tab, or by dropping a terminal's title bar on another tab's label; the terminals keep running, a tab left
  empty closes, and moving a tab with several terminals asks first
- Quick buttons no longer make terminals wider: they wrap onto more lines when there is no room, so
  terminals side by side can be narrow again and the window no longer grows past the screen
- A window restored bigger than the largest screen is made to fit it

## 1.5.0 - 2026-12-13

- Quick buttons: emoji buttons at the bottom of every terminal that send prewritten text, with or without
  Enter; set up with Quick Buttons… in the menu or in the config file

## 1.4.4 - 2026-12-13

- Closing a terminal, tab or window, or Quit All, asks first when a program other than the shell still runs,
  and names it; an idle shell closes right away

## 1.4.3 - 2026-12-13

- Files dropped on a terminal, e.g. from the file manager, paste their quoted paths, as in other terminals

## 1.4.2 - 2026-12-13

- Website: a side menu (a Contents button on phones), feature cards, a section per feature with more
  screenshots, and the settings and session tables from the README

## 1.4.1 - 2026-12-12

- The snap built by CI downloads as a zip named after its version, e.g. `tileminal_1.4.1_amd64.zip`

## 1.4.0 - 2026-12-12

- Run a command in a new terminal of the last used window: `tileminal -w DIR -- COMMAND`, also as an
  `xdg-terminal-exec` terminal

## 1.3.1 - 2026-12-12

- The build line code is kept apart from the About dialog, so its tests run without GTK

## 1.3.0 - 2026-12-12

- About dialog with the version, the CI build it comes from and system details to copy

## 1.2.1 - 2026-12-12

- Fixed: in programs that use the mouse (e.g. full-screen apps such as Claude Code), right-click goes to the
  program, the same as in other terminals, so text it selected can be copied; Shift+right-click opens the
  menu there

## 1.2.0 - 2026-12-05

- Search in each terminal, with match case, whole word and regular expressions, a match counter and a
  question before wrapping around; each terminal remembers its last search

## 1.1.0 - 2026-11-29

- Asturian, Spanish and Catalan translations

## 1.0.1 - 2026-11-18

- Fixed: a crash on start without the GNOME settings schemas, or with GLibUnix lacking signal_add
- Fixed: the snap package missed Python and the SVG icon loader, its shells exited at once and its menu
  entry had no icon

## 1.0.0 - 2026-11-17

First release.

- Tabs, windows and splits with draggable dividers
- Pane title rows with rename, split, maximize and close; drag a pane by its title to move or swap it
- Names for windows, tabs and panes, defaulting to the terminal title
- Session restore of every window, tab, split and working directory after logout, reboot or a crash
- Quit All, and the dock's Quit, keep everything; closing the last window keeps it when it has splits or tabs
- Recently Closed panes, tabs and windows, shown as a tree of their tabs, splits and folders
- Session files: save a tab to a file, open one as a tab
- Session file written atomically after a read-back check, with the previous versions kept
- Settings file with font, colours, cursor, scrollback and history sizes
- Installer with optional pinning to the dock, and a snap package recipe
- Ready for translations (gettext), with a template of all UI texts
