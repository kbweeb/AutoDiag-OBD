// AutoDiag visual diagnosis: turns a diagnosis (DiagnosisDto JSON) into pictures.
//   window.autodiagViz.render(container, diagnosis, telemetry, { risks: true })
// - "Can I drive?" verdict with a 5-step urgency meter
// - car diagram (x-ray side view) with the faulty system, damaged parts and impact zone lit up
// - how sure the AI is (hero number, or ranked bars when there are alternatives)
// - fault timeline: when it started, today, when it turns critical
// - latest readings against their normal ranges
// - risk if ignored, and the steps to take as numbered cards
// Status colours always come with an icon or a text label, never colour alone.
(function () {
    "use strict";
    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
        ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const pct = (x) => Math.round((x || 0) * 100) + "%";

    // ---------- verdict ----------
    const LADDER = ["OK", "LOW", "MEDIUM", "HIGH", "CRITICAL"];
    const VERDICT = {
        OK: ["ok", "check", "Safe to drive", "Nothing needs fixing right now."],
        LOW: ["ok", "check", "Safe to drive", "Book a check at your next service."],
        MEDIUM: ["warn", "alert", "Drive gently", "Get it looked at within a week."],
        WARNING: ["warn", "alert", "Drive gently", "Get it looked at within a week."],
        HIGH: ["warn", "alert", "Only drive to a garage", "Get it fixed in the next day or two."],
        CRITICAL: ["crit", "stop", "Stop driving", "Driving on could damage the engine or leave you stranded."],
    };
    const ICON = {
        check: '<path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>',
        alert: '<path d="M12 3.5L22 20.5H2z" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/><path d="M12 10v5" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/><circle cx="12" cy="17.6" r="1.3" fill="currentColor"/>',
        stop: '<path d="M8 2.5h8l5.5 5.5v8L16 21.5H8L2.5 16V8z" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/><path d="M8 12h8" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/>',
        search: '<circle cx="10.5" cy="10.5" r="6" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M15 15l5.5 5.5" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>',
        wrench: '<path d="M14.5 3.5a5 5 0 0 0-4.6 6.9L3.5 16.8a2 2 0 0 0 2.8 2.8l6.4-6.4a5 5 0 0 0 6.9-4.6l-3 3-2.6-.6-.6-2.6z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>',
        garage: '<path d="M3 10l9-6 9 6v10.5H3z" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linejoin="round"/><path d="M7.5 20.5v-6h9v6M7.5 17h9" fill="none" stroke="currentColor" stroke-width="1.8"/>',
        drive: '<path d="M4 15l1.8-5.2A2 2 0 0 1 7.7 8.5h8.6a2 2 0 0 1 1.9 1.3L20 15v3.5H4z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><circle cx="7.5" cy="18.5" r="1.6" fill="currentColor"/><circle cx="16.5" cy="18.5" r="1.6" fill="currentColor"/>',
    };
    const icon = (name, cls = "") => `<svg class="vz-ico ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICON[name]}</svg>`;

    function verdictHtml(severity, why) {
        const s = (severity || "OK").toUpperCase();
        const [tone, ic, head, plainSub] = VERDICT[s] || VERDICT.OK;
        const sub = why && s !== "OK" && s !== "LOW" ? `${why} ${plainSub}` : plainSub;
        const level = Math.max(0, LADDER.indexOf(s === "WARNING" ? "MEDIUM" : s));
        const steps = LADDER.map((name, i) =>
            `<span class="vz-step ${i <= level ? "on vz-" + (i >= 4 ? "crit" : i >= 2 ? "warn" : "ok") : ""}" title="${name}"></span>`).join("");
        return `<div class="vz-verdict vz-tone-${tone}">
            <div class="vz-verdict-ico">${icon(ic)}</div>
            <div class="vz-verdict-text"><div class="vz-verdict-head">${esc(head)}</div><div class="vz-verdict-sub">${esc(sub)}</div></div>
            <div class="vz-meter" role="img" aria-label="Urgency ${esc(s)}, ${level + 1} of 5">
                <div class="vz-steps">${steps}</div><div class="vz-meter-lab">Urgency: <strong>${esc(s)}</strong></div>
            </div>
        </div>`;
    }

    // ---------- plain language, for people who don't know how cars work ----------
    // Every fault the model can name: [what it is, in everyday words; what it means; what you might notice]
    const PLAIN = {
        thermostat_stuck_open: ["The engine isn't warming up properly", "A valve that controls engine temperature is stuck open, so the engine runs colder than it should.", "a weak heater and higher fuel use"],
        thermostat_stuck_closed: ["The engine is getting too hot", "A valve that lets coolant reach the radiator is stuck shut, so heat can't escape the engine.", "the temperature gauge climbing, steam or a hot smell"],
        coolant_leak: ["The car is losing coolant", "The liquid that keeps the engine cool is leaking out, so the engine can overheat.", "puddles under the car or a low-coolant warning"],
        radiator_fan_failure: ["The cooling fan isn't working", "The fan that blows air through the radiator isn't switching on, so the engine gets hot when you drive slowly or stop.", "overheating in traffic but not on open roads"],
        water_pump_failure: ["The coolant pump is wearing out", "The pump that moves coolant around the engine is failing, so heat isn't carried away.", "overheating, a whining noise, drips at the front of the engine"],
        ect_sensor_fault: ["The engine's thermometer is faulty", "The sensor that measures engine temperature gives wrong readings, so the engine may run badly.", "a jumpy temperature gauge or hard starting"],
        ignition_coil_failure: ["One part of the engine isn't firing", "The part that makes the spark in one cylinder has failed, so the engine runs unevenly.", "shaking, jerky speeding up, a flashing engine light"],
        worn_spark_plugs: ["The spark plugs are worn out", "The small parts that make the spark to burn fuel are worn.", "rough running when stopped, slower speeding up, more fuel used"],
        vacuum_leak: ["Air is leaking into the engine", "Extra air is getting in through a crack or loose hose, which upsets the fuel mix.", "a hissing sound, rough or high revs when stopped"],
        dirty_maf_sensor: ["The air sensor is dirty", "The sensor that measures air going into the engine is dirty, so the car mixes fuel wrongly.", "hesitation, poor power, more fuel used"],
        fuel_delivery_weak: ["Not enough fuel is reaching the engine", "The fuel pump or fuel filter isn't delivering enough fuel.", "power loss uphill or when speeding up, cutting out"],
        catalyst_degraded: ["The exhaust cleaner is worn out", "The part that cleans the exhaust fumes (the catalytic converter) has worn out.", "a rotten-egg smell or a failed emissions test"],
        evap_leak: ["Fuel fumes are escaping", "Petrol vapour is leaking out, often just from a loose fuel cap.", "a fuel smell; usually not urgent"],
        idle_control_fault: ["The engine struggles when stopped", "The part that keeps the engine running smoothly at a standstill is dirty or failing.", "stalling or uneven revs at traffic lights"],
        vss_fault: ["The speed sensor isn't working", "The part that tells the car how fast it is going has stopped sending a signal.", "the speedometer dropping to zero, rough gear changes, an ABS light"],
        crank_cam_sensor: ["An engine timing sensor is failing", "A sensor the engine needs to know when to fire is failing.", "stalling, cutting out or trouble starting"],
        injector_leak_rich: ["Too much fuel is going in", "A fuel injector is leaking or fuel pressure is too high, so the engine gets more fuel than it can burn.", "black smoke, a fuel smell, high fuel use"],
        transmission_slip: ["The gearbox is slipping", "The gearbox isn't gripping properly, so engine power doesn't fully reach the wheels.", "revs rising without the car speeding up, delayed gear changes"],
        egr_flow_low: ["A pollution valve is blocked", "A valve that feeds some exhaust back into the engine to cut pollution is clogged.", "knocking noises or a failed emissions test"],
        low_oil_pressure: ["The engine isn't getting enough oil", "Oil protects the engine's moving parts; without enough pressure they wear fast.", "an oil warning light or ticking noises"],
        charging_system: ["The battery isn't charging", "The alternator or battery isn't keeping the battery topped up.", "dim lights, slow starting, a battery warning light"],
    };
    // Parts a crash or flood can hit, as a non-mechanic would say them
    const INC_PLAIN = {
        radiator: "radiator (it keeps the engine cool)", engine_bay_wiring: "wiring under the bonnet", engine_mounts: "mounts that hold the engine in place",
        ac_condenser: "air-con radiator", front_body: "front bumper and body", rear_body: "rear bumper and body", doors_body: "doors and side panels",
        front_suspension: "front suspension (what keeps the ride smooth and the wheels straight)", rear_suspension: "rear suspension",
        side_suspension: "suspension on that side", brakes_tyres: "brakes and tyres", wheel_speed_sensor: "wheel speed sensors (used by ABS)",
        front_crash_sensors: "crash sensors for the airbags", side_airbags: "side airbags", cooling_fan: "cooling fan",
        fuel_tank: "fuel tank", fuel_pump: "fuel pump", exhaust: "exhaust pipe", oil_pan: "engine oil sump", transmission_pan: "gearbox oil pan",
        charging: "battery and charging", fuses_electrics: "fuses and electrics", wet_electrics: "electrics", wet_intake: "engine air intake",
        engine_oil_water: "engine oil (water may have got in)", hydrolock: "engine (water may have got inside)", cv_joints: "drive shafts to the wheels",
    };
    const SYSTEM_PLAIN = {
        "Cooling": "Cooling", "Ignition": "Spark / ignition", "Fuel and air metering": "Fuel & air", "Fuel system": "Fuel supply",
        "Emissions": "Exhaust", "Air intake": "Air intake", "Transmission": "Gearbox", "Engine management": "Engine sensors",
        "Lubrication": "Engine oil", "Electrical": "Battery & electrics",
    };
    // What each part on the car picture does, in a few words
    const PART_DOES = {
        radiator: "keeps the engine cool", intake: "lets air into the engine", engine: "makes the power",
        ignition: "make the spark that burns the fuel", oilpan: "holds the engine oil", battery: "starts the car and powers the electrics",
        gearbox: "sends the power to the wheels", fueltank: "store and pump the fuel", exhaust: "carry away and clean the fumes",
        wheelF: "tyre, brakes and suspension", wheelR: "tyre, brakes and suspension", zoneFront: "bumper and front body",
        zoneRear: "bumper and rear body", zoneSide: "doors, side panels and side airbags", zoneRoof: "roof and pillars",
    };

    // ---------- car diagram ----------
    const SYSTEM_PARTS = {
        "cooling": ["radiator"], "ignition": ["ignition"], "fuel and air metering": ["intake"], "air intake": ["intake"],
        "fuel system": ["fueltank"], "emissions": ["exhaust"], "transmission": ["gearbox"],
        "engine management": ["engine"], "lubrication": ["oilpan"], "electrical": ["battery"],
    };
    const CAUSE_PARTS = {
        water_pump_failure: ["radiator", "engine"], crank_cam_sensor: ["engine"], injector_leak_rich: ["intake", "fueltank"],
        evap_leak: ["fueltank"], idle_control_fault: ["intake"], vss_fault: ["gearbox", "wheelF"],
    };
    const RISK_PARTS = {
        overheating: ["radiator"], engine_damage: ["engine"], catalytic_converter: ["exhaust"], ignition: ["ignition"],
        emissions: ["exhaust"], transmission: ["gearbox"], electrical: ["battery"],
    };
    const INCIDENT_PARTS = {
        radiator: ["radiator"], cooling_fan: ["radiator"], ac_condenser: ["radiator"], cooling_air_pocket: ["radiator"],
        water_pump: ["engine"], thermostat: ["engine"], crank_sensor: ["engine"], head_gasket: ["engine"], hydrolock: ["engine"],
        engine_mounts: ["engine", "gearbox"], engine_bay_wiring: ["ignition"], loose_connector: ["ignition"], rodent_wiring: ["ignition"],
        engine_oil_water: ["oilpan"], oil_pan: ["oilpan"], oil_service: ["oilpan"], intake: ["intake"], wet_intake: ["intake"],
        fuel_pump: ["fueltank"], fuel_tank: ["fueltank"], fuel_filter: ["fueltank"], fuel_contaminated: ["fueltank"], stale_fuel: ["fueltank"],
        exhaust: ["exhaust"], catalyst_risk: ["exhaust"], transmission_pan: ["gearbox"], wet_transmission: ["gearbox"],
        charging: ["battery"], fuses_electrics: ["battery"], wet_electrics: ["battery"], ecu_reset: ["battery"],
        cv_joints: ["wheelF"], front_suspension: ["wheelF"], rear_suspension: ["wheelR"], side_suspension: ["wheelF", "wheelR"],
        brakes_tyres: ["wheelF", "wheelR"], wet_brakes: ["wheelF", "wheelR"], wheel_speed_sensor: ["wheelF", "wheelR"],
        front_body: ["zoneFront"], front_crash_sensors: ["zoneFront"], rear_body: ["zoneRear"], doors_body: ["zoneSide"], side_airbags: ["zoneSide"],
    };
    const ZONES = { front: "zoneFront", rear: "zoneRear", side: "zoneSide", left: "zoneSide", right: "zoneSide", rollover: "zoneRoof" };
    // label anchor (x, y) for each component, front of the car on the left
    const LABEL_AT = {
        radiator: [46, 140], intake: [70, 128], engine: [136, 156], ignition: [140, 124], oilpan: [136, 190],
        battery: [211, 128], gearbox: [209, 162], fueltank: [410, 166], exhaust: [282, 206], wheelF: [152, 192],
        wheelR: [494, 192], zoneFront: [42, 170], zoneRear: [600, 160], zoneSide: [400, 140], zoneRoof: [390, 70],
    };
    const PART_NAME = {
        radiator: "Radiator", intake: "Air intake", engine: "Engine", ignition: "Ignition coils & plugs", oilpan: "Oil sump",
        battery: "Battery", gearbox: "Gearbox", fueltank: "Fuel tank & pump", exhaust: "Exhaust & catalyst",
        wheelF: "Front wheel", wheelR: "Rear wheel", zoneFront: "Front end", zoneRear: "Rear end", zoneSide: "Doors & side", zoneRoof: "Roof",
    };

    function carSvg(marks, fs) {
        fs = fs || 12;  // label size in drawing units: bigger on phones, where the drawing is scaled down
        // marks: { key: { level: "crit"|"warn"|"pre", why: "..." } }
        const m = (k) => marks[k] ? `vz-c vz-${marks[k].level}` : "vz-c";
        const t = (k) => `<title>${esc(PART_NAME[k] + (marks[k] ? " — " + marks[k].why : ""))}</title>`;
        const zone = (k, d) => marks[k] ? `<path class="vz-zone vz-${marks[k].level}" d="${d}">${t(k)}</path>` : "";
        // Labels sit in a row above the car (parts in its top half) or below it, spread so none overlap.
        const CHAR = 0.52, GAP = 14;  // bold label width per character (in font sizes), gap between labels
        const items = Object.keys(marks).map((k) => {
            const [x, y] = LABEL_AT[k] || [320, 100];
            return { k, x, y, top: y <= 150, fs };
        });
        ["top", "bottom"].forEach((row) => {
            // the top row leaves room for the FRONT / REAR markers in its corners
            const corner = 30 + fs * 5.2;
            const LEFT = row === "top" ? corner : 20, RIGHT = row === "top" ? 640 - corner : 620;
            const r = items.filter((i) => i.top === (row === "top")).sort((a, b) => a.x - b.x);
            // a crowded row gets smaller type instead of spilling into the corners
            const need = r.reduce((s, i) => s + PART_NAME[i.k].length * CHAR * fs + GAP, 0);
            const rowFs = need > RIGHT - LEFT ? Math.max(10, fs * (RIGHT - LEFT) / need) : fs;
            r.forEach((i) => { i.fs = rowFs; i.w = PART_NAME[i.k].length * CHAR * rowFs + GAP; });
            let edge = LEFT;
            r.forEach((i) => { i.lx = Math.max(i.x, edge + i.w / 2); edge = i.lx + i.w / 2; });
            edge = RIGHT;
            for (let j = r.length - 1; j >= 0; j--) { const i = r[j]; i.lx = Math.min(i.lx, edge - i.w / 2); edge = i.lx - i.w / 2; }
        });
        const y0 = items.some((i) => i.top) ? 0 : 34;
        const labels = items.map((i) => {
            const ly = i.top ? 8 + fs : 250;  // rows keep the full-size baseline even when their type shrinks
            return `<g class="vz-lab vz-${marks[i.k].level}">
                <line x1="${i.x}" y1="${i.y}" x2="${i.lx.toFixed(1)}" y2="${i.top ? ly + 5 : ly - i.fs - 1}"/>
                <circle cx="${i.x}" cy="${i.y}" r="3.5"/>
                <text x="${i.lx.toFixed(1)}" y="${ly}" text-anchor="middle" style="font-size:${i.fs.toFixed(1)}px">${esc(PART_NAME[i.k])}</text></g>`;
        });
        return `<svg class="vz-car" viewBox="0 ${y0} 640 ${258 - y0}" role="img" aria-label="Car diagram: ${esc(Object.keys(marks).map((k) => PART_NAME[k]).join(", ") || "no parts flagged")}">
          <line x1="20" y1="226" x2="620" y2="226" class="vz-ground"/>
          <text x="24" y="${y0 + fs + 2}" class="vz-dir" style="font-size:${Math.round(fs * 0.92)}px">◀ FRONT</text><text x="616" y="${y0 + fs + 2}" class="vz-dir" text-anchor="end" style="font-size:${Math.round(fs * 0.92)}px">REAR ▶</text>
          ${zone("zoneFront", "M30 188 L30 150 Q32 122 66 116 L100 113 L100 188 Z")}
          ${zone("zoneRear", "M556 120 L600 126 Q612 128 612 142 L612 188 L560 188 Z")}
          ${zone("zoneSide", "M250 116 L540 118 L540 188 L250 188 Z")}
          ${zone("zoneRoof", "M300 74 Q306 68 316 68 L460 68 Q470 68 478 74 L470 84 L310 84 Z")}
          <path class="vz-body" d="M30 188 L30 150 Q32 122 66 116 L236 106 L300 74 Q306 68 316 68 L460 68 Q470 68 478 74 L548 118 L600 126 Q612 128 612 142 L612 188 L538 188 A44 44 0 0 0 450 188 L196 188 A44 44 0 0 0 108 188 Z"/>
          <path class="vz-glass" d="M252 112 L304 82 L382 82 L382 116 Z M392 82 L470 82 L528 116 L392 116 Z"/>
          <g class="${m("exhaust")}">${t("exhaust")}<path class="vz-pipe" d="M150 184 L166 200 L590 200 L612 196"/><rect x="262" y="193" width="42" height="14" rx="7"/><rect x="540" y="193" width="44" height="14" rx="5"/></g>
          <g class="${m("wheelF")}">${t("wheelF")}<circle cx="152" cy="192" r="34" class="vz-tyre"/><circle cx="152" cy="192" r="14"/></g>
          <g class="${m("wheelR")}">${t("wheelR")}<circle cx="494" cy="192" r="34" class="vz-tyre"/><circle cx="494" cy="192" r="14"/></g>
          <g class="${m("fueltank")}">${t("fueltank")}<path class="vz-line" d="M380 178 L236 184"/><rect x="380" y="152" width="60" height="30" rx="6"/></g>
          <g class="${m("radiator")}">${t("radiator")}<rect x="38" y="140" width="13" height="44" rx="2"/><path class="vz-fins" d="M41 147h7M41 154h7M41 161h7M41 168h7M41 175h7"/></g>
          <g class="${m("intake")}">${t("intake")}<path class="vz-pipe-thick" d="M56 132 C 64 124, 78 124, 88 136"/></g>
          <g class="${m("engine")}">${t("engine")}<rect x="88" y="134" width="96" height="44" rx="5"/><path class="vz-fins" d="M98 146h76M98 156h76M98 166h76"/></g>
          <g class="${m("ignition")}">${t("ignition")}${[0, 1, 2, 3].map((i) => `<rect x="${96 + i * 22}" y="122" width="14" height="12" rx="2"/>`).join("")}</g>
          <g class="${m("oilpan")}">${t("oilpan")}<rect x="100" y="178" width="72" height="9" rx="3"/></g>
          <g class="${m("battery")}">${t("battery")}<rect x="196" y="124" width="30" height="20" rx="2"/><path class="vz-fins" d="M202 131h6M205 128v6M214 131h6"/></g>
          <g class="${m("gearbox")}">${t("gearbox")}<path d="M186 142 L232 150 L232 178 L186 184 Z"/></g>
          ${labels.join("")}
        </svg>`;
    }

    function buildMarks(d) {
        const marks = {};
        const put = (keys, level, why) => (keys || []).forEach((k) => {
            const rank = { crit: 3, warn: 2, pre: 1 };
            if (!marks[k] || rank[level] > rank[marks[k].level]) marks[k] = { level, why };
        });
        const a = d.analysis;
        if (a && !a.isHealthy && a.rootCause) {
            const rc = a.rootCause;
            put(CAUSE_PARTS[rc.id] || SYSTEM_PARTS[(rc.system || "").toLowerCase()], "crit", "most likely fault: " + rc.title);
            (a.alternatives || []).forEach((alt) =>
                put(CAUSE_PARTS[alt.id] || SYSTEM_PARTS[(alt.system || "").toLowerCase()], "warn", "also possible: " + alt.title));
            (a.prognosis?.risks || []).filter((r) => r.probability >= 0.2).forEach((r) =>
                put(RISK_PARTS[r.system], "warn", `${pct(r.probability)} risk: ${r.title}`));
        }
        const inc = d.incident;
        if (inc) {
            if (inc.zone && ZONES[inc.zone]) put([ZONES[inc.zone]], "crit", "impact zone");
            (inc.parts || []).forEach((p) => {
                const level = p.status === "likely_damaged" ? "crit" : p.status === "inspect" ? "warn" : p.status === "pre_existing" ? "pre" : null;
                if (level) put(INCIDENT_PARTS[p.id], level, p.name + (p.status === "likely_damaged" ? ": data shows damage" : ": check by eye"));
            });
        }
        // No model result (e.g. no history yet): fall back to what the fault codes point at.
        if (!Object.keys(marks).length) (d.references || []).forEach((r) => {
            const c = r.code || "";
            const k = /^P03[0-9]/.test(c) ? "ignition" : /^P02(1|17)/.test(c) || /^P011[5-8]|P0128|P048/.test(c) ? "radiator"
                : /^P01|^P050/.test(c) ? "intake" : /^P04/.test(c) ? "exhaust" : /^P07|^P050/.test(c) ? "gearbox" : null;
            if (k) put([k], "crit", c + " " + (r.title || ""));
        });
        return marks;
    }

    function carHtml(d, fs) {
        const marks = buildMarks(d);
        const has = (lvl) => Object.values(marks).some((v) => v.level === lvl);
        const legend = [
            has("crit") ? `<span><i class="vz-sw vz-crit"></i>Fault / damage found</span>` : "",
            has("warn") ? `<span><i class="vz-sw vz-warn"></i>At risk or check it</span>` : "",
            has("pre") ? `<span><i class="vz-sw vz-pre"></i>Was like this before</span>` : "",
        ].join("");
        const chips = [];
        if (d.incident) chips.push(d.incident.title + (d.incident.zone ? " · " + d.incident.zone : ""));
        if (d.analysis && !d.analysis.isHealthy) chips.push(SYSTEM_PLAIN[d.analysis.rootCause.system] || d.analysis.rootCause.system);
        return `<div class="vz-card">
            <div class="vz-title"><span>Where the problem is</span><span>${chips.map((c) => `<span class="vz-chip">${esc(c)}</span>`).join(" ")}</span></div>
            ${carSvg(marks, fs)}
            <div class="vz-legend">${legend || "<span>No part flagged.</span>"}</div>
            ${Object.keys(marks).length ? `<ul class="vz-partkey">${Object.keys(marks).map((k) =>
                `<li><i class="vz-sw vz-${marks[k].level}"></i><b>${esc(PART_NAME[k])}</b>${PART_DOES[k] ? " – " + esc(PART_DOES[k]) : ""}</li>`).join("")}</ul>` : ""}
        </div>`;
    }

    // ---------- confidence ----------
    function confidenceHtml(a) {
        if (!a || a.isHealthy || !a.rootCause) return "";
        const rc = a.rootCause, alts = a.alternatives || [];
        if (!alts.length) {
            const c = Math.max(0, Math.min(1, rc.confidence));
            const r = 30, L = 2 * Math.PI * r;
            return `<div class="vz-card vz-sure">
                <div class="vz-title"><span>How sure the AI is</span></div>
                <div class="vz-sure-row">
                    <svg viewBox="0 0 80 80" class="vz-ring" aria-hidden="true">
                        <circle cx="40" cy="40" r="${r}" class="vz-ring-bg"/>
                        <circle cx="40" cy="40" r="${r}" class="vz-ring-fg" stroke-dasharray="${(c * L).toFixed(1)} ${L.toFixed(1)}" transform="rotate(-90 40 40)"/>
                    </svg>
                    <div><div class="vz-hero">${pct(c)}</div><div class="vz-muted">sure it is <strong>${esc(PLAIN[rc.id]?.[0].toLowerCase() || rc.title)}</strong>${PLAIN[rc.id] ? ` (mechanics call it: ${esc(rc.title)})` : ""}</div>
                    ${rc.mechanism ? `<div class="vz-mech">${esc(rc.mechanism.split(/(?<=\.)\s/)[0])}</div>` : ""}
                    ${a.lowConfidence ? `<div class="vz-note">${icon("alert", "vz-warn-ink")} The data fits several faults: a best guess.</div>` : ""}</div>
                </div></div>`;
        }
        const rows = [rc, ...alts].slice(0, 5);
        return `<div class="vz-card">
            <div class="vz-title"><span>What it could be</span><span class="vz-muted">AI confidence</span></div>
            ${rows.map((r, i) => `<div class="vz-hbar ${i ? "" : "vz-top"}" title="${esc(r.title)}: ${pct(r.confidence)}">
                <div class="vz-hbar-top"><span>${i ? "" : "<strong>Most likely · </strong>"}${esc(r.title)}</span><strong>${pct(r.confidence)}</strong></div>
                <div class="vz-track"><div class="vz-fill" style="width:${Math.max(2, r.confidence * 100).toFixed(1)}%"></div></div>
            </div>`).join("")}
        </div>`;
    }

    // ---------- timeline ----------
    function timelineHtml(a) {
        if (!a || a.isHealthy || !a.onset) return "";
        const ago = a.onset.daysAgo, toCrit = a.prognosis?.daysToCritical;
        const prog = Math.max(0, Math.min(1, a.faultProgress || 0));
        const startLab = ago != null ? (ago < 1 ? "Started today" : `Started ~${Math.round(ago)} day${Math.round(ago) === 1 ? "" : "s"} ago`) : "Start unknown";
        const startDate = a.onset.estimatedDate ? new Date(a.onset.estimatedDate + "T00:00:00").toLocaleDateString(undefined, { day: "numeric", month: "short" }) : "";
        const critLab = toCrit == null ? "Not expected to turn critical" : toCrit < 1 ? "Critical now" : `Critical in ~${Math.round(toCrit)} day${Math.round(toCrit) === 1 ? "" : "s"}`;
        // place "today" by elapsed share of (onset -> critical); without a critical point, sit at 70%
        const nowAt = ago != null && toCrit != null ? Math.max(8, Math.min(92, ago / (ago + Math.max(toCrit, 0.0001)) * 100)) : toCrit != null && toCrit < 1 ? 92 : 70;
        const critTone = toCrit == null ? "ok" : toCrit < 7 ? "crit" : "warn";
        return `<div class="vz-card">
            <div class="vz-title"><span>Fault timeline</span><span class="vz-muted">developed ${pct(prog)}</span></div>
            <div class="vz-tl-today" style="left:${nowAt}%">Today</div>
            <div class="vz-tl" role="img" aria-label="${esc(startLab)}; today; ${esc(critLab)}">
                <div class="vz-tl-track"><div class="vz-tl-fill" style="width:${nowAt}%"></div></div>
                <span class="vz-tl-dot vz-tl-start" style="left:0%"></span>
                <span class="vz-tl-dot vz-tl-now" style="left:${nowAt}%"></span>
                <span class="vz-tl-dot vz-tl-end vz-${critTone}" style="left:100%"></span>
            </div>
            <div class="vz-tl-labels">
                <div><strong>${esc(startLab)}</strong><div class="vz-muted">${esc(startDate)}${a.onset.firstCode ? " · first code " + esc(a.onset.firstCode) : ""}</div></div>
                <div class="vz-right"><strong class="vz-ink-${critTone}">${esc(critLab)}</strong>${a.prognosis?.criticalMeaning ? `<div class="vz-muted">${esc(a.prognosis.criticalMeaning)}</div>` : ""}</div>
            </div>
            <div class="vz-progress" title="How far the fault has developed: ${pct(prog)}">
                <span class="vz-muted">How far it has developed</span>
                <div class="vz-track"><div class="vz-fill vz-fill-warn" style="width:${(prog * 100).toFixed(1)}%"></div></div>
            </div>
        </div>`;
    }

    // ---------- readings vs normal ----------
    const RANGES = [
        { key: "coolantTempC", label: "Coolant", unit: "°C", min: 40, max: 130, lo: 75, hi: 105, sys: ["cooling"] },
        { key: "rpm", label: "Engine speed", unit: "rpm", min: 0, max: 7000, lo: 600, hi: 4500, sys: ["ignition", "engine management", "air intake"] },
        { key: "engineLoadPct", label: "Engine load", unit: "%", min: 0, max: 100, lo: 0, hi: 85, sys: ["fuel and air metering", "fuel system", "transmission"] },
        { key: "fuelLevelPct", label: "Fuel", unit: "%", min: 0, max: 100, lo: 12, hi: 100, sys: ["fuel system"] },
    ];
    function readingsHtml(t, d) {
        if (!t) return "";
        const sys = (d.analysis?.rootCause?.system || "").toLowerCase();
        const rows = RANGES.filter((r) => typeof t[r.key] === "number").map((r) => {
            const v = t[r.key], at = (x) => Math.max(0, Math.min(100, (x - r.min) / (r.max - r.min) * 100));
            const state = v > r.hi ? ["crit", "High"] : v < r.lo ? ["warn", "Low"] : ["ok", "Normal"];
            const fmt = r.key === "rpm" ? Math.round(v).toLocaleString() : (Math.round(v * 10) / 10).toString();
            return `<div class="vz-range ${r.sys.includes(sys) ? "vz-related" : ""}" title="${esc(r.label)} ${fmt} ${r.unit}; normal ${r.lo}–${r.hi} ${r.unit}">
                <div class="vz-range-top"><span>${esc(r.label)}${r.sys.includes(sys) ? ' <span class="vz-chip vz-chip-sm">linked to fault</span>' : ""}</span>
                    <span><strong>${fmt}</strong> <span class="vz-muted">${r.unit}</span> <span class="vz-state vz-ink-${state[0]}">${state[0] === "ok" ? icon("check") : icon("alert")}${state[1]}</span></span></div>
                <div class="vz-range-track">
                    <div class="vz-range-band" style="left:${at(r.lo)}%;width:${at(r.hi) - at(r.lo)}%"></div>
                    <div class="vz-range-mark vz-${state[0]}" style="left:${at(v)}%"></div>
                </div>
                <div class="vz-range-axis"><span>${r.min}</span><span>normal ${r.lo}–${r.hi}</span><span>${r.max.toLocaleString()}</span></div>
            </div>`;
        });
        const codes = (t.dtcs || []).map((c) => {
            const ref = (d.references || []).find((r) => r.code === c);
            return `<span class="vz-code"><b>${esc(c)}</b>${ref ? " " + esc(ref.title) : ""}</span>`;
        }).join("");
        return `<div class="vz-card">
            <div class="vz-title"><span>Readings vs normal</span><span class="vz-muted">green = normal</span></div>
            ${rows.join("")}
            ${codes ? `<div class="vz-codes"><span class="vz-muted">Fault codes</span>${codes}</div>` : ""}
        </div>`;
    }

    // ---------- risk if ignored ----------
    function risksHtml(a) {
        const risks = a && !a.isHealthy ? (a.prognosis?.risks || []) : [];
        if (!risks.length) return "";
        return `<div class="vz-card">
            <div class="vz-title"><span>If it is not fixed</span><span class="vz-muted">chance in ${risks[0].horizonDays} days</span></div>
            ${risks.map((r) => {
                const tone = r.probability >= 0.5 ? "crit" : r.probability >= 0.2 ? "warn" : "low";
                return `<div class="vz-hbar" title="${esc(r.title)}: ${pct(r.probability)}">
                    <div class="vz-hbar-top"><span>${esc(r.title)}</span><strong>${pct(r.probability)}</strong></div>
                    <div class="vz-track"><div class="vz-fill vz-fill-${tone}" style="width:${Math.max(2, r.probability * 100).toFixed(1)}%"></div></div>
                </div>`;
            }).join("")}
        </div>`;
    }

    // ---------- steps ----------
    function stepIcon(text) {
        const s = text.toLowerCase();
        if (/\b(stop|reduce speed|pull over|do not drive|don't drive|switch off|turn off)\b/.test(s)) return ["stop", "crit"];
        if (/\b(mechanic|garage|workshop|professional|tow)\b/.test(s)) return ["garage", "info"];
        if (/\b(replace|swap|fit|repair|refill|top up|clean|tighten|change)\b/.test(s)) return ["wrench", "info"];
        if (/\b(look|check|inspect|test|listen|watch)\b/.test(s)) return ["search", "info"];
        if (/\b(drive|driving)\b/.test(s)) return ["drive", "info"];
        return ["search", "info"];
    }
    function allSteps(d) {
        const a = d.analysis;
        // After an incident its safety checks come first, then the fix for the fault the model found.
        const fix = a && !a.isHealthy && a.actions?.length ? a.actions : d.recommendedActions || [];
        return [...new Set([...(d.incident?.safety || []).slice(0, 3), ...fix])].slice(0, 7);
    }
    function stepsHtml(steps, title) {
        if (!steps.length) return "";
        return `<div class="vz-card">
            <div class="vz-title"><span>${esc(title)}</span></div>
            <ol class="vz-steps-list">${steps.map((s, i) => {
                const [ic, tone] = stepIcon(s);
                return `<li class="vz-stepcard vz-step-${tone}"><span class="vz-num">${i + 1}</span>${icon(ic)}<span>${esc(s)}</span></li>`;
            }).join("")}</ol>
        </div>`;
    }

    // ---------- the plain-language answer shown first ----------
    const sure = (c) => c >= 0.8 ? "very likely" : c >= 0.5 ? "likely" : "possibly";
    const listOf = (names) => names.length <= 2 ? names.join(" and ")
        : `${names.slice(0, 2).join(", ")} and ${names.length - 2} more`;
    const firstSentence = (t) => (String(t || "").match(/^.*?[.!?](\s|$)/) || [t || ""])[0].trim();
    function headlines(d) {
        // [big line, explanation, "you might notice"] in everyday words
        const out = [];
        const inc = d.incident, a = d.analysis;
        if (inc) {
            const hit = (inc.parts || []).filter((p) => p.status === "likely_damaged").map((p) => INC_PLAIN[p.id] || p.name.toLowerCase());
            out.push(hit.length
                ? [`The ${inc.title.toLowerCase()} probably damaged the ${listOf(hit)}`, "The readings after it point to this. Have these checked before relying on the car.", ""]
                : [`No damage from the ${inc.title.toLowerCase()} shows in the data yet`, "Some parts can't be seen by the car's sensors, so give them a look.", ""]);
        }
        if (a && !a.isHealthy && a.rootCause) {
            const rc = a.rootCause, p = PLAIN[rc.id];
            const how = sure(rc.confidence);
            out.push(p ? [p[0], `${p[1]} The AI thinks this is ${how} the problem.`, p[2]]
                       : [rc.title, `The AI thinks this is ${how} the problem.`, ""]);
        } else if (a && a.isHealthy && !inc) out.push(["No fault found", "Everything the car reports looks normal.", ""]);
        if (!out.length) out.push([firstSentence(d.summary), "", ""]);
        return out;
    }
    const OFF_WORDS = {
        coolantTempC: ["too hot", "still cold"], rpm: ["revving very high", "very low"],
        engineLoadPct: ["working very hard", ""], fuelLevelPct: ["", "running low"],
    };
    function offChips(t) {
        if (!t) return [];
        return RANGES.filter((r) => typeof t[r.key] === "number" && (t[r.key] > r.hi || t[r.key] < r.lo)).map((r) => {
            const v = t[r.key], high = v > r.hi, word = OFF_WORDS[r.key][high ? 0 : 1];
            if (!word) return "";
            const fmt = r.key === "rpm" ? Math.round(v).toLocaleString() : Math.round(v);
            return `<span class="vz-off vz-off-${high ? "crit" : "warn"}">${icon("alert")}<span><b>${esc(r.label)}</b> ${fmt} ${r.unit} · ${word}</span></span>`;
        }).filter(Boolean);
    }
    function simpleHtml(d, t) {
        const chips = offChips(t);
        const codes = (t?.dtcs || []).length;
        if (codes) chips.push(`<span class="vz-off vz-off-crit">${icon("alert")}<span><b>Warning light:</b> the car's computer has logged ${codes === 1 ? "a fault" : codes + " faults"}</span></span>`);
        return `<div class="vz-card vz-what">
            <div class="vz-title"><span>What's wrong</span></div>
            ${headlines(d).map(([big, why, notice]) => `<div class="vz-problem">
                <p class="vz-head-line">${esc(big)}</p>
                ${why ? `<p class="vz-why">${esc(why)}</p>` : ""}
                ${notice ? `<p class="vz-notice"><b>You might notice:</b> ${esc(notice)}.</p>` : ""}
            </div>`).join("")}
            ${chips.length ? `<div class="vz-offs">${chips.join("")}</div>` : ""}
        </div>`;
    }

    // The single most pressing reason behind an urgent verdict, so "Stop driving" never looks unexplained.
    function urgentReason(d, t) {
        if (t && t.coolantTempC > 105) return "The engine is overheating.";
        if (d.incident?.airbagsDeployed) return "The airbags went off.";
        if (d.incident && (d.incident.parts || []).some((p) => p.critical && p.status === "likely_damaged")) return `The ${d.incident.title.toLowerCase()} damaged something important.`;
        if (t && t.rpm > 4500) return "The engine is revving dangerously high.";
        if (t && (t.dtcs || []).some((c) => /^P030/.test(c))) return "The engine is misfiring.";
        if (t && t.fuelLevelPct < 5) return "The car is almost out of fuel.";
        return "";
    }

    function render(container, d, telemetry, opts) {
        if (!container || !d) return;
        opts = Object.assign({ risks: true, detailNodes: [] }, opts);
        const wasOpen = container.querySelector(".vz-detail") && !container.querySelector(".vz-detail").hidden;
        const steps = allSteps(d);
        const fs = container.clientWidth && container.clientWidth < 520 ? 21 : 12;
        container.innerHTML = `<div class="vz">
            ${verdictHtml(d.severity, urgentReason(d, telemetry))}
            <div class="vz-simple">
                ${simpleHtml(d, telemetry)}
                ${carHtml(d, fs)}
                ${stepsHtml(steps.slice(0, 2), "Do this first")}
            </div>
            <button type="button" class="vz-more" aria-expanded="false">${icon("search")}<span>Explain more</span></button>
            <div class="vz-detail" hidden>
                <p class="vz-detail-intro">The details behind this answer: how sure the AI is, what the readings show, how the fault developed and what happens if it is left.</p>
                <div class="vz-grid">
                    ${confidenceHtml(d.analysis)}
                    ${readingsHtml(telemetry, d)}
                    ${timelineHtml(d.analysis)}
                    ${opts.risks ? risksHtml(d.analysis) : ""}
                </div>
                ${stepsHtml(steps, "Every step, in order")}
                <div class="vz-detail-extra"></div>
            </div>
        </div>`;
        const more = container.querySelector(".vz-more"), detail = container.querySelector(".vz-detail");
        const extra = container.querySelector(".vz-detail-extra");
        (opts.detailNodes || []).forEach((n) => n && extra.appendChild(n));
        const set = (open) => {
            detail.hidden = !open;
            more.setAttribute("aria-expanded", String(open));
            more.querySelector("span").textContent = open ? "Show less" : "Explain more";
        };
        more.addEventListener("click", () => {
            const open = detail.hidden;
            set(open);
            if (open) detail.scrollIntoView({ behavior: "smooth", block: "start" });
        });
        if (wasOpen) set(true);
    }

    window.autodiagViz = { render };
})();
