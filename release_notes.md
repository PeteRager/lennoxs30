# 2027.1.0

## #544 - Equipment Parameters for cloud connections

The **Equipment Parameters** option, which was only available for local connections, can now be enabled for cloud connections too. It is available on the cloud setup form and in the cloud **Configure** options. It is off by default for existing and new cloud connections. Reload the integration after enabling it.

## #545 - Icon for the circulate fan mode

The thermostat's **circulate** fan mode showed a generic dot instead of an icon. It now shows `mdi:fan-clock`. Thanks @KevinOlive for the report and the fix!

## #546 - Icons for entities

Entities now have icons that match what they do, instead of the generic default. This covers buttons, numbers, selects, switches, binary sensors and sensors, including:

- **Alert** sensor: an icon for each alert level. The `minor` level uses the default icon.
- **Diagnostic** sensors: grouped by name, such as blower, pressure, timer, relay, ignition and temperature. Sensors with a device class keep the device class icon.
- **Equipment parameters**: grouped by unit, such as airflow, duration, humidity, pressure and temperature offset. Absolute temperature parameters keep the temperature icon.
- The zone **Defrost** binary sensor's icon is now set in the integration's icon file instead of in code.

Entity names and entity IDs do not change.

# 2026.12.4

Requires lennoxs30api 0.3.2.

## #531 - Setup hangs on non-zoned systems

A non-zoned system sends an empty zone name, and setup kept waiting for a name that never arrived. An empty name is now accepted and the zone is called `Zone 0`, after the system name. Thanks @bl00dyg33k for the report, logs and fix!

