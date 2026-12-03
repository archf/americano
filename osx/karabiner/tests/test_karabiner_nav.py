"""Check NAV JSON and its variable/replay lifecycle, not the native HID engine."""

import json
import re
import unittest

try:
    from test_karabiner import HRM, ROOT  # noqa: F401
except ImportError:  # dotted "unittest osx.karabiner.tests..." layout
    from osx.karabiner.tests.test_karabiner import HRM, ROOT  # noqa: F401


class NavHarness:
    """Small interpreter for the generated rule's documented Karabiner primitives.

    Conditions use a sequence-entry snapshot, as Karabiner does. Held transitions
    release initial `to` outputs before evaluating `to_if_held_down`, including
    variable key_up_value resets. Delayed cancellation runs in manipulator order,
    even after an earlier handler consumes the key. A non-modifier key-down
    consumes sticky modifiers; explicit off events also clear them. As in
    Karabiner 17, a key-down cancels other keys' to_if_alone only when its `to`
    posts an event (vk_none excluded) or it passes through unmatched. Native
    timing, key repeat, modifier restoration and multi-device ordering still
    need hardware.
    """

    MODIFIERS = {
        "left_control",
        "right_control",
        "left_option",
        "right_option",
        "left_command",
        "right_command",
        "left_shift",
        "right_shift",
        "fn",
    }

    def __init__(self, rule):
        self.rule = rule
        self.variables = {}
        self.modifiers = set()
        self.sticky_modifiers = set()
        self.sessions = {}
        self.events = []
        self.now = 0

    def conditions_match(self, conditions, variables):
        for condition in conditions:
            if condition["type"] == "expression_if":
                left, right, operator = re.fullmatch(
                    r"(\w+) \+ (\w+) (>|==) 0", condition["expression"]
                ).groups()
                value = variables.get(left, 0) + variables.get(right, 0)
                matched = value > 0 if operator == ">" else value == 0
            else:
                matched = variables.get(condition["name"], 0) == condition["value"]
                if condition["type"] == "variable_unless":
                    matched = not matched
            if not matched:
                return False
        return True

    def matches(self, manipulator, key):
        source = manipulator["from"]
        if source.get("key_code") != key:
            return False
        modifiers = source.get("modifiers", {})
        mandatory = set(modifiers.get("mandatory", []))
        optional = set(modifiers.get("optional", []))
        if "any" not in mandatory:
            allowed = mandatory | optional
            if "shift" in allowed:
                allowed |= {"left_shift", "right_shift"}
            if not mandatory <= self.modifiers:
                return False
            if "any" not in optional and not self.modifiers <= allowed:
                return False
        return self.conditions_match(manipulator.get("conditions", []), self.variables)

    def run(self, events, session):
        snapshot = self.variables.copy()
        halted = False
        for event in events:
            if not self.conditions_match(event.get("conditions", []), snapshot):
                continue
            if event.get("key_code") != "vk_none":
                self.posted = True
            if "set_variable" in event:
                variable = event["set_variable"]
                self.variables[variable["name"]] = variable["value"]
                if "key_up_value" in variable:
                    session["key_up_values"][variable["name"]] = variable[
                        "key_up_value"
                    ]
            elif "sticky_modifier" in event:
                for modifier, state in event["sticky_modifier"].items():
                    if state == "on":
                        self.sticky_modifiers.add(modifier)
                        self.modifiers.add(modifier)
                    elif state == "off":
                        self.sticky_modifiers.discard(modifier)
                        self.release_sticky_modifier(modifier)
                    else:
                        raise AssertionError(f"Unsupported sticky state: {state}")
            elif event.get("key_code") not in self.MODIFIERS:
                self.events.append(
                    (
                        event["key_code"],
                        frozenset(
                            session["modifiers"]
                            | self.sticky_modifiers
                            | set(event.get("modifiers", []))
                        ),
                    )
                )
                self.consume_sticky_modifiers()
            elif event.get("key_code") in self.MODIFIERS:
                # Timed modifier events (e.g. Hyper posted by to_if_held_down)
                # press those modifiers until the session's key is released.
                added = {event["key_code"], *event.get("modifiers", [])}
                self.modifiers.update(added)
                session.setdefault("held_modifiers", set()).update(added)
            halted |= event.get("halt", False)
        return halted

    def release_sticky_modifier(self, modifier):
        if modifier not in self.sessions and not any(
            modifier in s.get("held_modifiers", set()) for s in self.sessions.values()
        ):
            self.modifiers.discard(modifier)

    def consume_sticky_modifiers(self):
        for modifier in self.sticky_modifiers:
            self.release_sticky_modifier(modifier)
        self.sticky_modifiers.clear()

    def down(self, key):
        others = list(self.sessions.values())
        for session in others:
            session["timer"] = False
        manipulator = None
        for candidate in self.rule["manipulators"]:
            for session in list(self.sessions.values()):
                if session["rule"] is candidate:
                    delayed = session.pop("delayed", None)
                    if delayed:
                        session["halted"] |= self.run(
                            delayed.get("to_if_canceled", []), session
                        )
            if manipulator is None and self.matches(candidate, key):
                manipulator = candidate
                session = self.start_session(key, manipulator)
                self.posted = False
                self.run(manipulator.get("to", []), session)
                cancels_alone = self.posted
                if "to_delayed_action" in manipulator:
                    session["delayed"] = manipulator["to_delayed_action"]
        if manipulator is None or cancels_alone:
            for session in others:
                session["alone"] = False
        if manipulator is None:
            self.start_session(key, {})
            if key not in self.MODIFIERS:
                self.events.append((key, frozenset(self.modifiers)))
                self.consume_sticky_modifiers()
        if key in self.MODIFIERS:
            self.modifiers.add(key)

    def start_session(self, key, manipulator):
        session = {
            "rule": manipulator,
            "start": self.now,
            "alone": True,
            "timer": True,
            "halted": False,
            "key_up_values": {},
            "modifiers": self.modifiers.copy(),
        }
        self.sessions[key] = session
        if manipulator:
            if "any" in manipulator["from"].get("modifiers", {}).get("mandatory", []):
                session["modifiers"] = set()
            else:
                session["modifiers"].difference_update(
                    manipulator["from"].get("modifiers", {}).get("mandatory", [])
                )
        return session

    def release_outputs(self, session):
        self.variables.update(session["key_up_values"])
        session["key_up_values"].clear()
        self.modifiers.difference_update(session.pop("held_modifiers", set()))
        self.modifiers.update(self.sticky_modifiers)

    def wait(self, milliseconds):
        self.now += milliseconds
        for session in self.sessions.values():
            manipulator = session["rule"]
            parameters = manipulator.get("parameters", {})
            elapsed = self.now - session["start"]
            if session["timer"] and elapsed >= parameters.get(
                "basic.to_if_held_down_threshold_milliseconds", float("inf")
            ):
                # Karabiner posts initial `to` key-up events before held events.
                self.release_outputs(session)
                self.run(manipulator.get("to_if_held_down", []), session)
                session["timer"] = False
            if "delayed" in session and elapsed >= parameters.get(
                "basic.to_delayed_action_delay_milliseconds", float("inf")
            ):
                delayed = session.pop("delayed")
                self.run(delayed.get("to_if_invoked", []), session)

    def up(self, key):
        session = self.sessions.pop(key)
        manipulator = session["rule"]
        self.release_outputs(session)
        timeout = manipulator.get("parameters", {}).get(
            "basic.to_if_alone_timeout_milliseconds", 1000
        )
        if session["alone"] and self.now - session["start"] < timeout:
            session["halted"] |= self.run(manipulator.get("to_if_alone", []), session)
        if not session["halted"]:
            self.run(manipulator.get("to_after_key_up", []), session)
        self.modifiers.discard(key)
        self.modifiers.update(self.sticky_modifiers)


