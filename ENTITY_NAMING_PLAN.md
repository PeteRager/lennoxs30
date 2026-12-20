# Plan: Modern entity names for the Lennox integration

## Goal

Home Assistant now builds the entity name, and from it the `entity_id`, from the **area + device name + entity name**.
The integration still bakes the system (and zone / equipment) name into every entity name, so that name appears twice:

| | Today | Target |
|---|---|---|
| name (`_myname`) | `System_home_state` | `Home state` |
| `entity_id` (snapshot) | `binary_sensor.basement_system_system_home_state` | `binary_sensor.basement_system_home_state` |
| friendly name | `System System_home_state` | `System Home state` |

(`basement` = suggested area, `System` = device name taken from the Lennox configuration.)

Changes to make:

1. Set the short entity name directly in `_attr_name` (class attribute for static names, `__init__` for dynamic ones), and drop `self._myname` and the `name` property.
2. Set `_attr_has_entity_name = True`, so the name is device-relative on every supported HA version. It is also a Bronze quality-scale rule and `manifest.json` claims `platinum`.
3. Existing installs must keep their current `entity_id`s.

## 1. Validation: existing registry entries are not renamed (done)

Checked on HA 2026.12.0 (the version in `.venv`) before writing this plan.

**Code reading**

- Platform setup (`helpers/entity_platform.py`, `_async_add_entity`) calls `entity_registry.async_get_or_create(...)`.
  For an existing `unique_id` this only refreshes `original_name`, `object_id_base`, `has_entity_name`, etc.
- `entity_id` is generated only for new registry entries.
- The only caller of `async_regenerate_entity_id` is the websocket command behind the UI's "recreate entity IDs" action, which is user initiated.

**Experiment (throwaway test, deleted afterwards)**

The test pre-seeded the registry with the old entry (`unique_id=HD21212121_HS`, `entity_id=binary_sensor.basement_system_system_home_state`).
It then loaded the config entry with `S30HomeStateBinarySensor.name` patched to `"Home state"`, with `has_entity_name` both `False` and `True`.

| Scenario | has_entity_name | entity_id | friendly_name |
|---|---|---|---|
| Existing registry entry | False | `binary_sensor.basement_system_system_home_state` (unchanged) | `System Home state` |
| Existing registry entry | True | `binary_sensor.basement_system_system_home_state` (unchanged) | `System Home state` |
| Fresh install | False | `binary_sensor.basement_system_home_state` | `System Home state` |
| Fresh install | True | `binary_sensor.basement_system_home_state` | `System Home state` |

Conclusions:

- `entity_id`s of registered entities do not change, and new installs get the shorter id.
- What does change for existing users is the **friendly name** (`System System_home_state` becomes `System Home state`) and the registry's `original_name`.
  This affects dashboards that show the friendly name, voice assistant names, and templates that use `friendly_name`.
  User-customised names (`name` in the registry) are untouched.
  Call it out in `release_notes.md`.

Deferred: the same behaviour on the minimum supported HA (`hacs.json` says 2026.9.0) is out of scope for this change.
`pytest-homeassistant` starts at 2026.11.0, so it cannot be tested here. Review the minimum version before release (see §5).
Only 2026.12.0 was checked, and the area/device prefixing in ids is version-dependent.

## 2. Current naming patterns (from `tests/snapshots/*.ambr`, 259 entities)

| Group | Device | Current `original_name` | Current entity_id | New name | New entity_id |
|---|---|---|---|---|---|
| System | `System` | `System_home_state` | `basement_system_system_home_state` | `Home state` | `basement_system_home_state` |
| Zone (sensor/number/select/binary_sensor) | `System_Basement` | `System_Basement_defrost` | `system_basement_system_basement_defrost` | `Defrost` | `system_basement_defrost` |
| Equipment parameter / diagnostic | `System Furnace`, `System Air Conditioner`, `System Zoning Controller (zone 1 to 4)`, `System Ventilator` | `System_par_iu_Cooling_Indoor_Blower_ON_Delay` | `basement_system_furnace_system_par_iu_cooling_indoor_blower_on_delay` | `Cooling Indoor Blower ON Delay` | `basement_system_furnace_cooling_indoor_blower_on_delay` |
| BLE sensors | `System Basement`, `System air_sensor` | `System Basement battery` | `system_basement_battery` (HA already strips the device prefix) | `Battery` | unchanged |
| Climate | zone device | `System_Basement` | `climate.system_basement` | `None` (the device is the entity) | unchanged |
| Weather (`wt_env`) | `KL20H56000` | `System wt env dewpoint` | `sensor.basement_system_wt_env_dewpoint` | `Weather dew point` | `sensor.basement_system_weather_dew_point` |

