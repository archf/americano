"""Generate temporary Americano HRM/NAV rules; no packages or network required.

Adapted from the release-order design in gregorias/karabiner.ts-greg-mods,
published as https://ke-complex-modifications.pqrs.org/?rule=json%2Fhome_row_mods.json.
Unlike a lazy modifier alone, pending opposite-hand input can replay typing rolls.
"""

# Sensitivity tuning (all times are milliseconds):
# Edit kanata/settings.kbd, then run `make karabiner-generate` and
# `make karabiner-check` to refresh and check the assets and selected profile.
# - hrm-hold-ms (default 225): delay before a/p/r/d/t/u becomes a held modifier.
# - nav-hold-ms (default 230): delay before l/i enters the held NAV layer.
#   Lower values make holds faster but easier to trigger while typing; higher
#   values favor typing at the cost of slower holds. Each value also sets that
#   role's tap-alone deadline and delayed typing-replay window. Opposite-hand
#   nested chords can activate before the timeout, depending on release order.
# - basic.simultaneous_threshold_milliseconds (50 in generate_rule below):
#   maximum press gap for same-hand HRM pairs/triples. Raise it for easier
#   modifier combinations; lower it to avoid capturing ordinary typing rolls.
# - Space2Hyper's parameters in karabiner.json: independent of Kanata's
#   space-hold-ms. The hold gate (held-down and delayed-action, currently 140)
#   sets when Hyper arms; the tap timeout (to_if_alone, currently 400) lets a
#   slow lone press still type Space. The validator requires a positive gate, a
#   tap timeout >= gate, held-only Hyper, plain typing replay, and immediate
#   Space+Tab/backtick with Command held until Space release. Tune this manually
#   maintained rule in place.
# hrm-idle-ms, nav-idle-ms and letter-repress-ms are Kanata-only guards; changing
# them has no effect on these Karabiner rules. No other manually maintained
# karabiner.json rules (Fn, simple modifications) are timed or validated here.

import argparse
import copy
import itertools
import json
from pathlib import Path
import re
from typing import Union


DIRECTORY = Path(__file__).resolve().parent
DESCRIPTION = "Americano HRM: a/p Ctrl, r/d Option, t/u Shift (release-aware)"
LEGACY_DESCRIPTION = "Americano HRM: a/p Ctrl, r/d Option, t/u Command (release-aware)"
NAV_DESCRIPTION = "Americano NAV: hold l/i for panes, Space or t/d for OS focus"
SPACE_DESCRIPTION = (
    "Space2Hyper - held Hyper, plain overlap typing, instant Space+Tab/backtick"
)
SPACE_MODIFIER = {
    "key_code": "right_option",
    "lazy": True,
    "modifiers": ["command"],
}
SPACE_VARIABLE = "space_hyper_pressed"
NAV_ACTIVE = "americano_nav_active"
NAV_SPACE = "americano_nav_space"
NAV_SHIFTS = {
    "left_shift": "americano_nav_left_shift",
    "right_shift": "americano_nav_right_shift",
}
# Trigger -> physical hand, silent OS selector, left/up/down/right cluster.
NAV_ROLES = {
    "e": ("left", "f", ("j", "i", "k", "l")),
    "i": ("right", "l", ("s", "e", "d", "f")),
}
# Physical QWERTY positions, not letters produced by the OS layout.
ROLES = {
    "a": ("left", "left_control"),
    "s": ("left", "left_option"),
    "f": ("left", "left_shift"),
    "j": ("right", "left_shift"),
    "l": ("right", "left_option"),
    "semicolon": ("right", "left_control"),
}
HANDS = {
    "left": "grave_accent_and_tilde 1 2 3 4 5 q w e r t a s d f g z x c v b".split(),
    "right": (
        "6 7 8 9 0 hyphen equal_sign y u i o p open_bracket close_bracket "
        "backslash h j k l semicolon quote n m comma period slash"
    ).split(),
}
# Kanata classifies these as unknown-hand: typing before the timeout.
OTHER_KEYS = (
    "escape tab spacebar return_or_enter delete_or_backspace delete_forward "
    "insert home end left_arrow up_arrow down_arrow right_arrow page_up page_down"
).split() + [f"f{i}" for i in range(1, 25)]
ACTIVE = "americano_hrm_active"
BROWSERS = ["^org\\.mozilla\\.firefox$", "^com\\.google\\.Chrome$"]
FORWARDED = set("abcdefghijklmnopqrstuvwxyz") | {
    "hyphen",
    "equal_sign",
    "open_bracket",
    "close_bracket",
    "return_or_enter",
    "delete_or_backspace",
    "delete_forward",
}


