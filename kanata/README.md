# Kanata

Keyboard remapping below the OS layout. Keep americano/XKB/Ukelele installed:
Kanata does not replace character layouts.

## Install

```sh
make kanata-install
make -C kanata check
```

`make kanata-install` (or `make -C kanata install`):

- Downloads **v1.12.0** with `gh release download`; verifies the release's SHA-256 checksum.
- Installs the binary with command execution disabled at `/usr/local/bin/kanata`.
- Links this directory to `${XDG_CONFIG_HOME:-$HOME/.config}/kanata`;
  moves existing config to `.bak` without overwriting backups.
- Starts nothing; leaves Karabiner config untouched.

Only `kanata-install` and `kanata-uninstall` are exposed at the root.
Use `make -C kanata help` for maintenance. Installation and tests do not require
Hammerspoon or Karabiner configuration. macOS still requires the VirtualHIDDevice
driver described below.

### Uninstall

```sh
make kanata-uninstall
```

Stop foreground Kanata first. Kanata uninstall removes the executable at
`KANATA_INSTALL_DIR/kanata` (sudo only if needed), disables/stops and removes the
Linux user unit at `KANATA_SERVICE_DIR/kanata.service`, and removes the config
link. It restores `.bak` configs only when undoing links to this checkout.
Replaced configs and orphaned config backups stay untouched. Binary and service
paths are treated as managed output: replacements at those paths are removed
without content checks; binary symlinks are removed without deleting their targets.
Missing files are a no-op. Service-stop failures abort cleanup before deleting
the unit, binary, or config link. No service backups are created or restored;
existing `kanata.service.bak` files stay untouched.
Use the same install/config/service directory overrides as installation.

Drivers, Linux groups/memberships, udev rules, and module setup remain because
other remappers may share them. **Security:** Raw-input read/injection privileges
remain after uninstall. Revoke them separately if no longer needed.

### Requirements and overrides

- Dependencies: authenticated `gh`, `unzip`, `shasum` (Ubuntu: `libdigest-sha-perl`).
- Tests: Python 3 and Lua 5.3+.
- `KANATA_BIN=kanata`: resolve through PATH.
- `KANATA_INSTALL_DIR`: binary install directory.
- `KANATA_CONFIG_HOME`: config link location.

### Platforms and versions

- Bash `OSTYPE`: `darwin*` selects macOS; otherwise Linux.
- Assets: macOS Apple Silicon/Intel, Linux x86-64. Installer requests the matching
  asset; GitHub reports availability. Without an asset, build from the same Rust tag.
- Supported pair: `KANATA_VERSION=v1.12.0`, `KANATA_DRIVER_VERSION=6.2.0`.
  Driver version means **Karabiner-DriverKit-VirtualHIDDevice package**, not
  Karabiner-Elements.
- macOS install/foreground startup checks installed manager/daemon versions and
  extension activation/enabling. `make -C kanata driver-check` checks separately;
  never changes drivers.
- Before upgrading both pins, review release notes and rerun behavior tests:
  minor Kanata releases can change timing and driver protocols.

## Linux

