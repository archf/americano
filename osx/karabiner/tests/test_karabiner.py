import importlib.util
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "home_row_mods", ROOT / "osx/karabiner/generate_home_row_mods.py"
)
HRM = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HRM)


class KarabinerTests(unittest.TestCase):
    def setUp(self):
        config = json.loads((ROOT / "osx/karabiner/karabiner.json").read_text())
        self.profile = next(
            profile for profile in config["profiles"] if profile.get("selected")
        )
        self.rules = [
            rule
            for rule in self.profile["complex_modifications"]["rules"]
            if rule.get("enabled", True)
        ]

    def test_opencode_matches_ubuntu_ctrl_editing(self):
        rule = next(r for r in self.rules if r["description"].startswith("[OpenCode]"))
        index = self.rules.index(rule)
        caps_to_command = next(
            i
            for i, r in enumerate(self.rules)
            if r["description"].startswith("[MOD] left_control to left_command")
        )
        # The generic Caps->Cmd rule would otherwise claim Caps first.
        self.assertLess(index, caps_to_command)
        app = {
            "type": "frontmost_application_if",
            "bundle_identifiers": ["^ai\\.opencode\\.desktop$"],
        }
        flag = "opencode_caps_command"
        flagged = [app, {"type": "variable_if", "name": flag, "value": 1}]
        caps, *keys = rule["manipulators"]
        self.assertEqual(caps["from"]["key_code"], "left_control")
        self.assertEqual(caps["conditions"], [app])
        self.assertEqual(
            caps["to"],
            [
                {"set_variable": {"name": flag, "value": 1}},
                {"key_code": "left_command"},
            ],
        )
        self.assertEqual(
            caps["to_after_key_up"], [{"set_variable": {"name": flag, "value": 0}}]
        )
        self.assertEqual(caps["to_if_alone"], [{"key_code": "escape"}])

        # Only what OpenCode Desktop also does on Ubuntu with Caps=Ctrl:
        # ` toggles the terminal and Backspace deletes the previous word, from
        # Caps or Right Command. Caps + arrows/Delete move or delete by word
        # (Shift extends). Readline a/e/k/u and Option+b/t/d are gone: Desktop
        # has no Ctrl+A/E/K/U line editing off macOS.
        shared = {
            "grave_accent_and_tilde": [
                {"key_code": "grave_accent_and_tilde", "modifiers": ["left_control"]}
            ],
            "delete_or_backspace": [
                {"key_code": "delete_or_backspace", "modifiers": ["left_option"]}
            ],
        }
        caps_only = {
            "left_arrow": (["shift", "caps_lock"], "left_arrow"),
            "right_arrow": (["shift", "caps_lock"], "right_arrow"),
            "delete_forward": (["caps_lock"], "delete_forward"),
        }
        by_modifier = {}
        for manipulator in keys:
            mandatory = tuple(manipulator["from"]["modifiers"]["mandatory"])
            by_modifier.setdefault(mandatory, {})[
                manipulator["from"]["key_code"]
            ] = manipulator
        self.assertEqual(set(by_modifier), {("left_command",), ("right_command",)})
        left = by_modifier[("left_command",)]
        right = by_modifier[("right_command",)]
        self.assertEqual(set(left), {*shared, *caps_only})
        self.assertEqual(set(right), set(shared))
        for key, to in shared.items():
            for command, manipulator, conditions in [
                ("left_command", left[key], flagged),
                ("right_command", right[key], [app]),
            ]:
                with self.subTest(command=command, key=key):
                    self.assertEqual(manipulator["to"], to)
                    self.assertEqual(manipulator["conditions"], conditions)
                    # No optional Shift: Shift chords keep Cmd shortcuts.
                    self.assertEqual(
                        manipulator["from"]["modifiers"]["optional"], ["caps_lock"]
                    )
        for key, (optional, out) in caps_only.items():
            with self.subTest(key=key):
                manipulator = left[key]
                self.assertEqual(
                    manipulator["to"], [{"key_code": out, "modifiers": ["left_option"]}]
                )
                self.assertEqual(manipulator["conditions"], flagged)
                self.assertEqual(manipulator["from"]["modifiers"]["optional"], optional)

        # Right Command + arrows keeps its earlier Ctrl+arrows rule (Spaces).
        right_arrows = next(
            r
            for r in self.rules[:index]
            if r["description"].startswith("[MOD] right_command to control with")
        )
        self.assertTrue(
            any(
                m["from"].get("key_code") == "left_arrow"
                and "right_command" in m["from"]["modifiers"].get("mandatory", [])
                for m in right_arrows["manipulators"]
            )
        )

        # Earlier idle-state rules (HRM roles) must let Caps Command chords through.
        claimed = {"any", "command", "left_command"}
        for earlier in self.rules[:index]:
            for manipulator in earlier["manipulators"]:
                if manipulator["from"].get("key_code") not in {"left_control", *left}:
                    continue
                # Skip held-state followers and rules scoped to other apps.
                if any(
                    (c["type"] == "variable_if" and c["value"] != 0)
                    or c["type"] == "frontmost_application_if"
                    for c in manipulator.get("conditions", [])
                ):
                    continue
                modifiers = manipulator["from"].get("modifiers", {})
                allowed = {
                    *modifiers.get("mandatory", []),
                    *modifiers.get("optional", []),
                }
                with self.subTest(rule=earlier["description"]):
                    self.assertFalse(allowed & claimed)

    def test_option_taps_emit_plain_f15_and_preserve_chords(self):
        rule = next(
            rule
            for rule in self.rules
            if rule["description"]
            == "Option tap to F15 for dictation; retain Option chords"
        )
        self.assertEqual(len(rule["manipulators"]), 2)
        for manipulator, key in zip(
            rule["manipulators"], ["left_option", "right_option"]
        ):
            with self.subTest(key=key):
                self.assertEqual(manipulator["type"], "basic")
                self.assertEqual(
                    manipulator["from"],
                    {"key_code": key, "modifiers": {"optional": ["caps_lock"]}},
                )
                self.assertEqual(manipulator["to"], [{"key_code": key, "lazy": True}])
                self.assertEqual(manipulator["to_if_alone"], [{"key_code": "f15"}])
                self.assertEqual(
                    manipulator["parameters"],
                    {"basic.to_if_alone_timeout_milliseconds": 250},
                )
                self.assertNotIn("to_if_held_down", manipulator)
                self.assertNotIn("to_after_key_up", manipulator)
                self.assertNotIn("conditions", manipulator)

        # Earlier rules must not intercept physical Option before the tap rule.
        for earlier in self.rules[: self.rules.index(rule)]:
            for manipulator in earlier["manipulators"]:
                self.assertNotIn(
                    manipulator["from"].get("key_code"),
                    {"left_option", "right_option"},
                )

    def test_browser_control_m_maps_physical_r_to_return_before_forwarding(self):
        descriptions = [rule["description"] for rule in self.rules]
        index = descriptions.index("Browser Ctrl+M to Return (Americano physical R)")
        self.assertLess(
            index,
            descriptions.index(
                "[forwarder] control to command shortcuts in firefox|chrome."
            ),
        )
        (manipulator,) = self.rules[index]["manipulators"]
        self.assertEqual(
            manipulator["from"],
            {
                "key_code": "r",
                "modifiers": {"mandatory": ["control"], "optional": ["caps_lock"]},
            },
        )
        self.assertEqual(manipulator["to"], [{"key_code": "return_or_enter"}])
        self.assertEqual(
            manipulator["conditions"],
            [{"type": "frontmost_application_if", "bundle_identifiers": HRM.BROWSERS}],
        )

    def test_generated_browser_control_m_preserves_shift_terminal_and_replay(self):
        for role in ["a", "semicolon"]:
            state = f"americano_hrm_{role}"
            for pending in [0, 1]:
                with self.subTest(role=role, pending=pending):
                    candidates = [
                        m
                        for m in self.hrm_rule()["manipulators"]
                        if m["from"].get("key_code") == "r"
                        and m["conditions"]
                        == [
                            HRM.make_condition(state),
                            HRM.make_condition(state + "_pending", pending),
                        ]
                    ]
                    if role == "a" and pending:
                        # Same-hand typing before timeout must remain a roll.
                        self.assertEqual(len(candidates), 1)
                        self.assertEqual(
                            candidates[0]["to"][:2],
                            [{"key_code": "a"}, {"key_code": "r"}],
                        )
                        continue
                    plain, shifted = candidates
                    self.assertEqual(
                        plain["from"]["modifiers"], {"optional": ["caps_lock"]}
                    )
                    self.assertEqual(
                        shifted["from"]["modifiers"],
                        {"mandatory": ["shift"], "optional": ["caps_lock"]},
                    )
                    output = "to_after_key_up" if pending else "to"
                    self.assertEqual(plain[output][0]["key_code"], "return_or_enter")
                    self.assertNotIn("modifiers", plain[output][0])
                    self.assertEqual(shifted[output][0]["key_code"], "r")
                    self.assertEqual(shifted[output][0]["modifiers"], ["left_command"])
                    self.assertEqual(
                        plain[output][0]["conditions"], shifted[output][0]["conditions"]
                    )
                    self.assertEqual(plain[output][1:], shifted[output][1:])
                    self.assertEqual(plain[output][1]["modifiers"], ["left_control"])
                    if pending:
                        self.assertEqual(
                            plain["to_delayed_action"], shifted["to_delayed_action"]
                        )

    def test_fn_alone_rule_is_enabled_and_retains_fn_chords(self):
        fn = next(
            manipulator
            for rule in self.rules
            for manipulator in rule["manipulators"]
            if manipulator["from"].get("key_code") == "fn"
        )
        self.assertEqual(fn["to"], [{"key_code": "fn"}])
        self.assertEqual(fn["to_if_alone"], [{"key_code": "escape"}])

    def test_exact_command_h_is_disabled_before_browser_forwarding(self):
        descriptions = [rule["description"] for rule in self.rules]
        index = descriptions.index(
            "Disable exact Command+H globally (prevent app hiding)"
        )
        self.assertLess(
            index,
            descriptions.index(
                "[forwarder] control to command shortcuts in firefox|chrome."
            ),
        )
        command, browser = self.rules[index]["manipulators"]
        self.assertEqual(
            command["from"],
            {
                "key_code": "h",
                "modifiers": {"mandatory": ["command"], "optional": ["caps_lock"]},
            },
        )
        self.assertNotIn("conditions", command)
        self.assertEqual(
            browser["from"],
            {
                "key_code": "h",
                "modifiers": {
                    "mandatory": ["control"],
                    "optional": ["command", "caps_lock"],
                },
            },
        )
        self.assertEqual(
            browser["conditions"],
            [{"type": "frontmost_application_if", "bundle_identifiers": HRM.BROWSERS}],
        )
        for manipulator in [command, browser]:
            self.assertEqual(manipulator["to"], [{"key_code": "vk_none"}])

    def test_generated_command_h_suppression_preserves_shift_and_typing_rolls(self):
        manipulators = self.hrm_rule()["manipulators"]
        for role, modifier in [("a", "left_control")]:
            state = f"americano_hrm_{role}"
            for pending in [0, 1]:
                candidates = [
                    m
                    for m in manipulators
                    if m["from"].get("key_code") == "h"
                    and m["conditions"]
                    == [
                        HRM.make_condition(state),
                        HRM.make_condition(state + "_pending", pending),
                    ]
                ]
                plain, shifted = candidates
                self.assertEqual(
                    plain["from"]["modifiers"], {"optional": ["caps_lock"]}
                )
                self.assertEqual(
                    shifted["from"]["modifiers"],
                    {"mandatory": ["shift"], "optional": ["caps_lock"]},
                )
                output = "to_after_key_up" if pending else "to"
                blocked, retained = plain[output][0], shifted[output][0]
                self.assertEqual(blocked["key_code"], "vk_none")
                self.assertNotIn("modifiers", blocked)
                self.assertEqual(retained["key_code"], "h")
                self.assertEqual(retained["modifiers"], ["left_command"])
                self.assertEqual(blocked.get("conditions"), retained.get("conditions"))
                # Non-browser Ctrl+H stays Ctrl+H; typing replay/cleanup is untouched.
                self.assertEqual(plain[output][1:], shifted[output][1:])
                if modifier == "left_control":
                    self.assertEqual(plain[output][1]["modifiers"], [modifier])
                if pending:
                    self.assertEqual(
                        plain["to_delayed_action"], shifted["to_delayed_action"]
                    )

    def test_shift_hrm_h_survives_command_h_suppression(self):
        for role in ["f", "j"]:
            state = f"americano_hrm_{role}"
            for pending in [0, 1]:
                with self.subTest(role=role, pending=pending):
                    candidates = [
                        m
                        for m in self.hrm_rule()["manipulators"]
                        if m["from"].get("key_code") == "h"
                        and m["conditions"]
                        == [
                            HRM.make_condition(state),
                            HRM.make_condition(state + "_pending", pending),
                        ]
                    ]
                    self.assertEqual(len(candidates), 1)
                    if role == "j" and pending:
                        # H is same-hand with U: before timeout this stays typing.
                        self.assertEqual(
                            candidates[0]["to"][:2],
                            [HRM.make_key_event("j"), HRM.make_key_event("h")],
                        )
                        continue
                    output = "to_after_key_up" if pending else "to"
                    self.assertEqual(candidates[0][output][0]["key_code"], "h")
                    self.assertEqual(
                        candidates[0][output][0]["modifiers"], ["left_shift"]
                    )

    def test_ctrl_mouse_side_buttons_emit_ctrl_page_keys_in_all_apps(self):
        rule = next(
            rule
            for rule in self.rules
            if rule["description"] == "Ctrl + Mouse Back/Forward to Ctrl + Page Up/Down"
        )
        self.assertEqual(len(rule["manipulators"]), 2)
        for manipulator, button, key in zip(
            rule["manipulators"], ["button4", "button5"], ["page_up", "page_down"]
        ):
            with self.subTest(button=button):
                self.assertEqual(manipulator["type"], "basic")
                self.assertEqual(
                    manipulator["from"],
                    {
                        "pointing_button": button,
                        "modifiers": {"mandatory": ["control"], "optional": ["any"]},
                    },
                )
                self.assertEqual(
                    manipulator["to"],
                    [{"key_code": key, "modifiers": ["left_control"]}],
                )
                self.assertNotIn("conditions", manipulator)

    def held_space_rule(self):
        rules = [
            rule
            for rule in self.rules
            if rule["description"].startswith("Space2Hyper")
            and rule.get("enabled", True)
        ]
        self.assertEqual(len(rules), 1)
        return rules[0]

    def assert_clean_space(self, harness):
        self.assertFalse(harness.sessions)
        self.assertFalse(harness.modifiers)
        self.assertFalse(harness.sticky_modifiers)
        self.assertEqual(harness.variables, {"space_hyper_pressed": 0})

    def space_harness(self, rule=None):
        try:
            from test_karabiner_nav import NavHarness  # unittest discover layout
        except ImportError:
            from osx.karabiner.tests.test_karabiner_nav import NavHarness

        return NavHarness(self.held_space_rule() if rule is None else rule)

    def space_hold_ms(self):
        space = next(
            m
            for m in self.held_space_rule()["manipulators"]
            if m["from"].get("key_code") == "spacebar"
        )
        return space["parameters"]["basic.to_if_held_down_threshold_milliseconds"]

    def space_tap_ms(self):
        space = next(
            m
            for m in self.held_space_rule()["manipulators"]
            if m["from"].get("key_code") == "spacebar"
        )
        return space["parameters"]["basic.to_if_alone_timeout_milliseconds"]

    def test_space_gate_structure_keeps_local_timing_and_instant_tab(self):
        hold_ms = self.space_hold_ms()
        rule = self.held_space_rule()
        HRM.validate_space_rule(rule)
        space = next(
            m for m in rule["manipulators"] if m["from"]["key_code"] == "spacebar"
        )
        tab = next(m for m in rule["manipulators"] if m["from"]["key_code"] == "tab")
        # Slow lone presses on the built-in keyboard exceed the Hyper gate.
        self.assertGreater(self.space_tap_ms(), hold_ms)
        gate = {
            "basic.to_delayed_action_delay_milliseconds": hold_ms,
            "basic.to_if_alone_timeout_milliseconds": self.space_tap_ms(),
            "basic.to_if_held_down_threshold_milliseconds": hold_ms,
        }
        self.assertEqual(
            space["from"],
            {"key_code": "spacebar", "modifiers": {"optional": ["any"]}},
        )
        self.assertEqual(space["parameters"], gate)
        # No modifier may be posted from immediate `to`: that was the Oct 2026
        # regression that turned Space/letter overlaps into Hyper chords.
        self.assertEqual(
            space["to"],
            [
                {
                    "set_variable": {
                        "name": "space_hyper_pressed",
                        "value": 1,
                    }
                }
            ],
        )
        self.assertEqual(
            space["to_if_held_down"],
            [
                {
                    "key_code": "right_option",
                    "lazy": True,
                    "modifiers": ["command"],
                    "conditions": [
                        {
                            "type": "variable_if",
                            "name": "space_hyper_pressed",
                            "value": 1,
                        }
                    ],
                }
            ],
        )
        reset = {"set_variable": {"name": "space_hyper_pressed", "value": 0}}
        self.assertEqual(
            space["to_after_key_up"],
            [
                {
                    "sticky_modifier": {"right_command": "off"},
                    "conditions": [HRM.make_condition(HRM.SPACE_VARIABLE, 2)],
                },
                reset,
            ],
        )
        self.assertEqual(
            space["to_if_alone"], [reset, {"halt": True, "key_code": "spacebar"}]
        )
        self.assertEqual(
            space["to_delayed_action"],
            {
                "to_if_canceled": [
                    {
                        **reset,
                        "conditions": [HRM.make_condition(HRM.SPACE_VARIABLE)],
                    },
                    {
                        "key_code": "spacebar",
                        "conditions": [HRM.make_condition(HRM.SPACE_VARIABLE)],
                    },
                ],
                "to_if_invoked": [],
            },
        )
        # Command must not be consumed/re-emitted with Tab: that would close
        # the switcher between taps. Optional modifiers also preserve Shift.
        self.assertEqual(
            tab["from"],
            {
                "key_code": "tab",
                "modifiers": {"mandatory": ["right_option"], "optional": ["any"]},
            },
        )
        self.assertEqual(
            tab["conditions"],
            [{"type": "variable_if", "name": "space_hyper_pressed", "value": 1}],
        )
        self.assertEqual(tab["to"], [{"key_code": "tab"}])

    def test_space_validator_rejects_gate_replay_release_and_priority_regressions(self):
        rule = self.held_space_rule()
        for timeout in [0, -1, True, "140"]:
            broken = json.loads(json.dumps(rule))
            space = broken["manipulators"][-1]
            space["parameters"]["basic.to_if_held_down_threshold_milliseconds"] = (
                timeout
            )
            with self.subTest(timeout=timeout):
                with self.assertRaisesRegex(ValueError, "positive integer"):
                    HRM.validate_space_rule(broken)
        broken = json.loads(json.dumps(rule))
        broken["manipulators"][-1]["parameters"][
            "basic.to_delayed_action_delay_milliseconds"
        ] += 1
        with self.assertRaisesRegex(ValueError, "local hold gate"):
            HRM.validate_space_rule(broken)
        gate = self.space_hold_ms()
        for tap in [gate - 1, True, str(gate), None]:
            broken = json.loads(json.dumps(rule))
            broken["manipulators"][-1]["parameters"][
                "basic.to_if_alone_timeout_milliseconds"
            ] = tap
            with self.subTest(tap=tap):
                with self.assertRaisesRegex(ValueError, "tap timeout"):
                    HRM.validate_space_rule(broken)
        broken = json.loads(json.dumps(rule))
        del broken["manipulators"][-1]["to_delayed_action"]["to_if_canceled"][0][
            "conditions"
        ]
        with self.assertRaisesRegex(ValueError, "replay plain Space"):
            HRM.validate_space_rule(broken)
        broken = json.loads(json.dumps(rule))
        broken["manipulators"][-1]["to_after_key_up"].pop(0)
        with self.assertRaisesRegex(ValueError, "physical release"):
            HRM.validate_space_rule(broken)
        broken = json.loads(json.dumps(rule))
        broken["manipulators"].insert(0, broken["manipulators"].pop())
        with self.assertRaisesRegex(ValueError, "precede Space cancellation"):
            HRM.validate_space_rule(broken)

    def test_space_gate_can_be_tuned_without_changing_kanata(self):
        tuned = json.loads(json.dumps(self.held_space_rule()))
        for parameter in tuned["manipulators"][-1]["parameters"]:
            tuned["manipulators"][-1]["parameters"][parameter] = 100
        HRM.validate_space_rule(tuned)
        h = self.space_harness(tuned)
        h.down("spacebar")
        h.wait(99)
        self.assertFalse(h.modifiers)
        h.wait(1)
        h.down("j")
        h.up("j")
        h.up("spacebar")
        self.assertEqual(h.events, [("j", frozenset({"right_option", "command"}))])
        self.assert_clean_space(h)

    def test_space_gate_behavior_tap_roll_hold_and_leftover(self):
        # Harness labels only; real key order needs Karabiner-EventViewer.
        h = self.space_harness()
        h.down("spacebar")
        h.wait(30)
        h.up("spacebar")
        self.assertEqual(h.events, [("spacebar", frozenset())])
        self.assert_clean_space(h)

        for first, last in [("spacebar", "j"), ("j", "spacebar")]:
            with self.subTest(first=first, last=last):
                h = self.space_harness()
                h.down("spacebar")
                h.wait(30)
                h.down("j")
                h.wait(self.space_hold_ms() + 1)
                h.up(first)
                h.up(last)
                self.assertEqual(
                    h.events, [("spacebar", frozenset()), ("j", frozenset())]
                )
                self.assert_clean_space(h)

        h = self.space_harness()
        h.down("spacebar")
        h.wait(self.space_hold_ms())
        h.down("j")
        h.up("j")
        h.up("spacebar")
        self.assertEqual(h.events, [("j", frozenset({"right_option", "command"}))])
        self.assert_clean_space(h)

        # Slow lone press past the gate but within the tap timeout: Space,
        # without the lazy Hyper modifiers.
        for held in [self.space_hold_ms(), self.space_tap_ms() - 1]:
            with self.subTest(held=held):
                h = self.space_harness()
                h.down("spacebar")
                h.wait(held)
                h.up("spacebar")
                self.assertEqual(h.events, [("spacebar", frozenset())])
                self.assert_clean_space(h)

        # Slow press that becomes a chord after the gate: Hyper only, no Space.
        h = self.space_harness()
        h.down("spacebar")
        h.wait(self.space_hold_ms() + 60)
        h.down("j")
        h.up("j")
        h.wait(self.space_tap_ms())
        h.up("spacebar")
        self.assertEqual(h.events, [("j", frozenset({"right_option", "command"}))])
        self.assert_clean_space(h)

        # Tap timeout passed with no chord: no stray Space after release.
        h = self.space_harness()
        h.down("spacebar")
        h.wait(self.space_tap_ms())
        h.up("spacebar")
        self.assertEqual(h.events, [])
        self.assert_clean_space(h)

    def test_space_initial_key_up_reset_reproduces_blocked_hyper(self):
        broken = json.loads(json.dumps(self.held_space_rule()))
        space = next(
            m for m in broken["manipulators"] if m["from"]["key_code"] == "spacebar"
        )
        space["to"][0]["set_variable"]["key_up_value"] = 0
        h = self.space_harness(broken)
        h.down("spacebar")
        h.wait(self.space_hold_ms())
        # Synthetic `to` release clears the guard before held-event conditions.
        self.assertEqual(h.variables["space_hyper_pressed"], 0)
        h.down("j")
        h.up("j")
        h.up("spacebar")
        self.assertEqual(h.events, [("j", frozenset())])
        self.assert_clean_space(h)
        with self.assertRaisesRegex(ValueError, "must only arm"):
            HRM.validate_space_rule(broken)

    def test_early_space_tab_is_immediate_and_holds_command_across_taps(self):
        for delay in [0, 1, 30, self.space_hold_ms() - 1]:
            for shift in [None, "left_shift", "right_shift"]:
                for first, last in [("tab", "spacebar"), ("spacebar", "tab")]:
                    with self.subTest(delay=delay, shift=shift, first=first):
                        h = self.space_harness()
                        if shift:
                            h.down(shift)
                        h.down("spacebar")
                        h.wait(delay)
                        h.down("tab")
                        mods = {"right_command"} | ({shift} if shift else set())
                        self.assertEqual(h.events, [("tab", frozenset(mods))])
                        self.assertEqual(h.variables["space_hyper_pressed"], 2)
                        h.up("tab")
                        self.assertIn("right_command", h.modifiers)
                        h.wait(self.space_hold_ms() + 1)
                        self.assertNotIn("right_option", h.modifiers)
                        for _ in range(2):
                            h.down("tab")
                            h.up("tab")
                            self.assertIn("right_command", h.modifiers)
                        h.down("tab")
                        h.up(first)
                        if first == "spacebar":
                            self.assertNotIn("right_command", h.modifiers)
                        h.up(last)
                        if shift:
                            h.up(shift)
                        self.assertEqual(h.events, [("tab", frozenset(mods))] * 4)
                        self.assert_clean_space(h)
                        h.down("j")
                        h.up("j")
                        h.down("tab")
                        h.up("tab")
                        self.assertEqual(
                            h.events[-2:],
                            [("j", frozenset()), ("tab", frozenset())],
                        )
                        self.assert_clean_space(h)

    def test_early_space_tab_keeps_command_when_shift_changes(self):
        h = self.space_harness()
        h.down("spacebar")
        h.down("tab")
        h.up("tab")
        h.down("left_shift")
        self.assertIn("right_command", h.modifiers)
        h.down("tab")
        h.up("tab")
        h.up("left_shift")
        self.assertIn("right_command", h.modifiers)
        h.down("tab")
        h.up("tab")
        h.up("spacebar")
        self.assertEqual(
            h.events,
            [
                ("tab", frozenset({"right_command"})),
                ("tab", frozenset({"right_command", "left_shift"})),
                ("tab", frozenset({"right_command"})),
            ],
        )
        self.assert_clean_space(h)

    def test_space_release_does_not_release_physical_command(self):
        for command in ["left_command", "right_command"]:
            with self.subTest(command=command):
                h = self.space_harness()
                h.down(command)
                h.down("spacebar")
                h.down("tab")
                h.up("tab")
                h.up("spacebar")
                self.assertIn(command, h.modifiers)
                self.assertFalse(h.sticky_modifiers)
                h.up(command)
                self.assert_clean_space(h)

    def test_typing_roll_disarms_early_tab_and_priority_is_required(self):
        h = self.space_harness()
        h.down("spacebar")
        h.wait(30)
        h.down("j")
        h.up("j")
        h.down("tab")
        h.up("tab")
        h.wait(self.space_hold_ms() + 1)
        h.up("spacebar")
        self.assertEqual(
            h.events,
            [
                ("spacebar", frozenset()),
                ("j", frozenset()),
                ("tab", frozenset()),
            ],
        )
        self.assert_clean_space(h)

        broken = json.loads(json.dumps(self.held_space_rule()))
        broken["manipulators"].insert(0, broken["manipulators"].pop())
        h = self.space_harness(broken)
        h.down("spacebar")
        h.down("tab")
        h.up("tab")
        h.up("spacebar")
        self.assertEqual(h.events, [("spacebar", frozenset()), ("tab", frozenset())])
        self.assert_clean_space(h)

    def test_early_tab_must_rearm_sticky_command_after_tab_consumes_it(self):
        broken = json.loads(json.dumps(self.held_space_rule()))
        fast = broken["manipulators"][1]
        fast["to"][1], fast["to"][2] = fast["to"][2], fast["to"][1]
        with self.assertRaisesRegex(ValueError, "Tab/backtick handlers"):
            HRM.validate_space_rule(broken)
        h = self.space_harness(broken)
        h.down("spacebar")
        h.down("tab")
        h.up("tab")
        self.assertFalse(h.sticky_modifiers)
        self.assertNotIn("right_command", h.modifiers)
        h.up("spacebar")
        self.assert_clean_space(h)

    def test_early_tab_dispatch_never_releases_command_between_taps(self):
        # Model v16.3's event_sender and post_event_to_virtual_devices boundary:
        # temporary to.modifiers are lazy; non-modifier events sync modifiers
        # before applying their state change. Key-down consumes sticky flags.
        class Dispatch:
            def __init__(self):
                self.modifiers = Counter()
                self.sticky = set()
                self.reported = set()
                self.command_changes = []
                self.tabs = []

            def sync(self):
                current = self.sticky | {
                    key for key, count in self.modifiers.items() if count > 0
                }
                if ("right_command" in current) != ("right_command" in self.reported):
                    self.command_changes.append("right_command" in current)
                self.reported = current

            def emit(self, event, down):
                self.sync()
                if down and "key_code" in event:
                    self.tabs.append((event["key_code"], frozenset(self.reported)))
                    self.sticky.clear()
                elif down and "sticky_modifier" in event:
                    for key, state in event["sticky_modifier"].items():
                        if state == "on":
                            self.sticky.add(key)
                        else:
                            self.sticky.discard(key)

            def output(self, events, extra=False):
                for index, event in enumerate(events):
                    temporary = event.get("modifiers", [])
                    self.modifiers.update(temporary)
                    self.emit(event, True)
                    if extra or index < len(events) - 1:
                        self.emit(event, False)
                    self.modifiers.subtract(temporary)

            def shift(self, down):
                self.modifiers["left_shift"] += 1 if down else -1
                self.sync()

        _, fast, repeat = [
            m
            for m in self.held_space_rule()["manipulators"]
            if m["from"]["key_code"] == "tab"
        ]
        space = self.held_space_rule()["manipulators"][-1]
        dispatch = Dispatch()
        dispatch.output(fast["to"])
        dispatch.emit(fast["to"][-1], False)  # Physical Tab release.
        dispatch.shift(True)
        dispatch.output(repeat["to"])
        dispatch.emit(repeat["to"][-1], False)
        dispatch.shift(False)
        dispatch.output(repeat["to"])
        dispatch.emit(repeat["to"][-1], False)
        self.assertEqual(dispatch.command_changes, [True])
        self.assertEqual(
            dispatch.tabs,
            [
                ("tab", frozenset({"right_command"})),
                ("tab", frozenset({"right_command", "left_shift"})),
                ("tab", frozenset({"right_command"})),
            ],
        )
        dispatch.output(space["to_after_key_up"], extra=True)
        self.assertEqual(dispatch.command_changes, [True, False])

        # Without Command on the sticky-on event, its pre-event sync closes
        # the switcher between Tab and the new sticky state.
        broken = json.loads(json.dumps(fast["to"]))
        del broken[-1]["modifiers"]
        dispatch = Dispatch()
        dispatch.output(broken)
        dispatch.emit(broken[-1], False)
        self.assertEqual(dispatch.command_changes, [True, False, True])

    def test_held_space_tab_repeats_preserve_command_shift_and_release_order(self):
        for shift in [None, "left_shift", "right_shift"]:
            for first, last in [("tab", "spacebar"), ("spacebar", "tab")]:
                with self.subTest(shift=shift, first=first):
                    h = self.space_harness()
                    if shift:
                        h.down(shift)
                    h.down("spacebar")
                    h.wait(self.space_hold_ms() - 1)
                    self.assertNotIn("command", h.modifiers)
                    h.wait(1)
                    self.assertEqual(h.variables["space_hyper_pressed"], 1)
                    for _ in range(2):
                        h.down("tab")
                        h.up("tab")
                        self.assertIn("command", h.modifiers)
                    h.down("tab")
                    h.up(first)
                    h.up(last)
                    if shift:
                        h.up(shift)
                    mods = {"command"} | ({shift} if shift else set())
                    self.assertEqual(h.events, [("tab", frozenset(mods))] * 3)
                    self.assert_clean_space(h)
                    # Following letters must not inherit the held modifiers.
                    h.down("j")
                    h.up("j")
                    self.assertEqual(h.events[-1], ("j", frozenset()))
                    self.assert_clean_space(h)

    def test_space_backtick_handlers_match_tab_and_are_validated(self):
        rule = self.held_space_rule()
        tabs = [m for m in rule["manipulators"] if m["from"]["key_code"] == "tab"]
        graves = [
            m
            for m in rule["manipulators"]
            if m["from"]["key_code"] == "grave_accent_and_tilde"
        ]
        self.assertEqual(len(graves), 3)
        for tab, grave in zip(tabs, graves):
            expected = json.loads(json.dumps(tab))
            expected["from"]["key_code"] = "grave_accent_and_tilde"
            for event in expected["to"]:
                if event.get("key_code") == "tab":
                    event["key_code"] = "grave_accent_and_tilde"
            self.assertEqual(grave, expected)
            broken = json.loads(json.dumps(rule))
            broken["manipulators"].remove(grave)
            with self.assertRaisesRegex(ValueError, "handlers"):
                HRM.validate_space_rule(broken)

    def test_space_backtick_preserves_shift_repeat_and_release_order(self):
        key = "grave_accent_and_tilde"
        for delay in [0, 1, 30, self.space_hold_ms() - 1, self.space_hold_ms()]:
            for shift in [None, "left_shift", "right_shift"]:
                for first, last in [(key, "spacebar"), ("spacebar", key)]:
                    with self.subTest(delay=delay, shift=shift, first=first):
                        h = self.space_harness()
                        if shift:
                            h.down(shift)
                        h.down("spacebar")
                        h.wait(delay)
                        command = (
                            "right_command"
                            if delay < self.space_hold_ms()
                            else "command"
                        )
                        mods = {command} | ({shift} if shift else set())
                        for _ in range(3):
                            h.down(key)
                            h.up(key)
                            self.assertIn(command, h.modifiers)
                        h.wait(self.space_hold_ms() + 1)
                        h.down(key)
                        self.assertEqual(h.events, [(key, frozenset(mods))] * 4)
                        h.up(first)
                        if first == "spacebar":
                            self.assertNotIn(command, h.modifiers)
                        h.up(last)
                        if shift:
                            h.up(shift)
                        self.assert_clean_space(h)
                        for following in [key, "tab", "j"]:
                            h.down(following)
                            h.up(following)
                            self.assertEqual(h.events[-1], (following, frozenset()))
                            self.assert_clean_space(h)

    def test_space_mixed_tab_backtick_keeps_command_when_shift_changes(self):
        key = "grave_accent_and_tilde"
        for delay in [0, self.space_hold_ms()]:
            for keys in [("tab", key, "tab"), (key, "tab", key)]:
                with self.subTest(delay=delay, keys=keys):
                    h = self.space_harness()
                    h.down("spacebar")
                    h.wait(delay)
                    command = "right_command" if delay == 0 else "command"
                    for index, following in enumerate(keys):
                        if index == 1:
                            h.down("left_shift")
                        elif index == 2:
                            h.up("left_shift")
                        h.down(following)
                        h.up(following)
                        self.assertIn(command, h.modifiers)
                    h.up("spacebar")
                    self.assertEqual(
                        h.events,
                        [
                            (keys[0], frozenset({command})),
                            (keys[1], frozenset({command, "left_shift"})),
                            (keys[2], frozenset({command})),
                        ],
                    )
                    self.assert_clean_space(h)

    def test_space_backtick_preserves_typing_disarm_and_physical_command(self):
        key = "grave_accent_and_tilde"
        h = self.space_harness()
        h.down("spacebar")
        h.down("j")
        h.up("j")
        h.down(key)
        h.up(key)
        h.up("spacebar")
        self.assertEqual(
            h.events,
            [("spacebar", frozenset()), ("j", frozenset()), (key, frozenset())],
        )
        self.assert_clean_space(h)
        for command in ["left_command", "right_command"]:
            with self.subTest(command=command):
                h = self.space_harness()
                h.down(command)
                h.down(key)
                h.up(key)
                self.assertEqual(h.events, [(key, frozenset({command}))])
                h.down("spacebar")
                h.down(key)
                h.up(key)
                h.up("spacebar")
                self.assertIn(command, h.modifiers)
                self.assertFalse(h.sticky_modifiers)
                h.up(command)
                self.assert_clean_space(h)

    def test_nav_space_backtick_does_not_activate_command(self):
        nav = next(r for r in self.rules if r["description"] == HRM.NAV_DESCRIPTION)
        rule = {
            "manipulators": [
                *nav["manipulators"],
                *self.held_space_rule()["manipulators"],
            ]
        }
        for trigger in ["e", "i"]:
            with self.subTest(trigger=trigger):
                h = self.space_harness(rule)
                h.down(trigger)
                h.wait(
                    nav["manipulators"][0]["parameters"][
                        "basic.to_if_held_down_threshold_milliseconds"
                    ]
                )
                h.down("spacebar")
                h.down("grave_accent_and_tilde")
                h.up("grave_accent_and_tilde")
                h.up("spacebar")
                h.up(trigger)
                self.assertEqual(h.events, [("grave_accent_and_tilde", frozenset())])
                self.assertFalse(h.sessions)
                self.assertFalse(h.modifiers)
                self.assertFalse(h.sticky_modifiers)
                self.assertFalse(any(h.variables.values()))

    def hrm_rule(self):
        return next(
            rule for rule in self.rules if rule["description"] == HRM.DESCRIPTION
        )

    def test_generated_hrm_asset_matches_enabled_profile_and_kanata_timing(self):
        asset = json.loads(
            (
                ROOT
                / "osx/karabiner/assets/complex_modifications/americano_home_row_mods.json"
            ).read_text()
        )
        self.assertEqual(asset["rules"], [self.hrm_rule()])
        settings = (ROOT / "kanata/settings.kbd").read_text()
        hold_ms = int(re.search(r"^\s*hrm-hold-ms\s+(\d+)", settings, re.MULTILINE)[1])
        self.assertEqual(self.hrm_rule(), HRM.generate_rule(hold_ms))

    def test_six_americano_hrm_positions_and_shortcut_bypass(self):
        starters = [
            m for m in self.hrm_rule()["manipulators"] if "to_if_held_down" in m
        ]
        self.assertEqual(len(starters), 6)
        expected = {
            "a": "left_control",
            "semicolon": "left_control",
            "s": "left_option",
            "l": "left_option",
            "f": "left_shift",
            "j": "left_shift",
        }
        for starter in starters:
            key = starter["from"]["key_code"]
            with self.subTest(key=key):
                self.assertEqual(starter["to_if_alone"], [{"key_code": key}])
                held = starter["to_if_held_down"][-1]
                self.assertEqual(held["key_code"], expected[key])
                self.assertNotIn("modifiers", held)  # Single modifier, not Hyper.
                # Existing Ctrl/Option/Cmd shortcuts must not start another HRM.
                self.assertEqual(
                    starter["from"]["modifiers"]["optional"], ["shift", "caps_lock"]
                )
                state = f"americano_hrm_{key}"
                self.assertEqual(held["conditions"], [HRM.make_condition(state)])
                releases = starter["to_after_key_up"]
                self.assertIn(HRM.make_variable_event(state, 0), releases)
                self.assertIn(HRM.make_variable_event(state + "_pending", 0), releases)
                self.assertEqual(
                    releases[0],
                    HRM.make_variable_event(
                        HRM.ACTIVE, 0, conditions=[HRM.make_condition(HRM.ACTIVE, key)]
                    ),
                )

    def test_same_hand_input_cancels_hold_and_opposite_hand_input_replays_rolls(self):
        manipulators = self.hrm_rule()["manipulators"]
        for role, (hand, modifier) in HRM.ROLES.items():
            state = f"americano_hrm_{role}"
            for follower in [*HRM.HANDS["left"], *HRM.HANDS["right"], *HRM.OTHER_KEYS]:
                if follower == role:
                    continue
                with self.subTest(role=role, follower=follower):
                    pending = next(
                        m
                        for m in manipulators
                        if m["from"].get("key_code") == follower
                        and m["conditions"]
                        == [
                            HRM.make_condition(state),
                            HRM.make_condition(state + "_pending"),
                        ]
                    )
                    if follower in HRM.HANDS[hand] or follower in HRM.OTHER_KEYS:
                        self.assertEqual(
                            pending["to"][:2],
                            [HRM.make_key_event(role), HRM.make_key_event(follower)],
                        )
                        self.assertIn(HRM.make_variable_event(state, 0), pending["to"])
                        self.assertIn(
                            HRM.make_variable_event(HRM.ACTIVE, 0), pending["to"]
                        )
                    else:
                        released = HRM.make_condition(state, 0)
                        replay_once = [released, HRM.make_condition(state + "_replay")]
                        self.assertIn(
                            HRM.make_key_event(role, conditions=replay_once),
                            pending["to_after_key_up"],
                        )
                        self.assertIn(
                            HRM.make_variable_event(
                                state + "_replay", 0, conditions=replay_once
                            ),
                            pending["to_after_key_up"],
                        )
                        self.assertIn(
                            HRM.make_key_event(follower, conditions=[released]),
                            pending["to_after_key_up"],
                        )
                        self.assertEqual(
                            pending["to_delayed_action"]["to_if_invoked"], []
                        )

    def test_pending_followers_post_output_to_cancel_role_tap(self):
        # Karabiner 17 keeps to_if_alone pending across key-downs without output.
        nav = next(r for r in self.rules if r["description"] == HRM.NAV_DESCRIPTION)
        for rule in [self.hrm_rule(), nav]:
            for manipulator in rule["manipulators"]:
                if "to_delayed_action" in manipulator:
                    self.assertTrue(manipulator.get("to"), manipulator["from"])

    def test_opposite_hand_roll_and_nested_chord_do_not_repeat_role_letter(self):
        for role, (hand, modifier) in HRM.ROLES.items():
            follower = "h" if hand == "left" else "g"
            sequences = {"roll": [role, follower]}
            if modifier != "left_control":  # browser conditions need an app
                sequences["nested"] = [follower, role]
            for name, releases in sequences.items():
                with self.subTest(role=role, sequence=name):
                    h = self.space_harness(self.hrm_rule())
                    h.down(role)
                    h.wait(20)
                    h.down(follower)
                    h.wait(20)
                    for key in releases:
                        h.up(key)
                    expected = (
                        [(role, frozenset()), (follower, frozenset())]
                        if name == "roll"
                        else [(follower, frozenset({modifier}))]
                    )
                    self.assertEqual(h.events, expected)
                    state = f"americano_hrm_{role}"
                    for variable in [HRM.ACTIVE, state, state + "_pending"]:
                        self.assertEqual(h.variables[variable], 0, variable)

    def test_simultaneous_combos_are_same_hand_and_include_shift_hrm(self):
        tuples = [
            m for m in self.hrm_rule()["manipulators"] if "simultaneous" in m["from"]
        ]
        self.assertEqual(len(tuples), 24)
        for manipulator in tuples:
            keys = [event["key_code"] for event in manipulator["from"]["simultaneous"]]
            self.assertEqual(len({HRM.ROLES[key][0] for key in keys}), 1)
            event = manipulator["to"][0]
            self.assertEqual(
                [event["key_code"], *event["modifiers"]],
                [HRM.ROLES[key][1] for key in keys],
            )
            self.assertEqual(
                [event["key_code"] for event in manipulator["to_if_alone"]], keys
            )

    def test_early_ctrl_chords_preserve_browser_forwarding(self):
        for key in ["c", "s", "f", "j", "l", "a"]:
            events = HRM.make_chord_events(
                key, "left_control", [HRM.make_condition("example")]
            )
            self.assertEqual(
                [event["modifiers"] for event in events],
                [["left_command"], ["left_control"]],
            )
            self.assertEqual(
                events[0]["conditions"][-1]["type"], "frontmost_application_if"
            )
            self.assertEqual(
                events[1]["conditions"][-1]["type"], "frontmost_application_unless"
            )
        self.assertEqual(
            HRM.make_chord_events("tab", "left_control"),
            [HRM.make_key_event("tab", modifiers=["left_control"])],
        )

    def test_generator_only_changes_hrm_in_selected_profile(self):
        original = (ROOT / "osx/karabiner/karabiner.json").read_text()
        self.assertEqual(HRM.update_profile_text(original, self.hrm_rule()), original)
        before = json.loads(original)
        selected = next(
            profile for profile in before["profiles"] if profile.get("selected")
        )
        selected["complex_modifications"]["rules"] = [
            rule
            for rule in selected["complex_modifications"]["rules"]
            if rule["description"] != HRM.DESCRIPTION
        ]
        text = json.dumps(before, indent=4)
        after = json.loads(HRM.update_profile_text(text, self.hrm_rule()))
        selected = next(
            profile for profile in after["profiles"] if profile.get("selected")
        )
        rules = selected["complex_modifications"]["rules"]
        nav_index = next(
            i
            for i, rule in enumerate(rules)
            if rule["description"] == HRM.NAV_DESCRIPTION
        )
        self.assertEqual(rules.pop(nav_index + 1), self.hrm_rule())
        self.assertEqual(after, before)

    def test_generator_replaces_legacy_command_hrm_without_duplicating_rule(self):
        original = (ROOT / "osx/karabiner/karabiner.json").read_text()
        legacy = original.replace(HRM.DESCRIPTION, HRM.LEGACY_DESCRIPTION)
        self.assertEqual(HRM.update_profile_text(legacy, self.hrm_rule()), original)

    def test_generator_rejects_ambiguous_profile_rules(self):
        config = {
            "profiles": [
                {"complex_modifications": {"rules": [self.hrm_rule()]}},
                {
                    "selected": True,
                    "complex_modifications": {"rules": [self.hrm_rule()]},
                },
            ]
        }
        with self.assertRaisesRegex(ValueError, "refusing to edit"):
            HRM.update_profile_text(json.dumps(config, indent=4), self.hrm_rule())

    def test_parse_hold_ms_returns_configured_timing_and_rejects_missing_values(self):
        settings = "(defvar\n  hrm-hold-ms 175\n  nav-hold-ms 240\n)"
        self.assertEqual(HRM.parse_hold_ms(settings, "hrm-hold-ms"), 175)
        self.assertEqual(HRM.parse_hold_ms(settings, "nav-hold-ms"), 240)
        for name in ["hrm-hold-ms", "nav-hold-ms"]:
            for value in [None, "", "invalid", "-1"]:
                with self.subTest(name=name, value=value):
                    invalid = (
                        "(defvar)" if value is None else f"(defvar\n  {name} {value}\n)"
                    )
                    with self.assertRaisesRegex(
                        ValueError, f"Missing or invalid {name}"
                    ):
                        HRM.parse_hold_ms(invalid, name)

    def test_make_targets_check_without_writing_and_regenerate_changed_timing(self):
        outputs = [
            "osx/karabiner/karabiner.json",
            "osx/karabiner/assets/complex_modifications/americano_home_row_mods.json",
            "osx/karabiner/assets/complex_modifications/americano_navigation.json",
        ]
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            for name in [
                "osx/karabiner/generate_home_row_mods.py",
                "kanata/settings.kbd",
                *outputs,
            ]:
                destination = fixture / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, destination)

            def run_make(target):
                return subprocess.run(
                    [
                        "make",
                        "--no-print-directory",
                        "-f",
                        str(ROOT / "Makefile"),
                        target,
                    ],
                    cwd=fixture,
                    capture_output=True,
                    text=True,
                )

            before = {
                name: (
                    (fixture / name).read_bytes(),
                    (fixture / name).stat().st_mtime_ns,
                )
                for name in outputs
            }
            checked = run_make("karabiner-check")
            self.assertEqual(checked.returncode, 0, checked.stderr)
            settings = fixture / "kanata/settings.kbd"
            settings.write_text(
                re.sub(
                    r"(\b(?:hrm|nav)-hold-ms\s+)\d+", r"\g<1>300", settings.read_text()
                )
            )
            stale = run_make("karabiner-check")
            self.assertNotEqual(stale.returncode, 0)
            self.assertIn("Generated HRM/NAV rules out of date", stale.stderr)
            for name in outputs:
                self.assertEqual(
                    (
                        (fixture / name).read_bytes(),
                        (fixture / name).stat().st_mtime_ns,
                    ),
                    before[name],
                )
            generated = run_make("karabiner-generate")
            self.assertEqual(generated.returncode, 0, generated.stderr)
            for name, expected in zip(
                outputs[1:], [HRM.generate_rule(300), HRM.generate_nav_rule(300)]
            ):
                self.assertEqual(
                    json.loads((fixture / name).read_text())["rules"], [expected]
                )
            checked = run_make("karabiner-check")
            self.assertEqual(checked.returncode, 0, checked.stderr)
