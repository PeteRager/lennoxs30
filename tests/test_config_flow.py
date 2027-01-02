"""Test the Lennox S30 config flow."""

from unittest.mock import AsyncMock, MagicMock, patch

from lennoxs30api.s30api_async import s30api_async
from lennoxs30api.s30exception import EC_COMMS_ERROR, EC_LOGIN, S30Exception
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.config_flow import host_valid, lennox30_entries
from custom_components.lennoxs30.const import (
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
from custom_components.lennoxs30.util import redact_email
from homeassistant.config_entries import SOURCE_USER, ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_HOST, CONF_PASSWORD, CONF_PROTOCOL, CONF_SCAN_INTERVAL, CONF_TIMEOUT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData

from .conftest import create_lennox_config_entry

TEST_HOST = "10.11.12.13:4444"
TEST_EMAIL = "pete.rage@rage.com"
TEST_PASSWORD = "secret"

LOCAL_USER_INPUT = {CONF_HOST: TEST_HOST}
CLOUD_USER_INPUT = {CONF_EMAIL: TEST_EMAIL, CONF_PASSWORD: TEST_PASSWORD}
GENERATED_V2_APP_ID = "generated-v2-app-id"
V2_APP_ID = "mapp0123456789012345678"


async def _start_flow(hass: HomeAssistant, *, cloud: bool, api_version: str | None = None) -> ConfigFlowResult:
    """Start the user flow and select the connection type, returning the cloud or local form.

    For cloud connections the API version step is submitted with api_version, or its default when None.
    """
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_CLOUD_CONNECTION: cloud, CONF_LOCAL_CONNECTION: not cloud},
    )
    assert result["type"] is FlowResultType.FORM
    assert not result.get("errors")
    if cloud:
        assert result["step_id"] == "cloud_api"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {} if api_version is None else {CONF_CLOUD_API_VERSION: api_version}
        )
        assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == ("cloud" if cloud else "local")
    return result


@pytest.mark.usefixtures("mock_manager")
async def test_user_step_defaults_to_local(hass: HomeAssistant) -> None:
    """Test the connection type defaults to a local connection."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "local"


@pytest.mark.parametrize("both_selected", [True, False])
async def test_user_step_requires_exactly_one_connection_type(hass: HomeAssistant, both_selected: bool) -> None:
    """Test selecting both or neither of cloud and local is rejected."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_CLOUD_CONNECTION: both_selected, CONF_LOCAL_CONNECTION: both_selected},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {CONF_LOCAL_CONNECTION: "select_cloud_or_local"}


async def test_configure_local_entry(hass: HomeAssistant, mock_manager: MagicMock, mock_setup_entry: AsyncMock) -> None:
    """Test we can configure a local connection with all defaults."""
    result = await _start_flow(hass, cloud=False)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOCAL_USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "advanced"
    assert result["errors"] == {}

    mock_manager.assert_called_once()
    assert mock_manager.call_args.kwargs["ip_address"] == "10.11.12.13:4444"
    assert mock_manager.call_args.kwargs["protocol"] == "https"
    assert mock_manager.call_args.kwargs["timeout"] == DEFAULT_LOCAL_TIMEOUT
    mock_manager.return_value.connect.assert_awaited_once()
    mock_manager.return_value.async_shutdown.assert_awaited_once()

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == TEST_HOST
    assert result["data"] == {
        CONF_CLOUD_CONNECTION: False,
        CONF_HOST: TEST_HOST,
        CONF_APP_ID: LENNOX_DEFAULT_LOCAL_APP_ID,
        CONF_CREATE_INVERTER_POWER: False,
        CONF_CREATE_DIAGNOSTICS_SENSORS: False,
        CONF_CREATE_PARAMETERS: False,
        CONF_PROTOCOL: "https",
        CONF_SCAN_INTERVAL: 1,
        CONF_FAST_POLL_INTERVAL: 0.75,
        CONF_FAST_POLL_COUNT: 10,
        CONF_INIT_WAIT_TIME: 30,
        CONF_TIMEOUT: DEFAULT_LOCAL_TIMEOUT,
        CONF_PII_IN_MESSAGE_LOGS: False,
        CONF_MESSAGE_DEBUG_LOGGING: True,
        CONF_LOG_MESSAGES_TO_FILE: False,
        CONF_MESSAGE_DEBUG_FILE: "",
    }
    assert result["result"].unique_id == f"{DOMAIN}_{TEST_HOST}"
    mock_setup_entry.assert_called_once()


