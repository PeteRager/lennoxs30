# Unreleased

## Modern entity names

Entities now use short names relative to their device, for example `Home state` on the `System` device instead of `System_home_state`. Home Assistant builds the entity id from the area, device name and entity name, so the system, zone or equipment name is no longer repeated. Details in the docs - https://github.com/PeteRager/lennoxs30#entity-names-and-entity-ids

- **Existing installs keep their entity ids.** Only new installs get the shorter ids.
- **Friendly names change** for existing entities (for example `System System_home_state` becomes `System Home state`), unless you have already renamed the entity. Dashboards, voice assistants and templates that use the friendly name are affected.
- To adopt the new ids on an existing install, use **Recreate entity IDs** in the Home Assistant entity settings, then update your automations, scripts and dashboards.
- Device names no longer contain underscores (for example `System_Basement` becomes `System Basement`). Entity ids are unchanged.
- BLE sensor devices have a model suffix (`Sensor`, `Repeater`) so that new installs do not get conflicting ids with the zone temperature and humidity sensors.
- Weather sensors are named `Weather <name>`, and grass, tree and weed are named as pollen, for example `sensor.<system_name>_weather_tree_pollen`.
- Error messages shown in Home Assistant now identify the entity by its entity id.

## Fix - Setpoint numbers created for inactive zones

Humidification and dehumidification setpoint numbers are no longer created for inactive zones. Previously an inactive zone with the option enabled got a setpoint attached to a device that was never registered, so Home Assistant created an extra device named after the config entry (for example `localhost:8082`). Existing installs will lose that device after upgrading; the setpoint entities for active zones are unchanged.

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