def make_condition(name: str, value: Union[int, str] = 1, unless: bool = False):
    return {
        "type": "variable_unless" if unless else "variable_if",
        "name": name,
        "value": value,
    }


def make_variable_event(name, value, **extra):
    return {"set_variable": {"name": name, "value": value}, **extra}


def make_key_event(key, **extra):
    return {"key_code": key, **extra}


def make_chord_events(key, modifier, conditions=None):
    extra = {"conditions": conditions} if conditions else {}
    if modifier == "left_control" and key in FORWARDED:
        # Generated events do not re-enter later Complex Modifications. Preserve
        # the existing browser Ctrl->Cmd forwarder for early nested HRM chords.
        return [
            make_key_event(
                key,
                modifiers=["left_command"],
                conditions=[
                    *(conditions or []),
                    {
                        "type": "frontmost_application_if",
                        "bundle_identifiers": BROWSERS,
                    },
                ],
            ),
            make_key_event(
                key,
                modifiers=[modifier],
                conditions=[
                    *(conditions or []),
                    {
                        "type": "frontmost_application_unless",
                        "bundle_identifiers": BROWSERS,
                    },
                ],
            ),
        ]
    return [make_key_event(key, modifiers=[modifier], **extra)]


def make_roll_guard(pending):
    """Rewrite the already-set pending flag so this key press cancels to_if_alone.

    Karabiner 17 only cancels another key's pending to_if_alone when the press
    produces output. Without it, the role tap fires and the release replay types
    the role letter again (e.g. "tthe").
    """
    return [make_variable_event(pending, 1)]


def make_basic_manipulator(from_event, conditions, **outputs):
    return {"type": "basic", "from": from_event, "conditions": conditions, **outputs}


def browser_control_m_to_return(manipulators):
    """Map plain browser Ctrl+M (physical R) without changing Shift or replay."""
    result = []
    for manipulator in manipulators:
        if manipulator["from"].get("key_code") != "r":
            result.append(manipulator)
            continue
        plain = copy.deepcopy(manipulator)
        changed = False
        for output in ["to", "to_after_key_up"]:
            for event in plain.get(output, []):
                if event.get("key_code") == "r" and event.get("modifiers") == [
                    "left_command"
                ]:
                    event["key_code"] = "return_or_enter"
                    del event["modifiers"]
                    changed = True
        if not changed:
            result.append(manipulator)
            continue
        plain["from"]["modifiers"] = {"optional": ["caps_lock"]}
        shifted = copy.deepcopy(manipulator)
        shifted["from"]["modifiers"] = {
            "mandatory": ["shift"],
            "optional": ["caps_lock"],
        }
        result.extend([plain, shifted])
    return result


def suppress_command_h(manipulators):
    """Block generated Cmd+H without swallowing Shift+Cmd+H or typing replay.

    Generated events bypass later rules. Split affected H followers by physical
    Shift, replacing only Command+H outputs (including browser Ctrl forwarding).
    """

    def block_outputs(value):
        blocked = False
        if isinstance(value, dict):
            if value.get("key_code") == "h" and value.get("modifiers") == [
                "left_command"
            ]:
                value["key_code"] = "vk_none"
                del value["modifiers"]
                return True
            for child in value.values():
                blocked |= block_outputs(child)
        elif isinstance(value, list):
            for child in value:
                blocked |= block_outputs(child)
        return blocked

    result = []
    for manipulator in manipulators:
        plain = copy.deepcopy(manipulator)
        if manipulator["from"].get("key_code") != "h" or not block_outputs(plain):
            result.append(manipulator)
            continue
        plain["from"]["modifiers"] = {"optional": ["caps_lock"]}
        shifted = copy.deepcopy(manipulator)
        shifted["from"]["modifiers"] = {
            "mandatory": ["shift"],
            "optional": ["caps_lock"],
        }
        result.extend([plain, shifted])
    return result