@pytest.mark.parametrize("error", [None, S30Exception("Transport Error", EC_COMMS_ERROR, 0)])
async def test_local_trial_connection_detaches_its_session(
    hass: HomeAssistant, mock_manager: MagicMock, error: S30Exception | None
) -> None:
    """Test a local trial connection has a usable session, which is detached whether or not it connects."""

    async def connect() -> None:
        assert not mock_manager.call_args.kwargs["session"].closed
        if error:
            raise error

    mock_manager.return_value.connect.side_effect = connect
    result = await _start_flow(hass, cloud=False)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOCAL_USER_INPUT)

    assert result["step_id"] == ("local" if error else "advanced")
    assert mock_manager.call_args.kwargs["session"].closed


@patch.object(s30api_async, "generate_v2_app_id", new=MagicMock(return_value=GENERATED_V2_APP_ID))
async def test_configure_cloud_entry(hass: HomeAssistant, mock_manager: MagicMock, mock_setup_entry: AsyncMock) -> None:
    """Test we can configure a cloud connection with all defaults."""
    result = await _start_flow(hass, cloud=True)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], CLOUD_USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "advanced"
    assert result["errors"] == {}

    mock_manager.assert_called_once()
    assert mock_manager.call_args.kwargs["email"] == TEST_EMAIL
    assert mock_manager.call_args.kwargs["password"] == TEST_PASSWORD
    assert mock_manager.call_args.kwargs["ip_address"] is None
    assert mock_manager.call_args.kwargs["timeout"] == DEFAULT_CLOUD_TIMEOUT
    assert mock_manager.call_args.kwargs["cloud_api_version"] == "v2"
    assert mock_manager.call_args.kwargs["session"] is None
    mock_manager.return_value.connect.assert_awaited_once()
    mock_manager.return_value.async_shutdown.assert_awaited_once()

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == redact_email(TEST_EMAIL)
    assert result["data"] == {
        CONF_CLOUD_CONNECTION: True,
        CONF_EMAIL: TEST_EMAIL,
        CONF_PASSWORD: TEST_PASSWORD,
        CONF_CLOUD_API_VERSION: "v2",
        CONF_APP_ID: GENERATED_V2_APP_ID,
        CONF_CREATE_PARAMETERS: False,
        CONF_SCAN_INTERVAL: 5,
        CONF_FAST_POLL_INTERVAL: 0.75,
        CONF_FAST_POLL_COUNT: 10,
        CONF_INIT_WAIT_TIME: 60,
        CONF_TIMEOUT: DEFAULT_CLOUD_TIMEOUT,
        CONF_PII_IN_MESSAGE_LOGS: False,
        CONF_MESSAGE_DEBUG_LOGGING: True,
        CONF_LOG_MESSAGES_TO_FILE: False,
        CONF_MESSAGE_DEBUG_FILE: "",
    }
    assert result["result"].unique_id == f"{DOMAIN}_{redact_email(TEST_EMAIL)}"
    mock_setup_entry.assert_called_once()


