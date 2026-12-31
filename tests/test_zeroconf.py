"""Test discovery of thermostats over mDNS."""

from dataclasses import replace
from fnmatch import fnmatch
from ipaddress import ip_address
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import CONF_CLOUD_CONNECTION
from homeassistant.config_entries import SOURCE_ZEROCONF, ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from homeassistant.loader import async_get_zeroconf

from .conftest import create_lennox_cloud_config_entry, create_lennox_config_entry

SERIAL = "BT00A00001"
HOSTNAME = f"Lennox-S40-{SERIAL}.local"
LENNOX_TYPE = "_icomfort4._res._lii._http._tcp.local."
HTTP_TYPE = "_http._tcp.local."
# As announced by an S40: a generic http service, with the Lennox service type as part of its name
SERVICE_INFO = ZeroconfServiceInfo(
    ip_address=ip_address("192.0.2.10"),
    ip_addresses=[ip_address("192.0.2.10")],
    port=443,
    hostname=f"{HOSTNAME}.",
    type=HTTP_TYPE,
    name=f"_{SERIAL}_1.{LENNOX_TYPE}{HTTP_TYPE}",
    properties={"Upstairs": None},
)
S30_SERIAL = "KL00A00001"
S30_NAME = f"_{S30_SERIAL}_1._smarthub._res._lii._http._tcp.local.{HTTP_TYPE}"


async def _discover(hass: HomeAssistant, info: ZeroconfServiceInfo = SERVICE_INFO) -> ConfigFlowResult:
    """Start a flow from an mDNS advertisement."""
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_ZEROCONF}, data=info)


@pytest.mark.parametrize(("port", "host"), [(443, HOSTNAME), (8443, f"{HOSTNAME}:8443")])
async def test_discovery_creates_entry(
    hass: HomeAssistant, mock_manager: MagicMock, mock_setup_entry: AsyncMock, port: int, host: str
) -> None:
    """Test the advertised address is offered, and is only connected to once the user submits it."""
    result = await _discover(hass, replace(SERVICE_INFO, port=port))
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "local"
    assert result["data_schema"]({})[CONF_HOST] == host
    mock_manager.assert_not_called()

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: host})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == host
    assert result["data"][CONF_HOST] == host
    assert result["result"].unique_id == f"{DOMAIN}_{SERIAL}"


@pytest.mark.usefixtures("mock_manager", "mock_setup_entry")
async def test_discovery_without_serial_uses_host(hass: HomeAssistant) -> None:
    """Test a thermostat that advertises no serial number is identified by its address, like a manual entry."""
    result = await _discover(hass, replace(SERVICE_INFO, hostname="Lennox-S40-.local.", name=f"__1.{LENNOX_TYPE}{HTTP_TYPE}"))
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: "Lennox-S40-.local"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == f"{DOMAIN}_Lennox-S40-.local"


@pytest.mark.parametrize(
    ("name", "matches"),
    [
        pytest.param(SERVICE_INFO.name, True, id="s40"),
        pytest.param(S30_NAME, True, id="s30"),
        pytest.param(f"printer.{HTTP_TYPE}", False, id="other"),
    ],
)
async def test_discovery_matches_announcement(hass: HomeAssistant, name: str, matches: bool) -> None:
    """Test the manifest selects the announcements of an S30 and S40, and not other http services."""
    patterns = [matcher["name"] for matcher in (await async_get_zeroconf(hass))[HTTP_TYPE] if matcher["domain"] == DOMAIN]

    assert any(fnmatch(name.lower(), pattern) for pattern in patterns) is matches


async def test_discovery_identifies_s30(hass: HomeAssistant) -> None:
    """Test an S30 announcement is accepted and identified by its serial number."""
    result = await _discover(hass, replace(SERVICE_INFO, hostname=f"lcc-{S30_SERIAL}.local.", name=S30_NAME))

    assert result["type"] is FlowResultType.FORM
    assert hass.config_entries.flow.async_progress()[0]["context"]["unique_id"] == f"{DOMAIN}_{S30_SERIAL}"


@pytest.mark.parametrize(
    "changes",
    [
        {"hostname": "Lennox-S40-.local."},
        {"type": LENNOX_TYPE, "name": f"Lennox-S40-{SERIAL}.{LENNOX_TYPE}"},
    ],
)
async def test_discovery_identifies_thermostat(hass: HomeAssistant, changes: dict[str, str]) -> None:
    """Test the serial number is found in the service name, and with the Lennox service type."""
    result = await _discover(hass, replace(SERVICE_INFO, **changes))

    assert result["type"] is FlowResultType.FORM
    assert hass.config_entries.flow.async_progress()[0]["context"]["unique_id"] == f"{DOMAIN}_{SERIAL}"


async def test_discovery_prefers_advertised_property(hass: HomeAssistant) -> None:
    """Test an identity in the service properties is used over the hostname."""
    await _discover(hass, replace(SERVICE_INFO, properties={"serialNumber": "BT00A00002"}))

    assert hass.config_entries.flow.async_progress()[0]["context"]["unique_id"] == f"{DOMAIN}_BT00A00002"


@pytest.mark.parametrize("host", ["192.0.2.10", "192.0.2.10:443", HOSTNAME.lower(), f"{HOSTNAME}:443"])
async def test_discovery_ignores_configured_address(hass: HomeAssistant, host: str) -> None:
    """Test a thermostat configured by address or hostname is not offered again, and is left unchanged."""
    entry = create_lennox_config_entry(**{CONF_HOST: host})
    entry.add_to_hass(hass)

    result = await _discover(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == host


@pytest.mark.usefixtures("mock_manager", "mock_setup_entry")
async def test_discovery_ignores_known_serial_at_new_address(hass: HomeAssistant) -> None:
    """Test a discovered thermostat is recognised by its serial number when it advertises another address."""
    result = await _discover(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOSTNAME})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    entry = result["result"]

    result = await _discover(
        hass, replace(SERVICE_INFO, ip_address=ip_address("192.0.2.20"), hostname="other.local.", properties={"serial": SERIAL})
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == HOSTNAME


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_discovery_ignores_known_controller_identifier_at_new_address(hass: HomeAssistant, lennox_config_entry) -> None:
    """Test legacy IP entries match an already-registered controller identity."""
    entry = lennox_config_entry
    dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, SERIAL)})

    result = await _discover(hass, replace(SERVICE_INFO, ip_address=ip_address("192.0.2.20")))

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == "10.0.0.1"


async def test_discovery_leaves_other_entries_unchanged(hass: HomeAssistant) -> None:
    """Test discovering another thermostat does not touch existing local or cloud entries."""
    entries = [create_lennox_config_entry(**{CONF_HOST: "192.0.2.20"}), create_lennox_cloud_config_entry()]
    before = []
    for entry in entries:
        entry.add_to_hass(hass)
        before.append((entry.unique_id, dict(entry.data)))

    result = await _discover(hass)

    assert result["type"] is FlowResultType.FORM
    assert [(entry.unique_id, dict(entry.data)) for entry in entries] == before
    assert entries[1].data[CONF_EMAIL]
    assert entries[1].data[CONF_CLOUD_CONNECTION]


async def test_discovery_rejects_other_services(hass: HomeAssistant) -> None:
    """Test an unrelated service does not start the local flow."""
    result = await _discover(hass, replace(SERVICE_INFO, name=f"printer.{HTTP_TYPE}"))

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_lennox"