def generate_rule(hold_ms=150):
    manipulators = []
    # Upstream requires same-hand modifiers to be pressed together, not chained.
    # Physical hand, not emitted modifier side, determines the tuple groups.
    for size in [3, 2]:
        for hand in HANDS:
            hand_keys = [key for key, (side, _) in ROLES.items() if side == hand]
            for keys in itertools.permutations(hand_keys, size):
                modifiers = [ROLES[key][1] for key in keys]
                manipulators.append(
                    make_basic_manipulator(
                        {
                            "simultaneous": [{"key_code": key} for key in keys],
                            "simultaneous_options": {"key_down_order": "strict"},
                            "modifiers": {"optional": ["shift", "caps_lock"]},
                        },
                        [make_condition(ACTIVE, 0)],
                        parameters={"basic.simultaneous_threshold_milliseconds": 50},
                        to=[
                            make_key_event(
                                modifiers[0], lazy=True, modifiers=modifiers[1:]
                            )
                        ],
                        to_if_alone=[
                            make_key_event(key, **({"halt": True} if i == 0 else {}))
                            for i, key in enumerate(keys)
                        ],
                    )
                )

    for role, (hand, modifier) in ROLES.items():
        state = f"americano_hrm_{role}"
        pending = f"{state}_pending"
        replay = f"{state}_replay"
        manipulators.append(
            make_basic_manipulator(
                {"key_code": role, "modifiers": {"optional": ["shift", "caps_lock"]}},
                [make_condition(ACTIVE, 0)],
                parameters={
                    "basic.to_if_held_down_threshold_milliseconds": hold_ms,
                    "basic.to_if_alone_timeout_milliseconds": hold_ms,
                },
                to=[
                    make_variable_event(ACTIVE, role),
                    make_variable_event(state, 1),
                    make_variable_event(pending, 1),
                    make_variable_event(replay, 1),
                ],
                to_after_key_up=[
                    make_variable_event(
                        ACTIVE, 0, conditions=[make_condition(ACTIVE, role)]
                    ),
                    make_variable_event(state, 0),
                    make_variable_event(pending, 0),
                ],
                to_if_alone=[make_key_event(role)],
                to_if_held_down=[
                    make_variable_event(pending, 0, conditions=[make_condition(state)]),
                    make_key_event(modifier, conditions=[make_condition(state)]),
                ],
            )
        )
        for follower in [*HANDS["left"], *HANDS["right"], *OTHER_KEYS]:
            if follower == role:
                continue
            source = {
                "key_code": follower,
                "modifiers": {"optional": ["shift", "caps_lock"]},
            }
            # Once the actual modifier is output at the timeout, these rules no
            # longer match. Existing app-specific shortcut rules handle the key.
            manipulators.append(
                make_basic_manipulator(
                    source,
                    [make_condition(state), make_condition(pending, 0)],
                    to=make_chord_events(follower, modifier),
                )
            )
            if follower not in HANDS[hand] and follower not in OTHER_KEYS:
                released = [make_condition(state, 0)]
                replay_once = [*released, make_condition(replay)]
                roll = [
                    make_key_event(role, conditions=replay_once),
                    make_variable_event(replay, 0, conditions=replay_once),
                    make_key_event(follower, conditions=released),
                ]
                manipulators.append(
                    make_basic_manipulator(
                        source,
                        [make_condition(state), make_condition(pending)],
                        to=make_roll_guard(pending),
                        to_after_key_up=[
                            *make_chord_events(
                                follower, modifier, [make_condition(state)]
                            ),
                            *roll,
                            make_variable_event(pending, 0, halt=True),
                        ],
                        to_delayed_action={
                            "to_if_invoked": [],
                            "to_if_canceled": [*roll[:-1], {**roll[-1], "halt": True}],
                        },
                        parameters={
                            "basic.to_delayed_action_delay_milliseconds": hold_ms
                        },
                    )
                )
            else:
                # Same/unknown-hand press before timeout resolves as typing.
                # Cancel the pending hold too; it must not fire later mid-word.
                manipulators.append(
                    make_basic_manipulator(
                        source,
                        [make_condition(state), make_condition(pending)],
                        to=[
                            make_key_event(role),
                            make_key_event(follower),
                            make_variable_event(state, 0),
                            make_variable_event(pending, 0),
                            make_variable_event(replay, 0),
                            make_variable_event(ACTIVE, 0),
                        ],
                    )
                )
    return {
        "description": DESCRIPTION,
        "manipulators": suppress_command_h(browser_control_m_to_return(manipulators)),
    }


