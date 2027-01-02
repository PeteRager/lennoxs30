"""Integration Configuration."""

from __future__ import annotations

import ipaddress
import logging
import re
from typing import Any

from lennoxs30api.s30api_async import LennoxCloudApiVersion, s30api_async
from lennoxs30api.s30exception import EC_LOGIN, S30Exception
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_HOST, CONF_PASSWORD, CONF_PROTOCOL, CONF_SCAN_INTERVAL, CONF_TIMEOUT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, device_registry as dr, selector
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from . import Manager
from .const import (
    CONF_APP_ID,
    CONF_CLOUD_API_VERSION,
    CONF_CLOUD_CONNECTION,
    CONF_CREATE_DIAGNOSTICS_SENSORS,
    CONF_CREATE_INVERTER_POWER,
    CONF_CREATE_PARAMETERS,
    CONF_FAST_POLL_COUNT,
    CONF_FAST_POLL_INTERVAL,
    CONF_INIT_WAIT_TIME,
    CONF_LOCAL_CONNECTION,
    CONF_LOG_MESSAGES_TO_FILE,
    CONF_MESSAGE_DEBUG_FILE,
    CONF_MESSAGE_DEBUG_LOGGING,
    CONF_PII_IN_MESSAGE_LOGS,
    DEFAULT_CLOUD_TIMEOUT,
    DEFAULT_LOCAL_TIMEOUT,
    LENNOX_DEFAULT_CLOUD_APP_ID,
    LENNOX_DEFAULT_LOCAL_APP_ID,
)
from .util import dict_redact_fields, redact_email

DEFAULT_POLL_INTERVAL: int = 10
DEFAULT_FAST_POLL_INTERVAL: float = 0.75
DEFAULT_FAST_POLL_COUNT: int = 10
MAX_ERRORS = 5
RETRY_INTERVAL_SECONDS = 60
DOMAIN = "lennoxs30"
ZEROCONF_TYPE = "_icomfort4._res._lii._http._tcp.local."
ZEROCONF_SMARTHUB_TYPE = "_smarthub._res._lii._http._tcp.local."
_LOGGER = logging.getLogger(__name__)


STEP_ONE = vol.Schema(
    {
        vol.Required(CONF_LOCAL_CONNECTION, default=True): cv.boolean,
        vol.Required(CONF_CLOUD_CONNECTION, default=False): cv.boolean,
    }
)

CLOUD_API_VERSION_OPTIONS = [version.value for version in LennoxCloudApiVersion]
CLOUD_API_VERSION_SELECTOR = selector.SelectSelector(
    selector.SelectSelectorConfig(options=CLOUD_API_VERSION_OPTIONS, mode=selector.SelectSelectorMode.DROPDOWN)
)

STEP_CLOUD_API_VERSION = vol.Schema(
    {
        vol.Optional(CONF_CLOUD_API_VERSION, default=LennoxCloudApiVersion.V2.value): CLOUD_API_VERSION_SELECTOR,
    }
)


def default_cloud_app_id(cloud_api_version: str) -> str:
    """Return the default app_id for a cloud API version."""
    if cloud_api_version == LennoxCloudApiVersion.V1.value:
        return LENNOX_DEFAULT_CLOUD_APP_ID
    return s30api_async.generate_v2_app_id()


def cloud_schema(cloud_api_version: str) -> vol.Schema:
    """Return the cloud connection schema with the app_id default for the selected API version."""
    return vol.Schema(
        {
            vol.Required(CONF_EMAIL): cv.string,
            vol.Required(CONF_PASSWORD): cv.string,
            vol.Optional(CONF_APP_ID, default=default_cloud_app_id(cloud_api_version)): cv.string,
            vol.Optional(CONF_CREATE_PARAMETERS, default=False): cv.boolean,
        }
    )


STEP_LOCAL = vol.Schema(
    {
        vol.Required(CONF_HOST): cv.string,
        vol.Optional(CONF_APP_ID, default=LENNOX_DEFAULT_LOCAL_APP_ID): cv.string,
        vol.Optional(CONF_CREATE_INVERTER_POWER, default=False): cv.boolean,
        vol.Optional(CONF_CREATE_DIAGNOSTICS_SENSORS, default=False): cv.boolean,
        vol.Optional(CONF_CREATE_PARAMETERS, default=False): cv.boolean,
        vol.Optional(CONF_PROTOCOL, default="https"): cv.string,
    }
)


