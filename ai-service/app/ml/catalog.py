"""
Root causes the model is trained to recognise.

Each entry is used three ways:
  * the simulator reads `progression` and `consequences` to generate training histories,
  * the trainer uses the ids as class labels,
  * the predictor uses the text fields to explain the result to the driver.

`consequences` maps a prognosis system (see SYSTEMS) to the daily hazard of that outcome when the
fault is at full severity. The simulator turns these into 30-day risk labels.
"""
from dataclasses import dataclass, field

SEVERITY_LADDER = ["OK", "LOW", "MEDIUM", "HIGH", "CRITICAL"]

# Outcomes the prognosis head predicts, with the text shown to the driver.
SYSTEMS = {
    "overheating": "Engine overheats (temperature gauge in the red, possible boil-over)",
    "engine_damage": "Internal engine damage (head gasket, warped cylinder head or bearing wear)",
    "catalytic_converter": "Catalytic converter damage from unburnt fuel",
    "ignition": "Misfires spread or get worse",
    "breakdown": "Breakdown: stalling, cutting out or failing to start",
    "emissions": "Fails an emissions / roadworthiness test",
    "transmission": "Transmission damage",
    "electrical": "Battery or electrical failure",
}

# Fault codes the model sees as individual features (the rest only count towards totals).
DTC_VOCAB = [
    "P0100", "P0101", "P0113", "P0115", "P0117", "P0118", "P0128", "P0130", "P0133", "P0171",
    "P0172", "P0217", "P0219", "P0300", "P0301", "P0302", "P0303", "P0304", "P0305", "P0306",
    "P0325", "P0335", "P0340", "P0401", "P0420", "P0442", "P0455", "P0480", "P0500", "P0505",
    "P0506", "P0507", "P0520", "P0524", "P0562", "P0606", "P0700",
]


@dataclass(frozen=True)
class RootCause:
    id: str
    title: str
    system: str
    severity: str                       # severity once the fault is fully developed
    mechanism: str                      # "how it happened"
    contributing: list[str]             # what usually leads to it
    actions: list[str]                  # how to proceed, most urgent first
    related_dtcs: list[str]
    key_metrics: list[str]              # metrics shown as evidence (see features.METRICS)
    progression: tuple[float, float]    # days from onset to full severity (min, max)
    consequences: dict[str, float] = field(default_factory=dict)
    critical_note: str = ""             # what "critical" means for this fault
    can_become_critical: bool = True