def make_nav_chord_events(direction, selector, conditions=None):
    """Exact output modifiers; only real Shift, not a generated modifier, survives."""
    events = []
    for os_mode, shifted in itertools.product([False, True], repeat=2):
        modifiers = ["left_command", "right_option"] if os_mode else ["left_control"]
        if shifted:
            modifiers.append("left_shift")
        events.append(
            make_key_event(
                direction,
                modifiers=modifiers,
                conditions=[
                    *(conditions or []),
                    {
                        "type": "expression_if",
                        "expression": f"{NAV_SPACE} + {selector} {'>' if os_mode else '=='} 0",
                    },
                    {
                        "type": "expression_if",
                        "expression": (
                            f"{NAV_SHIFTS['left_shift']} + {NAV_SHIFTS['right_shift']} "
                            f"{'>' if shifted else '=='} 0"
                        ),
                    },
                ],
            )
        )
    return events


def generate_nav_rule(hold_ms=230):
    manipulators = []
    for role, (hand, selector_key, direction_keys) in NAV_ROLES.items():
        state = f"americano_nav_{role}"
        pending = f"{state}_pending"
        replay = f"{state}_replay"
        selector = f"{state}_selector"
        directions = dict(
            zip(direction_keys, ["left_arrow", "up_arrow", "down_arrow", "right_arrow"])
        )
        manipulators.append(
            make_basic_manipulator(
                {"key_code": role, "modifiers": {"optional": ["shift", "caps_lock"]}},
                [make_condition(NAV_ACTIVE, 0), make_condition(ACTIVE, 0)],
                parameters={
                    "basic.to_if_held_down_threshold_milliseconds": hold_ms,
                    "basic.to_if_alone_timeout_milliseconds": hold_ms,
                },
                to=[
                    make_variable_event(NAV_ACTIVE, role),
                    make_variable_event(state, 1),
                    make_variable_event(pending, 1),
                    make_variable_event(replay, 1),
                ],
                to_if_alone=[make_key_event(role), make_variable_event(replay, 0)],
                to_if_held_down=[
                    make_variable_event(pending, 0, conditions=[make_condition(state)]),
                    make_variable_event(replay, 0, conditions=[make_condition(state)]),
                ],
                to_after_key_up=[
                    # A modifier or mouse event can cancel Karabiner's timer
                    # without matching a follower rule. Resolve that pending tap
                    # here; typing rolls then only need to replay their follower.
                    make_key_event(
                        role,
                        conditions=[
                            make_condition(state),
                            make_condition(pending),
                            make_condition(replay),
                        ],
                    ),
                    make_variable_event(
                        NAV_ACTIVE, 0, conditions=[make_condition(NAV_ACTIVE, role)]
                    ),
                    make_variable_event(state, 0),
                    make_variable_event(pending, 0),
                    make_variable_event(replay, 0),
                ],
            )
        )
        for key, direction in directions.items():
            manipulators.append(
                make_basic_manipulator(
                    # mandatory:any consumes all current modifiers. Direction
                    # events restore physical Shift, matching Kanata unmod.
                    {"key_code": key, "modifiers": {"mandatory": ["any"]}},
                    [make_condition(state), make_condition(pending, 0)],
                    to=make_nav_chord_events(direction, selector),
                )
            )
        for key, flag in [("spacebar", NAV_SPACE), (selector_key, selector)]:
            manipulators.append(
                make_basic_manipulator(
                    {"key_code": key, "modifiers": {"optional": ["any"]}},
                    [make_condition(state), make_condition(pending, 0)],
                    # Release is attached to this key, not the current layer.
                    # Independent flags keep two simultaneously held selectors valid.
                    to=[
                        {"set_variable": {"name": flag, "value": 1, "key_up_value": 0}}
                    ],
                )
            )
        for follower in [*HANDS["left"], *HANDS["right"], *OTHER_KEYS, *NAV_SHIFTS]:
            if follower == role:
                continue
            source = {
                "key_code": follower,
                "modifiers": {"optional": ["shift", "caps_lock"]},
            }
            if (
                follower not in HANDS[hand]
                and follower not in OTHER_KEYS
                and follower not in NAV_SHIFTS
            ):
                released = [make_condition(state, 0)]
                replay_once = [*released, make_condition(replay)]
                roll = [
                    make_key_event(role, conditions=replay_once),
                    make_variable_event(replay, 0, conditions=replay_once),
                    make_key_event(follower, conditions=released),
                ]
                held = [make_condition(state)]
                nested = (
                    make_nav_chord_events(directions[follower], selector, held)
                    if follower in directions
                    else [make_key_event(follower, conditions=held)]
                )
                manipulators.append(
                    make_basic_manipulator(
                        source,
                        [make_condition(state), make_condition(pending)],
                        to=make_roll_guard(pending),
                        to_after_key_up=[
                            *nested,
                            *roll,
                            make_variable_event(replay, 0, conditions=held),
                            make_variable_event(pending, 0, halt=True),
                        ],
                        to_delayed_action={
                            "to_if_invoked": [],
                            "to_if_canceled": [*roll[:-1], {**roll[-1], "halt": True}],
                        },
                        parameters={
                            "basic.to_delayed_action_delay_milliseconds": hold_ms
                        },
                    )
                )
            else:
                typing = [make_key_event(role)]
                if follower in NAV_SHIFTS:
                    typing.append(
                        {
                            "set_variable": {
                                "name": NAV_SHIFTS[follower],
                                "value": 1,
                                "key_up_value": 0,
                            }
                        }
                    )
                typing.append(make_key_event(follower))
                manipulators.append(
                    make_basic_manipulator(
                        source,
                        [make_condition(state), make_condition(pending)],
                        to=[
                            *typing,
                            make_variable_event(state, 0),
                            make_variable_event(pending, 0),
                            make_variable_event(replay, 0),
                            make_variable_event(NAV_ACTIVE, 0),
                        ],
                    )
                )
    for key, flag in NAV_SHIFTS.items():
        # Pass real Shift through unchanged, even outside NAV. Generated HRM or
        # Hyper events do not re-enter these rules, so they cannot set this flag.
        manipulators.append(
            make_basic_manipulator(
                {"key_code": key, "modifiers": {"optional": ["any"]}},
                [],
                to=[
                    {"set_variable": {"name": flag, "value": 1, "key_up_value": 0}},
                    make_key_event(key),
                ],
            )
        )
    return {"description": NAV_DESCRIPTION, "manipulators": manipulators}