@pytest.mark.usefixtures("mock_manager", "mock_setup_entry")
async def test_configure_local_entry_with_options(hass: HomeAssistant) -> None:
    """Test the user supplied values are stored instead of the defaults."""
    result = await _start_flow(hass, cloud=False)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        LOCAL_USER_INPUT
        | {
            CONF_APP_ID: "my_app",
            CONF_CREATE_INVERTER_POWER: True,
            CONF_CREATE_DIAGNOSTICS_SENSORS: True,
            CONF_CREATE_PARAMETERS: True,
            CONF_PROTOCOL: "http",
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_SCAN_INTERVAL: 5,
            CONF_FAST_POLL_INTERVAL: 0.5,
            CONF_FAST_POLL_COUNT: 20,
            CONF_INIT_WAIT_TIME: 45,
            CONF_TIMEOUT: 60,
            CONF_PII_IN_MESSAGE_LOGS: True,
            CONF_MESSAGE_DEBUG_LOGGING: False,
            CONF_LOG_MESSAGES_TO_FILE: True,
            CONF_MESSAGE_DEBUG_FILE: "s30_messages.log",
        },
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {
        CONF_CLOUD_CONNECTION: False,
        CONF_HOST: TEST_HOST,
        CONF_APP_ID: "my_app",
        CONF_CREATE_INVERTER_POWER: True,
        CONF_CREATE_DIAGNOSTICS_SENSORS: True,
        CONF_CREATE_PARAMETERS: True,
        CONF_PROTOCOL: "http",
        CONF_SCAN_INTERVAL: 5,
        CONF_FAST_POLL_INTERVAL: 0.5,
        CONF_FAST_POLL_COUNT: 20,
        CONF_INIT_WAIT_TIME: 45,
        CONF_TIMEOUT: 60,
        CONF_PII_IN_MESSAGE_LOGS: True,
        CONF_MESSAGE_DEBUG_LOGGING: False,
        CONF_LOG_MESSAGES_TO_FILE: True,
        CONF_MESSAGE_DEBUG_FILE: "s30_messages.log",
    }


@pytest.mark.usefixtures("mock_manager", "mock_setup_entry")
async def test_debug_file_cleared_when_not_logging_to_file(hass: HomeAssistant) -> None:
    """Test the debug file name is dropped when logging to file is disabled."""
    result = await _start_flow(hass, cloud=False)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOCAL_USER_INPUT)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_LOG_MESSAGES_TO_FILE: False, CONF_MESSAGE_DEBUG_FILE: "ignored.log"},
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_MESSAGE_DEBUG_FILE] == ""


@pytest.mark.usefixtures("mock_manager", "mock_setup_entry")
@pytest.mark.parametrize(
    ("field", "value"),
    [
        (CONF_SCAN_INTERVAL, 0),
        (CONF_SCAN_INTERVAL, 301),
        (CONF_FAST_POLL_INTERVAL, 0.1),
        (CONF_FAST_POLL_INTERVAL, 301.0),
        (CONF_FAST_POLL_COUNT, 0),
        (CONF_FAST_POLL_COUNT, 101),
        (CONF_INIT_WAIT_TIME, 0),
        (CONF_INIT_WAIT_TIME, 301),
        (CONF_TIMEOUT, 14),
        (CONF_TIMEOUT, 301),
    ],
)
async def test_advanced_step_rejects_out_of_range_values(hass: HomeAssistant, field: str, value: float) -> None:
    """Test the advanced options are range checked."""
    result = await _start_flow(hass, cloud=False)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOCAL_USER_INPUT)

    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(result["flow_id"], {field: value})


