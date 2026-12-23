"""Tests for the reminder sensors."""

from unittest.mock import patch

import pytest
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LOCAL_SYSTEM_ID, LennoxMessageSender, lennox_messages_with_files, loadfile


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize(
    "lennox_messages",
    [lennox_messages_with_files("reminders_calendar.json")],
    ids=["calendar"],
)
@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_reminder_calendar_attributes(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """A calendar reminder reports its set and expiry times as UTC timestamps."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_REMINDER_1")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert dict(state.attributes) == snapshot


@pytest.mark.parametrize(
    ("remaining_pct", "expired", "expected_state"),
    [(0, True, "0"), (40, False, "40")],
    ids=["expired", "remaining"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_reminder_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    remaining_pct: int,
    expired: bool,
    expected_state: str,
) -> None:
    """The filter reminder updates when the S30 reports new remaining life."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_REMINDER_0")
    assert entity_id is not None

    await send_lennox_message({"reminders": [{"id": 0, "status": {"reminderRemainingPct": remaining_pct, "reminderExpired": expired}}]})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected_state
    assert state.attributes["expired"] is expired


def _messages_without_reminders() -> list[dict]:
    """The default system messages without the reminders, so they arrive after setup."""
    return [message for message in lennox_messages_with_files() if "reminders" not in message["Data"]]


@pytest.mark.parametrize("lennox_messages", [_messages_without_reminders()])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_reminders_arrive_after_setup(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Reminders sent after setup get sensors, and later updates do not add them again."""
    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_REMINDER_0") is None

    await send_lennox_message(loadfile("reminders.json", LOCAL_SYSTEM_ID)["Data"])
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_REMINDER_0")
    assert entity_id is not None

    await send_lennox_message({"reminders": [{"id": 0, "status": {"reminderRemainingPct": 40}}]})
    assert hass.states.get(entity_id).state == "40"

    # Unlike a percentage update, a change of validity makes the integration look for new reminders again
    for is_valid in (False, True):
        await send_lennox_message({"reminders": [{"id": 0, "status": {"isValid": is_valid}}]})
    assert "does not generate unique IDs" not in caplog.text


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_reminder_update_for_other_reminder_ignored(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """An update for a different reminder leaves the filter reminder unchanged."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_REMINDER_0")
    assert entity_id is not None
    before = hass.states.get(entity_id)

    await send_lennox_message({"reminders": [{"id": 2, "status": {"reminderRemainingPct": 0, "reminderExpired": True}}]})

    assert hass.states.get(entity_id).state == before.state
