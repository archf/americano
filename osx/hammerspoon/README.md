# Hammerspoon

Personal macOS configuration. Install the Hammerspoon app separately; these
targets only manage configuration and repository Spoons. Kanata is not required
to install, uninstall, or test this component.

## Install

From the repository root:

```sh
make hammerspoon-install
```

Or from this directory: `make install`.
Links this directory to `~/.hammerspoon`; moves existing config to
`.hammerspoon.bak` without overwriting backups. Start/reload Hammerspoon manually
and grant Accessibility in System Settings → Privacy & Security.

`HAMMERSPOON_CONFIG_HOME` overrides the config link location.

## Uninstall

```sh
make hammerspoon-uninstall
```

Or from this directory: `make uninstall`.
Only removes a config symlink pointing to this checkout; restores `.bak` config
when undoing that link. Replaced configs and orphaned backups stay untouched.
Does not quit or uninstall the app, remove repository Spoons, or change Kanata.
Use the same `HAMMERSPOON_CONFIG_HOME` override as installation.

## Maintenance

From this directory:

```sh
make help
make spoons
make test
```

`spoons` clones or updates PaperWM, ActiveSpace, WarpMouse, and Swipe under
`Spoons/`. Existing checkouts update with `git pull --ff-only`.

## Tests

Requires Python 3 and Lua 5.3+. `make test` runs config install/uninstall safety
tests and mocked run-or-raise/window-cycle and dictation-router tests. It
excludes bridge tests.
No GUI session, Kanata binary/config, Karabiner config, or root Makefile required.

## Kanata bridge

`kanata.lua` is an optional runtime integration, started by `init.lua`.
When using it, install and run [Kanata](../../kanata/README.md) separately.
Kanata owns keyboard rules; Hammerspoon supplies app context and mouse events
over `127.0.0.1:5829`. Hammerspoon runs in the user GUI session; macOS Kanata runs
separately with its required driver and permissions.

### Job 1: select app-specific keyboard layers

The bridge watches foreground-app activation and sends `ChangeLayer`.
These mappings select rules defined in Kanata's `macos.kbd`, not in Hammerspoon:

| Foreground app | Kanata layer |
| --- | --- |
| Chrome / Firefox, exact bundle IDs | `browser` |
| Other Chrome / Firefox bundle-prefix matches, including web-app variants | `browser-tabs` |
| Apple Terminal / iTerm2 | `terminal` |
| Alacritty | `alacritty` |
| Executable `/usr/local/bin/nvim-qt` | `editor` |
| Slack | `slack` |
| Finder and Finder bundle-prefix matches | `finder` |
| OpenCode desktop | `opencode` |
| Other apps or no foreground app | `base` |

App-layer selection enables these keyboard differences:

- In `browser`, `terminal`, `alacritty`, and `editor`, Caps supplies Control for
  normal chords and right Ctrl supplies Control rather than Command.
- In `terminal`, `alacritty`, and `editor`, physical right Option on the built-in
  keyboard supplies Control rather than right Command.
- In `browser`, selected Ctrl+letter/punctuation/editing shortcuts forward to
  Command shortcuts. Plain Ctrl+M (Americano M, physical R) sends unmodified
  Return; plain Ctrl+H is suppressed rather than hiding the app.
- In `browser` and `browser-tabs`, Option+1…9 without extra modifiers sends
  Command+1…9. The prefix-only `browser-tabs` layer does not enable full-browser
  Ctrl forwarding or mouse-click rewriting.
- In `alacritty`, Insert sends Ctrl+Shift+V instead of Command+V.
- In `slack`, Home/End sends Ctrl+A / Ctrl+K.
- In `finder`, Delete sends Command+Backspace.
- In `opencode`, keys match what OpenCode Desktop does on Ubuntu with Caps as
  Ctrl. Caps or Right Command alone + ` sends Ctrl+` (terminal toggle) and
  + Backspace sends Option+Backspace (delete previous word). Caps alone +
  Left/Right/Delete sends Option+same (word motion or delete; Shift extends).
  Right Command + arrows keeps Ctrl+arrows. Other Caps chords, including
  Americano a/e/k/u, keep Command: Desktop has no Ctrl+A/E/K/U line editing
  outside macOS.