async def test_cloud_api_step_rejects_unknown_api_version(hass: HomeAssistant, mock_manager: MagicMock) -> None:
    """Test the cloud API version must be one of the LennoxCloudApiVersion values."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_CLOUD_CONNECTION: True, CONF_LOCAL_CONNECTION: False})
    assert result["step_id"] == "cloud_api"

    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_CLOUD_API_VERSION: "v3"})
    mock_manager.assert_not_called()


@pytest.mark.usefixtures("mock_setup_entry")
async def test_cloud_entry_with_v1_api(hass: HomeAssistant, mock_manager: MagicMock) -> None:
    """Test a cloud connection can select the v1 API and the choice is passed to the connection and saved."""
    result = await _start_flow(hass, cloud=True, api_version="v1")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CLOUD_USER_INPUT)
    assert result["step_id"] == "advanced"
    assert mock_manager.call_args.kwargs["cloud_api_version"] == "v1"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_CLOUD_API_VERSION] == "v1"
    assert result["data"][CONF_APP_ID] == LENNOX_DEFAULT_CLOUD_APP_ID


async def test_cloud_app_id_default_api_version_1(hass: HomeAssistant, mock_manager: MagicMock) -> None:
    """Test the app_id used when none is entered depends on the selected API version."""
    result = await _start_flow(hass, cloud=True, api_version="v1")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CLOUD_USER_INPUT)

    assert result["step_id"] == "advanced"
    assert mock_manager.call_args.kwargs["app_id"] == LENNOX_DEFAULT_CLOUD_APP_ID


async def test_cloud_app_id_default_api_version_2(hass: HomeAssistant, mock_manager: MagicMock) -> None:
    """Test the app_id used when none is entered depends on the selected API version."""
    with patch.object(s30api_async, "generate_v2_app_id", return_value=GENERATED_V2_APP_ID) as mock_generate:
        result = await _start_flow(hass, cloud=True, api_version="v2")
        result = await hass.config_entries.flow.async_configure(result["flow_id"], CLOUD_USER_INPUT)

    mock_generate.assert_called_once()
    assert result["step_id"] == "advanced"
    assert mock_manager.call_args.kwargs["app_id"] == GENERATED_V2_APP_ID


async def test_local_connection_passes_no_api_version(hass: HomeAssistant, mock_manager: MagicMock, mock_setup_entry: AsyncMock) -> None:
    """Test a local connection passes no cloud API version."""
    result = await _start_flow(hass, cloud=False)
    await hass.config_entries.flow.async_configure(result["flow_id"], LOCAL_USER_INPUT)

    assert mock_manager.call_args.kwargs["cloud_api_version"] is None


@pytest.mark.parametrize(
    ("cloud", "user_input", "error", "conf_error"),
    [
        (True, CLOUD_USER_INPUT, S30Exception("bad login", EC_LOGIN, 100), {"base": "unable_to_connect_login"}),
        (True, CLOUD_USER_INPUT, S30Exception("no comms", EC_COMMS_ERROR, 100), {"base": "unable_to_connect_cloud"}),
        (False, LOCAL_USER_INPUT, S30Exception("bad login", EC_LOGIN, 100), {CONF_HOST: "unable_to_connect_local"}),
        (False, LOCAL_USER_INPUT, S30Exception("no comms", EC_COMMS_ERROR, 100), {CONF_HOST: "unable_to_connect_local"}),
    ],
)
async def test_configure_entry_exceptions(
    hass: HomeAssistant,
    mock_manager: MagicMock,
    mock_setup_entry: AsyncMock,
    caplog: pytest.LogCaptureFixture,
    cloud: bool,
    user_input: dict[str, str],
    error: S30Exception,
    conf_error: dict[str, str],
) -> None:
    """Test we handle connection errors and recover by adding a new entry."""
    result = await _start_flow(hass, cloud=cloud)

    mock_manager.return_value.connect.side_effect = error
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == ("cloud" if cloud else "local")
    assert result["errors"] == conf_error
    assert error.message in caplog.text
    assert mock_setup_entry.call_count == 0

    mock_manager.return_value.connect.side_effect = None
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "advanced"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_setup_entry.call_count == 1


@pytest.mark.usefixtures("mock_manager", "mock_setup_entry")
async def test_local_host_already_configured(hass: HomeAssistant) -> None:
    """Test a host that is already configured is rejected."""
    create_lennox_config_entry(**{CONF_HOST: TEST_HOST}).add_to_hass(hass)
    result = await _start_flow(hass, cloud=False)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOCAL_USER_INPUT)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "local"
    assert result["errors"] == {CONF_HOST: "already_configured"}


@pytest.mark.usefixtures("mock_manager", "mock_setup_entry")
async def test_local_host_unique_id_already_configured(hass: HomeAssistant) -> None:
    """Test the flow aborts when an entry with the same unique id exists."""
    MockConfigEntry(domain=DOMAIN, unique_id=f"{DOMAIN}_{TEST_HOST}", data={CONF_CLOUD_CONNECTION: False}).add_to_hass(hass)
    result = await _start_flow(hass, cloud=False)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], LOCAL_USER_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.usefixtures("mock_setup_entry")
async def test_cloud_account_already_configured(hass: HomeAssistant, mock_manager: MagicMock) -> None:
    """Test a cloud account configured through the flow is detected before connecting."""
    result = await _start_flow(hass, cloud=True)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CLOUD_USER_INPUT)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    mock_manager.reset_mock()

    result = await _start_flow(hass, cloud=True)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], CLOUD_USER_INPUT)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_manager.assert_not_called()


@pytest.mark.usefixtures("mock_setup_entry")
async def test_local_invalid_hostname(hass: HomeAssistant, mock_manager: MagicMock) -> None:
    """Test an invalid hostname is rejected without attempting to connect."""
    result = await _start_flow(hass, cloud=False)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: "<>!!!!@@"})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "local"
    assert result["errors"] == {CONF_HOST: "invalid_hostname"}
    mock_manager.assert_not_called()


@pytest.mark.parametrize(
    ("host", "valid"),
    [
        ("10.23.23.45", True),
        ("10.23.23.45:9191", True),
        ("localhost", True),
        ("mydomain.google.com", True),
        ("mydomain.google.com:444", True),
        ("mydomain.google.com:0", False),
        ("mydomain.google.com:65536", False),
        ("mydomain.google.com:notaport", False),
        ("mydomain.google.com:443:443", False),
        (":443", False),
        ("<>DDDD>", False),
    ],
)
def test_host_valid(host: str, valid: bool) -> None:
    """Test hostname and IP address validation."""
    assert host_valid(host) is valid


LOCAL_OPTION_KEYS = {
    CONF_APP_ID,
    CONF_CREATE_INVERTER_POWER,
    CONF_CREATE_DIAGNOSTICS_SENSORS,
    CONF_CREATE_PARAMETERS,
    CONF_SCAN_INTERVAL,
    CONF_INIT_WAIT_TIME,
    CONF_FAST_POLL_INTERVAL,
    CONF_FAST_POLL_COUNT,
    CONF_TIMEOUT,
    CONF_PROTOCOL,
    CONF_PII_IN_MESSAGE_LOGS,
    CONF_MESSAGE_DEBUG_LOGGING,
    CONF_LOG_MESSAGES_TO_FILE,
    CONF_MESSAGE_DEBUG_FILE,
}
CLOUD_OPTION_KEYS = {
    CONF_PASSWORD,
    CONF_CLOUD_API_VERSION,
    CONF_APP_ID,
    CONF_CREATE_PARAMETERS,
    CONF_SCAN_INTERVAL,
    CONF_INIT_WAIT_TIME,
    CONF_FAST_POLL_INTERVAL,
    CONF_FAST_POLL_COUNT,
    CONF_TIMEOUT,
    CONF_PII_IN_MESSAGE_LOGS,
    CONF_MESSAGE_DEBUG_LOGGING,
    CONF_LOG_MESSAGES_TO_FILE,
    CONF_MESSAGE_DEBUG_FILE,
}


@pytest.fixture(name="local_entry")
def local_entry_fixture(hass: HomeAssistant) -> MockConfigEntry:
    """Add a local config entry to hass."""
    entry = create_lennox_config_entry(**{CONF_SCAN_INTERVAL: 10})
    entry.add_to_hass(hass)
    return entry


@pytest.fixture(name="cloud_entry")
def cloud_entry_fixture(hass: HomeAssistant) -> MockConfigEntry:
    """Add a cloud config entry to hass."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=7,
        title=redact_email(TEST_EMAIL),
        unique_id=f"{DOMAIN}_{redact_email(TEST_EMAIL)}",
        data={
            CONF_CLOUD_CONNECTION: True,
            CONF_EMAIL: TEST_EMAIL,
            CONF_PASSWORD: TEST_PASSWORD,
            CONF_CLOUD_API_VERSION: "v1",
            CONF_APP_ID: LENNOX_DEFAULT_CLOUD_APP_ID,
            CONF_CREATE_PARAMETERS: False,
            CONF_SCAN_INTERVAL: 10,
            CONF_FAST_POLL_INTERVAL: 1.0,
            CONF_FAST_POLL_COUNT: 5,
            CONF_INIT_WAIT_TIME: 30,
            CONF_TIMEOUT: 30,
            CONF_PII_IN_MESSAGE_LOGS: False,
            CONF_MESSAGE_DEBUG_LOGGING: False,
            CONF_LOG_MESSAGES_TO_FILE: False,
            CONF_MESSAGE_DEBUG_FILE: "",
        },
    )
    entry.add_to_hass(hass)
    return entry