- The **Configuration Wait time** option is now a limit on the total time (#532). Previously only polls that returned no messages were counted, so a busy thermostat could keep setup waiting indefinitely. If you now see initialization timeouts, increase this value.
- If the zone configuration has not arrived when the time is up, but the rest of the system has, setup continues with `Zone <number>` names. Entity IDs created this way do not change when the real name arrives.

# 2026.12.3

Requires lennoxs30api 0.3.2.

## #518 - Lennox V2 cloud API (fixes #507)

Lennox has moved its mobile app to new cloud servers. On affected accounts the old servers still accept the connection but send no data, so the integration stops working (for example `Timeout waiting for configuration data from Lennox`) while the Lennox app keeps working. This release adds support for the new V2 cloud API. Local connections are not affected. Thanks @TerribleTesla for the logs and testing!

- **New cloud connections** are asked for the API version, and default to V2. A unique V2 application id is generated for you.
- **Existing cloud connections stay on V1.** To switch, open the integration's **Configure** options, select V2 and submit. A V1 application id does not work with V2, so the form is shown again with a new V2 application id filled in. Submit again, then reload the integration.
- New cloud connections now default to a scan interval of 5 seconds (was 15). Existing connections keep their setting.

## #517 - Startup with incomplete data (fixes #432)

With a cloud connection the thermostat can send its name and zones before the rest of its configuration. This could log `Unable to find equipment_id [0] in device map`.

- Setup now waits for the thermostat's equipment data, so indoor and outdoor units get their model and serial number.
- Reminder sensors are added when reminders arrive after setup.

## #514 - Temperature and humidity sensor and allergenDefender options removed

Two configuration options have been removed. Existing configurations are migrated automatically.

- **create_sensors**: the zone temperature and humidity sensors are now always created. If you had this option turned off, you will see these new sensors.
- **allergen_defender_switch**: the allergenDefender switch is now always created, but is disabled by default. If you already have the switch, it stays enabled.

## #516 - YAML configuration import removed

Configuration moved from `configuration.yaml` to the Home Assistant UI in release 0.2.0, and the automatic import has now been removed. A leftover `lennoxs30:` block in `configuration.yaml` is ignored and can be deleted.

## #519 - Faster updates after a change

Every change made from Home Assistant now triggers fast polling, so the result shows up sooner. Previously some entities, such as numbers, selects and buttons, did not.

## Bug fixes

- Upgrading from an older version could fail with a configuration migration error (#499).
- Adding a cloud account that is already configured is now rejected before connecting to Lennox (#499).
- `climate.set_temperature` with an `hvac_mode` that does not accept a single temperature no longer changes the zone mode before failing (#469).
- `climate.turn_off` no longer logs an `incorrectly returns a coroutine object` error (#506).
- A BLE sensor without a value now logs a warning instead of raising an error (#475).
- The inverter power and cloud connected sensors show `unavailable` instead of `unknown` when the value is missing or unexpected (#503).
- A pending connection retry is now cancelled when the integration is unloaded, and expected connection errors are logged without a stack trace (#466).
- Calls made while not connected to Lennox no longer fail with `'NoneType' object has no attribute 'get'` (lennoxs30api 0.3.0).

## #508 - Modern entity names

Entities now use short names relative to their device, for example `Home state` on the `System` device instead of `System_home_state`. Home Assistant builds the entity id from the area, device name and entity name, so the system, zone or equipment name is no longer repeated. Details in the docs - https://github.com/PeteRager/lennoxs30#entity-names-and-entity-ids

- **Existing installs keep their entity ids.** Only new installs get the shorter ids.
- **Friendly names change** for existing entities (for example `System System_home_state` becomes `System Home state`), unless you have already renamed the entity. Dashboards, voice assistants and templates that use the friendly name are affected.
- To adopt the new ids on an existing install, use **Recreate entity IDs** in the Home Assistant entity settings, then update your automations, scripts and dashboards.
- Device names no longer contain underscores (for example `System_Basement` becomes `System Basement`). Entity ids are unchanged.
- BLE sensor devices have a model suffix (`Sensor`, `Repeater`) so that new installs do not get conflicting ids with the zone temperature and humidity sensors.
- Weather sensors are named `Weather <name>`, and grass, tree and weed are named as pollen, for example `sensor.<system_name>_weather_tree_pollen`.
- Error messages shown in Home Assistant now identify the entity by its entity id.

## Maintenance

The code now follows the Home Assistant ruff and pylint rules, the tests have been rewritten to follow Home Assistant patterns, and Dependabot keeps dependencies up to date.

## What's Changed
* Refactor sensor platform setup tests by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/461
* Refactor temperature sensor tests to drive the integration through the mocked S30 by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/462
* update ruff by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/463
* Configure ruff policy and apply safe autofixes by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/464
* Ruff D400, D415 by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/465
* Fix ruff issues in __init__.py by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/466
* Fix RUF012 mutable class attribute in zone runtime binary sensors by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/467
* Fix ruff TRY301 in climate async_set_temperature by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/469
* Fix ruff issues in config_flow.py by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/470
* Add no-commit-to-master hook and ruff fixes in device.py by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/471
* Suppress ruff C901 complexity warning in lennox_uom_to_ha_uom by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/472
* Ruff fixes for number.py by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/473
* Fix ruff issues in select.py by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/474
* Fix ruff issues and type hints in sensor_ble.py by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/475
* Apply ruff fixes to sensor_iaq by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/476
* Add missing docstrings to reminder sensor for ruff by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/477
* Fix ruff issues in sensor_wifi.py by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/478
* Apply ruff fixes and type annotations to sensor_wt_env by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/479
* Apply ruff fixes and type hints to sensor platform by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/480
* Adopt Home Assistant ruff rules and fix lint in custom_components by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/481
* Refactor sensor tests to config entry setup with syrupy snapshots by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/482
* Refactor binary sensor tests to use config entries and messages by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/483
* Refactor switch tests to config-entry pattern by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/484
* Refactor button tests to config-entry pattern by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/485
* enable isort by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/486
* Refactor outdoor temperature sensor tests to config-entry pattern by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/487
* Refactor away mode switch tests to config-entry pattern by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/491
* Refactor diagnostics tests to use snapshot by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/490
* Refactor number platform tests to config-entry pattern by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/489
* Refactor select tests to config-entry pattern by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/488
* Refactor climate tests to use config entries and service calls by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/492
* Fix ruff lint errors in tests by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/493
* Move BLE tests to config entry setup tests by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/494
* Refactor dehumidification mode select tests to config-entry pattern by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/495
* Refactor device tests to use config entries and the device registry by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/496
* Refactor diag sensor tests to config-entry pattern by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/497
* Rename test modules to match platform naming by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/498
* Refactor config flow tests to HA flow-manager pattern; fix entry migration by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/499
* Fix ruff errors in tests by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/500
* Enable full ruff check in pre-commit by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/501
* Limit climate tests to the climate platform by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/502
* Add coverage reporting and remove unreachable code by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/503
* Remove unreachable climate guards and cover remaining paths by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/504
* Add tests for manager unique id updates, callbacks, and zone name warning by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/505
* Add pylint configuration and fix findings by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/506
* Modern entity names (device-relative, has_entity_name) by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/508
* Bump actions/checkout from 6 to 7 by @dependabot[bot] in https://github.com/PeteRager/lennoxs30/pull/509
* Bump actions/setup-python from 6 to 7 by @dependabot[bot] in https://github.com/PeteRager/lennoxs30/pull/510
* Remove trailing whitespace in dependabot.yml by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/513
* Bump ruff from 0.17.7 to 0.17.8 in the minor-and-patch group across 1 directory by @dependabot[bot] in https://github.com/PeteRager/lennoxs30/pull/512
* Pin habluetooth to 7.2.1 to fix test collection by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/515
* Remove create_sensors and allergen_defender_switch options by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/514
* Remove YAML import migration code by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/516
* Handle equipment and reminders arriving after setup; require lennoxs30api 0.3.0 by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/517
* Add cloud API version selection (v1/v2) to cloud configuration by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/518
* Trigger fast poll from API publish callback by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/519
* Pass no cloud API version for local connections by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/520
* Bump lennoxs30api to 0.3.2 by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/521
* Validate cloud app_id when switching API version in options by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/522
* Bump pylint from 4.2.0 to 4.2.1 in the minor-and-patch group by @dependabot[bot] in https://github.com/PeteRager/lennoxs30/pull/523

**Full Changelog**: https://github.com/PeteRager/lennoxs30/compare/2026.12.0...main

# Version 2026.12.0 - Feature and Maintenance Release
Tested with HA 2026.12.0

Requires lennoxs30api 0.2.27.

## #454 - Parameter Reset Button for the Zoning Controller

When equipment parameters are enabled in configuration, a parameter reset button is created for the zoning controller. Pressing it resets the zoning controller parameters to their defaults, the same as **Reset Zoning Control** on the panel. The parameter safety switch must be turned off first. **WARNING** the reset changes parameters - the zone Temp Reading Calibration parameters return to 0 and Balance Point Control on the S30 device changes to Disabled - write down your values before using it. Details in the docs - https://github.com/PeteRager/lennoxs30/blob/master/docs/parameters.md#button-parameter-reset - thanks @kohai-ut for the contribution!

## #453 - Equipment parameter entities unavailable when the parameter is disabled

When the S30 reports an equipment parameter as disabled, its number or select entity now becomes unavailable, and becomes available again when the parameter is enabled. For example, after a power outage a zoning controller may report its zone parameters as disabled until the zoning controller is reset. Details in the docs - https://github.com/PeteRager/lennoxs30/blob/master/docs/parameters.md#disabled-parameters - thanks @kohai-ut for the contribution!

## #425 - Zone Runtime Binary Sensors

Adds binary sensors for each active zone that report the zone's current operation - fan running, auxiliary heat and defrost. These sensors are disabled by default; enable the ones you want to use in Home Assistant. Details in the docs - https://github.com/PeteRager/lennoxs30#zone-runtime - thanks @rlippmann for the contribution!

## #424 / #425 - Zone Demand and Humidity Operation Sensors

Adds a demand sensor for each active zone, reporting the zone's CFM demand as a percentage, and a humidity operation sensor for each active zone that supports humidification or dehumidification. These sensors are disabled by default; enable them in Home Assistant if you want to use them. Unlike the zone temperature and humidity sensors, they are created regardless of the **create_sensors** configuration parameter. Thanks @pete-jorgensen and @rlippmann for the contributions!

## #451 - Fix deprecated climate temperature properties

Home Assistant 2026.11 renamed the climate temperature properties (for example target_temperature to native_target_temperature). The integration now provides the new properties, while keeping compatibility with older versions of Home Assistant. Thanks @cmgrayb for the contribution!

## #449 - Fix deprecated CONN_CLASS_LOCAL_POLL

Removes the use of the deprecated config flow connection class. Thanks @cmgrayb for the contribution!

## #447 - Migrate tests to pytest-homeassistant

The test suite now uses the pytest-homeassistant package. Thanks @balloobbot for the contribution!

## What's Changed
* Add per-zone demand sensor by @pete-jorgensen in https://github.com/PeteRager/lennoxs30/pull/424
* Migrate tests to pytest-homeassistant by @balloobbot in https://github.com/PeteRager/lennoxs30/pull/447
* Fix: conn_class_local_poll deprecation by @cmgrayb in https://github.com/PeteRager/lennoxs30/pull/449
* Fix/climate property renames by @cmgrayb in https://github.com/PeteRager/lennoxs30/pull/451
* Equipment parameter entities are unavailable when the parameter is disabled by @kohai-ut in https://github.com/PeteRager/lennoxs30/pull/453
* Add zone runtime sensor entities by @rlippmann in https://github.com/PeteRager/lennoxs30/pull/425
* Add parameter reset button for the zoning controller by @kohai-ut in https://github.com/PeteRager/lennoxs30/pull/454
* Pre-release review fixes for 2026.12.0 by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/455
* update pytest-homeassistant to 2026.12.0 by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/456
* remove binary_sensor.allergen_defender by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/457
* Create Zone Demand and Humidity Operation Sensors by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/458
* Create zone sensors always by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/459

## New Contributors
* @balloobbot made their first contribution in https://github.com/PeteRager/lennoxs30/pull/447
* @cmgrayb made their first contribution in https://github.com/PeteRager/lennoxs30/pull/449
* @kohai-ut made their first contribution in https://github.com/PeteRager/lennoxs30/pull/453
* @rlippmann made their first contribution in https://github.com/PeteRager/lennoxs30/pull/425

**Full Changelog**: https://github.com/PeteRager/lennoxs30/compare/2026.11.0...2026.12.0

# Version 2026.11.0- Feature and Maintenance Release
Tested with HA 2026.10.4

## #438 - Maintenance Reminder Sensors

Creates sensors for each maintenance reminder that you have enabled on the panel. Details in the docs - https://github.com/PeteRager/lennoxs30#reminder_kind - thanks @aneisch for the contribution!

## #446 - Add support for BLE 22v26 repeater

Add support and entities for this BLE repeater device

## #445 - BLE entities not created

On some systems, the BLE configuration data was arriving after the integration had completed its configuration setup; resulting in the entities not being created. The issue is resolved and the sensor will be created when the configuration arrives.

## #429 - Fix deprecated concentration unit constants

Update replaces HA deprecated constants with new ones.  Thanks @chrisae9 for the contribution!

## #440 - Fix deprecated via_device

Updates replaces use of deprecated via_device.

## #441 - Message Logging blocking call

Initialization of message logging was blocking the HA event loop. The issue had no effect on performance and has been corrected.

## What's Changed
* Add local brand assets by @frenck in https://github.com/PeteRager/lennoxs30/pull/437
* Add maintenance reminder sensors by @aneisch in https://github.com/PeteRager/lennoxs30/pull/438
* Fix deprecated concentration unit constants by @chrisae9 in https://github.com/PeteRager/lennoxs30/pull/429
* FIx deprecation - use via_device_id by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/440
* run constructor in executor job by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/441
* fix test warnings by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/442
* Create BLE Sensors when the data arrives by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/445
* Add support for BLE 22v26 repeater by @PeteRager in https://github.com/PeteRager/lennoxs30/pull/446

## New Contributors
* @frenck made their first contribution in https://github.com/PeteRager/lennoxs30/pull/437
* @aneisch made their first contribution in https://github.com/PeteRager/lennoxs30/pull/438
* @chrisae9 made their first contribution in https://github.com/PeteRager/lennoxs30/pull/429

**Full Changelog**: https://github.com/PeteRager/lennoxs30/compare/2026.8.0...2026.11.0
