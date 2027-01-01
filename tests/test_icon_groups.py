"""Tests for diagnostic sensor and equipment parameter icon group mapping."""

import json
from pathlib import Path

import pytest

from custom_components.lennoxs30.icon_groups import (
    DIAGNOSTIC_RULES,
    DIAGNOSTIC_UNKNOWN_KEY,
    diagnostic_translation_key,
    number_parameter_translation_key,
    select_parameter_translation_key,
)
from homeassistant.const import UnitOfTemperature, UnitOfTime, UnitOfVolumeFlowRate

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


@pytest.mark.parametrize(
    ("name", "unit", "expected"),
    [
        ("Supply Humidity Setpoint", "%", "param_humidity"),
        ("Fan Speed", "%", "param_percent"),
        ("Fan Speed", None, "param_generic"),
        ("PI Gain", "Unknown", "param_generic"),
        ("Zone Airflow", UnitOfVolumeFlowRate.CUBIC_FEET_PER_MINUTE, "param_airflow"),
        ("Offset", UnitOfTemperature.FAHRENHEIT, "param_temperature_offset"),
        ("Cycle Time", UnitOfTime.MINUTES, "param_duration"),
    ],
)
def test_number_parameter_translation_key(name: str, unit: str | None, expected: str) -> None:
    assert number_parameter_translation_key(name, unit) == expected


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        (["Disabled", "Enabled"], "param_toggle"),
        (["Enabled", "Disabled"], "param_toggle"),
        (["Disabled", "Enabled", "Auto"], "param_option"),
    ],
)
def test_select_parameter_translation_key(options: list[str], expected: str) -> None:
    assert select_parameter_translation_key(options) == expected


def test_every_rule_key_has_an_icon() -> None:
    icons = json.loads(ICONS_JSON.read_text())["entity"]
    sensor_keys = {key for _, key in DIAGNOSTIC_RULES} | {DIAGNOSTIC_UNKNOWN_KEY}
    assert sorted(key for key in sensor_keys if key not in icons["sensor"]) == []

    number_keys = {
        number_parameter_translation_key("x", unit) for unit in ["%", "F", "CFM", "min", "Hour", "PSI", "V", "Hz", "kBTU", "sqft", None]
    }
    number_keys |= {number_parameter_translation_key("hum", "%")}
    assert sorted(key for key in number_keys if key not in icons["number"]) == []

    select_keys = {select_parameter_translation_key(["Disabled", "Enabled"]), select_parameter_translation_key(["a"])}
    assert sorted(key for key in select_keys if key not in icons["select"]) == []
