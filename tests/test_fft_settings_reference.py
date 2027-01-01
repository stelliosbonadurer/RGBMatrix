"""The FFT layer-setting tables in ARCHITECTURE.md (agent-doc-checks M5).

Each group of ``current_bars_settings_descriptor()`` has one generated region in the
README, between ``<!-- BEGIN GENERATED fft-settings:<group> -->`` and
``<!-- END GENERATED fft-settings:<group> -->``. The headings and the notes around the
regions are hand-written. The test fails when a region is missing, repeated, unknown,
or differs from what the descriptor generates.

Regenerate the regions with ``python -m tests.test_fft_settings_reference --write``.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest

from tests.test_fft_catalog import current_bars_settings_descriptor


ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "ARCHITECTURE.md"
WRITE_COMMAND = "python -m tests.test_fft_settings_reference --write"
REGION = re.compile(
    r"<!-- BEGIN GENERATED fft-settings:(?P<group>[\w-]+) -->\n"
    r"(?P<body>.*?)"
    r"<!-- END GENERATED fft-settings:(?P=group) -->",
    re.DOTALL,
)
BEGIN_MARK = re.compile(r"<!-- BEGIN GENERATED fft-settings:([\w-]+) -->")
END_MARK = re.compile(r"<!-- END GENERATED fft-settings:([\w-]+) -->")
# A choice field lists its choices in its row up to this many; past it, below the table.
MAX_INLINE_CHOICES = 6


def _number(value: object) -> str:
    # 15 significant digits: exact for every literal default, and 0.1 * 100 is "10".
    return format(value, ".15g") if isinstance(value, float) else str(value)


def _range(low: object, high: object) -> str:
    low_text, high_text = _number(low), _number(high)
    negative = isinstance(low, (int, float)) and low < 0
    return f"{low_text} to {high_text}" if negative else f"{low_text}-{high_text}"


def _code(value: object) -> str:
    if isinstance(value, bool):
        return f"`{str(value).lower()}`"
    return f"`{_number(value) if isinstance(value, (int, float)) else value}`"


def _either(items: list[str], conjunction: str = "or") -> str:
    if len(items) <= 2:
        return f" {conjunction} ".join(items)
    return ", ".join(items[:-1]) + f", {conjunction} {items[-1]}"


def _values(values: list[object]) -> str:
    ints = [v for v in values if isinstance(v, int) and not isinstance(v, bool)]
    if len(ints) == len(values) > 2 and ints == list(range(ints[0], ints[-1] + 1)):
        return _range(ints[0], ints[-1])
    return _either([_code(value) for value in values])


def _type_cell(field: dict) -> str:
    kind = field["type"]
    if kind in ("number", "integer"):
        cell = f"{kind}, {_range(field['min'], field['max'])}"
        display = field.get("display")
        if display:
            low, high = (display["scale"] * field[end] for end in ("min", "max"))
            cell += f" (page: {_range(low, high)} {display['unit']})"
        return cell
    if kind == "choice":
        choices = field["choices"]
        if len(choices) > MAX_INLINE_CHOICES:
            return "one of the choices below"
        return _either([_code(choice) for choice in choices])
    if kind == "points":
        return f"{field['min_items']}-{field['max_items']} points"
    if kind == "themes":
        return f"list of up to {field['max_items']} different themes"
    return kind


def _default_cell(field: dict) -> str:
    default = field["default"]
    if field["type"] == "points":
        return "see below" if len(default) > 1 else f"`{json.dumps(default)}`"
    return _code(default)


def _what_cell(field: dict) -> str:
    if "\n" in field["help"]:
        raise ValueError(f"{field['name']}: help has a newline, which splits the table row")
    parts = [field["help"]]
    if field["type"] == "points":
        items = [
            f"`{item['name']}` {_range(item['min'], item['max'])}"
            for item in field["item_fields"]
        ]
        parts.append(f"Each point has {' and '.join(items)}.")
    condition = field.get("shown_when")
    if condition:
        # D-004: every field the page hides is also unused while hidden.
        used = f"Used only when `{condition['field']}` is " + (
            f"not {_values(condition['except'])}" if "except" in condition
            else _values(condition["values"])
        )
        if other := condition.get("or"):
            used += f", or `{other['field']}` lists one"
        parts.append(f"{used}.")
    return " ".join(parts).replace("|", "\\|")


def generate_region(group: str, descriptor: dict) -> str:
    fields = [field for field in descriptor["fields"] if field["group"] == group]
    lines = [
        "| Setting | Type and range | Default | What it changes |",
        "| --- | --- | --- | --- |",
    ]
    for field in fields:
        lines.append(
            f"| `{field['name']}` | {_type_cell(field)} | {_default_cell(field)} "
            f"| {_what_cell(field)} |"
        )
    for field in fields:
        if field["type"] == "points" and len(field["default"]) > 1:
            body = ",\n".join(f"  {json.dumps(point)}" for point in field["default"])
            lines += ["", f"The default `{field['name']}` are:", "", "```json",
                      "[", body, "]", "```"]
        if field["type"] == "choice" and len(field["choices"]) > MAX_INLINE_CHOICES:
            choices = _either([_code(choice) for choice in field["choices"]], "and")
            lines += ["", f"The `{field['name']}` choices are {choices}."]
    return "\n".join(lines) + "\n"


def reference_problems(text: str, descriptor: dict) -> list[str]:
    """Return one line per region that is missing, repeated, unknown, or stale."""

    groups = [group["id"] for group in descriptor["groups"]]
    begun = BEGIN_MARK.findall(text)
    ended = END_MARK.findall(text)
    found: dict[str, str] = {}
    for match in REGION.finditer(text):
        found.setdefault(match["group"], match["body"])
    problems = []
    for group in groups:
        count = begun.count(group)
        if count == 0:
            problems.append(f"fft-settings:{group}: region is missing")
        elif count > 1:
            problems.append(f"fft-settings:{group}: region appears {count} times")
        elif group not in found:
            problems.append(
                f"fft-settings:{group}: BEGIN has no matching END, or a marker line is malformed"
            )
        elif found[group] != generate_region(group, descriptor):
            problems.append(f"fft-settings:{group}: region differs from the descriptor")
    for group in sorted(set(begun) - set(groups)):
        problems.append(f"fft-settings:{group}: no descriptor group has this id")
    for group in sorted(set(ended)):
        if ended.count(group) != begun.count(group) and group in groups:
            problems.append(f"fft-settings:{group}: END markers don't pair with BEGIN markers")
    return problems


def rewrite(text: str, descriptor: dict) -> str:
    def replace(match: re.Match) -> str:
        group = match["group"]
        return (
            f"<!-- BEGIN GENERATED fft-settings:{group} -->\n"
            f"{generate_region(group, descriptor)}"
            f"<!-- END GENERATED fft-settings:{group} -->"
        )

    return REGION.sub(replace, text)


class SettingsReferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.descriptor = current_bars_settings_descriptor()
        self.text = README.read_text(encoding="utf-8")

    def test_readme_tables_match_the_descriptor(self) -> None:
        problems = reference_problems(self.text, self.descriptor)
        self.assertEqual(problems, [], f"regenerate with: {WRITE_COMMAND}")

    def test_a_hand_edit_inside_a_region_fails(self) -> None:
        edited = self.text.replace("| `gain` | number, 0.1-10 |", "| `gain` | number, 0.1-20 |")
        self.assertNotEqual(edited, self.text)
        self.assertEqual(
            reference_problems(edited, self.descriptor),
            ["fft-settings:level: region differs from the descriptor"],
        )

    def test_a_missing_or_repeated_region_fails(self) -> None:
        match = next(m for m in REGION.finditer(self.text) if m["group"] == "peaks")
        removed = self.text.replace(match[0], "")
        self.assertEqual(
            reference_problems(removed, self.descriptor),
            ["fft-settings:peaks: region is missing"],
        )
        repeated = self.text.replace(match[0], match[0] + "\n\n" + match[0])
        self.assertEqual(
            reference_problems(repeated, self.descriptor),
            ["fft-settings:peaks: region appears 2 times"],
        )

    def test_an_unknown_region_fails(self) -> None:
        bogus = ("<!-- BEGIN GENERATED fft-settings:bogus -->\n"
                 "<!-- END GENERATED fft-settings:bogus -->\n")
        self.assertEqual(
            reference_problems(self.text + bogus, self.descriptor),
            ["fft-settings:bogus: no descriptor group has this id"],
        )

    def test_a_changed_help_string_fails(self) -> None:
        for field in self.descriptor["fields"]:
            if field["name"] == "bars":
                field["help"] = "Changed."
        self.assertEqual(
            reference_problems(self.text, self.descriptor),
            ["fft-settings:look: region differs from the descriptor"],
        )

    def test_every_hidden_field_was_reviewed_for_used_only_when(self) -> None:
        # D-004: the README says "Used only when" for each field below. This test
        # can't check usage; it pins the list, so a new or changed condition fails
        # here until someone confirms the field is unused while hidden (or, like
        # attack and release, has a note beside the table) and updates the list.
        auto, peaks = ("auto_level", [True]), ("peak_enabled", [True])
        dynamic = ("theme", ["dynamic", "dynamic_lateral_gradient"])
        reviewed = {
            "sound_part_strength": ("sound_part", ["everything"]),
            "analysis_window": ("analysis_method", ["overlapping", "separate"]),
            "window_cycles": ("analysis_method", ["per_frequency"]),
            **{name: ("frequency_scale", ["log", "linear"])
               for name in ("aggregation", "floor_points", "weight_points")},
            "auto_level_headroom": auto, "auto_level_attack_seconds": auto,
            "auto_level_release_seconds": auto, "auto_level_max_boost_db": auto,
            "peak_color_mode": peaks, "peak_hold_seconds": peaks, "peak_fall_rate": peaks,
            "average_strength": ("average_window", ["off"]),
            "dynamic_cycle_speed": dynamic, "dynamic_frozen": dynamic,
            "particle_theme": ("particle_color", ["theme"]),
            **{name: ("rotation_enabled", [True]) for name in (
                "rotation_themes", "rotation_change", "rotation_fade_seconds")},
            "rotation_enabled": ("theme", ["display_color_1", "display_color_2", "display_color_3", "display_color_4"]),
            "rotation_seconds": ("rotation_change", ["time", "time_or_song", "time_or_moment"]),
            **{name: ("particles_enabled", [True]) for name in (
                "particle_count", "particle_radius", "particle_color", "particle_gravity", "particle_kick",
                "particle_bounce", "particle_slide", "particle_scatter",
                "particle_fade_seconds", "particle_interact",
            )},
        }
        self.assertEqual(
            {field["name"]: (field["shown_when"]["field"], field["shown_when"].get("values") or field["shown_when"]["except"])
             for field in self.descriptor["fields"] if "shown_when" in field},
            reviewed,
        )


if __name__ == "__main__":
    if "--write" in sys.argv:
        descriptor = current_bars_settings_descriptor()
        text = rewrite(README.read_text(encoding="utf-8"), descriptor)
        README.write_text(text, encoding="utf-8")
        print(f"wrote {README.relative_to(ROOT)}")
        remaining = reference_problems(text, descriptor)
        if remaining:
            # --write fills existing regions only; it never adds or removes markers.
            sys.exit("still wrong after --write (fix the markers by hand):\n"
                     + "\n".join(remaining))
    else:
        unittest.main()