def render_rule(rule, indent=0):
    """One generated manipulator per line keeps large rule diffs readable."""
    prefix = " " * indent
    lines = [
        prefix + "{",
        prefix + '    "description": ' + json.dumps(rule["description"]) + ",",
        prefix + '    "manipulators": [',
    ]
    lines.extend(
        prefix
        + "        "
        + json.dumps(m)
        + ("," if i < len(rule["manipulators"]) - 1 else "")
        for i, m in enumerate(rule["manipulators"])
    )
    return "\n".join([*lines, prefix + "    ]", prefix + "}"])


def update_profile_text(text, rule):
    """Change only this rule, preserving formatting and unrelated user edits."""
    config = json.loads(text)
    profile = next(p for p in config["profiles"] if p.get("selected"))
    rules = profile["complex_modifications"]["rules"]
    decoder = json.JSONDecoder()
    # Locate the selected profile's rules array by its parsed content.
    matches = []
    for match in re.finditer(r'"rules"\s*:\s*\[', text):
        candidate = match.end() - 1
        parsed, _ = decoder.raw_decode(text[candidate:])
        if parsed == rules:
            matches.append(candidate)
    if len(matches) != 1:
        raise ValueError(
            "Cannot uniquely locate selected profile rules; refusing to edit"
        )
    start = matches[0]
    position = start + 1
    while position < len(text) and text[position].isspace():
        position += 1
    indent = position - text.rfind("\n", 0, position) - 1
    for existing in rules:
        parsed, length = decoder.raw_decode(text[position:])
        if parsed.get("description") == rule["description"] or (
            rule["description"] == DESCRIPTION
            and parsed.get("description") == LEGACY_DESCRIPTION
        ):
            return (
                text[:position]
                + render_rule(rule, indent).lstrip()
                + text[position + length :]
            )
        position += length
        while text[position] in " \t\r\n,":
            position += 1
    position = start + 1
    while text[position].isspace():
        position += 1
    if not rules:
        raise ValueError("Expected existing rules in the selected profile")
    if rule["description"] == DESCRIPTION:
        # Re-adding HRM must not move it ahead of an existing NAV adapter.
        for existing in rules:
            parsed, length = decoder.raw_decode(text[position:])
            if parsed.get("description") == NAV_DESCRIPTION:
                end = position + length
                return text[:end] + ",\n" + render_rule(rule, indent) + text[end:]
            position += length
            while text[position] in " \t\r\n,":
                position += 1
        position = start + 1
        while text[position].isspace():
            position += 1
    return (
        text[:position]
        + render_rule(rule, indent).lstrip()
        + ",\n"
        + " " * indent
        + text[position:]
    )


