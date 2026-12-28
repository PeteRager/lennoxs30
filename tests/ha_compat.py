"""Compatibility helpers so the test suite runs on older Home Assistant releases in the CI matrix."""

from enum import StrEnum

from homeassistant.const import MAJOR_VERSION, MINOR_VERSION

try:
    from homeassistant.const import TargetKey
except ImportError:  # Home Assistant < 2026.12

    class TargetKey(StrEnum):
        """Fallback for homeassistant.const.TargetKey, which is only available from 2026.12."""

        ENTITY_ID = "entity_id"


HA_2026_12_OR_LATER = (MAJOR_VERSION, MINOR_VERSION) >= (2026, 12)
