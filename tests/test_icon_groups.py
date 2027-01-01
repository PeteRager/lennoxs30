"""Tests for diagnostic sensor icon group mapping."""

import json
from pathlib import Path

import pytest

from custom_components.lennoxs30.icon_groups import DIAGNOSTIC_RULES, DIAGNOSTIC_UNKNOWN_KEY, diagnostic_translation_key

ICONS_JSON = Path(__file__).parent.parent / "custom_components" / "lennoxs30" / "icons.json"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Blower On Delay", "diag_timer"),
        ("Electric Heat On Delay", "diag_timer"),
        ("High Pressure Switch", "diag_switch"),
        ("Suction Line Pressure", "diag_pressure"),
        ("Dehumidification Relay Status", "diag_relay"),
        ("Indoor Blower RPM", "diag_blower"),
        ("Compressor Speed Reduction", "diag_compressor_speed"),
        ("Zone 1 Damper % Open", "diag_valve"),
        ("Unknown Thing", DIAGNOSTIC_UNKNOWN_KEY),
    ],
)
def test_diagnostic_translation_key(name: str, expected: str) -> None:
    assert diagnostic_translation_key(name) == expected


def test_every_rule_key_has_an_icon() -> None:
    icons = json.loads(ICONS_JSON.read_text())["entity"]["sensor"]
    keys = {key for _, key in DIAGNOSTIC_RULES} | {DIAGNOSTIC_UNKNOWN_KEY}
    missing = sorted(key for key in keys if key not in icons)
    assert missing == []