CAUSES: list[RootCause] = [
    RootCause(
        "healthy", "No fault detected", "General", "OK",
        "Readings and fault-code history match a healthy engine.",
        [], ["Keep up regular servicing (oil, coolant, filters)."],
        [], [], (1, 1), {}, can_become_critical=False,
    ),
    RootCause(
        "thermostat_stuck_open", "Thermostat stuck open", "Cooling", "LOW",
        "The thermostat is not closing, so coolant runs through the radiator all the time. The engine "
        "warms up slowly and runs cold, especially at speed when air rushes through the radiator.",
        ["Thermostat worn out with age", "Debris or scale holding the valve open", "Wrong thermostat fitted"],
        ["Replace the thermostat (and gasket); it is a cheap part.",
         "Top up or refresh the coolant while the system is open.",
         "Clear the code and confirm the engine now reaches 85–95 °C on a drive."],
        ["P0128"], ["cruiseCoolantAvg", "coolantAvg"], (20, 200),
        {"emissions": 0.004, "engine_damage": 0.0004},
        can_become_critical=False,
    ),
    RootCause(
        "thermostat_stuck_closed", "Thermostat stuck closed", "Cooling", "CRITICAL",
        "The thermostat is not opening fully, so hot coolant cannot reach the radiator. Temperature climbs "
        "under load and at speed, and it can overheat within minutes.",
        ["Thermostat failed with age", "Corrosion from old or wrong coolant"],
        ["Stop driving if the gauge goes above normal; let the engine cool before opening the cap.",
         "Replace the thermostat and flush the cooling system.",
         "Pressure-test for head-gasket damage if it has already overheated."],
        ["P0217"], ["coolantMax", "cruiseCoolantAvg", "coolantAvg"], (2, 25),
        {"overheating": 0.08, "engine_damage": 0.03, "breakdown": 0.03},
        "the engine overheats",
    ),
    RootCause(
        "coolant_leak", "Coolant leak / low coolant", "Cooling", "HIGH",
        "Coolant is slowly escaping, so there is less fluid to carry heat away and air pockets form. "
        "Temperatures creep up over weeks and swing up and down as air passes the sensor.",
        ["Leaking radiator, hose or clamp", "Weeping water-pump seal", "Cracked expansion tank or cap not sealing"],
        ["Check the coolant level with the engine cold and top up with the correct coolant.",
         "Look for wet spots, white crust or a sweet smell around hoses, radiator and pump.",
         "Have the system pressure-tested and the leak repaired."],
        ["P0217", "P0115"], ["coolantAvg", "coolantStd", "coolantMax"], (15, 120),
        {"overheating": 0.06, "engine_damage": 0.02, "breakdown": 0.02},
        "the engine overheats",
    ),
    RootCause(
        "radiator_fan_failure", "Radiator cooling fan not working", "Cooling", "HIGH",
        "At speed, air flowing through the radiator keeps the engine cool, so it looks fine on the road. "
        "In traffic or at idle there is no airflow without the fan, so the temperature climbs.",
        ["Burnt-out fan motor", "Failed fan relay or blown fuse", "Damaged wiring or connector", "Faulty fan temperature switch"],
        ["Avoid long idling and heavy traffic until fixed.",
         "Check the fan fuse and relay; with the engine hot the fan should spin.",
         "Replace the fan motor, relay or wiring as needed."],
        ["P0480", "P0217"], ["idleCoolantAvg", "coolantMax"], (5, 60),
        {"overheating": 0.06, "engine_damage": 0.015, "breakdown": 0.015},
        "the engine overheats in traffic",
    ),
    RootCause(
        "water_pump_failure", "Water pump failing", "Cooling", "CRITICAL",
        "The water pump is not moving enough coolant: the impeller is worn or the bearing is going. "
        "Heat builds fastest at high rpm and load, and the pump can seize or leak suddenly.",
        ["Worn impeller or bearing (age/mileage)", "Old coolant causing corrosion", "Timing/drive belt problems"],
        ["Limit driving; watch the temperature gauge closely.",
         "Check for coolant weeping from the pump's weep hole and for bearing noise.",
         "Replace the water pump (often with the timing belt on engines that drive it)."],
        ["P0217"], ["coolantAvg", "cruiseCoolantAvg", "coolantMax"], (10, 90),
        {"overheating": 0.08, "engine_damage": 0.025, "breakdown": 0.04},
        "the engine overheats or the pump seizes",
    ),
    RootCause(
        "ect_sensor_fault", "Coolant temperature sensor fault", "Cooling", "MEDIUM",
        "The coolant temperature sensor or its wiring is giving false readings, such as impossible jumps to "
        "-40 °C or 139 °C. The ECU and the gauge can no longer tell how hot the engine really is.",
        ["Failed sensor", "Corroded connector", "Chafed or broken wiring"],
        ["Confirm the real engine temperature (feel the upper hose, or use an infrared thermometer).",
         "Inspect the sensor connector and wiring.",
         "Replace the coolant temperature sensor."],
        ["P0115", "P0117", "P0118"], ["implausibleRate", "coolantStd"], (5, 120),
        {"overheating": 0.01, "breakdown": 0.006, "emissions": 0.006},
        can_become_critical=False,
    ),
    RootCause(
        "ignition_coil_failure", "Ignition coil failing on one cylinder", "Ignition", "CRITICAL",
        "The ignition coil on one cylinder is breaking down internally, so its spark is weak or missing. "
        "That cylinder misfires, the engine shakes at idle and unburnt fuel goes into the exhaust.",
        ["Coil insulation cracked by heat and age", "Worn spark plug overloading the coil", "Oil or water in the plug well"],
        ["Avoid hard acceleration and long trips; a flashing check-engine light means stop.",
         "Swap the coil with a neighbouring cylinder: if the misfire follows the coil, replace it.",
         "Replace the spark plug on that cylinder at the same time."],
        ["P0301", "P0302", "P0303", "P0304", "P0305", "P0306", "P0300"],
        ["idleRpmStd", "idleRpmAvg"], (7, 60),
        {"ignition": 0.05, "catalytic_converter": 0.03, "breakdown": 0.01, "emissions": 0.02},
        "misfires become constant and start damaging the catalytic converter",
    ),
    RootCause(
        "worn_spark_plugs", "Worn spark plugs", "Ignition", "HIGH",
        "The spark plugs are worn, so the gap is too wide and the spark weakens. Misfires come and go on "
        "different cylinders, mostly under load or at idle, and get slowly worse.",
        ["Plugs past their service interval", "Carbon or oil fouling", "Incorrect plug type"],
        ["Replace all spark plugs with the type the manufacturer specifies.",
         "Inspect the coils and plug wires while the plugs are out.",
         "Clear the codes and recheck after a few drives."],
        ["P0300", "P0301", "P0302", "P0303", "P0304"], ["idleRpmStd", "cruiseLoadAvg"], (60, 300),
        {"ignition": 0.03, "catalytic_converter": 0.015, "emissions": 0.015, "breakdown": 0.003},
        "misfires become frequent",
    ),
    RootCause(
        "vacuum_leak", "Vacuum (intake air) leak", "Fuel and air metering", "MEDIUM",
        "Air is entering the engine after the airflow sensor, through a cracked hose or a leaking gasket. "
        "The ECU cannot account for that air, so the mixture runs lean and the idle is high and unsteady.",
        ["Cracked or disconnected vacuum hose", "Leaking intake manifold gasket", "Faulty PCV valve or brake-booster hose"],
        ["Listen for hissing around the intake with the engine idling.",
         "Have a smoke test done to find the leak.",
         "Replace the cracked hose or gasket."],
        ["P0171", "P0507", "P0300"], ["idleRpmAvg", "idleLoadAvg", "idleRpmStd"], (10, 150),
        {"ignition": 0.01, "emissions": 0.02, "breakdown": 0.005, "catalytic_converter": 0.003},
        "lean misfires",
    ),
    RootCause(
        "dirty_maf_sensor", "Dirty or failing MAF sensor", "Fuel and air metering", "MEDIUM",
        "The mass-airflow sensor is coated with dirt or oil, so it under-reads the air coming in. The ECU "
        "adds too little fuel, so the engine hesitates and calculated load looks low for the throttle opening.",
        ["Dirty or oiled air filter", "Air filter missing or badly fitted", "Sensor ageing"],
        ["Replace the air filter if it is dirty.",
         "Clean the MAF sensor with MAF-safe spray (never touch the element).",
         "Replace the MAF sensor if the code returns."],
        ["P0101", "P0100", "P0171"], ["loadPerThrottle", "idleLoadAvg"], (60, 300),
        {"emissions": 0.015, "ignition": 0.005, "breakdown": 0.005},
        can_become_critical=False,
    ),
    RootCause(
        "fuel_delivery_weak", "Weak fuel delivery (pump or filter)", "Fuel system", "HIGH",
        "The fuel pump or a clogged filter cannot supply enough fuel when the engine works hard. The "
        "mixture goes lean under load, so the car loses power climbing hills or overtaking and may cut out.",
        ["Clogged fuel filter (dirty fuel)", "Fuel pump wearing out", "Often running on a near-empty tank, which overheats the pump"],
        ["Avoid running the tank low; refuel at reputable stations.",
         "Have the fuel pressure tested under load.",
         "Replace the fuel filter, then the pump if pressure is still low."],
        ["P0171", "P0300"], ["cruiseLoadAvg", "stallRate", "loadPerThrottle"], (20, 150),
        {"breakdown": 0.05, "ignition": 0.01, "engine_damage": 0.003},
        "the engine cuts out under load or will not start",
    ),
    RootCause(
        "o2_sensor_aging", "Oxygen sensor ageing", "Emissions", "LOW",
        "The upstream oxygen sensor responds slowly, so the ECU's fuel corrections lag. Fuel economy and "
        "emissions get worse, and the catalytic converter works harder.",
        ["Normal sensor ageing", "Contamination from oil or coolant burning", "Exhaust leak near the sensor"],
        ["Check for exhaust leaks before the sensor.",
         "Replace the upstream oxygen sensor.",
         "Fix any oil or coolant burning first, or the new sensor will foul too."],
        ["P0133", "P0130"], [], (60, 400),
        {"emissions": 0.02, "catalytic_converter": 0.01},
        can_become_critical=False,
    ),
    RootCause(
        "catalyst_degraded", "Catalytic converter worn out", "Emissions", "MEDIUM",
        "The catalytic converter no longer stores and converts exhaust gases efficiently. This usually "
        "follows a long period of misfires or rich running that overheated it.",
        ["Earlier misfires sending unburnt fuel into the exhaust", "Oil or coolant burning", "Age"],
        ["Fix any misfire or fuelling fault first, or a new converter will fail too.",
         "Check the downstream oxygen sensor and for exhaust leaks.",
         "Replace the catalytic converter if efficiency stays low."],
        ["P0420"], [], (60, 400),
        {"emissions": 0.05, "breakdown": 0.003},
        can_become_critical=False,
    ),
    RootCause(
        "evap_leak", "Fuel vapour (EVAP) leak", "Emissions", "LOW",
        "The sealed fuel-vapour system has a leak, most often a loose or worn fuel cap, so fuel vapour escapes.",
        ["Fuel cap loose, missing or with a worn seal", "Cracked EVAP hose", "Faulty purge or vent valve"],
        ["Tighten the fuel cap until it clicks, or replace a worn cap.",
         "Clear the code and drive for a few days.",
         "If it returns, have an EVAP smoke test done."],
        ["P0455", "P0442"], [], (5, 200),
        {"emissions": 0.02},
        can_become_critical=False,
    ),
    RootCause(
        "idle_control_fault", "Idle control / dirty throttle body", "Air intake", "MEDIUM",
        "Carbon has built up in the throttle body, or the idle-air control valve is sticking, so not enough "
        "air gets past at idle. Idle speed sags and the engine can stall at junctions.",
        ["Carbon build-up in the throttle body", "Sticking idle-air control valve", "Unplugged or failing valve connector"],
        ["Clean the throttle body and idle-air control valve.",
         "Run an idle relearn procedure after cleaning.",
         "Replace the idle-air control valve if idle stays low."],
        ["P0505", "P0506"], ["idleRpmAvg", "lowIdleRate", "idleRpmStd"], (30, 200),
        {"breakdown": 0.02},
        "the engine stalls regularly at idle",
    ),
    RootCause(
        "vss_fault", "Vehicle speed sensor fault", "Transmission", "MEDIUM",
        "The vehicle speed sensor signal drops out: the ECU sees 0 km/h while the engine is clearly "
        "driving the car. Speedometer, gear shifts and ABS can all misbehave.",
        ["Failed speed sensor", "Damaged wiring or connector", "Worn sensor drive gear"],
        ["Check whether the speedometer drops to zero while driving.",
         "Inspect the speed-sensor connector and wiring.",
         "Replace the vehicle speed sensor."],
        ["P0500"], ["dropoutRate"], (5, 120),
        {"transmission": 0.01, "breakdown": 0.002},
        can_become_critical=False,
    ),
    RootCause(
        "crank_cam_sensor", "Crankshaft / camshaft position sensor failing", "Engine management", "HIGH",
        "The crankshaft or camshaft position sensor drops out intermittently. Without it the ECU loses "
        "track of engine position and cuts spark and fuel, so the engine cuts out while driving.",
        ["Sensor failing with heat", "Damaged wiring near the exhaust", "Metal debris on the magnetic sensor tip"],
        ["Treat it as a breakdown risk: avoid motorways until fixed.",
         "Inspect and clean the sensor and its connector.",
         "Replace the sensor named by the fault code."],
        ["P0335", "P0340"], ["stallRate"], (10, 120),
        {"breakdown": 0.08},
        "the engine cuts out or will not restart",
    ),
    RootCause(
        "injector_leak_rich", "Running rich (leaking injector / high fuel pressure)", "Fuel system", "MEDIUM",
        "Too much fuel is reaching the cylinders, from a leaking injector or a faulty pressure regulator. "
        "The mixture runs rich, fuel economy drops and unburnt fuel overheats the catalytic converter.",
        ["Leaking or dirty injector", "Faulty fuel pressure regulator", "Coolant temperature sensor reading cold"],
        ["Check for a fuel smell or black smoke.",
         "Have the fuel pressure and injector balance tested.",
         "Clean or replace the leaking injector or regulator."],
        ["P0172", "P0300"], ["idleRpmStd"], (20, 200),
        {"catalytic_converter": 0.02, "emissions": 0.02, "engine_damage": 0.004},
        "the catalytic converter overheats",
    ),
    RootCause(
        "transmission_slip", "Transmission slipping", "Transmission", "HIGH",
        "The transmission is not transferring power fully: rpm rises without the matching gain in speed. "
        "Low or burnt fluid or worn clutches make it worse over time.",
        ["Low or old transmission fluid", "Worn clutch packs or bands", "Faulty shift solenoid"],
        ["Check the transmission fluid level and colour (burnt smell or dark = bad).",
         "Avoid heavy loads and hard acceleration.",
         "Have the transmission scanned and serviced by a specialist."],
        ["P0700"], ["cruiseRpmPerKph", "rpmAvg"], (20, 200),
        {"transmission": 0.06, "breakdown": 0.02},
        "the transmission stops engaging gears",
    ),
    RootCause(
        "egr_flow_low", "EGR flow insufficient", "Emissions", "LOW",
        "Carbon is blocking the exhaust-gas recirculation (EGR) valve or passages, so not enough exhaust "
        "gas is recirculated. Combustion runs hotter, NOx rises and the engine may knock under load.",
        ["Carbon build-up in the EGR valve or passages", "Failed EGR valve", "Vacuum supply problem"],
        ["Clean the EGR valve and passages.",
         "Check the vacuum line or electrical supply to the valve.",
         "Replace the EGR valve if it is stuck."],
        ["P0401"], [], (60, 400),
        {"emissions": 0.02, "ignition": 0.004},
        can_become_critical=False,
    ),
    RootCause(
        "low_oil_pressure", "Low oil pressure", "Lubrication", "CRITICAL",
        "Oil pressure is low or the pressure circuit is faulty. Without enough pressure the bearings and "
        "camshaft are not lubricated, and damage can happen within minutes.",
        ["Low oil level (leak or burning oil)", "Worn oil pump or bearings", "Blocked oil pickup", "Faulty oil pressure sensor"],
        ["Stop and check the oil level now; do not drive with the oil warning light on.",
         "Top up with the correct oil and look for leaks.",
         "Have the oil pressure measured with a mechanical gauge before driving further."],
        ["P0524", "P0520"], ["coolantAvg"], (5, 90),
        {"engine_damage": 0.1, "breakdown": 0.05},
        "the engine bearings are damaged",
    ),
    RootCause(
        "charging_system", "Charging system weak (alternator / battery)", "Electrical", "HIGH",
        "System voltage is dropping: the alternator is not charging properly or the battery cannot hold "
        "charge. Electronics misbehave and eventually the car will not start or will cut out.",
        ["Worn alternator or voltage regulator", "Slipping or worn drive belt", "Ageing battery", "Corroded battery terminals"],
        ["Clean and tighten the battery terminals.",
         "Have the battery and alternator output tested (about 13.8–14.5 V with the engine running).",
         "Replace the failing alternator, belt or battery."],
        ["P0562"], ["lowIdleRate"], (10, 150),
        {"electrical": 0.07, "breakdown": 0.05},
        "the battery goes flat and the car will not start",
    ),
]

CAUSE_IDS = [c.id for c in CAUSES]
BY_ID = {c.id: c for c in CAUSES}

# 30-day risk for a healthy car, per year of age (scaled in the simulator).
BASELINE_DAILY_HAZARD = 0.0003


def severity_for(cause: RootCause, fault_severity: float, days_to_critical: float | None) -> str:
    """Overall severity from the fault type, how developed it is and how soon it becomes critical."""
    if cause.id == "healthy":
        return "OK"
    idx = SEVERITY_LADDER.index(cause.severity)
    if fault_severity < 0.35:
        idx -= 1
    if fault_severity < 0.15:
        idx -= 1
    if cause.can_become_critical and days_to_critical is not None:
        if days_to_critical <= 3:
            idx = max(idx, SEVERITY_LADDER.index("CRITICAL"))
        elif days_to_critical <= 14:
            idx = max(idx, SEVERITY_LADDER.index("HIGH"))
    return SEVERITY_LADDER[max(1, min(idx, len(SEVERITY_LADDER) - 1))]
