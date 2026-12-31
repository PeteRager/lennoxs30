# Lennox S30 Equipment Parameters

**WARNING** improperly setting equipment parameters could render your HVAC system inoperable - please use caution and write down old values before changing and review this document.

This feature is in Beta, as we learn how to better use it, the methods and entities may change. If you use this beta, please provide feedback and your use cases.

Please raise issues and post in this discussion topic:

https://github.com/PeteRager/lennoxs30/discussions/197

## What are Equipment Parameters

Equipment Parameters are the tuning parameters for your HVAC system. They are also settable from the Lennox Panel in Settings / Advanced Settings / Dealer Control Panel / Equipment.

## How does it work and not work?

There is some varying behavior that we are trying to understand, as not all equipment parameters seems to function the same.

When some equipment parameters are set via the S30 Dealer Control Panel, the systems goes through a Test cycle - which pauses the current HVAC cycle and then resumes the HVAC cycle. This process typically takes 1 minute 3 seconds. You may want to experiment using the panel first.

Like when parameters are set via the Integration, the system goes through a Test cycle. Sometimes, this process takes **4 minutes** before the panel become operable! Please do not panic when this happens (like I did). You can always reset the panel by power cycling the S30 (using the breaker.) We did find a special command, that seems to accelerate this and created a Button entity.

Part of what we need to figure out is how the different parameters behave and when to use the button.

## How to Enable

Go into the integration configuration and check the "BETA - Equipment Parameters" option and reload the integration. This option is available for both local and cloud connections.

You may want to enable message logging so that message are captured if problems are encountered.

https://github.com/PeteRager/lennoxs30#reporting-bugs

## Entities Created

There are two type of entities created; Number Entities for numeric parameters like CFM, Temp Offset, etc; Select Entities for parameters that have different options (on/off, timed/continous, etc.) The entities are created under the devices and are categorized as Configuration.

Here's an example of the entities created under the main S30 device. Not all devices have parameters.

![plot](../doc_images/eq_parameters_device.png)

Parameters in Lovelace

![plot](../doc_images/eq_parameters_lovelace.png)

## Entities

### Switch Parameter Safety

`switch.<system_name>_parameter_safety`

In order to prevent accidental setting of parameters, a parameters safety switch is created.

When the switch is on (its default), attempts to set parameters will be rejected. When the switch is off parameters can be set. The safety will automatically turn back on after 60 seconds.

### Button Parameter Update

`button.<system_name>_parameter_update`

After setting parameters, if the system goes through at 4 minute testing cycle, then you may want to use this button to accelerate the process. During system test, we saw that setting the parameter and then pressing the button made the S30 go through its standard 1 minute testing cycle.

### Button Parameter Reset

Button.\<systemname\>\_\<equipmentname\>\_Parameter_Reset

Resets the parameters of one piece of equipment to their defaults. This is the same as the reset on the Lennox Panel in Settings / Advanced Settings / Service Control Center / Comm. Equip, for example **Reset Zoning Control**. The parameter safety switch must be turned off before pressing the button.

The button is currently only created for the zoning controller, where it is attached to the Zoning Controller device. That is the only equipment the reset has been tested on.

**WARNING** the reset changes parameters, write down your values before using it. When tested on an S40 with a zoning controller:

- The zone **Temp Reading Calibration** parameters returned to 0.
- **Balance Point Control** on the main S30 device changed to Disabled.
- Other parameters, including the zone CFM parameters, did not change.
- The system goes through a commissioning cycle that takes about 30 seconds. The S30 does not reboot.

The button does not put these parameters back, set them again after the reset.

A use case for the button: after a power outage a zoning controller may report its zone parameters as disabled, see [Disabled Parameters](#disabled-parameters). A restart of the S30 does not bring them back, the reset does.

### Number Parameters

Number.\<systemName\>\_par\_\<ParameterName\>

Number entities are created for numeric equipment parameters. The limits on the parameters should be the same as the S30 panel as well as the increment.

### Select Parameters

Select.\<systemName\>\_par\_\<ParameterName\>

Select entities are created for numeric equipment parameters. The selections available should be the same as the S30 panel.

### Disabled Parameters

The S30 reports each parameter as enabled or disabled. A parameter is disabled when it does not apply to the current configuration, the panel hides it or shows it greyed out. For example, the balance point temperatures are disabled while **Balance Point Control** is set to Disabled.

- Entities are only created for parameters that are enabled when the integration starts. If a parameter becomes enabled later, reload the integration to create its entity.
- If the S30 reports that a parameter with an entity has become disabled, the entity becomes **unavailable**. It becomes available again when the S30 reports the parameter as enabled.

A parameter entity that is unexpectedly unavailable while the rest of the system is available can be used to detect a problem. For example, after a power outage a zoning controller may report its zone parameters as disabled until **Reset Zoning Control** is run from the panel or with the [Parameter Reset button](#button-parameter-reset).

## Services

### Set Zone Test Parameter

This service places a Zoning parameters into Test Mode allowing you to manipulate the Zone CFM directly. This is only supported for Zone Systems and only supports the Zoning CFM Parameters for Blower, Heating, Cooling. The service takes the following parameters:

1. Entity Id - The equipment parameter number entites for the Zone CFM parameter to target
2. Value - The value to set the parameter to
3. Enable - Turns zone testing on or off for this parameter

Note: It is unclear what happens when Zone Testing is left on for a while. It is possible the blower keeps going regardless of the HVAC cycle?

Note: Make sure you disable zone testing by callnig the service with enable = False when done.

![plot](../doc_images/zoneTest.png)

## Known Parameters Behaviors

| Parameter                                        | Description                                                 | Behavior                                                                            | Nontes |
| ------------------------------------------------ | ----------------------------------------------------------- | ----------------------------------------------------------------------------------- | ------ |
| number.<system_name>_<equipment_name>_continuous_indoor_blower_airflow | Sets the blower CFM when the Fan is On or in Circulate Mode | Puts system into 4 minute test cycle or 1 minute with parameter update button press | None   |