@pytest.mark.parametrize(
    ("entry_fixture", "option_keys"),
    [("local_entry", LOCAL_OPTION_KEYS), ("cloud_entry", CLOUD_OPTION_KEYS)],
)
async def test_options_flow_form(hass: HomeAssistant, request: pytest.FixtureRequest, entry_fixture: str, option_keys: set[str]) -> None:
    """Test the options form offers the connection type's options, defaulted to the saved values."""
    entry: MockConfigEntry = request.getfixturevalue(entry_fixture)

    result = await hass.config_entries.options.async_init(entry.entry_id)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"
    schema = result["data_schema"].schema
    assert {str(key) for key in schema} == option_keys
    assert {str(key): key.default() for key in schema} == {key: entry.data[key] for key in option_keys}


async def test_options_flow_save_local(hass: HomeAssistant, local_entry: MockConfigEntry) -> None:
    """Test saving local options updates the entry and keeps the connection identity."""
    user_input = {
        CONF_APP_ID: "my_app",
        CONF_CREATE_INVERTER_POWER: False,
        CONF_CREATE_DIAGNOSTICS_SENSORS: False,
        CONF_CREATE_PARAMETERS: False,
        CONF_SCAN_INTERVAL: 5,
        CONF_INIT_WAIT_TIME: 45,
        CONF_FAST_POLL_INTERVAL: 0.5,
        CONF_FAST_POLL_COUNT: 20,
        CONF_TIMEOUT: 60,
        CONF_PROTOCOL: "http",
        CONF_PII_IN_MESSAGE_LOGS: True,
        CONF_MESSAGE_DEBUG_LOGGING: True,
        CONF_LOG_MESSAGES_TO_FILE: True,
        CONF_MESSAGE_DEBUG_FILE: "s30_message.log",
    }
    result = await hass.config_entries.options.async_init(local_entry.entry_id)

    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert local_entry.data == user_input | {CONF_HOST: "10.0.0.1", CONF_CLOUD_CONNECTION: False}


