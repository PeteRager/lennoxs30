"""Support for Lennoxs30 button entities."""
# pylint: disable=global-statement
# pylint: disable=broad-except
# pylint: disable=unused-argument
# pylint: disable=line-too-long
# pylint: disable=invalid-name

import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from lennoxs30api.s30api_async import (
    LENNOX_EQUIPMENT_TYPE_ZONING_CONTROLLER,
    lennox_equipment,
    lennox_system,
)
from lennoxs30api.s30exception import S30Exception

from . import DOMAIN, Manager
from .base_entity import S30BaseEntityMixin
from .const import (
    LOG_INFO_BUTTON_PRESS,
    MANAGER,
    UNIQUE_ID_SUFFIX_PARAMETER_RESET_BUTTON,
    UNIQUE_ID_SUFFIX_PARAMETER_UPDATE_BUTTON,
    UNIQUE_ID_SUFFIX_RESET_SMART_HUB,
)
from .helpers import (
    helper_create_equipment_entity_name,
    helper_create_system_unique_id,
    helper_get_equipment_device_info,
)

_LOGGER = logging.getLogger(__name__)

# The equipment types that get a parameter reset button. The reset has only been tested on the
# zoning controller, on other equipment it returns the installer settings to factory defaults.
PARAMETER_RESET_EQUIPMENT_TYPES: tuple[int, ...] = (LENNOX_EQUIPMENT_TYPE_ZONING_CONTROLLER,)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> bool:
    """Create the button entities."""
    _LOGGER.debug("buttomn:async_setup_platform enter")

    button_list = []
    manager: Manager = hass.data[DOMAIN][entry.unique_id][MANAGER]
    for system in manager.api.system_list:
        if manager.create_equipment_parameters:
            button = EquipmentParameterUpdateButton(hass, manager, system)
            button_list.append(button)
            button_list.append(ResetSmartHubButton(hass, manager, system))
            button_list.extend(
                EquipmentParameterResetButton(hass, manager, system, equipment)
                for equipment in system.equipment.values()
                if equipment.equipType in PARAMETER_RESET_EQUIPMENT_TYPES
            )

    if len(button_list) != 0:
        async_add_entities(button_list, update_before_add=True)
    return True


class EquipmentParameterUpdateButton(S30BaseEntityMixin, ButtonEntity):
    """Update equiment parameters."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
    ) -> None:
        """Create object."""
        super().__init__(manager, system)
        self.hass: HomeAssistant = hass
        self._myname = self._system.name + "_parameter_update"
        _LOGGER.debug("Create EquipmentParameterUpdateButton myname [%s]", self._myname)

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        # HA fails with dashes in IDs
        return (self._system.unique_id + UNIQUE_ID_SUFFIX_PARAMETER_UPDATE_BUTTON).replace("-", "")

    @property
    def name(self) -> str:
        """Return entitiy name."""
        return self._myname

    async def async_press(self) -> None:
        """Update the current value."""
        _LOGGER.info(LOG_INFO_BUTTON_PRESS, self.__class__.__name__, self._myname)
        if self._manager.parameter_safety_on(self._system.sysId):
            err = f"Unable to parameter update [{self._myname}] parameter safety switch is on"
            raise HomeAssistantError(err)
        try:
            await self._system.set_parameter_value(0, 0, "")
        except S30Exception as ex:
            err = f"Unable to parameter update [{self._myname}] [{ex.as_string()}]"
            raise HomeAssistantError(err) from ex
        except Exception as ex:
            err = f"EquipmentParameterUpdateButton::async_press unexpected exception, please log issue, [{self._myname}] exception [{ex}]"
            raise HomeAssistantError(err) from ex

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return helper_get_equipment_device_info(self._manager, self._system, 0)

    @property
    def entity_category(self) -> EntityCategory:
        """Return entity_category."""
        return EntityCategory.CONFIG


class ResetSmartHubButton(S30BaseEntityMixin, ButtonEntity):
    """Reset the LCC."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
    ) -> None:
        """Create object."""
        super().__init__(manager, system)
        self.hass: HomeAssistant = hass
        self._myname = self._system.name + "_reset_smarthub"
        _LOGGER.debug("Create ResetSmartHubButton myname [%s]", self._myname)

    @property
    def unique_id(self) -> str:
        """Return entity unique_id."""
        return helper_create_system_unique_id(self._system, UNIQUE_ID_SUFFIX_RESET_SMART_HUB)

    @property
    def name(self) -> str:
        """Return entity name."""
        return self._myname

    async def async_press(self) -> None:
        """Update the current value."""
        _LOGGER.info(LOG_INFO_BUTTON_PRESS, self.__class__.__name__, self._myname)

        if self._manager.parameter_safety_on(self._system.sysId):
            err = f"Unable to reset controller [{self._myname}] parameter safety switch is on"
            raise HomeAssistantError(err)

        try:
            await self._system.reset_smart_controller()
        except S30Exception as ex:
            err = f"Unable ResetSmartHub [{self._myname}] [{ex.as_string()}]"
            raise HomeAssistantError(err) from ex
        except Exception as ex:
            err = f"ResetSmartHubButton::async_press unexpected exception, please log issue, [{self._myname}] exception [{ex}]"
            raise HomeAssistantError(err) from ex

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return helper_get_equipment_device_info(self._manager, self._system, 0)

    @property
    def entity_category(self) -> EntityCategory:
        """Return entity category."""
        return EntityCategory.DIAGNOSTIC


class EquipmentParameterResetButton(S30BaseEntityMixin, ButtonEntity):
    """Reset the parameters of a piece of equipment to their defaults."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
        equipment: lennox_equipment,
    ) -> None:
        """Create object."""
        super().__init__(manager, system)
        self.hass: HomeAssistant = hass
        self.equipment = equipment
        self._myname = helper_create_equipment_entity_name(system, equipment, "parameter_reset")
        _LOGGER.debug(
            "Create EquipmentParameterResetButton eq [%d] myname [%s]",
            equipment.equipment_id,
            self._myname,
        )

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        # HA fails with dashes in IDs
        return (f"{self._system.unique_id}{UNIQUE_ID_SUFFIX_PARAMETER_RESET_BUTTON}_{self.equipment.equipment_id}").replace("-", "")

    @property
    def name(self) -> str:
        """Return entity name."""
        return self._myname

    async def async_press(self) -> None:
        """Reset the parameters of the equipment."""
        _LOGGER.info(LOG_INFO_BUTTON_PRESS, self.__class__.__name__, self._myname)

        if self._manager.parameter_safety_on(self._system.sysId):
            err = f"Unable to parameter reset [{self._myname}] parameter safety switch is on"
            raise HomeAssistantError(err)

        try:
            await self._system.reset_equipment_parameters(self.equipment.equipment_id)
        except S30Exception as ex:
            err = f"Unable to parameter reset [{self._myname}] [{ex.as_string()}]"
            raise HomeAssistantError(err) from ex
        except Exception as ex:
            err = f"EquipmentParameterResetButton::async_press unexpected exception, please log issue, [{self._myname}] exception [{ex}]"
            raise HomeAssistantError(err) from ex

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return helper_get_equipment_device_info(self._manager, self._system, self.equipment.equipment_id)

    @property
    def entity_category(self) -> EntityCategory:
        """Return entity category."""
        return EntityCategory.CONFIG