def _local_schema(default_host: str | None = None) -> vol.Schema:
    """Return the local configuration schema, optionally prefilled by discovery."""
    if default_host is None:
        return STEP_LOCAL
    return STEP_LOCAL.extend({vol.Required(CONF_HOST, default=default_host): cv.string})


def _discovered_identity(discovery_info: ZeroconfServiceInfo) -> str | None:
    """Extract the thermostat identity without opening an API connection."""
    for key in ("id", "uuid", "device_id", "deviceId", "thermostat_id", "thermostatId", "serial", "serialNumber"):
        value = discovery_info.properties.get(key)
        if value:
            return str(value).strip()

    for name in (discovery_info.hostname, discovery_info.name):
        match = re.search(r"(?:^|[^A-Z0-9])((?:BT|KL)[A-Z0-9]+)", name or "", re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def host_valid(hostport: str) -> bool:
    """Return True if hostname or IP address is valid."""
    # We allow an host:port syntax.
    splits = hostport.split(":")
    if len(splits) > 2:
        return False
    host = splits[0]
    if len(splits) == 2 and (not splits[1].isdigit() or not 1 <= int(splits[1]) <= 65535):
        return False
    if not host:
        return False
    try:
        if ipaddress.ip_address(host).version == 4:
            return True
    except ValueError:
        disallowed = re.compile(r"[^a-zA-Z\d\-]")
        return all(x and not disallowed.search(x) for x in host.split("."))


@callback
def lennox30_entries(hass: HomeAssistant) -> set:
    """Return the hosts already configured."""
    return {entry.data[CONF_HOST] for entry in hass.config_entries.async_entries(DOMAIN) if CONF_HOST in entry.data}


class Lennoxs30ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Lennox S30 configflow."""

    VERSION = 7

    def __init__(self) -> None:
        """Initialize the config flow."""
        super().__init__()
        self.config_input: dict[str, Any] = {}
        self._discovered_host: str | None = None
        self._discovered_unique_id: str | None = None

    def _host_in_configuration_exists(self, host: str) -> bool:
        """Return True if host exists in configuration."""
        return host in lennox30_entries(self.hass)

    def _identity_in_configuration_exists(self, identity: str) -> bool:
        """Return True if a local entry already owns the discovered thermostat identity."""
        identity = identity.lower()
        device_registry = dr.async_get(self.hass)
        for entry in self.hass.config_entries.async_entries(DOMAIN):
            if entry.data.get(CONF_CLOUD_CONNECTION, False):
                continue
            if entry.unique_id and entry.unique_id.lower() == f"{DOMAIN}_{identity}":
                return True
            for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
                if any(identifier[0] == DOMAIN and identifier[1].lower() == identity for identifier in device.identifiers):
                    return True
        return False

    def get_advanced_schema(self, is_cloud: bool) -> vol.Schema:
        """Return the schema based on whether cloud or local."""
        if is_cloud:
            scan_interval = 5
            conf_wait_time = 60
            timeout = DEFAULT_CLOUD_TIMEOUT
        else:
            scan_interval = 1
            conf_wait_time = 30
            timeout = DEFAULT_LOCAL_TIMEOUT
        return vol.Schema(
            {
                vol.Optional(CONF_SCAN_INTERVAL, default=scan_interval): vol.All(vol.Coerce(int), vol.Range(min=1, max=300)),
                vol.Optional(CONF_FAST_POLL_INTERVAL, default=DEFAULT_FAST_POLL_INTERVAL): vol.All(
                    vol.Coerce(float), vol.Range(min=0.25, max=300.0)
                ),
                vol.Optional(CONF_FAST_POLL_COUNT, default=DEFAULT_FAST_POLL_COUNT): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
                vol.Optional(CONF_INIT_WAIT_TIME, default=conf_wait_time): vol.All(vol.Coerce(int), vol.Range(min=1, max=300)),
                vol.Optional(CONF_TIMEOUT, default=timeout): vol.All(vol.Coerce(int), vol.Range(min=15, max=300)),
                vol.Optional(CONF_PII_IN_MESSAGE_LOGS, default=False): cv.boolean,
                vol.Optional(CONF_MESSAGE_DEBUG_LOGGING, default=True): cv.boolean,
                vol.Optional(CONF_LOG_MESSAGES_TO_FILE, default=False): cv.boolean,
                vol.Optional(CONF_MESSAGE_DEBUG_FILE, default=""): cv.string,
            }
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        errors = {}
        self.config_input = {}
        _LOGGER.debug("async_step_user user_input [%s]", dict_redact_fields(user_input))
        if user_input is not None:
            cloud_connection = user_input[CONF_CLOUD_CONNECTION]
            local_connection = user_input[CONF_LOCAL_CONNECTION]
            if cloud_connection == local_connection:
                errors[CONF_LOCAL_CONNECTION] = "select_cloud_or_local"
            else:
                update_dict = {CONF_CLOUD_CONNECTION: cloud_connection}
                self.config_input.update(update_dict)
                if cloud_connection:
                    return await self.async_step_cloud_api()
                return await self.async_step_local()

        return self.async_show_form(step_id="user", data_schema=STEP_ONE, errors=errors)

    async def async_step_cloud_api(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Select the cloud API version, which determines the app_id default in the cloud step."""
        _LOGGER.debug("async_step_cloud_api user_input [%s]", dict_redact_fields(user_input))
        if user_input is not None:
            self.config_input.update(user_input)
            return await self.async_step_cloud()
        return self.async_show_form(step_id="cloud_api", data_schema=STEP_CLOUD_API_VERSION)

    async def async_step_cloud(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        errors = {}
        _LOGGER.debug("async_step_cloud user_input [%s]", dict_redact_fields(user_input))
        cloud_api_version = self.config_input[CONF_CLOUD_API_VERSION]
        if user_input is not None:
            # Must match the unique id create_entry assigns, so duplicates are detected before connecting.
            await self.async_set_unique_id(DOMAIN + "_" + redact_email(user_input[CONF_EMAIL]))
            self._abort_if_unique_id_configured()
            try:
                await self.try_to_connect(user_input)
                self.config_input.update(user_input)
                return await self.async_step_advanced()
            except S30Exception as ex:
                _LOGGER.exception("async_step_cloud error")
                if ex.error_code == EC_LOGIN:
                    errors["base"] = "unable_to_connect_login"
                else:
                    errors["base"] = "unable_to_connect_cloud"
        return self.async_show_form(step_id="cloud", data_schema=cloud_schema(cloud_api_version), errors=errors)

    async def async_step_local(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial step."""
        errors = {}
        _LOGGER.debug("async_step_local user_input [%s]", dict_redact_fields(user_input))

        if user_input is not None:
            host = user_input[CONF_HOST]
            if self._host_in_configuration_exists(host):
                errors[CONF_HOST] = "already_configured"
            elif not host_valid(user_input[CONF_HOST]):
                errors[CONF_HOST] = "invalid_hostname"
            else:
                await self.async_set_unique_id(self._discovered_unique_id or DOMAIN + "_" + user_input[CONF_HOST])
                self._abort_if_unique_id_configured()
                try:
                    await self.try_to_connect(user_input)
                    self.config_input.update(user_input)
                    return await self.async_step_advanced()
                except S30Exception:
                    _LOGGER.exception("async_step_local error")
                    errors[CONF_HOST] = "unable_to_connect_local"
        return self.async_show_form(step_id="local", data_schema=_local_schema(self._discovered_host), errors=errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the address of an existing local connection, at the user's request."""
        entry = self._get_reconfigure_entry()
        if entry.data[CONF_CLOUD_CONNECTION]:
            return self.async_abort(reason="reconfigure_local_only")
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            other_hosts = {
                other.data[CONF_HOST].lower()
                for other in self.hass.config_entries.async_entries(DOMAIN)
                if other.entry_id != entry.entry_id and CONF_HOST in other.data
            }
            if host.lower() in other_hosts:
                errors[CONF_HOST] = "already_configured"
            elif not host_valid(host):
                errors[CONF_HOST] = "invalid_hostname"
            else:
                # No trial login: it would share the app_id of the live connection and interfere with it.
                # The unique_id stays as is, because the manager is stored under it.
                return self.async_update_reload_and_abort(
                    entry,
                    title=host if entry.title == entry.data[CONF_HOST] else entry.title,
                    data_updates={CONF_HOST: host},
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema({vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): cv.string}),
            errors=errors,
        )

    async def async_step_zeroconf(self, discovery_info: ZeroconfServiceInfo) -> ConfigFlowResult:
        """Handle a thermostat discovered by Home Assistant's Zeroconf flow."""
        _LOGGER.debug("async_step_zeroconf name [%s] hostname [%s]", discovery_info.name, discovery_info.hostname)
        if discovery_info.type != ZEROCONF_TYPE and not any(
            f".{service_type}" in discovery_info.name.lower() for service_type in (ZEROCONF_TYPE, ZEROCONF_SMARTHUB_TYPE)
        ):
            return self.async_abort(reason="not_lennox")
        hostname = (discovery_info.hostname or discovery_info.name.split(".", 1)[0]).rstrip(".")
        port = discovery_info.port or 443
        self._discovered_host = hostname if port == 443 else f"{hostname}:{port}"
        advertised = (discovery_info.host.lower(), hostname.lower())
        if any(
            not entry.data.get(CONF_CLOUD_CONNECTION, False)
            and str(entry.data.get(CONF_HOST, "")).split(":", 1)[0].rstrip(".").lower() in advertised
            for entry in self.hass.config_entries.async_entries(DOMAIN)
        ):
            return self.async_abort(reason="already_configured")
        identity = _discovered_identity(discovery_info)
        if identity:
            if self._identity_in_configuration_exists(identity):
                return self.async_abort(reason="already_configured")
            self._discovered_unique_id = f"{DOMAIN}_{identity}"
            await self.async_set_unique_id(self._discovered_unique_id)
            self._abort_if_unique_id_configured()
        self.context["title_placeholders"] = {"name": hostname}
        self.config_input = {CONF_CLOUD_CONNECTION: False}
        return await self.async_step_local()

    async def async_step_advanced(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle advanced configuration."""
        errors = {}
        _LOGGER.debug("async_step_advanced user_input [%s]", dict_redact_fields(user_input))

        if user_input is not None:
            self.config_input.update(user_input)
            return await self.create_entry()
        return self.async_show_form(
            step_id="advanced",
            data_schema=self.get_advanced_schema(self.config_input[CONF_CLOUD_CONNECTION]),
            errors=errors,
        )

    async def create_entry(self) -> ConfigFlowResult:
        """Create the config entry."""
        title = redact_email(self.config_input[CONF_EMAIL]) if self.config_input[CONF_CLOUD_CONNECTION] else self.config_input[CONF_HOST]
        await self.async_set_unique_id(self._discovered_unique_id or DOMAIN + "_" + title)
        self._abort_if_unique_id_configured()
        if self.config_input[CONF_LOG_MESSAGES_TO_FILE] is False:
            self.config_input[CONF_MESSAGE_DEBUG_FILE] = ""
        _LOGGER.debug("async_step_advanced config_input [%s]", dict_redact_fields(self.config_input))
        return self.async_create_entry(title=title, data=self.config_input)

    async def try_to_connect(self, user_input: dict[str, Any]) -> None:
        """Determine if account or device is reachable."""
        if self.config_input[CONF_CLOUD_CONNECTION]:
            email = user_input[CONF_EMAIL]
            password = user_input[CONF_PASSWORD]
            ip_address = None
            protocol = "https"
            timeout = DEFAULT_CLOUD_TIMEOUT
            cloud_api_version = self.config_input[CONF_CLOUD_API_VERSION]
        else:
            email = None
            password = None
            ip_address = user_input[CONF_HOST]
            protocol = user_input[CONF_PROTOCOL]
            timeout = DEFAULT_LOCAL_TIMEOUT
            cloud_api_version = None

        # No config entry owns this session, so it is detached here when the trial connection is over.
        session = None if ip_address is None else async_create_clientsession(self.hass, verify_ssl=False, auto_cleanup=False)
        try:
            manager = Manager(
                hass=self.hass,
                config=None,
                email=email,
                password=password,
                poll_interval=1,
                fast_poll_interval=1.0,
                app_id=user_input[CONF_APP_ID],
                conf_init_wait_time=30,
                ip_address=ip_address,
                create_inverter_power=False,
                protocol=protocol,
                pii_message_logs=False,
                message_debug_logging=True,
                message_logging_file=None,
                timeout=timeout,
                fast_poll_count=10,
                cloud_api_version=cloud_api_version,
                session=session,
            )
            await manager.connect()
            await manager.async_shutdown(None)
        finally:
            if session is not None:
                session.detach()

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> OptionsFlowHandler:
        """Return the options flow handler."""
        return OptionsFlowHandler()


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Class to handle options flow."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage the options."""
        _LOGGER.debug(
            "OptionsFlowHandler:async_step_init user_input [%s] data [%s]",
            dict_redact_fields(user_input),
            dict_redact_fields(self.config_entry.data),
        )
        if user_input is not None and self.config_entry.data[CONF_CLOUD_CONNECTION]:
            # An app_id not in the new API version's format will not work after switching; replace it with the default.
            new_api_version = user_input[CONF_CLOUD_API_VERSION]
            app_id_format = s30api_async.identify_app_id(user_input[CONF_APP_ID])
            if new_api_version != self.config_entry.data[CONF_CLOUD_API_VERSION] and app_id_format != LennoxCloudApiVersion(
                new_api_version
            ):
                return self._async_show_cloud_form(
                    new_api_version,
                    default_cloud_app_id(new_api_version),
                    {CONF_APP_ID: "invalid_app_id"},
                )

        if user_input is not None:
            # Keep stored values the form does not show
            user_input = {**self.config_entry.data, **user_input}
            if CONF_HOST in self.config_entry.data:
                user_input[CONF_HOST] = self.config_entry.data[CONF_HOST]
            if CONF_EMAIL in self.config_entry.data:
                user_input[CONF_EMAIL] = self.config_entry.data[CONF_EMAIL]
            if CONF_CLOUD_CONNECTION in self.config_entry.data:
                user_input[CONF_CLOUD_CONNECTION] = self.config_entry.data[CONF_CLOUD_CONNECTION]
            if user_input[CONF_LOG_MESSAGES_TO_FILE] is False:
                user_input[CONF_MESSAGE_DEBUG_FILE] = ""

            self.hass.config_entries.async_update_entry(self.config_entry, data=user_input, options=self.config_entry.options)
            return self.async_create_entry(title="", data={})

        if self.config_entry.data[CONF_CLOUD_CONNECTION] is False:
            # Local Connection
            return self.async_show_form(
                step_id="init",
                data_schema=vol.Schema(
                    {
                        vol.Optional(CONF_APP_ID, default=self.config_entry.data[CONF_APP_ID]): cv.string,
                        vol.Optional(
                            CONF_CREATE_INVERTER_POWER,
                            default=self.config_entry.data[CONF_CREATE_INVERTER_POWER],
                        ): cv.boolean,
                        vol.Optional(
                            CONF_CREATE_DIAGNOSTICS_SENSORS,
                            default=self.config_entry.data[CONF_CREATE_DIAGNOSTICS_SENSORS],
                        ): cv.boolean,
                        vol.Optional(
                            CONF_CREATE_PARAMETERS,
                            default=self.config_entry.data[CONF_CREATE_PARAMETERS],
                        ): cv.boolean,
                        vol.Optional(
                            CONF_SCAN_INTERVAL,
                            default=self.config_entry.data[CONF_SCAN_INTERVAL],
                        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=300)),
                        vol.Optional(
                            CONF_INIT_WAIT_TIME,
                            default=self.config_entry.data[CONF_INIT_WAIT_TIME],
                        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=300)),
                        vol.Optional(
                            CONF_FAST_POLL_INTERVAL,
                            default=self.config_entry.data[CONF_FAST_POLL_INTERVAL],
                        ): vol.All(vol.Coerce(float), vol.Range(min=0.25, max=300.0)),
                        vol.Optional(
                            CONF_FAST_POLL_COUNT,
                            default=self.config_entry.data[CONF_FAST_POLL_COUNT],
                        ): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
                        vol.Optional(CONF_TIMEOUT, default=self.config_entry.data[CONF_TIMEOUT]): vol.All(
                            vol.Coerce(int), vol.Range(min=15, max=300)
                        ),
                        vol.Optional(CONF_PROTOCOL, default=self.config_entry.data[CONF_PROTOCOL]): cv.string,
                        vol.Optional(
                            CONF_PII_IN_MESSAGE_LOGS,
                            default=self.config_entry.data[CONF_PII_IN_MESSAGE_LOGS],
                        ): cv.boolean,
                        vol.Optional(
                            CONF_MESSAGE_DEBUG_LOGGING,
                            default=self.config_entry.data[CONF_MESSAGE_DEBUG_LOGGING],
                        ): cv.boolean,
                        vol.Optional(
                            CONF_LOG_MESSAGES_TO_FILE,
                            default=self.config_entry.data[CONF_LOG_MESSAGES_TO_FILE],
                        ): cv.boolean,
                        vol.Optional(
                            CONF_MESSAGE_DEBUG_FILE,
                            default=self.config_entry.data[CONF_MESSAGE_DEBUG_FILE],
                        ): cv.string,
                    }
                ),
            )
        # Cloud Connection
        return self._async_show_cloud_form(
            self.config_entry.data[CONF_CLOUD_API_VERSION],
            self.config_entry.data[CONF_APP_ID],
            {},
        )

    def _async_show_cloud_form(self, cloud_api_version: str, app_id: str, errors: dict[str, str]) -> ConfigFlowResult:
        """Show the cloud connection options with the given API version and app_id as defaults."""
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Optional(
                        CONF_PASSWORD,
                        default=self.config_entry.data[CONF_PASSWORD],
                    ): cv.string,
                    vol.Optional(
                        CONF_CLOUD_API_VERSION,
                        default=cloud_api_version,
                    ): CLOUD_API_VERSION_SELECTOR,
                    vol.Optional(CONF_APP_ID, default=app_id): cv.string,
                    vol.Optional(
                        CONF_CREATE_PARAMETERS,
                        default=self.config_entry.data[CONF_CREATE_PARAMETERS],
                    ): cv.boolean,
                    vol.Optional(
                        CONF_SCAN_INTERVAL,
                        default=self.config_entry.data[CONF_SCAN_INTERVAL],
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=300)),
                    vol.Optional(
                        CONF_INIT_WAIT_TIME,
                        default=self.config_entry.data[CONF_INIT_WAIT_TIME],
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=300)),
                    vol.Optional(
                        CONF_FAST_POLL_INTERVAL,
                        default=self.config_entry.data[CONF_FAST_POLL_INTERVAL],
                    ): vol.All(vol.Coerce(float), vol.Range(min=0.25, max=300.0)),
                    vol.Optional(
                        CONF_FAST_POLL_COUNT,
                        default=self.config_entry.data[CONF_FAST_POLL_COUNT],
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
                    vol.Optional(CONF_TIMEOUT, default=self.config_entry.data[CONF_TIMEOUT]): vol.All(
                        vol.Coerce(int), vol.Range(min=15, max=300)
                    ),
                    vol.Optional(
                        CONF_PII_IN_MESSAGE_LOGS,
                        default=self.config_entry.data[CONF_PII_IN_MESSAGE_LOGS],
                    ): cv.boolean,
                    vol.Optional(
                        CONF_MESSAGE_DEBUG_LOGGING,
                        default=self.config_entry.data[CONF_MESSAGE_DEBUG_LOGGING],
                    ): cv.boolean,
                    vol.Optional(
                        CONF_LOG_MESSAGES_TO_FILE,
                        default=self.config_entry.data[CONF_LOG_MESSAGES_TO_FILE],
                    ): cv.boolean,
                    vol.Optional(
                        CONF_MESSAGE_DEBUG_FILE,
                        default=self.config_entry.data[CONF_MESSAGE_DEBUG_FILE],
                    ): cv.string,
                }
            ),
            errors=errors,
        )
