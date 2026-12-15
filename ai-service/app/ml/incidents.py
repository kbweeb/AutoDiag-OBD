"""
What can happen to a car, and what each kind of event damages.

An incident (a crash, driving through flood water, bad fuel...) is something the driver tells us about;
the readings alone cannot know it happened. Each incident lists the parts it puts at risk, by impact zone
for collisions. Each part says why it is at risk, how damage to it would show up in the data the
car sends (a reading that rises or drops after the incident, or a fault code that appears), and what
to inspect by eye when the data cannot tell.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Check:
    """One way damage shows up in the data.

    kind: "rise" / "drop" (metric moved after the incident by at least `delta`, or is past `limit`
          when there is no "before"), "dtc" (one of `codes` reported since the incident),
          "dtc_prefix" (any code starting with one of `codes`, e.g. "B0" airbag codes),
          "new_codes" (at least `delta` distinct codes that were never seen before the incident).
    """
    kind: str
    metric: str = ""
    delta: float = 0.0
    limit: float | None = None
    codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Part:
    id: str
    name: str
    why: str                      # why this incident puts it at risk
    inspect: str                  # what to look at by hand
    checks: tuple[Check, ...] = ()
    causes: tuple[str, ...] = ()  # matching root causes in catalog.py
    critical: bool = False        # damage here can wreck the engine or strand the driver


MISFIRES = ("P0300", "P0301", "P0302", "P0303", "P0304", "P0305", "P0306")

PARTS: dict[str, Part] = {p.id: p for p in [
    # ---- front of the car
    Part("radiator", "Radiator and coolant hoses",
         "It sits right behind the front bumper, so a front impact often punctures it or cracks a hose.",
         "With the engine cold, check the coolant level and look under the front for green, pink or orange drips.",
         (Check("rise", "coolantAvg", 4, 100), Check("rise", "coolantMax", 6, 108), Check("dtc", codes=("P0217", "P0115"))),
         ("coolant_leak",), critical=True),
    Part("cooling_fan", "Radiator cooling fan",
         "It is mounted on the back of the radiator; when the radiator is pushed back the fan can jam, crack or lose its wiring.",
         "With the engine hot, the fan should spin. Listen for blades scraping the shroud.",
         (Check("rise", "idleCoolantAvg", 5, 103), Check("dtc", codes=("P0480",))),
         ("radiator_fan_failure",), critical=True),
    Part("ac_condenser", "A/C condenser",
         "It is the first heat exchanger behind the grille, in front of the radiator.",
         "Check the air-conditioning still blows cold and look for oily residue on the condenser."),
    Part("charging", "Battery, alternator and their wiring",
         "On most cars the battery and alternator sit at the front of the engine bay, where a crash can loosen them.",
         "Check the battery is still clamped down and the terminals and alternator plug were not knocked loose.",
         (Check("dtc", codes=("P0562",)), Check("rise", "lowIdleRate", 5, 10)),
         ("charging_system",)),
    Part("intake", "Air filter box, intake hose and airflow sensor",
         "The intake runs along the front of the engine bay; a crack or an unplugged sensor lets in unmeasured air.",
         "Check the air-filter box and intake hose for cracks and that the airflow (MAF) sensor plug is pushed in.",
         (Check("dtc", codes=("P0100", "P0101", "P0113", "P0171")), Check("rise", "idleRpmAvg", 80, 1050)),
         ("vacuum_leak", "dirty_maf_sensor")),
    Part("engine_mounts", "Engine and gearbox mounts",
         "The force of an impact goes through the engine, which can tear its rubber mounts.",
         "Look for torn or split rubber on the mounts, and feel for new vibration in the cabin at idle.",
         (Check("rise", "idleRpmStd", 15, 45),)),
    Part("front_crash_sensors", "Airbag crash sensors and module",
         "Front crash sensors sit behind the bumper; after an impact they often store a fault even if the airbags did not open.",
         "If the airbag light is on, the crash sensors or module need checking. Deployed airbags mean the module must be replaced.",
         (Check("dtc_prefix", codes=("B0",)),)),
    Part("engine_bay_wiring", "Engine-bay connectors and ignition wiring",
         "The jolt of an impact can pull plugs half out of sensors and ignition coils, which sets new fault codes and misfires.",
         "Check every connector on top of the engine is fully clicked in, especially the ignition coils and sensors near the front.",
         (Check("new_codes", delta=1), Check("dtc", codes=MISFIRES)), ("ignition_coil_failure",)),
    Part("front_suspension", "Front suspension and steering",
         "Hitting something with a front wheel bends track rods and control arms.",
         "If the car pulls to one side or the steering wheel is off-centre, have the alignment, track rods and control arms checked."),
    Part("front_body", "Headlights, bonnet latch and bumper mounts",
         "They take the first hit.",
         "Check both headlights work and the bonnet closes and latches properly."),
    Part("crank_sensor", "Crankshaft and camshaft sensors",
         "A heavy jolt can damage these sensors or their wiring, which makes the engine cut out.",
         "Check the sensor plugs and wiring near the front and bottom of the engine.",
         (Check("dtc", codes=("P0335", "P0340")), Check("rise", "stallRate", 0.5, 1.0)),
         ("crank_cam_sensor",), critical=True),
    # ---- rear
    Part("exhaust", "Exhaust, catalytic converter and oxygen sensors",
         "The exhaust runs to the back of the car and hangs low, so rear impacts and bumps bend it or break its hangers.",
         "Listen for a louder exhaust or new rattles and check the silencer and its rubber hangers.",
         (Check("dtc", codes=("P0420", "P0133", "P0130")),), ("catalyst_degraded", "o2_sensor_aging")),
    Part("fuel_tank", "Fuel tank, filler neck and vapour (EVAP) lines",
         "The tank sits just ahead of the rear axle on most cars.",
         "Smell for petrol, look for drips under the rear and check the filler neck and cap.",
         (Check("dtc", codes=("P0455", "P0442")),), ("evap_leak",), critical=True),
    Part("fuel_pump", "Fuel pump and fuel lines",
         "The pump sits in the tank; its wiring and the fuel lines run underneath the car.",
         "Listen for the pump humming for two seconds at key-on, and note any cutting out under load.",
         (Check("dtc", codes=("P0171",)), Check("rise", "stallRate", 0.5, 1.0)), ("fuel_delivery_weak",)),
    Part("rear_suspension", "Rear suspension and wheels",
         "A rear impact can bend the rear axle or wheels.",
         "Look for uneven tyre wear, a crooked rear wheel or the car sitting lower on one side."),
    Part("rear_body", "Rear lights, boot lid and parking sensors",
         "They take the first hit from behind.",
         "Check brake lights, reversing lights and that the boot closes and seals."),
    # ---- sides
    Part("side_suspension", "Wheel, steering arm and suspension on the hit side",
         "A side hit near a wheel bends the wheel, track rod or control arm.",
         "Check for a bent rim, uneven tyre wear and whether the car pulls to one side; have the alignment checked."),
    Part("wheel_speed_sensor", "Wheel speed sensor (ABS / speedometer)",
         "It sits at the wheel hub, right where a side impact lands.",
         "Check whether the ABS light is on or the speedometer drops out.",
         (Check("dtc", codes=("P0500",)), Check("rise", "dropoutRate", 1.0, 3.0)), ("vss_fault",)),
    Part("side_airbags", "Side airbags and door sensors",
         "Side airbag sensors sit in the doors and pillars.",
         "If the airbag light is on, have the side sensors and module checked.",
         (Check("dtc_prefix", codes=("B0",)),)),
    Part("doors_body", "Doors, windows and pillars",
         "They absorb a side impact.",
         "Check the doors open, close and seal properly and the windows still work."),
    # ---- underneath
    Part("oil_pan", "Engine oil sump (oil pan)",
         "It is the lowest part of the engine; hitting a rock, kerb or gutter edge can crack it and drain the oil.",
         "Check the dipstick now and look for oil drips under the engine. Do not drive if the oil light is on.",
         (Check("dtc", codes=("P0520", "P0524")), Check("rise", "coolantAvg", 4, 100)),
         ("low_oil_pressure",), critical=True),
    Part("transmission_pan", "Gearbox (transmission) pan and fluid",
         "It hangs under the middle of the car next to the engine.",
         "Look for red or brown fluid under the middle of the car and check the gearbox fluid level.",
         (Check("dtc", codes=("P0700",)), Check("rise", "cruiseRpmPerKph", 2.0)),
         ("transmission_slip",), critical=True),
    Part("cv_joints", "Drive shafts and CV joints",
         "They run from the gearbox to the wheels close to the ground.",
         "Listen for clicking when turning at full lock and look for torn rubber boots spraying grease."),
    # ---- water
    Part("hydrolock", "Engine internals (water sucked into the cylinders)",
         "If water reaches the air intake, the engine sucks it in; water does not compress, so it can bend connecting rods.",
         "If the engine stalled in the water, do not restart it: have the spark plugs pulled and the cylinders checked for water first.",
         (Check("dtc", codes=MISFIRES), Check("rise", "stallRate", 0.5, 1.0), Check("rise", "idleRpmStd", 15, 45)),
         ("worn_spark_plugs", "ignition_coil_failure"), critical=True),
    Part("engine_oil_water", "Engine oil contaminated with water",
         "Water can get into the oil through the breather or the dipstick tube.",
         "Pull the dipstick: milky, coffee-coloured oil means water got in. Change the oil and filter before driving."),
    Part("wet_electrics", "Sensors, connectors and the ECU",
         "Water in connectors causes short circuits and random warning lights, sometimes days later as corrosion sets in.",
         "Watch for new warning lights; have the connectors under the car and in the footwells dried and checked.",
         (Check("new_codes", delta=2),)),
    Part("wet_intake", "Air filter and airflow sensor",
         "The air filter soaks up water and the airflow sensor can be damaged.",
         "Replace a wet air filter and check the airflow sensor.",
         (Check("dtc", codes=("P0100", "P0101", "P0113")),), ("dirty_maf_sensor",)),
    Part("wet_transmission", "Gearbox and differential",
         "Water gets in through their breather vents.",
         "Check the gearbox fluid; milky fluid means water got in and it must be changed.",
         (Check("dtc", codes=("P0700",)),), ("transmission_slip",)),
    Part("wet_brakes", "Brakes",
         "Wet brakes lose grip, and mud and sand wear the pads and discs.",
         "Brake gently a few times at low speed to dry them, then have them checked for grit."),
    # ---- overheating event
    Part("head_gasket", "Head gasket and cylinder head",
         "Running the engine while it overheats can warp the cylinder head and blow the head gasket.",
         "Look for white, sweet-smelling exhaust smoke, bubbles in the coolant tank and milky oil; ask for a combustion-leak (block) test.",
         (Check("dtc", codes=MISFIRES), Check("rise", "coolantStd", 1.5, 6), Check("rise", "coolantMax", 6, 108)),
         ("coolant_leak",), critical=True),
    Part("thermostat", "Thermostat",
         "A stuck thermostat is one of the most common reasons an engine overheats in the first place.",
         "Feel both radiator hoses once warm: a cold lower hose with a hot engine means the thermostat is not opening.",
         (Check("rise", "cruiseCoolantAvg", 5, 102), Check("dtc", codes=("P0217", "P0128"))),
         ("thermostat_stuck_closed", "thermostat_stuck_open")),
    Part("water_pump", "Water pump",
         "A worn pump that stops moving coolant also makes the engine overheat, worst at high rpm.",
         "Look for coolant weeping from the pump and listen for a whining bearing.",
         (Check("rise", "coolantAvg", 4, 100),), ("water_pump_failure",), critical=True),
    # ---- fuel problems
    Part("fuel_contaminated", "Fuel system (contaminated or wrong fuel)",
         "Wrong or adulterated fuel burns badly, causing misfires and knocking, and can clog injectors.",
         "If the wrong fuel went in and the engine has not run, do not start it: have the tank drained. If it ran, also flush the lines and change the fuel filter.",
         (Check("dtc", codes=MISFIRES + ("P0171", "P0172")), Check("rise", "idleRpmStd", 10, 40)),
         ("fuel_delivery_weak", "injector_leak_rich"), critical=True),
    Part("fuel_filter", "Fuel filter and injectors",
         "Dirt from the bottom of the tank gets pulled through when it runs nearly empty or when fuel is dirty.",
         "Replace the fuel filter; have the injectors cleaned if the engine still runs rough.",
         (Check("dtc", codes=("P0171",) + MISFIRES),), ("fuel_delivery_weak",)),
    Part("catalyst_risk", "Catalytic converter",
         "Unburnt fuel from misfires overheats and melts the catalytic converter.",
         "If the check-engine light flashes, stop driving: that is a misfire bad enough to damage the converter.",
         (Check("dtc", codes=("P0420",)),), ("catalyst_degraded",)),
    # ---- battery, storage and recent work
    Part("ecu_reset", "Engine computer (learned settings wiped)",
         "When the battery goes flat, the ECU forgets its learned idle and fuel trims, so idle can be unstable for a few drives.",
         "Drive normally for 20-30 minutes; if idle is still unstable, ask for an idle relearn.",
         (Check("dtc", codes=("P0505", "P0506", "P0507")), Check("rise", "idleRpmStd", 10, 40)),
         ("idle_control_fault",)),
    Part("fuses_electrics", "Main fuses and electronics",
         "A jump start with the cables the wrong way round blows the main fuses and can damage the ECU or alternator diodes.",
         "If anything electrical stopped working after the jump, check the main fuse box first.",
         (Check("new_codes", delta=2),)),
    Part("stale_fuel", "Old fuel in the tank",
         "Petrol goes stale after a couple of months and makes the engine misfire and start badly.",
         "Top up with fresh fuel; if it still runs rough, have the old fuel drained.",
         (Check("dtc", codes=MISFIRES),), ("worn_spark_plugs",)),
    Part("rodent_wiring", "Wiring chewed by rodents",
         "Parked cars attract rats, which chew wiring insulation.",
         "Look for chewed wires and nesting material in the engine bay.",
         (Check("new_codes", delta=2),)),
    Part("brakes_tyres", "Brakes and tyres",
         "Discs rust and tyres lose pressure or flat-spot when a car stands for weeks.",
         "Check tyre pressures and that the brakes do not grind or pull after the first few stops."),
    Part("loose_connector", "Connectors and hoses disturbed during the work",
         "A plug left loose or a hose not clipped back is the most common fault after a repair.",
         "Take it back to the mechanic to check what they unplugged; new faults right after a repair are usually from the work.",
         (Check("new_codes", delta=1),)),
    Part("cooling_air_pocket", "Air trapped in the cooling system",
         "After coolant work, air left in the system makes the temperature jump around and can overheat the engine.",
         "Have the cooling system bled; the coolant level often drops once the air works its way out.",
         (Check("rise", "coolantStd", 1.5, 6), Check("rise", "coolantMax", 6, 108)), ("coolant_leak",)),
    Part("oil_service", "Oil level and oil type",
         "A wrong oil grade or a level left low or overfilled after a service affects oil pressure.",
         "Check the dipstick is between the marks and ask which oil grade was used.",
         (Check("dtc", codes=("P0520", "P0524")),), ("low_oil_pressure",), critical=True),
]}


@dataclass(frozen=True)
class Incident:
    id: str
    title: str
    parts: dict[str, tuple[str, ...]]          # zone -> parts, most likely first ("any" = no zone)
    safety: tuple[str, ...]
    follow_ups: tuple[str, ...] = ()
    severe_parts: tuple[str, ...] = ()         # extra parts for a severe incident
    description: dict[str, str] = field(default_factory=dict)  # zone -> how to describe it


FRONT = ("radiator", "cooling_fan", "ac_condenser", "charging", "intake", "engine_bay_wiring", "engine_mounts",
         "front_crash_sensors", "front_suspension", "front_body")
REAR = ("exhaust", "fuel_tank", "fuel_pump", "rear_suspension", "rear_body")
SIDE = ("side_suspension", "wheel_speed_sensor", "side_airbags", "doors_body")
UNDER = ("oil_pan", "transmission_pan", "exhaust", "fuel_pump", "fuel_tank", "cv_joints", "front_suspension")

INCIDENTS: dict[str, Incident] = {i.id: i for i in [
    Incident(
        "collision", "Collision",
        {"front": FRONT, "rear": REAR, "left": SIDE, "right": SIDE, "side": SIDE,
         "rollover": FRONT[:2] + ("oil_pan", "charging", "front_crash_sensors", "side_airbags", "fuel_tank", "doors_body"),
         "any": FRONT[:5] + REAR[:2]},
        ("If the temperature, oil or brake warning light is on, do not drive it; have it towed or inspected.",
         "Before driving, look under the car for fresh fluid leaks (coolant, oil, fuel, brake fluid)."),
        ("Which part of the car took the hit?", "Did the airbags go off?", "Is any warning light on now?",
         "Does the car pull to one side or vibrate?"),
        severe_parts=("crank_sensor", "engine_mounts", "oil_pan"),
        description={"front": "a front-end collision", "rear": "a rear-end collision",
                     "left": "a collision on the left (driver's) side", "right": "a collision on the right side",
                     "side": "a side collision", "rollover": "a rollover", "any": "a collision"},
    ),
    Incident(
        "underbody_strike", "Hit something underneath",
        {"any": UNDER},
        ("Check the oil dipstick and look under the car for leaks before driving further.",
         "If the oil or temperature warning light comes on, stop the engine immediately."),
        ("What did it hit: pothole, kerb, rock or a gutter?", "Did you hear scraping or a bang under the engine?"),
        description={"any": "a hard hit underneath the car (pothole, kerb, rock or gutter)"},
    ),
    Incident(
        "flood", "Drove through deep water",
        {"any": ("hydrolock", "engine_oil_water", "wet_electrics", "wet_intake", "wet_transmission", "wet_brakes")},
        ("If the engine stalled in the water, do not try to restart it.",
         "Check the oil dipstick for milky oil before driving."),
        ("How deep was the water: below the wheels, up to the doors or higher?", "Did the engine stall in the water?"),
        description={"any": "driving through deep water"},
    ),
    Incident(
        "overheat_event", "Engine overheated",
        {"any": ("head_gasket", "radiator", "thermostat", "cooling_fan", "water_pump")},
        ("Do not keep driving with the temperature gauge in the red; switch off and let it cool.",
         "Never open the radiator cap while the engine is hot."),
        ("How long did you drive while it was overheating?", "Was there steam or white smoke?",
         "Did you have to top up the coolant?"),
        description={"any": "the engine overheating"},
    ),
    Incident(
        "bad_fuel", "Wrong or bad fuel",
        {"any": ("fuel_contaminated", "fuel_filter", "catalyst_risk", "fuel_pump")},
        ("If the wrong fuel went in and the engine has not run since, do not start it.",
         "If the check-engine light is flashing, stop driving."),
        ("Was it the wrong type of fuel (petrol/diesel), or fuel from a seller you don't usually use?",
         "Did the problems start right after refuelling?"),
        description={"any": "wrong or bad fuel"},
    ),
    Incident(
        "ran_out_of_fuel", "Ran out of fuel",
        {"any": ("fuel_pump", "fuel_filter", "catalyst_risk")},
        ("Keep at least a quarter tank for the next few weeks so the pump stays cool and submerged.",),
        ("Does it cut out or hesitate when you accelerate hard?",),
        description={"any": "running out of fuel"},
    ),
    Incident(
        "battery_jump", "Flat battery / jump start",
        {"any": ("charging", "ecu_reset", "fuses_electrics")},
        ("If the battery warning light stays on while driving, the alternator is not charging; do not take long trips.",),
        ("Did the battery go flat on its own, or were the lights left on?",
         "Were the jump leads connected the right way round?"),
        description={"any": "a flat battery and jump start"},
    ),
    Incident(
        "long_storage", "Car stood unused",
        {"any": ("charging", "stale_fuel", "brakes_tyres", "rodent_wiring")},
        ("Check tyre pressures and brakes before the first drive.",),
        ("How long was it parked?",),
        description={"any": "the car standing unused for a long time"},
    ),
    Incident(
        "recent_service", "Recent repair or service",
        {"any": ("loose_connector", "cooling_air_pocket", "oil_service", "intake")},
        ("If a warning light came on right after the work, take it back to the same mechanic first.",),
        ("What exactly was done, and did the problem start right after it?",),
        description={"any": "recent work on the car"},
    ),
]}

INCIDENT_IDS = list(INCIDENTS)
