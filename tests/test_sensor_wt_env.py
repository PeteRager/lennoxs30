"""Tests for the wt_env (weather) sensors on an S40."""

import logging
from unittest.mock import patch

import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender, lennox_messages_s40_with_weather

S40_UNIQUE_ID = "KL20H56000"


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize("lennox_messages", [lennox_messages_s40_with_weather()], ids=["s40_weather"])
@pytest.mark.usefixtures("load_lennox_config_entry")
@pytest.mark.parametrize(
    ("env", "expected_state"),
    [({"humidity": 65.4}, "65.0"), ({"humidity": 86}, "86.0")],
    ids=["fractional", "integer"],
)
async def test_wt_env_humidity_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    env: dict,
    expected_state: str,
) -> None:
    """The weather humidity sensor updates when the S30 reports a new humidity."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"{S40_UNIQUE_ID}wt_env_humidity")
    assert entity_id is not None

    await send_lennox_message({"weather": {"status": {"env": env}}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected_state


@pytest.mark.parametrize("lennox_messages", [lennox_messages_s40_with_weather()], ids=["s40_weather"])
@pytest.mark.usefixtures("load_lennox_config_entry")
@pytest.mark.parametrize(
    "status",
    [
        {"env": {"humidity": "error"}},
        {"isValid": False},
    ],
    ids=["error_value", "invalid_weather"],
)
async def test_wt_env_humidity_unavailable(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    status: dict,
) -> None:
    """The weather humidity sensor is unavailable when the value is an error or the weather is invalid."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"{S40_UNIQUE_ID}wt_env_humidity")
    assert entity_id is not None

    await send_lennox_message({"weather": {"status": status}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE


@pytest.mark.parametrize("lennox_messages", [lennox_messages_s40_with_weather()], ids=["s40_weather"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_wt_env_humidity_not_an_integer(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A humidity that is not a number has no state and logs a warning."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"{S40_UNIQUE_ID}wt_env_humidity")
    assert entity_id is not None

    with caplog.at_level(logging.WARNING):
        await send_lennox_message({"weather": {"status": {"env": {"humidity": "not an integer"}}}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert "not an integer" in caplog.text