Because the device name already carries the system / zone / equipment name, the entity name should only be the *what*.

## 3. Proposed names

Sentence case, no underscores, per HA convention.

- **binary_sensor.py**
  - `Home state`, `Internet status`, `Relay server`, `Cloud connected`
  - `Heat pump low ambient lockout`, `Auxiliary heat high ambient lockout`
  - Zone runtime: `Fan running`, `Auxiliary heat`, `Defrost`
  - BLE: `Comm status`, plus each sensor's own name, sentence-cased (see Rules)
- **button.py**: `Parameter update`, `Reset smart hub`, `Parameter reset`
- **climate.py**: no name (`_attr_name = None`), so the entity takes the zone device's name
- **number.py**
  - `Diagnostic level`, `Dehumidification overcooling`, `Circulate time`, `Ventilate now`
  - Zone: `Humidification setpoint`, `Dehumidification setpoint`
  - Equipment parameters: `parameter.name` as reported by the S30 (drop the `par_<eq>` prefix)
- **select.py**: `Humidity mode`, `Dehumidification mode`, `Ventilation mode`, `HVAC mode`, plus equipment parameters (`parameter.name`)
- **sensor*.py**
  - `Outdoor temperature`, `Temperature`, `Humidity`, `Demand`, `Humidity operation`
  - `Inverter energy`, `Alert`, `Active alerts`, `WiFi RSSI`
  - Diagnostics: `diagnostic.name` as reported by the S30 (drop the `<eq>_` prefix)
  - Reminders: `<kind> reminder` (for example `Filter 1 reminder`, `Humidifier pad reminder`)
  - BLE / IAQ: the sensor's own name, sentence-cased (see Rules)
  - Weather (`wt_env`): `Weather <sensor name>` (for example `Weather dew point`)
- **switch.py**: `Ventilation`, `Allergen defender`, `Manual away mode`, `Smart away enable`, `Zoning enable`, `Parameter safety`

Rules:

- Device-table names (BLE sensors such as `alarm_status`, `ble rssi`, `pm25 sta`) are sentence-cased for the entity name: first letter upper case, underscores replaced by spaces (`Alarm status`, `Ble rssi`, `Pm25 sta`). HA slugifies the name, so entity ids are unchanged.
- Acronyms keep their conventional upper case: `RSSI`, `BLE RSSI`, `CO2`, `VOC`, and `PM25` (not `PM2.5`, whose slug would change the entity id to `pm2_5_sta`). Example: `Co2 sta` becomes `CO2 sta`.
- Parameter and diagnostic names come from the device, so no translation is possible for them.
  For the static names, `strings.json` entity translations could be a later follow-up.
- Names only need to be unique per device and domain (HA appends `_2` on a clash, as it does today).
  Before merging, run a script over the new snapshots to confirm no `(domain, device, name)` collisions, for example a parameter and a diagnostic with the same text on the same device.

## 4. Implementation steps

4.1 **Mixin** (done)
   - Add `_attr_has_entity_name = True` to `S30BaseEntityMixin` in `base_entity.py`.
   - Confirm in a test that it wins over `Entity`'s default (mixin is first in the MRO).