The bridge also checks the selected layer once per second and resyncs after a
config reload. It does not overwrite held `nav-left` / `nav-right` overlays.

### Job 2: cancel modifier-alone actions on mouse chords

While connected and ready, left, right, and other mouse-button presses send
`ActOnFakeKey` for the virtual `mouse-chord` key. Kanata defines that key as `XX`
(no output); its press makes pending tap-hold actions resolve as a chord.

This prevents a short Caps+click also emitting Escape, physical left-Option+click
also triggering Mission Control, or Fn+click also emitting Escape when the key
is released. Without these notifications, a mouse-only chord can still look
like a modifier tapped alone before its timeout.

### Job 3: rewrite browser Ctrl+click

Hammerspoon rewrites the mouse event itself: **left Ctrl + left click →
Command + left click**. Requires a connected, ready bridge, `browser` app
context, and the mouse event's left-Control raw flag. Right Control alone and
`browser-tabs` context do not match.

Other event modifiers are preserved. The rewrite is latched through left-button
release, even if focus or physical modifier state changes during the click.

### What remains independent

The bridge is not needed for Linux Kanata, home-row modifiers, NAV overlays,
Space chords, or ordinary modifier swaps. Kanata handles Ctrl+mouse
Back/Forward → Page Up/Down natively; side-button remapping is not implemented
by this bridge. App-specific exceptions above still need a layer selector.

Hammerspoon window cycling, run-or-raise, AeroSpace/PaperWM integration, and the
dictation router do not consume the bridge. Kanata's held Command+F15 dictation
chord reaches the router independently of the socket.

### Protocol and repository boundary

The runtime contract is newline-delimited JSON over TCP, not shared files:

| Message | Contract |
| --- | --- |
| `{"RequestLayerNames":{}}` | Server replies with `LayerNames.names`; bridge requires `base`, `browser`, `browser-tabs`, `terminal`, `alacritty`, `editor`, `slack`, `finder`, and `opencode` before enabling routing/mouse jobs. |
| `{"ChangeLayer":{"new":"browser"}}` | Select the app-specific base layer (`browser` shown as an example). |
| `{"RequestCurrentLayerName":{}}` | Server replies with `CurrentLayerName.name`; held `nav-left` / `nav-right` overlays are left alone. |
| `{"ActOnFakeKey":{"name":"mouse-chord","action":"Tap"}}` | Notify Kanata of a mouse chord; matching virtual key must exist. |
| Server `ConfigFileReload` event | Bridge re-requests layer names and resyncs app context. |

Kanata must listen on `127.0.0.1:5829`; the macOS `run` target sets this port.
Readiness checks layer names, not the virtual-key definition. Keep `mouse-chord`
and its cancellation behavior compatible when changing Kanata configs.

Moving Hammerspoon config to another repo preserves these jobs if `kanata.lua`,
its startup call, and this protocol stay intact. Keep bridge implementation,
tests, and this documentation with Hammerspoon. No shared checkout, root
Makefile, or cross-repo install/test target is needed. Update documentation links
when the destination repo is known.

### Disconnect, stopping, and verification

- On disconnect, Kanata keeps its last app layer; it does not fall back to
  `base`. Stopping in a browser can leave browser shortcuts applied in a terminal.
- Mouse notifications and click rewriting stop while disconnected. The bridge
  retries connection once per second and revalidates layer names on reconnect.
- Stop explicitly with `kanataBridge.stop()` in the Hammerspoon console.
  The current startup call runs it again on Hammerspoon reload. Before removing
  the client permanently, restart Kanata into `base` or provide another layer
  selector; keyboard remapping otherwise continues without app tracking.
- Test shortcuts just after app changes and fast Caps+click releases. App/mouse
  notifications cross an async socket, unlike Karabiner's per-event app query.

Run mocked protocol/routing/mouse tests with `make bridge-test` from this
directory. These require no running Kanata instance or Kanata config and are
excluded from `make test`. Mocks do not verify real focus/HID timing; test the
jobs interactively before switching remappers or removing the bridge.

The Kanata TCP server is loopback-only and unauthenticated. Other local processes
can change layers, inject configured virtual keys, or request config reloads.
Do not expose it to the network.