async def test_options_flow_save_cloud(hass: HomeAssistant, cloud_entry: MockConfigEntry) -> None:
    """Test saving cloud options updates the entry, keeps the account and clears an unused debug file."""
    user_input = {
        CONF_PASSWORD: "new_secret",
        CONF_CLOUD_API_VERSION: "v2",
        CONF_APP_ID: V2_APP_ID,
        CONF_CREATE_PARAMETERS: True,
        CONF_SCAN_INTERVAL: 20,
        CONF_INIT_WAIT_TIME: 90,
        CONF_FAST_POLL_INTERVAL: 0.5,
        CONF_FAST_POLL_COUNT: 20,
        CONF_TIMEOUT: 60,
        CONF_PII_IN_MESSAGE_LOGS: True,
        CONF_MESSAGE_DEBUG_LOGGING: True,
        CONF_LOG_MESSAGES_TO_FILE: False,
        CONF_MESSAGE_DEBUG_FILE: "ignored.log",
    }
    result = await hass.config_entries.options.async_init(cloud_entry.entry_id)

    result = await hass.config_entries.options.async_configure(result["flow_id"], user_input)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert cloud_entry.data == user_input | {CONF_EMAIL: TEST_EMAIL, CONF_CLOUD_CONNECTION: True, CONF_MESSAGE_DEBUG_FILE: ""}