class KarabinerNavTests(unittest.TestCase):
    MAPS = {
        "e": (
            "f",
            {"j": "left_arrow", "i": "up_arrow", "k": "down_arrow", "l": "right_arrow"},
        ),
        "i": (
            "l",
            {"s": "left_arrow", "e": "up_arrow", "d": "down_arrow", "f": "right_arrow"},
        ),
    }

    def setUp(self):
        config = json.loads((ROOT / "osx/karabiner/karabiner.json").read_text())
        self.profile = next(p for p in config["profiles"] if p.get("selected"))
        self.rules = self.profile["complex_modifications"]["rules"]
        self.rule = next(
            r for r in self.rules if r["description"] == HRM.NAV_DESCRIPTION
        )

    def harness(self):
        return NavHarness(self.rule)

    def assert_clean(self, harness):
        self.assertFalse(harness.sessions)
        self.assertFalse(harness.modifiers)
        self.assertFalse(any(harness.variables.values()), harness.variables)

    def enter(self, harness, trigger):
        harness.down(trigger)
        harness.wait(300)

    def test_asset_enabled_profile_generator_and_kanata_timing_match(self):
        asset = json.loads(
            (
                ROOT
                / "osx/karabiner/assets/complex_modifications/americano_navigation.json"
            ).read_text()
        )
        self.assertEqual(asset["rules"], [self.rule])
        settings = (ROOT / "kanata/settings.kbd").read_text()
        hold_ms = int(re.search(r"^\s*nav-hold-ms\s+(\d+)", settings, re.MULTILINE)[1])
        self.assertEqual(self.rule, HRM.generate_nav_rule(hold_ms))
        self.assertTrue(self.rule.get("enabled", True))
        starters = [m for m in self.rule["manipulators"] if "to_if_held_down" in m]
        self.assertEqual({m["from"]["key_code"] for m in starters}, {"e", "i"})
        for starter in starters:
            self.assertEqual(
                starter["parameters"]["basic.to_if_held_down_threshold_milliseconds"],
                hold_ms,
            )
            self.assertEqual(
                starter["from"]["modifiers"]["optional"], ["shift", "caps_lock"]
            )
            self.assertIn(HRM.make_condition(HRM.ACTIVE, 0), starter["conditions"])
            self.assertIn(HRM.make_condition(HRM.NAV_ACTIVE, 0), starter["conditions"])

    def test_nav_precedes_hrm_and_space_without_changing_other_rules(self):
        descriptions = [r["description"] for r in self.rules]
        nav = descriptions.index(HRM.NAV_DESCRIPTION)
        self.assertLess(nav, descriptions.index(HRM.DESCRIPTION))
        self.assertLess(
            nav,
            next(i for i, d in enumerate(descriptions) if d.startswith("Space2Hyper")),
        )
        text = (ROOT / "osx/karabiner/karabiner.json").read_text()
        self.assertEqual(HRM.update_profile_text(text, self.rule), text)
        before = json.loads(text)
        selected = next(p for p in before["profiles"] if p.get("selected"))
        selected["complex_modifications"]["rules"].remove(self.rule)
        after = json.loads(
            HRM.update_profile_text(json.dumps(before, indent=4), self.rule)
        )
        selected_after = next(p for p in after["profiles"] if p.get("selected"))
        self.assertEqual(
            selected_after["complex_modifications"]["rules"].pop(0), self.rule
        )
        self.assertEqual(after, before)

    def test_taps_and_symmetric_pane_navigation(self):
        for trigger, (_, directions) in self.MAPS.items():
            with self.subTest(trigger=trigger, action="tap"):
                h = self.harness()
                h.down(trigger)
                h.wait(30)
                h.up(trigger)
                self.assertEqual(h.events, [(trigger, frozenset())])
                self.assert_clean(h)
            for key, direction in directions.items():
                with self.subTest(trigger=trigger, key=key):
                    h = self.harness()
                    self.enter(h, trigger)
                    h.down(key)
                    h.up(key)
                    h.up(trigger)
                    self.assertEqual(
                        h.events, [(direction, frozenset({"left_control"}))]
                    )
                    self.assert_clean(h)

    def test_both_os_selectors_and_shift_on_each_cluster(self):
        for trigger, (alternate, directions) in self.MAPS.items():
            for selector in [None, "spacebar", alternate]:
                for shift in [None, "left_shift", "right_shift"]:
                    for key, direction in directions.items():
                        with self.subTest(
                            trigger=trigger, selector=selector, shift=shift, key=key
                        ):
                            h = self.harness()
                            self.enter(h, trigger)
                            if selector:
                                h.down(selector)
                            if shift:
                                h.down(shift)
                            h.down(key)
                            h.up(key)
                            if shift:
                                h.up(shift)
                            if selector:
                                h.up(selector)
                            h.up(trigger)
                            mods = (
                                {"left_command", "right_option"}
                                if selector
                                else {"left_control"}
                            )
                            if shift:
                                mods.add("left_shift")
                            self.assertEqual(h.events, [(direction, frozenset(mods))])
                            self.assert_clean(h)

    def test_shift_held_before_nav_and_unrelated_modifiers_added_after_nav(self):
        for shift in [None, "left_shift", "right_shift"]:
            for modifier in [
                "left_control",
                "right_control",
                "left_option",
                "right_option",
                "left_command",
                "right_command",
                "fn",
            ]:
                with self.subTest(shift=shift, modifier=modifier):
                    h = self.harness()
                    if shift:
                        h.down(shift)
                    self.enter(h, "e")
                    h.down(modifier)
                    h.down("j")
                    h.up("j")
                    h.up(modifier)
                    h.up("e")
                    if shift:
                        h.up(shift)
                    mods = {"left_control"} | ({"left_shift"} if shift else set())
                    self.assertEqual(h.events, [("left_arrow", frozenset(mods))])
                    self.assert_clean(h)

    def test_repeated_directions_and_independent_selector_release(self):
        for trigger, (alternate, directions) in self.MAPS.items():
            key = next(iter(directions))
            for first, last in [("spacebar", alternate), (alternate, "spacebar")]:
                with self.subTest(trigger=trigger, first=first):
                    h = self.harness()
                    self.enter(h, trigger)
                    h.down("spacebar")
                    h.down(alternate)
                    h.up(first)
                    h.down(key)
                    h.up(key)
                    h.up(last)
                    h.down(key)
                    h.up(key)
                    h.up(trigger)
                    self.assertEqual(
                        h.events,
                        [
                            ("left_arrow", frozenset({"left_command", "right_option"})),
                            ("left_arrow", frozenset({"left_control"})),
                        ],
                    )
                    self.assert_clean(h)

    def test_nav_release_before_direction_or_selector_returns_to_typing(self):
        for selector in [None, "spacebar", "f"]:
            h = self.harness()
            self.enter(h, "e")
            if selector:
                h.down(selector)
            h.down("j")
            h.up("e")
            h.up("j")
            h.down("j")
            h.up("j")
            if selector:
                h.up(selector)
            mods = {"left_command", "right_option"} if selector else {"left_control"}
            self.assertEqual(
                h.events, [("left_arrow", frozenset(mods)), ("j", frozenset())]
            )
            self.assert_clean(h)

    def test_early_nested_direction_vs_typing_roll_release_order(self):
        for trigger, (_, directions) in self.MAPS.items():
            for key, direction in directions.items():
                for nested in [False, True]:
                    with self.subTest(trigger=trigger, key=key, nested=nested):
                        h = self.harness()
                        h.down(trigger)
                        h.wait(20)
                        h.down(key)
                        h.wait(20)
                        first, last = (key, trigger) if nested else (trigger, key)
                        h.up(first)
                        h.up(last)
                        expected = (
                            [(direction, frozenset({"left_control"}))]
                            if nested
                            else [
                                (trigger, frozenset()),
                                (key, frozenset()),
                            ]
                        )
                        self.assertEqual(h.events, expected)
                        self.assert_clean(h)

    def test_same_hand_and_unknown_input_cancel_pending_nav(self):
        for trigger, followers in [
            ("e", ["s", "spacebar", "f", "left_shift", "right_shift"]),
            ("i", ["j", "spacebar", "l"]),
        ]:
            for key in followers:
                with self.subTest(trigger=trigger, key=key):
                    h = self.harness()
                    h.down(trigger)
                    h.wait(20)
                    h.down(key)
                    h.wait(300)
                    h.up(key)
                    h.up(trigger)
                    expected = [(trigger, frozenset())]
                    if key not in h.MODIFIERS:
                        expected.append((key, frozenset()))
                    self.assertEqual(h.events, expected)
                    self.assert_clean(h)

    def test_modifier_first_and_pending_hrm_bypass_nav(self):
        for trigger in self.MAPS:
            for modifier in [
                "left_control",
                "right_control",
                "left_option",
                "right_option",
                "left_command",
                "right_command",
            ]:
                h = self.harness()
                h.down(modifier)
                h.down(trigger)
                h.wait(300)
                h.up(trigger)
                h.up(modifier)
                self.assertEqual(h.events, [(trigger, frozenset({modifier}))])
                self.assert_clean(h)
            h = self.harness()
            h.variables[HRM.ACTIVE] = "j"
            h.down(trigger)
            h.up(trigger)
            self.assertEqual(h.events, [(trigger, frozenset())])
            self.assertEqual(h.variables, {HRM.ACTIVE: "j"})

    def test_pending_roll_delayed_cancellation_replays_only_once(self):
        h = self.harness()
        h.down("e")
        h.down("j")
        h.up("e")
        h.down("b")
        h.up("b")
        h.up("j")
        self.assertEqual(
            h.events, [("e", frozenset()), ("j", frozenset()), ("b", frozenset())]
        )
        self.assert_clean(h)

    def test_modifier_during_pending_nav_cannot_leave_replay_state_stuck(self):
        for trigger in self.MAPS:
            h = self.harness()
            h.down(trigger)
            h.wait(20)
            h.down("left_option")
            h.wait(300)
            h.up("left_option")
            h.up(trigger)
            self.assertEqual([key for key, _ in h.events], [trigger])
            self.assert_clean(h)

    def test_inactive_hand_and_unbound_keys_do_not_become_directions(self):
        h = self.harness()
        self.enter(h, "e")
        for key in ["s", "x", "h"]:
            h.down(key)
            h.up(key)
        h.up("e")
        self.assertEqual(h.events, [(key, frozenset()) for key in ["s", "x", "h"]])
        self.assert_clean(h)

    def test_shift_trackers_only_forward_physical_shift_and_no_app_conditions(self):
        for key, flag in HRM.NAV_SHIFTS.items():
            tracker = next(
                m
                for m in self.rule["manipulators"]
                if m["from"].get("key_code") == key and not m["conditions"]
            )
            self.assertEqual(
                tracker["to"],
                [
                    {"set_variable": {"name": flag, "value": 1, "key_up_value": 0}},
                    {"key_code": key},
                ],
            )
        self.assertNotIn("frontmost_application", json.dumps(self.rule))
