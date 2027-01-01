"""Map dynamic entity names to icon groups. The icons for each group are defined in icons.json."""

from __future__ import annotations

import re
from typing import Final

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
