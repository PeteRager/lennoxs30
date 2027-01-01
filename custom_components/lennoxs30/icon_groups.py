"""Map dynamic entity names to icon groups. The icons for each group are defined in icons.json."""

from __future__ import annotations

from collections.abc import Iterable
import re
from typing import Final

from homeassistant.const import PERCENTAGE, UnitOfElectricPotential, UnitOfFrequency, UnitOfTemperature, UnitOfVolumeFlowRate

DIAGNOSTIC_UNKNOWN_KEY: Final = "diag_unknown"

# Order matters: the first matching pattern wins.
DIAGNOSTIC_RULES: Final[tuple[tuple[str, str], ...]] = (
    # Timers before pressure and switch rules: "Blower On Delay" and "Electric Heat On Delay" are timers.
    (r"Delay|Timer$|^Time Left|^Run Time", "diag_timer"),
    (r"Relay Status$", "diag_relay"),
    # Switch before pressure: "High Pressure Switch" is a switch.
    (r"Switch( Status)?$|^Freeze Sense$", "diag_switch"),
    (r"Pressure$", "diag_pressure"),
    (r" - Input$|^G Sense$", "diag_input"),
    (r"Electric(al)? Heat", "diag_electric_heat"),
    (r"Flame|Ignition|[Pp]urge$|^Gas Valve$|^HSI ", "diag_ignition"),
    (r"Blower", "diag_blower"),
    (r"^Heating Rate$", "diag_heating_rate"),
    (r"^Cooling Rate$", "diag_cooling_rate"),
    (r"Active Alarm$", "diag_compressor_alarm"),
    (r"Speed Reduction$", "diag_compressor_speed"),
    (r"^Defrost Status$", "diag_defrost"),
    (r"Reversing Valve|Damper", "diag_valve"),
    (r"^(Superheat|Subcooling)$|Delta$", "diag_temperature"),
    (r"Temp(erature)?\b", "diag_temperature"),
    (r"Counter$", "diag_counter"),
    (r"^Calibration", "diag_calibration"),
    (r"^Central Mode$", "diag_mode"),
)


def diagnostic_translation_key(name: str) -> str:
    """Return the icon group key for a diagnostic name."""
    for pattern, key in DIAGNOSTIC_RULES:
        if re.search(pattern, name):
            return key
    return DIAGNOSTIC_UNKNOWN_KEY


PARAMETER_GENERIC_KEY: Final = "param_generic"

# Keyed on the Home Assistant unit (see lennox_uom_to_ha_uom).
PARAMETER_UNIT_KEYS: Final[dict[str, str]] = {
    UnitOfTemperature.FAHRENHEIT: "param_temperature_offset",
    UnitOfTemperature.CELSIUS: "param_temperature_offset",
    # No volume flow rate device class: HA would convert CFM on some unit systems.
    UnitOfVolumeFlowRate.CUBIC_FEET_PER_MINUTE: "param_airflow",
    "Hour": "param_hour",
    # No pressure device class: HA would convert PSI to kPa on metric installs.
    "PSI": "param_pressure",
    UnitOfElectricPotential.VOLT: "param_voltage",
    UnitOfFrequency.HERTZ: "param_frequency",
    "kBTU": "param_capacity",
    "sqft": "param_area",
}


def number_parameter_translation_key(name: str | None, unit: str | None) -> str:
    """Return the icon group key for a numeric equipment parameter."""
    if unit == PERCENTAGE:
        return "param_humidity" if "hum" in (name or "").lower() else "param_percent"
    return PARAMETER_UNIT_KEYS.get(unit or "", PARAMETER_GENERIC_KEY)


def select_parameter_translation_key(options: Iterable[str]) -> str:
    """Return the icon group key for a radio equipment parameter."""
    return "param_toggle" if set(options) == {"Disabled", "Enabled"} else "param_option"