def parse_hold_ms(settings: str, name: str) -> int:
    match = re.search(rf"^\s*{re.escape(name)}\s+(\d+)", settings, re.MULTILINE)
    if match is None:
        raise ValueError(f"Missing or invalid {name} in kanata/settings.kbd")
    return int(match.group(1))


def validate_space_rule(rule: dict) -> None:
    """Validate Space2Hyper's local gate, replay, and immediate Tab/backtick paths.

    Hyper must activate only through to_if_held_down (the Oct 2026 regression
    posted it from immediate `to`), other-key overlaps must replay plain Space
    instead of arming Hyper for the rest of the hold. Space+Tab/backtick must
    remove Option. State 2 owns sticky right Command for either early chord;
    handlers must precede Space's delayed cancellation and re-arm sticky Command
    after each Tab/backtick consumes it. Explicit Command on both output events
    bridges modifier synchronization without closing the app switcher. Do not
    use key_up_value on the initial guard: Karabiner releases `to` outputs before
    evaluating held events.
    """
    if (
        rule.get("enabled", True) is not True
        or rule.get("description") != SPACE_DESCRIPTION
    ):
        raise ValueError(f"Expected exactly the enabled rule {SPACE_DESCRIPTION!r}")
    space = next(
        (
            m
            for m in rule["manipulators"]
            if m.get("type") == "basic"
            and m["from"].get("key_code") == "spacebar"
            and m["from"].get("modifiers", {}).get("optional") == ["any"]
        ),
        None,
    )
    if space is None:
        raise ValueError("Space2Hyper needs one bare spacebar manipulator")
    parameters = space.get("parameters", {})
    gate = parameters.get("basic.to_if_held_down_threshold_milliseconds")
    if type(gate) is not int or gate <= 0:
        raise ValueError("Space2Hyper gate must be a positive integer")
    # Hyper is lazy, so a lone press released after the gate can still type
    # Space. A longer tap timeout tolerates slow thumbs without delaying Hyper.
    tap = parameters.get("basic.to_if_alone_timeout_milliseconds")
    if type(tap) is not int or tap < gate:
        raise ValueError(
            f"Space2Hyper tap timeout must be an integer >= its hold gate: {tap!r}"
        )
    expected = {
        "basic.to_delayed_action_delay_milliseconds": gate,
        "basic.to_if_alone_timeout_milliseconds": tap,
        "basic.to_if_held_down_threshold_milliseconds": gate,
    }
    if parameters != expected:
        raise ValueError(
            "Space2Hyper delayed action must equal its local hold gate: "
            f"{parameters} != {expected}"
        )
    if space.get("to") != [
        {
            "set_variable": {
                "name": SPACE_VARIABLE,
                "value": 1,
            }
        }
    ]:
        raise ValueError("Space2Hyper `to` must only arm space_hyper_pressed")
    if space.get("to_if_held_down") != [
        {
            "key_code": SPACE_MODIFIER["key_code"],
            "lazy": True,
            "modifiers": SPACE_MODIFIER["modifiers"],
            "conditions": [{"type": "variable_if", "name": SPACE_VARIABLE, "value": 1}],
        }
    ]:
        raise ValueError("Space2Hyper Hyper must come from gated to_if_held_down only")
    reset = make_variable_event(SPACE_VARIABLE, 0)
    armed = [make_condition(SPACE_VARIABLE)]
    command_active = [make_condition(SPACE_VARIABLE, 2)]
    if space.get("to_after_key_up") != [
        {"sticky_modifier": {"right_command": "off"}, "conditions": command_active},
        reset,
    ]:
        raise ValueError("Space2Hyper must clear its guard on physical release")
    if space.get("to_if_alone") != [reset, {"halt": True, "key_code": "spacebar"}]:
        raise ValueError("Space2Hyper taps must clear the guard before halting")
    if space.get("to_delayed_action") != {
        "to_if_canceled": [
            make_variable_event(SPACE_VARIABLE, 0, conditions=armed),
            make_key_event("spacebar", conditions=armed),
        ],
        "to_if_invoked": [],
    }:
        raise ValueError(
            "Space2Hyper overlaps must replay plain Space and disarm Hyper"
        )
    expected_handlers = []
    for key in ["tab", "grave_accent_and_tilde"]:
        expected_handlers.extend(
            [
                make_basic_manipulator(
                    {
                        "key_code": key,
                        "modifiers": {
                            "mandatory": ["right_option"],
                            "optional": ["any"],
                        },
                    },
                    armed,
                    to=[make_key_event(key)],
                ),
                make_basic_manipulator(
                    {"key_code": key, "modifiers": {"optional": ["any"]}},
                    armed,
                    to=[
                        make_variable_event(SPACE_VARIABLE, 2),
                        make_key_event(key, modifiers=["right_command"]),
                        {
                            "sticky_modifier": {"right_command": "on"},
                            "modifiers": ["right_command"],
                        },
                    ],
                ),
                make_basic_manipulator(
                    {"key_code": key, "modifiers": {"optional": ["any"]}},
                    command_active,
                    to=[
                        make_key_event(key, modifiers=["right_command"]),
                        {
                            "sticky_modifier": {"right_command": "on"},
                            "modifiers": ["right_command"],
                        },
                    ],
                ),
            ]
        )
    if rule["manipulators"] != [*expected_handlers, space]:
        raise ValueError(
            "Space2Hyper Tab/backtick handlers must precede Space cancellation"
        )