4.1a **Log name property** (done; one small, behaviour-neutral change, before any platform work)
   - Add a `log_name` property to `S30BaseEntityMixin` in `base_entity.py` that returns `self.entity_id or self.unique_id`.
     After the entity is added it is the full entity ID (area, device and name). Before that (for example in `__init__`, and in tests that build entities without adding them to `hass`) it is the `unique_id`.
   - Add a test for the property: before add it returns `unique_id`, after add it returns `entity_id`.
   - Do not change any log or error text in this step. Each platform's log and error text is switched in its own 4.2 conversion.
   - Logs and `HomeAssistantError` messages use `self._myname` today (about 124 log and error lines; about 313 `_myname` references in total, including non-log uses). A bare short name such as `Defrost` would lose the system, zone and device context, which is why `log_name` is needed.
4.1b **Switch logs per platform** (part of each platform's 4.2 conversion; button done, the rest pending)
   - Replace `myname [%s]` / `name [%s]` in that platform's logs and error messages with `entity [%s]` using `self.log_name`, so the format can later change in one place.
     Error messages are shown in the HA UI, so they will now show the entity ID (for example `button.basement_system_parameter_update`) instead of the old name. This is intended; mention it in the release notes.
   - Move that platform's `Create X ...` debug logs from `__init__` to `async_added_to_hass`, where `entity_id` is set and `log_name` gives the full ID.
     If a log is needed in `__init__`, log the class name and `unique_id` instead, because `entity_id` is still `None` there.
   - The button conversion already in progress logs `self.name`; switch it to `self.log_name` as part of the button step.
   - Update the matching `tests/conftest.py` log assertions (`name [{entity._myname}]` and `name [{entity.name}]`, at lines 758, 772 and 785) to `entity [{entity.log_name}]` in the same PR as the platform they check.


4.2 **Convert each platform**
   - Order: binary_sensor, switch, button, number, select, sensor (all `sensor_*.py`), climate.
   - Status: binary_sensor done (`binary_sensor.py`, `binary_sensor_ble.py`); button done; sensor done (`sensor.py`, `sensor_ble.py`, `sensor_iaq.py`, `sensor_wifi.py`, `sensor_wt_env.py`, `sensor_reminder.py`), done ahead of switch, number and select at the user's request; climate done (`climate.py`, `_attr_name = None`); switch done (`switch.py`, `const.py` log text); number done (`number.py`, `const.py` log text, `tests/conftest.py` assertion); select done (`select.py`, `const.py` log text, `tests/conftest.py` assertions, `tests/test_select_humidity_mode.py`). Step 4.2 complete for all platforms.
   - Per entity: replace `self._myname = ...` with `_attr_name` (class-level when static), delete the `name` property, and remove `_myname` (logs and errors switch to `log_name` per step 4.1b).
   - Remove the helpers' name-building code once unused (`helper_create_equipment_entity_name`, and the name use of `helper_create_zone_entity_name`; it is still needed for the zone device name).
   - Number zone setpoints are done: `HumidifySetpointNumber` and `DehumidifySetpointNumber` use class-level `_attr_name` ("Humidification setpoint", "Dehumidification setpoint").


4.2a **BLE device suffix** (done)
   - Zone sensors are much more common than BLE sensors and are the primary reference even on systems with both, so the zone sensors keep their plain names (`Temperature`, `Humidity`) and the clean ids `sensor.system_basement_temperature` / `..._humidity`.
   - To remove the collision with the BLE sensors, give the BLE devices a model-specific suffix held in the BLE metadata, next to each model's sensor lists: for example `lennox_22v25_device_suffix = "Sensor"`, `lennox_21p02_device_suffix = "Air quality"`, `lennox_22v26_device_suffix = "Repeater"` (suffix wording to be confirmed).
   - `S40BleDevice.register_device` (`device.py`) builds the name as `f"{system.name} {deviceName} {suffix}"`. An unknown model gets no suffix. Decide a fallback for an empty `deviceName` (`helpers.py:88-91` only filters thermostats and devices without a model number).
   - Fresh installs then get BLE ids such as `sensor.system_basement_sensor_temperature`. Existing installs keep their registered BLE ids (`sensor.system_basement_temperature`), so nothing changes for them except the friendly names of the BLE entities.
   - Do this in the same release as 4.2, so fresh installs never see the colliding ids. The snapshots then show the BLE `entity_id`s with the suffix and the zone sensors without a `_2`; `compare_ambr.py` should report no remaining collisions.
4.3 **Tests**
   - The `tests/conftest.py` log assertions are updated per platform in step 4.1b.
   - `tests/test_select_humidity_mode.py:41` asserts the old full name; update it.
   - Regenerate the snapshots (`pytest --snapshot-update`) and review the git diff against the old `.ambr` files.
     The diff should only show:
     - `entity_id` (in both the `-entry` and `-state` blocks) and the matching test ids in the `# name:` headers. Blocks can also move, because syrupy sorts them by entity id.
     - `original_name` and `object_id_base`.
     - `has_entity_name` going from `False` to `True`.
     - `friendly_name` in the state blocks.
   - Any other change in the diff (`unique_id`, `device_id`, attributes, states, capabilities) is unintended and needs explaining.
   - Log and error text is not part of the snapshots, so the `log_name` change should not appear in the diff. If it does, investigate.
   - A one-off script can also check the mapping: old and new entries match one-to-one by `unique_id`, and only the fields above differ.
   - If the existing-registry guard (§1) is added, it must still pass.
4.4 **Docs**
   - README entity patterns (lines ~359-756, such as `sensor.<system_name>_<zone_name>_temperature`, `binary_sensor.<system_name>_home_state`) and the `docs/*.md` examples describe the old ids.
   - Update them to the new pattern, and state clearly that existing installs keep their current ids.
   - Add a `release_notes.md` entry: friendly names change, entity ids of existing entities do not, new installs get shorter ids, and how to regenerate ids if wanted (HA entity settings, "Recreate entity IDs").
4.5 **Verification before release**
   - Full test run and `pre-commit run --all-files`.
   - Manual upgrade check on a real HA instance with an existing registry: ids unchanged, entities still available, history intact.

## 5. Risks and open questions

- **Friendly-name change for existing users.**
  Not an id change, but visible (dashboards, voice, templates). Release-note it.
- **Zone vs BLE sensor id collisions (new installs only).**
  A zone device (`System_Basement`) and a BLE sensor device (`System Basement`) slug to the same prefix, so zone `Temperature` / `Humidity` and the BLE `Temperature` / `Humidity` both want `sensor.system_basement_temperature` / `..._humidity`.
  HA gives the second one `_2` (in the snapshot the BLE sensors get it), and which one depends on setup order.
  Existing installs are unaffected (registered ids are kept), but fresh installs get unstable, ambiguous ids.
  Decision: keep the zone sensor names and suffix the BLE device names from the BLE metadata (step 4.2a).
- **Min HA version.**
  Id composition (`area + device + entity`) was only verified on 2026.12.0. `pytest-homeassistant` starts at 2026.11.0, so 2026.9.0 cannot be tested in this repo.
  Review the minimum supported version before release.
- **Weather (`wt_env`) entities.**
  Dropping the `wt_env` prefix gives generic names (`Humidity`, `Dew point`) on a device that may not make the context obvious.
  Keep `Weather ...` in the name.
- **Device names.**
  Done: all device names (system, zone, equipment, ventilator and BLE) use `helper_create_device_name`, which replaces underscores with spaces. Entity ids are unchanged; only friendly names and device names change.
- **Icons.**
  Still future work (existing repo note); don't mix it into these PRs.
- **Scope of PRs.**
  Suggest one PR per platform to keep snapshot diffs reviewable (about 260 entities in total).

## 6. Release notes (draft)

Bug fix (commit `114c434`, not yet released):

- Humidification and dehumidification setpoint numbers are no longer created for inactive zones. Previously an inactive zone with the option enabled got a setpoint attached to a device that was never registered, so Home Assistant created an extra device named after the config entry (for example `localhost:8082`). Existing installs will lose that device after upgrading; the setpoint entities for active zones are unchanged.
  This bug was introduced in `08089be` (2025-05-08, "add humidity mode both") and has shipped in every release since 2025.5.0, including 2026.12.0.

Entity naming (section 4.4 entry, to be filled in as platforms are converted):

- Friendly names change for existing entities; `entity_id`s of existing entities do not. New installs get shorter ids.
- To regenerate ids, use Home Assistant's "Recreate entity IDs" action in the entity settings.
