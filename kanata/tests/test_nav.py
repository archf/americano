import test_behavior as behavior
import unittest


@unittest.skipUnless(behavior.SIMULATOR, "Set KANATA_SIMULATOR for dual-role/NAV tests")
class NavTests(unittest.TestCase):
    output = behavior.BehaviorTests.output

    def chords(self, platform, sequence):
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
                elif event[0] == "↑":
                    held.discard(key)
            elif event[0] == "↓":
                presses.append((key, frozenset(held)))
        self.assertFalse(held, f"Stuck modifiers after: {sequence}")
        return presses

    def test_americano_role_positions_tap_as_letters(self):
        for platform in ["linux", "macos"]:
            for key, output in [
                ("a", "A"),
                (";", "SColon"),
                ("s", "S"),
                ("l", "L"),
                ("f", "F"),
                ("j", "J"),
                ("d", "D"),
                ("k", "K"),
                ("e", "E"),
                ("i", "I"),
            ]:
                with self.subTest(platform=platform, key=key):
                    self.assertEqual(
                        self.chords(platform, f"t:300 d:{key} t:30 u:{key}"),
                        [(output, frozenset())],
                    )

    def test_ctrl_alt_and_shift_holds(self):
        for platform in ["linux", "macos"]:
            for key, follower, output, mods in [
                ("a", "j", "J", {"LCtrl"}),
                (";", "c", "C", {"LCtrl"}),
                ("s", "j", "J", {"LAlt"}),
                ("l", "c", "C", {"LAlt"}),
                ("f", "c", "C", {"LShift"}),
                ("j", "c", "C", {"LShift"}),
            ]:
                with self.subTest(platform=platform, key=key):
                    self.assertEqual(
                        self.chords(
                            platform,
                            f"t:300 d:{key} t:300 d:{follower} t:30 u:{follower} u:{key}",
                        ),
                        [(output, frozenset(mods))],
                    )

    def test_recent_typing_and_rolls_do_not_activate_roles(self):
        for platform in ["linux", "macos"]:
            for key, output, follower, follower_output in [
                ("a", "A", "j", "J"),
                (";", "SColon", "c", "C"),
                ("s", "S", "j", "J"),
                ("l", "L", "c", "C"),
                ("f", "F", "j", "J"),
                ("j", "J", "c", "C"),
                ("e", "E", "j", "J"),
                ("i", "I", "s", "S"),
            ]:
                with self.subTest(platform=platform, key=key):
                    expected = [(output, frozenset()), (follower_output, frozenset())]
                    self.assertEqual(
                        self.chords(
                            platform,
                            f"t:300 d:{key} t:30 d:{follower} t:30 u:{key} t:30 u:{follower}",
                        ),
                        expected,
                    )
                    self.assertEqual(
                        self.chords(
                            platform,
                            f"d:b t:20 u:b t:20 d:{key} t:300 d:{follower} t:30 u:{follower} u:{key}",
                        ),
                        [("B", frozenset())] + expected,
                    )

    def test_hrm_repeat_same_hand_and_retired_roles_stay_typing(self):
        for platform in ["linux", "macos"]:
            for key, output, follower, follower_output in [
                ("a", "A", "c", "C"),
                (";", "SColon", "m", "M"),
                ("s", "S", "c", "C"),
                ("l", "L", "m", "M"),
                ("f", "F", "c", "C"),
                ("j", "J", "m", "M"),
            ]:
                with self.subTest(platform=platform, role=key):
                    self.assertEqual(
                        self.chords(
                            platform,
                            f"t:300 d:{key} t:20 u:{key} t:130 d:{key} t:300 u:{key}",
                        ),
                        [(output, frozenset())] * 2,
                    )
                    self.assertEqual(
                        self.chords(
                            platform,
                            f"t:300 d:{key} t:20 d:{follower} t:20 u:{follower} t:300 u:{key}",
                        ),
                        [(output, frozenset()), (follower_output, frozenset())],
                    )
            for key, output in [("d", "D"), ("k", "K")]:
                with self.subTest(platform=platform, retired_role=key):
                    self.assertEqual(
                        self.chords(
                            platform, f"t:300 d:{key} t:300 d:c t:20 u:c u:{key}"
                        ),
                        [(output, frozenset()), ("C", frozenset())],
                    )

    def test_nav_is_symmetric_and_opposite_hand_only(self):
        maps = [
            ("e", [("j", "Left"), ("i", "Up"), ("k", "Down"), ("l", "Right")]),
            ("i", [("s", "Left"), ("e", "Up"), ("d", "Down"), ("f", "Right")]),
        ]
        for platform in ["linux", "macos"]:
            for trigger, directions in maps:
                for key, direction in directions:
                    with self.subTest(
                        platform=platform, trigger=trigger, direction=direction
                    ):
                        self.assertEqual(
                            self.chords(
                                platform,
                                f"t:300 d:{trigger} t:300 d:{key} t:30 u:{key} u:{trigger}",
                            ),
                            [(direction, frozenset({"LCtrl"}))],
                        )
            # Inactive hand is not another direction cluster (but t/d are selectors).
            self.assertEqual(
                self.chords(platform, "t:300 d:e t:300 d:s t:30 u:s u:e"),
                [("S", frozenset())],
            )

    def test_space_and_mirrored_selectors_are_equivalent(self):
        for platform in ["linux", "macos"]:
            mods = {"LGui"} if platform == "linux" else {"LGui", "RAlt"}
            for trigger, alternate, directions in [
                ("e", "f", [("j", "Left"), ("i", "Up"), ("k", "Down"), ("l", "Right")]),
                ("i", "l", [("s", "Left"), ("e", "Up"), ("d", "Down"), ("f", "Right")]),
            ]:
                for selector in ["spc", alternate]:
                    for key, direction in directions:
                        with self.subTest(
                            platform=platform,
                            trigger=trigger,
                            selector=selector,
                            key=key,
                        ):
                            self.assertEqual(
                                self.chords(
                                    platform,
                                    f"t:300 d:{trigger} t:300 d:{selector} d:{key} t:30 u:{key} u:{selector} u:{trigger}",
                                ),
                                [(direction, frozenset(mods))],
                            )

    def test_shift_modifies_both_modes(self):
        for platform in ["linux", "macos"]:
            for shift in ["lsft", "rsft"]:
                for selector, mods in [
                    (None, {"LCtrl", "LShift"}),
                    (
                        "spc",
                        {"LGui", "LShift"}
                        | ({"RAlt"} if platform == "macos" else set()),
                    ),
                ]:
                    with self.subTest(
                        platform=platform, shift=shift, selector=selector
                    ):
                        select = f"d:{selector}" if selector else ""
                        release = f"u:{selector}" if selector else ""
                        self.assertEqual(
                            self.chords(
                                platform,
                                f"t:300 d:e t:300 {select} d:{shift} d:j t:30 u:j u:{shift} {release} u:e",
                            ),
                            [("Left", frozenset(mods))],
                        )

    def test_selector_release_restores_pane_navigation(self):
        for platform in ["linux", "macos"]:
            mods = {"LGui"} if platform == "linux" else {"LGui", "RAlt"}
            self.assertEqual(
                self.chords(
                    platform, "t:300 d:e t:300 d:f d:j t:30 u:j u:f d:j t:30 u:j u:e"
                ),
                [("Left", frozenset(mods)), ("Left", frozenset({"LCtrl"}))],
            )
            # Releasing one of two held selectors must not cancel the other.
            self.assertEqual(
                self.chords(
                    platform, "t:300 d:e t:300 d:f d:spc u:f d:j t:30 u:j u:spc u:e"
                ),
                [("Left", frozenset(mods))],
            )

    def test_nav_strips_unrelated_modifiers_and_preserves_app_layer(self):
        for platform in ["linux", "macos"]:
            self.assertEqual(
                self.chords(platform, "t:300 d:e t:300 d:a t:300 d:j t:30 u:j u:a u:e"),
                [("Left", frozenset({"LCtrl"}))],
            )
        # A focus change updates base underneath NAV, not the held overlay.
        self.assertEqual(
            self.chords(
                "macos",
                "ls:browser t:300 d:e t:300 ls:terminal d:j t:30 u:j u:e d:caps d:c t:30 u:c u:caps",
            ),
            [("Left", frozenset({"LCtrl"})), ("C", frozenset({"LCtrl"}))],
        )

    def test_modified_role_letters_preserve_shortcuts(self):
        for platform in ["linux", "macos"]:
            # Americano p's hold -> Ctrl+l, not another NAV trigger.
            self.assertEqual(
                self.chords(platform, "t:300 d:; t:300 d:e t:300 u:e u:;"),
                [("E", frozenset({"LCtrl"}))],
            )
        for key, output in [
            ("a", "A"),
            ("s", "S"),
            ("l", "L"),
            ("f", "F"),
            ("j", "J"),
            ("d", "D"),
            ("e", "E"),
            ("i", "I"),
            ("k", "K"),
        ]:
            with self.subTest(key=key):
                self.assertEqual(
                    self.chords(
                        "macos", f"ls:browser d:caps d:{key} t:30 u:{key} u:caps"
                    ),
                    [(output, frozenset({"LGui"}))],
                )

    def test_nav_release_before_direction_does_not_leave_layer_stuck(self):
        for platform in ["linux", "macos"]:
            self.assertEqual(
                self.chords(
                    platform, "t:300 d:e t:300 d:j t:30 u:e t:20 u:j d:l t:20 u:l"
                ),
                [("Left", frozenset({"LCtrl"})), ("L", frozenset())],
            )

    def test_releasing_nav_while_selector_is_held_returns_to_typing(self):
        for platform in ["linux", "macos"]:
            mods = {"LGui"} if platform == "linux" else {"LGui", "RAlt"}
            self.assertEqual(
                self.chords(
                    platform,
                    "t:300 d:e t:300 d:spc d:j t:30 u:j u:e d:j t:30 u:j u:spc",
                ),
                [("Left", frozenset(mods)), ("J", frozenset())],
            )

    def test_opposite_hand_nested_chords_activate_before_timeout(self):
        for platform in ["linux", "macos"]:
            for trigger, direction in [("e", "j"), ("i", "s")]:
                with self.subTest(platform=platform, trigger=trigger):
                    self.assertEqual(
                        self.chords(
                            platform,
                            f"t:300 d:{trigger} t:20 d:{direction} t:20 u:{direction} t:20 u:{trigger}",
                        ),
                        [("Left", frozenset({"LCtrl"}))],
                    )
            for key, follower, output, mods in [
                ("a", "j", "J", {"LCtrl"}),
                (";", "c", "C", {"LCtrl"}),
                ("s", "j", "J", {"LAlt"}),
                ("l", "c", "C", {"LAlt"}),
                ("f", "n", "N", {"LShift"}),
                ("j", "c", "C", {"LShift"}),
            ]:
                with self.subTest(platform=platform, role=key):
                    self.assertEqual(
                        self.chords(
                            platform,
                            f"t:300 d:{key} t:20 d:{follower} t:20 u:{follower} t:20 u:{key}",
                        ),
                        [(output, frozenset(mods))],
                    )
            # Same-hand nested input remains typing even after the first key idles.
            self.assertEqual(
                self.chords(platform, "t:300 d:e t:20 d:s t:20 u:s t:20 u:e"),
                [("E", frozenset()), ("S", frozenset())],
            )
