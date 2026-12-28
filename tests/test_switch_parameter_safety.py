"""Tests for the parameter safety switch."""

from datetime import timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchService
from homeassistant.const import STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory

from tests.ha_compat import TargetKey

PARAMETER_SAFETY_UNIQUE_ID = "HD21212121_SW_PAR_SAFE"


@pytest.fixture(name="platform_switch", autouse=True)
def platform_switch_fixture():
    """Only load the switch platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SWITCH]):
        yield


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_parameter_safety_registered(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """The switch is a config entity and starts on, since safety is enabled when the entity is created."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)
    assert entity_id is not None

    entry = entity_registry.async_get(entity_id)
    assert entry.entity_category == EntityCategory.CONFIG

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_parameter_safety_turn_off_then_on(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """Turning the switch off and back on updates its state."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)

    await hass.services.async_call(
        SWITCH_DOMAIN,
        SwitchService.TURN_OFF,
        {TargetKey.ENTITY_ID: entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_OFF

    await hass.services.async_call(
        SWITCH_DOMAIN,
        SwitchService.TURN_ON,
        {TargetKey.ENTITY_ID: entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_ON


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_parameter_safety_rearms_after_turn_off(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, freezer: FrozenDateTimeFactory
) -> None:
    """Safety turns back on by itself once the re-arm delay has passed."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)

    await hass.services.async_call(
        SWITCH_DOMAIN,
        SwitchService.TURN_OFF,
        {TargetKey.ENTITY_ID: entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_OFF

    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == STATE_ON
