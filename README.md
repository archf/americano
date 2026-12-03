## The layout(s)

### americano-qwlm (multilingual)

qwlmf yéik[]' <br/>
arstg huep' <br/>
zxcvb nj,./ <br/>

QLWMF YÉIKOK{} <br/>
ARSTG HUPEDP" <br/>
ZXCVB NJ,.? <br/>

### americano-code

qwlmf y:ik[]' <br/>
arstg huep' <br/>
zxcvb nj,./ <br/>

QLWMF YUIKOK{} <br/>
ARSTG HNPEDP" <br/>
ZXCVB ÉJ,.? <br/>

* no Level3(ralt_switch)
* no deadgrave

## Supported platforms

* linux
* windows
* MacOS (using Ukelele app)

## Installation

## Linux

Run `make install`. This will install the layout in `~/.config/xkb` (symlinks)

Then add keyboard to your Desktop Environment.

For gnome-desktop: `make de-gnome`
For mate-desktop: `make de-mate`

And restart your session or logout-login to make it available to your desktop
environnement.

See `make help` for more.

### MacOS

Run `make osx`.

This will:
    - install the layout
    - install DefaultKeyBinding.Dict config
    - install Kanata binary/config and Hammerspoon app-aware companion

Kanata does not start automatically. For driver setup, permissions,
keyboard-grabber switchover, Linux Space→Meta setup, and timing/Hyper knobs:
see [Kanata setup](kanata/README.md).

Top-level component commands are `make kanata-install`, `make kanata-uninstall`,
`make hammerspoon-install`, and `make hammerspoon-uninstall`.
Maintenance commands live in standalone Makefiles: `make -C kanata help` and
`make -C osx/hammerspoon help`. Kanata and Hammerspoon install independently;
`make osx` installs both.
See [Hammerspoon setup](osx/hammerspoon/README.md) for its config, Spoons, and
optional Kanata bridge.

With the Karabiner config in `osx/karabiner/karabiner.json`, tapping either
Option key alone within 250 ms sends plain F15 on release. Hammerspoon routes
F15 to ChatGPT/Gemini dictation; elsewhere it reaches OpenWhispr's F15 hotkey.
Option stays a modifier for chords, including slow ones. Another key, mouse
button, scroll event, or a longer hold cancels the tap. Lazy Option output
suppresses standalone Option events, avoiding a second Hammerspoon tap route.
Existing Ctrl/F15 mappings are unchanged. OpenWhispr must use toggle mode for
these tap-generated F15 strokes to start and stop recording.

Component tests run independently:

```sh
make -C kanata test
make -C osx/hammerspoon test
python3 -m unittest discover -s osx/karabiner/tests -p 'test_*.py'
python3 -m unittest discover -s tests -p 'test_*.py'
```

Root tests verify install/uninstall dispatch and component isolation. The generic
`make/common.mk` supplies shared help/link safety; neither component includes or
invokes the root Makefile or another component's Makefile.

Until the Kanata switchover, the Karabiner `archf` profile includes Americano
home-row modifiers: **a/p → Ctrl**, **r/d → Option**, **t/u → Shift**.
It also mirrors Kanata's **hold l/i → opposite-hand navigation** while waiting
for Kanata 1.13: Ctrl-arrows for panes; add Space or t/d for OS focus; Shift
resizes panes or moves OS windows. Kanata uses the same HRM positions, with Alt
instead of Option on Linux. See
[home-row mapping and temporary Karabiner limits](kanata/README.md#home-row-modifiers).

## Gnome related configuration

```bash
> gsettings list-recursively org.gnome.desktop.input-sources
org.gnome.desktop.input-sources current uint32 0
org.gnome.desktop.input-sources mru-sources [('xkb', 'code'), ('xkb', 'qwlm'), ('xkb', 'us'), ('xkb', 'ca')]
org.gnome.desktop.input-sources per-window false
org.gnome.desktop.input-sources show-all-sources false
org.gnome.desktop.input-sources sources [('xkb', 'qwlm'), ('xkb', 'code'), ('xkb', 'us'), ('xkb', 'ca')]
org.gnome.desktop.input-sources xkb-model 'pc105+inet'
org.gnome.desktop.input-sources xkb-options @as []
```

### Windows installation

Simply run the installer. You can edit the klc file and recompile if you wish.
You will need microsoft keyboad layout creator though.

## XKB and libcommon guide

- NoSymbol → acts as a placeholder if you want to define a later symbol
- VoidSymbol → like a /dev/null symbol : it produces no actions

Useful articles:

- ()[]

## Et voilà!

Feel free to improve!