async def test_options_flow_save_local_clears_unused_debug_file(hass: HomeAssistant, local_entry: MockConfigEntry) -> None:
    """Test the debug file name is dropped when logging to file is disabled."""
    result = await hass.config_entries.options.async_init(local_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_LOG_MESSAGES_TO_FILE: False, CONF_MESSAGE_DEBUG_FILE: "ignored.log"},
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert local_entry.data[CONF_MESSAGE_DEBUG_FILE] == ""


@pytest.mark.parametrize(
    ("old_version", "old_app_id", "new_version", "entered_app_id", "expected_default"),
    [
        ("v1", LENNOX_DEFAULT_CLOUD_APP_ID, "v2", LENNOX_DEFAULT_CLOUD_APP_ID, GENERATED_V2_APP_ID),
        ("v2", V2_APP_ID, "v1", V2_APP_ID, LENNOX_DEFAULT_CLOUD_APP_ID),
        ("v1", LENNOX_DEFAULT_CLOUD_APP_ID, "v2", "12345678901234567", GENERATED_V2_APP_ID),
    ],
)
async def test_options_flow_cloud_api_switch_replaces_app_id_not_in_new_format(
    hass: HomeAssistant,
    cloud_entry: MockConfigEntry,
    old_version: str,
    old_app_id: str,
    new_version: str,
    entered_app_id: str,
    expected_default: str,
) -> None:
    """Test switching API version with an app_id not in the new version's format shows an error and the new default, without saving."""
    hass.config_entries.async_update_entry(
        cloud_entry, data=cloud_entry.data | {CONF_CLOUD_API_VERSION: old_version, CONF_APP_ID: old_app_id}
    )
    original_data = dict(cloud_entry.data)
    result = await hass.config_entries.options.async_init(cloud_entry.entry_id)

    with patch.object(s30api_async, "generate_v2_app_id", return_value=GENERATED_V2_APP_ID):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {CONF_CLOUD_API_VERSION: new_version, CONF_APP_ID: entered_app_id, CONF_PASSWORD: TEST_PASSWORD},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_APP_ID: "invalid_app_id"}
    defaults = {str(key): key.default() for key in result["data_schema"].schema}
    assert defaults[CONF_CLOUD_API_VERSION] == new_version
    assert defaults[CONF_APP_ID] == expected_default
    assert cloud_entry.data == original_data


async def test_options_flow_cloud_v1_to_v2_keeps_v2_app_id(hass: HomeAssistant, cloud_entry: MockConfigEntry) -> None:
    """Test switching to v2 saves an app_id already in the v2 format."""
    result = await hass.config_entries.options.async_init(cloud_entry.entry_id)

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_CLOUD_API_VERSION: "v2", CONF_APP_ID: V2_APP_ID, CONF_PASSWORD: TEST_PASSWORD},
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert cloud_entry.data[CONF_APP_ID] == V2_APP_ID


async def test_options_flow_keeps_values_not_shown(hass: HomeAssistant) -> None:
    """Test saving the options keeps stored values the form does not show."""
    entry = create_lennox_config_entry(**{CONF_SCAN_INTERVAL: 10}, not_shown="kept")
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)

    result = await hass.config_entries.options.async_configure(result["flow_id"], {CONF_CREATE_PARAMETERS: False})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.data["not_shown"] == "kept"
    assert entry.data[CONF_CREATE_PARAMETERS] is False


@pytest.mark.usefixtures("cloud_entry")
async def test_lennox30_entries(hass: HomeAssistant) -> None:
    """Test only the hosts of local entries are returned, cloud entries have none."""
    create_lennox_config_entry(**{CONF_HOST: "192.168.1.1"}).add_to_hass(hass)
    create_lennox_config_entry(**{CONF_HOST: "192.168.1.2"}).add_to_hass(hass)

    assert lennox30_entries(hass) == {"192.168.1.1", "192.168.1.2"}