def run_generator():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Check generated files without writing"
    )
    args = parser.parse_args()
    settings = (DIRECTORY.parents[1] / "kanata/settings.kbd").read_text()
    hold_ms = parse_hold_ms(settings, "hrm-hold-ms")
    nav_ms = parse_hold_ms(settings, "nav-hold-ms")
    rule = generate_rule(hold_ms)
    nav_rule = generate_nav_rule(nav_ms)
    asset = (
        '{\n    "title": "Americano home-row modifiers",\n    "rules": [\n'
        + render_rule(rule, 8)
        + "\n    ]\n}\n"
    )
    profile = DIRECTORY / "karabiner.json"
    updated_profile = update_profile_text(
        update_profile_text(profile.read_text(), rule), nav_rule
    )
    selected = next(
        p for p in json.loads(updated_profile)["profiles"] if p.get("selected")
    )
    descriptions = [
        r["description"] for r in selected["complex_modifications"]["rules"]
    ]
    if descriptions.index(NAV_DESCRIPTION) > descriptions.index(DESCRIPTION):
        raise ValueError("Move the Americano NAV rule before HRM, then regenerate")
    space_rules = [
        rule
        for rule in selected["complex_modifications"]["rules"]
        if rule.get("enabled", True) and rule["description"].startswith("Space2Hyper")
    ]
    if len(space_rules) != 1:
        raise ValueError(
            f"Expected exactly one enabled Space2Hyper rule, got {len(space_rules)}"
        )
    validate_space_rule(space_rules[0])
    outputs = {
        DIRECTORY / "assets/complex_modifications/americano_home_row_mods.json": asset,
        DIRECTORY / "assets/complex_modifications/americano_navigation.json": (
            '{\n    "title": "Americano navigation",\n    "rules": [\n'
            + render_rule(nav_rule, 8)
            + "\n    ]\n}\n"
        ),
        profile: updated_profile,
    }
    for path, content in outputs.items():
        if args.check:
            if not path.exists() or path.read_text() != content:
                raise SystemExit(f"Generated HRM/NAV rules out of date: {path}")
        else:
            path.write_text(content)


if __name__ == "__main__":
    run_generator()
