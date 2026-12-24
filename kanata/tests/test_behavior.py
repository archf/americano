import os
from pathlib import Path
import subprocess
import tempfile
import unittest


KANATA = Path(__file__).resolve().parents[1]
SIMULATOR = os.environ.get("KANATA_SIMULATOR")


@unittest.skipUnless(
    SIMULATOR, "Set KANATA_SIMULATOR to enable upstream state-machine tests"
)
class BehaviorTests(unittest.TestCase):
    def output(self, platform, sequence):
        with tempfile.TemporaryDirectory(prefix="kanata-sim-test-") as directory:
            sim = Path(directory) / "input.txt"
            sim.write_text(sequence + " t:300")
            result = subprocess.run(
                [
                    SIMULATOR,
                    "-c",
                    str(KANATA / f"{platform}.kbd"),
                    "-s",
                    str(sim),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return [
                line.removeprefix("out:")
                for line in result.stdout.splitlines()
                if line.startswith("out:")
            ]

    def presses(self, platform, sequence):
        modifiers = {
            "LCtrl",
            "RCtrl",
            "LAlt",
            "RAlt",
            "LGui",
            "RGui",
            "LShift",
            "RShift",
        }
        held = set()
        presses = []
        for event in self.output(platform, sequence):
            key = event[1:]
            if key in modifiers:
                if event[0] == "↓":
                    held.add(key)
                else:
                    held.discard(key)
            elif event[0] == "↓":
                presses.append((key, frozenset(held)))
        self.assertFalse(held, f"Stuck modifiers after: {sequence}")
        return presses

    def test_space_tap(self):
        for platform in ["linux", "macos"]:
            with self.subTest(platform=platform):
                self.assertEqual(
                    self.output(platform, "t:300 d:spc t:30 u:spc"),
                    ["↓Space", "↑Space"],
                )

    def test_linux_ctrl_mouse_side_buttons(self):
        for button, key in [("mbck", "PgUp"), ("mfwd", "PgDown")]:
            for modifier, output in [("lctl", "LCtrl"), ("rctl", "RCtrl")]:
                with self.subTest(button=button, modifier=modifier):
                    self.assertEqual(
                        self.presses(
                            "linux",
                            f"d:{modifier} d:{button} t:20 u:{button} u:{modifier}",
                        ),
                        [(key, frozenset({output}))],
                    )

    def test_mac_native_ctrl_mouse_side_buttons(self):
        for layer in ["browser", "terminal", "editor"]:
            for button, key in [("mbck", "PgUp"), ("mfwd", "PgDown")]:
                for modifier, output in [("caps", "LCtrl"), ("rctl", "RCtrl")]:
                    for shift in [False, True]:
                        for ctrl_first in [False, True]:
                            with self.subTest(
                                layer=layer,
                                button=button,
                                modifier=modifier,
                                shift=shift,
                                ctrl_first=ctrl_first,
                            ):
                                first, last = (
                                    (modifier, button)
                                    if ctrl_first
                                    else (button, modifier)
                                )
                                self.assertEqual(
                                    self.presses(
                                        "macos",
                                        f"ls:{layer} t:300 d:{modifier} t:20 "
                                        + ("d:lsft " if shift else "")
                                        + f"d:{button} t:20 u:{first} t:20 u:{last} "
                                        + ("u:lsft" if shift else ""),
                                    ),
                                    [
                                        (
                                            key,
                                            frozenset(
                                                {output}
                                                | ({"LShift"} if shift else set())
                                            ),
                                        )
                                    ],
                                )

    def test_space_roll_uses_platform_policy(self):
        sequence = "t:300 d:spc t:30 d:a t:30 u:spc t:30 u:a"
        self.assertEqual(
            self.output("linux", sequence), ["↓Space", "↓A", "↑Space", "↑A"]
        )
        self.assertEqual(
            self.output("macos", sequence),
            ["↓LGui", "↓RAlt", "↓A", "↑LGui", "↑RAlt", "↑A"],
        )

    def test_linux_recent_typing_forces_space_even_when_held(self):
        self.assertEqual(
            self.output(
                "linux", "t:300 d:a t:30 u:a t:30 d:spc t:30 d:b t:180 u:b u:spc"
            ),
            ["↓A", "↑A", "↓Space", "↓B", "↑B", "↑Space"],
        )

    def test_idle_hold_uses_platform_action_and_releases_it(self):
        sequence = "t:300 d:spc t:200 d:a t:30 u:a u:spc"
        self.assertEqual(self.output("linux", sequence), ["↓LGui", "↓A", "↑A", "↑LGui"])
        self.assertEqual(
            self.output("macos", sequence),
            ["↓LGui", "↓RAlt", "↓A", "↑A", "↑LGui", "↑RAlt"],
        )

    def test_double_space_uses_platform_policy(self):
        sequence = "t:300 d:spc t:30 u:spc t:50 d:spc t:300 u:spc"
        self.assertEqual(
            self.output("linux", sequence), ["↓Space", "↑Space", "↓Space", "↑Space"]
        )
        self.assertEqual(
            self.output("macos", sequence),
            ["↓Space", "↑Space", "↓LGui", "↓RAlt", "↑LGui", "↑RAlt"],
        )

    def test_mac_space_chords_are_immediate_after_idle_typing_and_repress(self):
        for prefix, prior in [
            ("t:300", []),
            ("d:b t:20 u:b t:20", [("B", frozenset())]),
            ("t:300 d:spc t:30 u:spc t:30", [("Space", frozenset())]),
        ]:
            for key, output in [
                ("a", "A"),
                ("e", "E"),
                ("i", "I"),
                ("c", "C"),
                ("down", "Down"),
                ("tab", "Tab"),
                ("grv", "Grave"),
            ]:
                with self.subTest(prefix=prefix, key=key):
                    mods = {"LGui"} if key in {"tab", "grv"} else {"LGui", "RAlt"}
                    self.assertEqual(
                        self.presses(
                            "macos", f"{prefix} d:spc t:10 d:{key} t:20 u:{key} u:spc"
                        ),
                        prior + [(output, frozenset(mods))],
                    )

    def test_mac_space_tab_keeps_command_down_between_tabs(self):
        sequence = "t:300 d:spc t:10 d:tab t:20 u:tab t:10 d:tab t:20 u:tab t:10 u:spc"
        output = self.output("macos", sequence)
        self.assertEqual(
            [event for event in output if event[1:] == "LGui"], ["↓LGui", "↑LGui"]
        )
        self.assertEqual(
            self.presses("macos", sequence), [("Tab", frozenset({"LGui"}))] * 2
        )

    def test_mac_space_tab_releases_command_with_space_before_tab(self):
        output = self.output("macos", "t:300 d:spc t:10 d:tab t:20 u:spc t:10 u:tab")
        self.assertEqual(output, ["↓LGui", "↓RAlt", "↑RAlt", "↓Tab", "↑LGui", "↑Tab"])

    def test_mac_space_tab_shift_and_app_layers(self):
        for layer in [
            "base",
            "browser",
            "browser-tabs",
            "terminal",
            "alacritty",
            "editor",
            "slack",
            "finder",
            "opencode",
        ]:
            for shift, modifier in [("lsft", "LShift"), ("rsft", "RShift")]:
                with self.subTest(layer=layer, shift=shift):
                    self.assertEqual(
                        self.presses(
                            "macos",
                            f"ls:{layer} d:{shift} d:spc t:10 d:tab "
                            f"t:20 u:tab u:spc u:{shift}",
                        ),
                        [("Tab", frozenset({"LGui", modifier}))],
                    )
        # Shift can also be added after the switcher is already open.
        sequence = (
            "t:300 d:spc t:10 d:tab t:20 u:tab d:lsft "
            "t:10 d:tab t:20 u:tab u:lsft u:spc"
        )
        self.assertEqual(
            self.presses("macos", sequence),
            [("Tab", frozenset({"LGui"})), ("Tab", frozenset({"LGui", "LShift"}))],
        )
        self.assertEqual(
            [event for event in self.output("macos", sequence) if event[1:] == "LGui"],
            ["↓LGui", "↑LGui"],
        )

    def test_mac_space_tab_preserves_base_changes_and_nav_selectors(self):
        self.assertEqual(
            self.presses(
                "macos",
                "ls:browser t:300 d:spc t:10 d:tab t:20 u:tab "
                "ls:terminal d:tab t:20 u:tab u:spc",
            ),
            [("Tab", frozenset({"LGui"}))] * 2,
        )
        for trigger in ["e", "i"]:
            with self.subTest(trigger=trigger):
                self.assertEqual(
                    self.presses(
                        "macos",
                        f"t:300 d:{trigger} t:300 d:spc t:10 "
                        f"d:tab t:20 u:tab u:spc u:{trigger}",
                    ),
                    [("Tab", frozenset())],
                )
        # Home-row Shift is independent of Space's Command+Option chord.
        self.assertEqual(
            self.presses("macos", "t:300 d:j t:300 d:tab t:20 u:tab u:j"),
            [("Tab", frozenset({"LShift"}))],
        )

    def test_mac_space_backtick_shift_app_layers_repeat_and_release_order(self):
        for layer in [
            "base",
            "browser",
            "browser-tabs",
            "terminal",
            "alacritty",
            "editor",
            "slack",
            "finder",
            "opencode",
        ]:
            for delay in [10, 200]:
                for shift, modifier in [
                    (None, None),
                    ("lsft", "LShift"),
                    ("rsft", "RShift"),
                ]:
                    for first, last in [("grv", "spc"), ("spc", "grv")]:
                        with self.subTest(
                            layer=layer, delay=delay, shift=shift, first=first
                        ):
                            sequence = (
                                f"ls:{layer} t:300 "
                                + (f"d:{shift} " if shift else "")
                                + f"d:spc t:{delay} d:grv t:20 u:grv "
                                + f"t:10 d:grv t:20 u:{first} t:10 u:{last} "
                                + (f"u:{shift}" if shift else "")
                            )
                            mods = {"LGui"} | ({modifier} if modifier else set())
                            self.assertEqual(
                                self.presses("macos", sequence),
                                [("Grave", frozenset(mods))] * 2,
                            )
                            self.assertEqual(
                                [
                                    e
                                    for e in self.output("macos", sequence)
                                    if e[1:] == "LGui"
                                ],
                                ["↓LGui", "↑LGui"],
                            )

    def test_mac_space_mixed_tab_backtick_keeps_command_when_shift_changes(self):
        for delay in [10, 200]:
            for keys, outputs in [
                (("tab", "grv", "tab"), ("Tab", "Grave", "Tab")),
                (("grv", "tab", "grv"), ("Grave", "Tab", "Grave")),
            ]:
                with self.subTest(delay=delay, keys=keys):
                    sequence = (
                        f"ls:browser t:300 d:spc t:{delay} d:{keys[0]} t:20 u:{keys[0]} "
                        f"ls:terminal d:lsft d:{keys[1]} t:20 u:{keys[1]} u:lsft "
                        f"d:{keys[2]} t:20 u:{keys[2]} u:spc"
                    )
                    self.assertEqual(
                        self.presses("macos", sequence),
                        [
                            (outputs[0], frozenset({"LGui"})),
                            (outputs[1], frozenset({"LGui", "LShift"})),
                            (outputs[2], frozenset({"LGui"})),
                        ],
                    )
                    self.assertEqual(
                        [e for e in self.output("macos", sequence) if e[1:] == "LGui"],
                        ["↓LGui", "↑LGui"],
                    )

    def test_mac_backtick_preserves_native_command_nav_and_linux(self):
        self.assertEqual(
            self.presses("macos", "d:grv t:20 u:grv"),
            [("Grave", frozenset())],
        )
        self.assertEqual(
            self.presses("macos", "d:lalt d:grv t:20 u:grv u:lalt"),
            [("Grave", frozenset({"LGui"}))],
        )
        for trigger in ["e", "i"]:
            with self.subTest(trigger=trigger):
                self.assertEqual(
                    self.presses(
                        "macos",
                        f"t:300 d:{trigger} t:300 d:spc t:10 d:grv t:20 u:grv u:spc u:{trigger}",
                    ),
                    [("Grave", frozenset())],
                )
        self.assertEqual(
            self.presses("linux", "t:300 d:spc t:200 d:grv t:20 u:grv u:spc"),
            [("Grave", frozenset({"LGui"}))],
        )

    def test_fn_alone_releases_fn_before_escape(self):
        for platform in ["linux", "macos"]:
            with self.subTest(platform=platform):
                self.assertEqual(
                    self.output(platform, "d:fn t:30 u:fn"),
                    ["↓K464", "↑K464", "↓Escape", "↑Escape"],
                )
                self.assertEqual(
                    self.output(platform, "d:fn t:1200 u:fn"), ["↓K464", "↑K464"]
                )

    def test_fn_chords_do_not_emit_escape(self):
        for platform in ["linux", "macos"]:
            for key, output in [("b", "B"), ("f1", "F1")]:
                for release in [f"u:{key} u:fn", f"u:fn t:10 u:{key}"]:
                    with self.subTest(platform=platform, key=key, release=release):
                        events = self.output(
                            platform, f"d:fn t:10 d:{key} t:20 {release}"
                        )
                        self.assertNotIn("↓Escape", events)
                        self.assertIn(f"↓{output}", events)
                        self.assertIn(f"↑{output}", events)
        self.assertEqual(
            self.output("macos", "d:fn t:20 vk:mouse-chord:tap t:20 u:fn"),
            ["↓K464", "↑K464"],
        )

    def test_linux_left_alt_tap_sends_only_pause(self):
        self.assertEqual(
            self.output("linux", "t:300 d:lalt t:100 u:lalt"), ["↓Pause", "↑Pause"]
        )
        self.assertEqual(
            self.output("linux", "t:300 d:lalt t:300 u:lalt"), ["↓LAlt", "↑LAlt"]
        )
        self.assertEqual(
            self.output("linux", "t:300 d:ralt t:100 u:ralt"), ["↓RAlt", "↑RAlt"]
        )

    def test_linux_left_alt_chords_stay_alt(self):
        for key, output in [("tab", "Tab"), ("f4", "F4"), ("a", "A"), ("s", "S")]:
            for release in [f"u:{key} t:20 u:lalt", f"u:lalt t:20 u:{key}"]:
                with self.subTest(key=key, release=release):
                    self.assertEqual(
                        self.presses(
                            "linux", f"t:300 d:lalt t:30 d:{key} t:30 {release}"
                        ),
                        [(output, frozenset({"LAlt"}))],
                    )
        for key, output in [("lctl", "LCtrl"), ("lsft", "LShift"), ("lmet", "LGui")]:
            with self.subTest(first=key):
                self.assertEqual(
                    self.output(
                        "linux", f"t:300 d:{key} t:30 d:lalt t:100 u:lalt t:20 u:{key}"
                    ),
                    [f"↓{output}", "↓LAlt", "↑LAlt", f"↑{output}"],
                )

    def test_linux_left_alt_quick_click_is_not_a_tap(self):
        for button in ["mlft", "mmid", "mrgt"]:
            with self.subTest(button=button):
                self.assertEqual(
                    self.output(
                        "linux", f"t:300 d:lalt t:30 d:{button} t:30 u:{button} u:lalt"
                    ),
                    ["↓LAlt", "↑LAlt"],
                )

    def test_linux_left_alt_during_drag_or_nav_is_not_a_tap(self):
        for held in ["mlft", "mmid", "mrgt", "e", "i"]:
            with self.subTest(held=held):
                self.assertEqual(
                    self.output(
                        "linux", f"t:300 d:{held} t:300 d:lalt t:100 u:lalt t:20 u:{held}"
                    ),
                    ["↓LAlt", "↑LAlt"],
                )

    def test_linux_left_alt_with_home_row_alt_is_not_a_tap(self):
        for held in ["s", "l"]:
            with self.subTest(held=held):
                self.assertNotIn(
                    "↓Pause",
                    self.output(
                        "linux", f"t:300 d:{held} t:300 d:lalt t:100 u:lalt t:20 u:{held}"
                    ),
                )

    def test_linux_mouse_buttons_are_mapped(self):
        # The simulator feeds unmapped buttons to the state machine too, unlike
        # the real evdev loop, so check the opt-in in the config itself.
        config = (KANATA / "linux.kbd").read_text()
        self.assertIn("mlft mlft mmid mmid mrgt mrgt", config)

    def test_linux_other_keys_are_unchanged(self):
        for key, output in [
            ("esc", "Escape"),
            ("lctl", "LCtrl"),
            ("ralt", "RAlt"),
        ]:
            with self.subTest(key=key):
                self.assertEqual(
                    self.output("linux", f"d:{key} t:30 u:{key}"),
                    [f"↓{output}", f"↑{output}"],
                )

    def test_linux_caps_alone_and_chorded(self):
        # A long isolated press remains Escape, not a 200ms timed Ctrl hold.
        for duration in [30, 1200]:
            with self.subTest(duration=duration):
                self.assertEqual(
                    self.output("linux", f"d:caps t:{duration} u:caps"),
                    ["↓Escape", "↑Escape"],
                )
        for key, output in [("c", "C"), ("bspc", "BSpace")]:
            with self.subTest(key=key):
                self.assertEqual(
                    self.output("linux", f"d:caps t:20 d:{key} t:20 u:{key} u:caps"),
                    ["↓LCtrl", f"↓{output}", f"↑{output}", "↑LCtrl"],
                )
        # Caps does not inherit Space's prior-idle gate.
        self.assertEqual(
            self.output("linux", "d:a t:20 u:a t:20 d:caps t:20 d:c t:20 u:c u:caps"),
            ["↓A", "↑A", "↓LCtrl", "↓C", "↑C", "↑LCtrl"],
        )

    def test_caps_tap_and_app_dependent_hold(self):
        self.assertEqual(
            self.output("macos", "d:caps t:30 u:caps"),
            ["↓LGui", "↑LGui", "↓Escape", "↑Escape"],
        )
        for layer, modifier in [
            ("base", "LGui"),
            ("terminal", "LCtrl"),
            ("alacritty", "LCtrl"),
            ("editor", "LCtrl"),
        ]:
            with self.subTest(layer=layer):
                self.assertEqual(
                    self.output("macos", f"ls:{layer} d:caps t:20 d:c t:20 u:c u:caps"),
                    [f"↓{modifier}", "↓C", "↑C", f"↑{modifier}"],
                )
        browser = self.output("macos", "ls:browser d:caps t:20 d:c t:20 u:c u:caps")
        self.assertEqual(
            browser,
            ["↓LCtrl", "↑LCtrl", "↓LGui", "↓C", "↑LGui", "↑C", "↓LCtrl", "↑LCtrl"],
        )

    def test_dictation_command_stays_held(self):
        for key in ["lctl", "f15"]:
            with self.subTest(key=key):
                self.assertEqual(
                    self.output("macos", f"d:{key} t:300 d:a t:30 u:a u:{key}"),
                    ["↓LGui", "↓F15", "↓A", "↑A", "↑F15", "↑LGui"],
                )

    def test_mission_control_and_escape(self):
        self.assertEqual(
            self.output("macos", "d:lalt t:30 u:lalt"),
            ["↓LGui", "↑LGui", "↓K252", "↑K252"],
        )
        self.assertEqual(
            self.output("macos", "d:esc t:30 u:esc"), ["↓CapsLock", "↑CapsLock"]
        )

    def test_right_command_tab_precedence_and_arrow(self):
        for key, modifier, output in [
            ("tab", "LGui", "Tab"),
            ("left", "LCtrl", "Left"),
        ]:
            with self.subTest(key=key):
                self.assertEqual(
                    self.output("macos", f"d:ralt t:20 d:{key} t:20 u:{key} u:ralt"),
                    [
                        "↓RGui",
                        "↑RGui",
                        f"↓{modifier}",
                        f"↓{output}",
                        f"↑{modifier}",
                        f"↑{output}",
                        "↓RGui",
                        "↑RGui",
                    ],
                )

    def test_mac_exact_command_h_is_silent_in_all_app_layers(self):
        for layer in [
            "base",
            "browser",
            "browser-tabs",
            "terminal",
            "alacritty",
            "editor",
            "slack",
            "finder",
            "opencode",
        ]:
            for modifier in ["lalt", "ralt"]:
                with self.subTest(layer=layer, modifier=modifier):
                    self.assertEqual(
                        self.presses(
                            "macos",
                            f"ls:{layer} d:{modifier} t:20 d:h t:20 u:h u:{modifier}",
                        ),
                        [],
                    )

    def test_mac_modified_command_h_and_plain_h_are_preserved(self):
        for layer in ["base", "browser", "finder"]:
            for modifier, output in [("lalt", "LGui"), ("ralt", "RGui")]:
                for extra, extra_output in [
                    ("lsft", "LShift"),
                    ("rsft", "RShift"),
                    ("lmet", "LAlt"),
                    ("rmet", "RAlt"),
                ]:
                    with self.subTest(layer=layer, modifier=modifier, extra=extra):
                        self.assertEqual(
                            self.presses(
                                "macos",
                                f"ls:{layer} d:{modifier} d:{extra} d:h t:20 "
                                f"u:h u:{extra} u:{modifier}",
                            ),
                            [("H", frozenset({output, extra_output}))],
                        )
            self.assertEqual(
                self.presses("macos", f"ls:{layer} d:h t:20 u:h"), [("H", frozenset())]
            )

    def test_mac_browser_forwarded_command_h_is_silent_but_terminal_ctrl_h_survives(
        self,
    ):
        for modifier, output in [("caps", "LCtrl"), ("rctl", "RCtrl")]:
            sequence = f"d:{modifier} t:20 d:h t:20 u:h u:{modifier}"
            self.assertEqual(self.presses("macos", f"ls:browser {sequence}"), [])
            for layer in ["terminal", "alacritty", "editor"]:
                self.assertEqual(
                    self.presses("macos", f"ls:{layer} {sequence}"),
                    [("H", frozenset({output}))],
                )
            self.assertEqual(
                self.presses(
                    "macos",
                    f"ls:browser d:{modifier} d:lsft d:h t:20 u:h u:lsft u:{modifier}",
                ),
                [("H", frozenset({"LGui", "LShift"}))],
            )

    def test_mac_browser_control_m_sends_unmodified_return(self):
        for modifier, delay in [
            ("caps", 20),
            ("rctl", 20),
            ("a", 230),
            (";", 230),
            (";", 20),
        ]:
            for release in [f"u:r u:{modifier}", f"u:{modifier} t:20 u:r"]:
                with self.subTest(modifier=modifier, delay=delay, release=release):
                    self.assertEqual(
                        self.presses(
                            "macos",
                            f"ls:browser t:300 d:{modifier} t:{delay} d:r t:20 {release}",
                        ),
                        # Early HRM release before R remains a typing roll.
                        [("SColon", frozenset()), ("R", frozenset())]
                        if modifier == ";" and delay == 20 and release.startswith("u:;")
                        else [("Enter", frozenset())],
                    )

    def test_mac_browser_control_m_preserves_other_chords_and_layers(self):
        for modifier, output in [("caps", "LCtrl"), ("rctl", "RCtrl")]:
            sequence = f"d:{modifier} t:20 d:r t:20 u:r u:{modifier}"
            for layer in ["terminal", "alacritty", "editor"]:
                self.assertEqual(
                    self.presses("macos", f"ls:{layer} {sequence}"),
                    [("R", frozenset({output}))],
                )
            for extra, extra_output in [("lsft", "LShift"), ("lmet", "LAlt")]:
                self.assertEqual(
                    self.presses(
                        "macos",
                        f"ls:browser d:{modifier} d:{extra} d:r t:20 u:r u:{extra} u:{modifier}",
                    ),
                    [("R", frozenset({"LGui", extra_output}))],
                )
        for modifier, output in [("lalt", "LGui"), ("ralt", "RGui")]:
            self.assertEqual(
                self.presses(
                    "macos", f"ls:browser d:{modifier} d:r t:20 u:r u:{modifier}"
                ),
                [("R", frozenset({output}))],
            )
        self.assertEqual(
            self.presses("macos", "ls:browser d:caps d:m t:20 u:m u:caps"),
            [("M", frozenset({"LGui"}))],
        )

    def test_mac_shift_hrm_h_is_not_command_h(self):
        for prefix in ["t:300 d:f t:200", "t:300 d:f t:20"]:
            self.assertEqual(
                self.presses("macos", f"{prefix} d:h t:20 u:h u:f"),
                [("H", frozenset({"LShift"}))],
            )

    def test_paste_slack_and_finder(self):
        cases = [
            ("base", "ins", ["↓LGui", "↓V", "↑LGui", "↑V"]),
            (
                "alacritty",
                "ins",
                ["↓LCtrl", "↓LShift", "↓V", "↑LCtrl", "↑LShift", "↑V"],
            ),
            ("slack", "home", ["↓LCtrl", "↓A", "↑LCtrl", "↑A"]),
            ("slack", "end", ["↓LCtrl", "↓K", "↑LCtrl", "↑K"]),
            ("finder", "del", ["↓LGui", "↓BSpace", "↑LGui", "↑BSpace"]),
        ]
        for layer, key, expected in cases:
            with self.subTest(layer=layer, key=key):
                self.assertEqual(
                    self.output("macos", f"ls:{layer} d:{key} t:30 u:{key}"), expected
                )

    def test_mac_opencode_matches_ubuntu_ctrl_editing(self):
        # Only what OpenCode Desktop also does on Ubuntu with Caps=Ctrl.
        for key, output in [
            ("grv", ("Grave", {"LCtrl"})),
            ("bspc", ("BSpace", {"LAlt"})),
        ]:
            with self.subTest(key=key):
                sequence = f"t:300 d:caps t:20 d:{key} t:20 u:{key} u:caps"
                self.assertEqual(
                    self.presses("macos", f"ls:opencode {sequence}"),
                    [(output[0], frozenset(output[1]))],
                )
                # Effective Right Command (physical right Option) mirrors Caps.
                self.assertEqual(
                    self.presses(
                        "macos",
                        f"ls:opencode t:300 d:ralt t:20 d:{key} t:20 u:{key} u:ralt",
                    ),
                    [(output[0], frozenset(output[1]))],
                )
        # Caps + arrows/Delete -> Option word motion; Shift extends.
        for key, name in [("left", "Left"), ("right", "Right"), ("del", "Delete")]:
            for shift, extra in [("", set()), ("d:lsft ", {"LShift"})]:
                with self.subTest(key=key, shift=bool(shift)):
                    release = "u:lsft " if shift else ""
                    self.assertEqual(
                        self.presses(
                            "macos",
                            f"ls:opencode t:300 d:caps {shift}t:20 d:{key} t:20 "
                            f"u:{key} {release}u:caps",
                        ),
                        [(name, frozenset({"LAlt", *extra}))],
                    )
            # Physical Command and other layers keep Command.
            for prefix, layer in [("d:lalt", "opencode"), ("d:caps", "base")]:
                with self.subTest(key=key, prefix=prefix, layer=layer):
                    release = prefix.replace("d:", "u:")
                    self.assertEqual(
                        self.presses(
                            "macos",
                            f"ls:{layer} t:300 {prefix} t:20 d:{key} t:20 "
                            f"u:{key} {release}",
                        ),
                        [(name, frozenset({"LGui"}))],
                    )
        # Right Command + arrows keeps Ctrl+arrows (Spaces).
        for key, name in [("left", "Left"), ("right", "Right")]:
            with self.subTest(key=key, right_command=True):
                self.assertEqual(
                    self.presses(
                        "macos",
                        f"ls:opencode t:300 d:ralt t:20 d:{key} t:20 u:{key} u:ralt",
                    ),
                    [(name, frozenset({"LCtrl"}))],
                )
        # Former readline keys (Americano a/e/k/u/w) keep Command.
        for key in ["a", "k", "p", "j", "w"]:
            with self.subTest(key=key):
                self.assertEqual(
                    self.presses(
                        "macos",
                        f"ls:opencode t:300 d:caps t:20 d:{key} t:20 u:{key} u:caps",
                    ),
                    [(key.upper(), frozenset({"LGui"}))],
                )
        # Option + Americano b/t/d types Option+letter again.
        for key in ["b", "f", "l"]:
            with self.subTest(key=key, option=True):
                self.assertEqual(
                    self.presses(
                        "macos",
                        f"ls:opencode t:300 d:lmet t:20 d:{key} t:20 u:{key} u:lmet",
                    ),
                    [(key.upper(), frozenset({"LAlt"}))],
                )

    def test_browser_numbers_and_non_forwarded_keys(self):
        for layer in ["browser", "browser-tabs"]:
            with self.subTest(layer=layer):
                self.assertEqual(
                    self.output("macos", f"ls:{layer} d:lmet t:20 d:1 t:20 u:1 u:lmet"),
                    [
                        "↓LAlt",
                        "↑LAlt",
                        "↓LGui",
                        "↓Kb1",
                        "↑LGui",
                        "↑Kb1",
                        "↓LAlt",
                        "↑LAlt",
                    ],
                )
        self.assertEqual(
            self.output("macos", "ls:browser d:caps t:20 d:tab t:20 u:tab u:caps"),
            ["↓LCtrl", "↓Tab", "↑Tab", "↑LCtrl"],
        )
        # Prefix-matched web apps retain the general Cmd/Caps mapping.
        self.assertEqual(
            self.output("macos", "ls:browser-tabs d:caps t:20 d:c t:20 u:c u:caps"),
            ["↓LGui", "↓C", "↑C", "↑LGui"],
        )

    def test_mac_mouse_chord_cancels_modifier_alone_taps(self):
        self.assertEqual(
            self.output(
                "macos", "ls:browser d:caps t:20 vk:mouse-chord:tap t:20 u:caps"
            ),
            ["↓LCtrl", "↑LCtrl"],
        )
        self.assertEqual(
            self.output("macos", "d:lalt t:20 vk:mouse-chord:tap t:20 u:lalt"),
            ["↓LGui", "↑LGui"],
        )