Uses evdev/uinput under X11 and Wayland. `make kanata-install` includes one-time
`make -C kanata linux-permissions` setup ([upstream guide](https://github.com/jtroo/kanata/blob/v1.12.0/docs/setup-linux.md)):

- Creates missing `input`/`uinput` groups; adds the login user without replacing
  memberships or deleting groups. Override `KANATA_USER` for another account.
- Sets uinput to group-writeable `0660`; persists module loading; reloads its udev rule.
- Uses sudo for setup, not Kanata. Binary/config-only installation leaves permissions unchanged.

**Security:** Membership in these groups lets programs under your account read
raw input and inject keystrokes. Do not grant it to untrusted accounts or run
untrusted programs. No world-writeable permissions are used.

1. Log out and back in after setup. Restart the user systemd manager if lingering kept old groups.
2. Stop `udevmon`/interception or any remapper owning the same keyboard.
3. Run `make -C kanata run`; stop with Ctrl+C. Stop the user service first if
   already running: `systemctl --user stop kanata.service`.

### Optional user service

To install, enable, and start the service after binary/permission setup:

```sh
make -C kanata service
systemctl --user status kanata.service
journalctl --user -u kanata.service
```

- `make -C kanata service` installs the unit, reloads systemd, then runs
  `systemctl --user enable --now kanata.service`. Command failures fail Make.
- `make install` does not call `service` or start remapping. Run `service` as
  your user, not `sudo make`, so it uses your user manager. Stop competing
  remappers before starting it.
- Copies checked-in [`kanata.service`](kanata.service) unchanged; overwrites an
  existing unit without creating a `.bak`. Save custom units separately first.
- Unit uses `/usr/local/bin/kanata` and `%E/kanata/linux.kbd`. For a user service,
  `%E` resolves to systemd's XDG config root, normally `$HOME/.config`.
- `KANATA_BIN`, `KANATA_INSTALL_DIR`, and `KANATA_CONFIG_HOME` overrides do not
  rewrite the static unit. For non-default paths, edit the unit or use
  `systemctl --user edit kanata.service` to override `ExecStart`:

  ```ini
  [Service]
  ExecStart=
  ExecStart=/custom/bin/kanata --no-wait --cfg "/custom/config/kanata/linux.kbd"
  ```

  Drop-ins created with `systemctl edit` are not removed by uninstall.
- Service restarts on failure, not successful emergency exit.
- `KANATA_SERVICE_DIR`: unit directory override.
- Disable autostart: `systemctl --user disable --now kanata.service`.

### App-layer switchers

- Hyprkan/kanata-switcher switch app layers; they are not remappers.
- Linux config has no per-app layers; installs neither switcher nor TCP server.
- For future per-app behavior, [`kanata-switcher`](https://github.com/7mind/kanata-switcher)
  covers GNOME/KDE/COSMIC/wlroots/X11; review its GNOME extension setup.
  Hyprkan covers wlroots/X11. Keep future TCP listeners loopback-only.

## macOS switchover

Before switching:

- Keep Karabiner active until Kanata **1.13** is released; verify driver compatibility.
- Update Kanata/driver pins; rerun validation against released 1.13.

Do not downgrade the installed Karabiner driver to run this pinned 1.12 config.

1. Install/activate **Karabiner-DriverKit-VirtualHIDDevice v6.2.0**,
   [the driver compatible with Kanata v1.12.0](https://github.com/pqrs-org/Karabiner-DriverKit-VirtualHIDDevice/releases/tag/v6.2.0).
   Review compatibility before replacing a newer driver: version changes can break
   Karabiner-Elements.
2. Keep the VirtualHIDDevice daemon running, separately from Karabiner's keyboard
   grabber. For the standalone driver package, follow
   [upstream daemon setup](https://github.com/jtroo/kanata/blob/v1.12.0/docs/setup-macos.md).
3. In System Settings → Privacy & Security, grant the installed Kanata binary
   **Input Monitoring** and **Accessibility**.
4. Inspect keyboard names with `sudo kanata --list`:
   - Old profile ignores USB `1423:37904` and `1452:34304`; add their exact names
     to `macos-dev-names-exclude` in `macos.kbd` before running.
   - Kanata skips Karabiner virtual keyboards automatically.
   - Built-in terminal behavior matches `Apple Internal Keyboard`; adjust if needed.
5. Disable Karabiner-Elements **Modify events** for keyboards Kanata will own,
   or quit its remapper. Noop profiles can still grab devices. Do not split rules
   between both tools on one keyboard.
6. Run `make -C kanata run`.

### App routing and startup

Kanata runs without an app-layer client. For per-app layers, mouse-chord
cancellation, and browser Ctrl+click forwarding, configure an optional client
separately. The [Hammerspoon bridge documentation](../osx/hammerspoon/README.md#kanata-bridge)
describes those jobs and affected shortcuts.

The macOS client contract is newline-delimited JSON over `127.0.0.1:5829`, the
app layers `base`, `browser`, `browser-tabs`, `terminal`, `alacritty`, `editor`,
`slack`, `finder`, and `opencode`, and virtual key `mouse-chord` (no output; cancels pending
modifier-alone actions). Keep `nav-left` / `nav-right` overlays intact when
syncing app context. This protocol does not require a shared repository or
cross-component install/test targets.

Without a connected client, Kanata keeps its current app layer, not necessarily
`base`; stopping a client in a browser can leave browser rules active elsewhere.
Restart Kanata into `base` or use another layer selector when removing the
client. Migration details live in `macos.kbd` comments.

**Security:** The TCP server has no authentication. It is bound to loopback,
but other local processes can change layers, inject configured virtual keys,
or request config reloads. Do not expose this port to the network. The installed
binary has command execution compiled out; keep privileged config and binary
paths under your control.

- No boot service installed. Test interactively first; then follow upstream launchd
  instructions with `--port 127.0.0.1:5829` in Kanata daemon args.
- Kanata/VirtualHIDDevice daemon need root.
- Prefer no automatic restart after successful emergency exit.

## Keyboard maps and tuning

Config comments explain behavior, timing, and edge cases:

* [`settings.kbd`](settings.kbd): each timing/modifier option, independently for Space and HRM.
* [`roles.kbd`](roles.kbd): americano letter roles, release-aware holds, shortcut bypass.
* [`nav.kbd`](nav.kbd): symmetric direction clusters, OS selectors, Shift behavior.
* [`linux.kbd`](linux.kbd) / [`macos.kbd`](macos.kbd): platform actions and macOS migration.

Edit → `make -C kanata check` → restart. OS layout still owns letters/accents.

### Left Alt tap (Linux)

- Alone, released within `linux-alt-tap-ms` (default 250 ms): sends only `Pause`,
  Hex's dictation shortcut ([setup](../../dictation/README.md#shortcut)). Alt is
  not sent, so app menus don't open.
- Held longer, or with a key or mouse button pressed after it: Alt. With a
  modifier, mouse button or NAV already held: Alt at once. A letter already held
  doesn't count: the tap still sends `Pause`.
- Right Alt and home-row Alt (`r`/`d`) never send `Pause`.
- `linux.kbd` maps left/middle/right mouse buttons to themselves so a click
  resolves a pending hold. Quick Caps+click is therefore Ctrl+click. A click
  within `space-hold-ms` of pressing Space waits until Space resolves; pointer
  motion does not wait.

### Home-row modifiers

Names are **Americano letters**, not QWERTY keycaps. Both hands emit the same
left-side modifier to avoid macOS right-modifier special cases.

| Americano | Physical QWERTY | Linux hold | macOS hold |
| --- | --- | --- | --- |
| `a` / `p` | `a` / `;` | Ctrl | Control |
| `r` / `d` | `s` / `l` | Alt | Option |
| `t` / `u` | `f` / `j` | Shift | Shift |

- Taps keep letters; former `s`/`e` HRMs type normally. Both `t`/`u` holds emit left Shift.
- macOS Space keeps its independent Command+right Option action.
- NAV `l`/`i`, selectors, and OS-focus chords are unchanged.
- Browser Ctrl→Cmd forwarding applies, except plain Ctrl+M → Return (details below).
- Timing: 120 ms prior idle; 225 ms hold timeout; 180 ms tap/repress repetition.
- Before timeout: opposite-hand nested press+release activates hold; releasing HRM
  first keeps a typing roll. Same/unknown-hand input types normally.
- Already-output Ctrl/Alt/Meta bypasses HRM for shortcuts. Physical Shift stays usable.

### Temporary Karabiner adapters

- Selected `archf` profile enables HRM/NAV adapters while waiting for Kanata 1.13.
- Requires **Karabiner-Elements 16+** for conditional replay.
- Keep Americano OS layout selected: rules use physical positions.
- Do not enable the original QWERTY HRM rule too; its Command/Shift positions differ.

#### Home-row adapter

- Adapts [Greg's release-aware home-row mods](https://ke-complex-modifications.pqrs.org/?rule=json%2Fhome_row_mods.json):
  same six positions, 225 ms hold timeout.
- Import: [`americano_home_row_mods.json`](../osx/karabiner/assets/complex_modifications/americano_home_row_mods.json).
- Replays two-key typing rolls; treats same/unknown-hand input as typing before timeout.
- Bypasses already-modified Ctrl/Option/Cmd shortcuts; preserves browser Ctrl→Cmd forwarding.
- Same-hand pairs/triples within **50 ms** combine modifiers; press together, not sequentially.
- Physical Shift/Caps Lock are optional; `t`/`u` also provide Shift HRMs.

#### Navigation adapter

- Separate enabled rule, **before HRM and Space2Hyper**; preserve order when importing.
- Import: [`americano_navigation.json`](../osx/karabiner/assets/complex_modifications/americano_navigation.json).
- Hold `l` or `i` separately; taps keep letters:

| Hold Americano | Physical trigger | Left / up / down / right | Physical direction keys | Alternate OS selector |
| --- | --- | --- | --- | --- |
| `l` | `e` | `u` / `i` / `e` / `d` | `j` / `i` / `k` / `l` | `t` (physical `f`) |
| `i` | `i` | `r` / `l` / `s` / `t` | `s` / `e` / `d` / `f` | `d` (physical `l`) |

- After **230 ms**, directions emit exact **Ctrl+arrows** for Neovim/tmux.
- Add **Space** or alternate selector → exact **Command+right Option+arrows** for AeroSpace focus.
- Either physical Shift adds Shift: pane resizing in Ctrl mode, window movement in
  OS mode. Shift passes through normally outside NAV.
- Other modifiers pressed after NAV entry are stripped from directions;
  modifier-first `l`/`i` shortcuts bypass NAV.
- Enter NAV **before** selectors. Selectors emit nothing; NAV Space is not Hyper
  and cannot open the app switcher.
- Selector flags are independent: releasing one of two held selectors keeps OS mode;
  releasing both restores Ctrl mode.
- Releasing `l`/`i` ends NAV immediately, even with directions/selectors held.
  Consumed selectors stay silent until release clears their flag; cannot sustain NAV
  or become modifiers.

#### Differences from Kanata

- No prior-idle/tap-repress guard: long letter presses can become HRM/NAV during
  typing; tap then hold does not repeat letters.
- Early nested chords replay on follower release, not press.
- Upstream replay limitations require hardware testing of fast three-key rolls
  and Shift changes during replay.
- If rolls lose letters, raise `hrm-hold-ms`/`nav-hold-ms`, regenerate, validate both configs.

#### Generate and validate

Python 3 standard library only; no downloads/dependencies. Works on macOS/Linux:

```sh
make karabiner-generate
make karabiner-check
```

- `karabiner-generate`: runs `osx/karabiner/generate_home_row_mods.py`.
- `karabiner-check`: runs `--check`; fails on stale outputs without writing.
- Reads `hrm-hold-ms`/`nav-hold-ms` from `settings.kbd`; updates both importable assets
  and selected profile's HRM/NAV rules only. Leaves other rules/profiles/devices unchanged.
- Run from this repo; neither target invokes the daemon, installs, or restarts remappers.
- Script's top comments explain hold/replay timing, simultaneous HRM combo window,
  and excluded Kanata-only guards.
- `make karabiner` links full config for fresh setups; linked configs should reload automatically.
- In EventViewer, test taps, fast words, rolls vs nested chords, Cmd+Tab, combined
  HRMs, Shift, browser shortcuts, both NAV clusters/selectors, and release ordering.
- Never run adapters alongside Kanata on the same keyboard. After validating
  switchover, disable both temporary Americano rules; no version check disables them.

### Prevent accidental application hiding (macOS)

- macOS Kanata/selected Karabiner profile suppress exact **Command+H** in every app,
  with either Command. Caps Lock does not bypass suppression.
- Shift/Option/Control variants stay unchanged, including Finder Command+Shift+H
  and Option+Command+H (hide other apps).
- Plain browser Ctrl+H is also blocked where forwarded to Command+H, including
  early Karabiner HRM chords. Ctrl+Shift+H/Ctrl+Option+H keep Command forwarding.
- Ctrl+H elsewhere and Linux are unchanged; no Backspace mapping or Hammerspoon handler.

### Browser Ctrl+M sends Return (macOS)

- Firefox/Chrome: plain **Ctrl+M → unmodified Return**, not Command+M (minimize).
  Applies to either Ctrl/both Ctrl HRMs, including early nested Karabiner chords.
  Caps Lock does not bypass it.
- Americano M is physical QWERTY `r`; physical `m` stays in the normal browser forwarder.
- Kanata/generated Karabiner HRM chords keep extra-modifier forwarding.
- Experiment: physical `r` is excluded from Karabiner's regular browser forwarder;
  regular Ctrl+Shift+M/other extra-modifier variants pass through. Plain Ctrl+M → Return stays active.
- Actual Command+M, terminal, other apps, and Linux are unchanged.

### Mouse side buttons

- Kanata/selected Karabiner profile: **Ctrl + Mouse Back → Ctrl + Page Up**;
  **Ctrl + Mouse Forward → Ctrl + Page Down** (either Ctrl; standard buttons 4/5).
- Extra modifiers preserved; plain clicks unchanged. Matches effective output Ctrl,
  not physical labels; app-specific Caps/right-Ctrl rules still apply.
- Linux: `linux-device-detect-mode any` grabs mouse-like devices.
  Explicit `linux-dev` paths must include keyboard and mouse.
- macOS: `mbck`/`mfwd` in `defsrc` enables native Kanata mouse input, independent of
  Hammerspoon's socket. Hammerspoon handles app routing/Ctrl+left-click, not side buttons.
- Karabiner: enable mouse **Modify events** in Devices if disabled.
- Test both buttons, either Ctrl, repeated clicks, Ctrl released before mouse button;
  check no normal Back/Forward action also fires.

### Fn and Space chords

#### Fn

- Alone: Escape on release within `fn-alone-ms` (default 1000 ms).
- Normal chords remain available; another key/macOS mouse-chord notification cancels Escape.
- Kanata delays Escape 5 ms so Fn releases first.
- Requires exposed Fn events; many Linux laptops handle Fn entirely in firmware.

#### Space (macOS Kanata)

- **Any key pressed while Space is down immediately activates Hyper** (Command + right Option),
  even after recent typing/Space re-press.
- Space+Tab removes Option → **Cmd+Tab**. Command stays down between Tabs until
  Space release; Shift reverses cycling.
- Space+backtick also removes Option → **Cmd+backtick**, cycling windows within
  the current app. Shift reverses cycling; Command stays down until Space release.
- Ordinary Tab/backtick and NAV's silent Space selector unchanged.

#### Space2Hyper (Karabiner)

Rule: [`osx/karabiner/karabiner.json`](../osx/karabiner/karabiner.json).

- Hyper activates via `to_if_held_down` after the rule's local hold gate (140 ms);
  Kanata's `space-hold-ms` is separate. Keep the held-down and delayed-action
  timeouts equal to the gate.
- A lone Space press released within the tap timeout (`to_if_alone`, 400 ms)
  types Space even after the gate; Hyper is lazy and posts nothing without a
  chord. This tolerates slow presses on the built-in keyboard.
- Space+Tab/backtick before the gate activates Command immediately on key-down;
  no Space replay. Each key sends Cmd+same key, then re-arms sticky right Command
  (non-modifier keys consume sticky modifiers). Command stays down between taps
  until Space release, including when Shift changes to reverse cycling. Right
  Command keeps this path separate from dictation's sticky left Command. Explicit Command
  on both output events prevents a release while re-arming sticky Command.
- Early-path Tab/backtick events are discrete taps; holding either does not
  auto-repeat. A different non-modifier key consumes sticky Command; the next
  Tab/backtick re-arms it. The held-Hyper path retains normal key repeat.
- Space+Tab/backtick after the gate removes Option from held Hyper; Command remains
  down between taps until Space release. Tab cycles apps; backtick cycles windows
  within the current app. Shift reverses cycling on both paths; Tab/backtick can
  be mixed during one Space hold.
- Space-down variable: 0 = inactive/disarmed, 1 = pending/held Hyper,
  2 = early-chord Command. Tab/backtick handlers must precede the Space manipulator
  so either early chord selects state 2 before delayed cancellation checks state 1.
- Other key within gate: cancels Hyper for that press; replays plain Space in either release order.
- Space-only press within the tap timeout: Space. Hold past the tap timeout
  without chord: leaves nothing behind.
- Holding past gate after early chord disarm cannot activate Hyper; release/repress Space.
- `to_after_key_up` clears early-chord sticky Command, then resets the guard;
  Space tap resets the guard before `halt`.
  Do not add `key_up_value: 0` to the initial guard: Karabiner releases initial `to`
  outputs before evaluating `to_if_held_down`, clearing the guard and suppressing Hyper.
  Regression tests model this order.
- `make karabiner-generate`/`make karabiner-check` validate a positive local gate,
  a tap timeout at least as long, held-only Hyper, typing replay, Tab/backtick priority, release cleanup.
  [`osx/karabiner/tests/test_karabiner.py`](../osx/karabiner/tests/test_karabiner.py) covers taps, rolls, held chords,
  early/repeated/mixed Tab/backtick, Shift changes, both release orders, leftovers.
  Verify real ordering in Karabiner-EventViewer and macOS app/window cycling.
- Linux keeps prior-idle/repress guards and release-aware Space behavior;
  home-row/NAV guards unchanged.

## Neovim and tmux receivers

- Parent dotfiles: smart-splits v3 (Neovim 0.11+) + `backend-tmux`, eagerly loaded
  to mark tmux panes before navigation.
- Ctrl-arrows traverse Neovim windows, then tmux panes; wrap at configured outer edges.
  Replace local-only mappings in normal/visual/operator/terminal modes;
  unshifted insert mappings unchanged. Hidden-buffer cycling stays separate from window focus.
- Parent [`tmux.conf`](../../tmux.conf) uses backend's TPM plugin: forward Ctrl-arrows
  to marked Neovim panes; otherwise focus neighbors. Copy-mode pane focus replaces
  Ctrl-Up/Down scrolling. No separate smart-splits bindings file needed.
- Ctrl-Shift arrows resize shell panes/Neovim windows with tmux fallback, replacing
  tab/line movement. Neovim modes: normal/visual/operator/insert/terminal.
- Alt-arrows, Ctrl+L, Ctrl+Space prefix unchanged.

Setup:

1. Install both Neovim plugins with `:Lazy install`; restart Neovim.
2. Install TPM plugin with prefix+I; reload: `tmux source-file "$HOME/dotfiles/tmux.conf"`.
3. Run `:checkhealth smart-splits` for backend detection.
4. Verify terminals send standard Ctrl-arrow sequences (Alacritty already does).
   On macOS, disable Mission Control Ctrl-arrow shortcuts if they consume input;
   no system shortcut settings are changed here.

## Verify / recover

```sh
make -C kanata test
# Optional upstream state-machine simulation tests:
cargo install --locked --git https://github.com/jtroo/kanata --tag v1.12.0 kanata-sim
KANATA_SIMULATOR="$HOME/.cargo/bin/kanata_simulated_input" make -C kanata test
```

### Test coverage

- `make -C kanata check`: syntax validation without device access.
- Setup: installation, inline backup/link safety, driver mismatch/activation,
  Linux permissions/user service (mocked system tools).
- Simulator: tap/hold/idle, Fn, immediate macOS Space chords/app switching,
  symmetric NAV, selectors, Shift, modifier release, app-layer outputs.
  Excludes real DriverKit, app-focus timing, hardware device matching.
- Parent [`nvim/tests/smart_splits.lua`](../../nvim/tests/smart_splits.lua): actual
  local/terminal navigation/resizing and TPM forwarding on an isolated server.

Hammerspoon bridge tests run separately; see [bridge testing](../osx/hammerspoon/README.md#kanata-bridge).
Karabiner adapter/NAV tests run separately:
`python3 -m unittest discover -s osx/karabiner/tests -p 'test_*.py'` from the repo root.

Run from parent dotfiles root, with plugin checkout paths:

```sh
SMART_SPLITS_CORE=/path/to/smart-splits.nvim \
SMART_SPLITS_TMUX=/path/to/backend-tmux \
env -u TMUX -u TMUX_PANE nvim --headless -u NONE -i NONE -l nvim/tests/smart_splits.lua
```

### Manual checks

Test each remapper separately; never let both grab the same keyboard.

- Typing: fast words/spaces, especially `a p r d t u l i`; hold Space after pause; repeat Space.
- Routing: Caps/Escape/dictation; browser ↔ terminal ↔ Finder/Slack; Ctrl+click;
  app-specific paste; unplug/reconnect keyboard.
- NAV: both direction clusters; Space vs `t`/`d` selectors; Shift; Neovim ↔ shell panes.
- macOS Space: quick chords after typing; repeated/mixed Space+Tab/backtick;
  Shift before/after cycling starts; Space released before Tab/backtick.
- Fn: alone vs Fn+function keys. If macOS also opens Globe-key action, set
  "Press Fn/Globe key to" → "Do Nothing".

### Recovery

Emergency exit: hold **physical Left Ctrl + Space + Escape** together (before remapping).

To roll back:

1. Stop Kanata.
2. If using an app-layer client, stop it separately; see its setup documentation.
3. Restore Karabiner keyboard grabbing if returning to that remapper. Original config remains intact.
