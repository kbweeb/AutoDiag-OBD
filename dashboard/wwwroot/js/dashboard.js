// AutoDiag live dashboard: polls /dash/api/{id}/live and renders gauges, bars, trend chart and alerts.
(function () {
    "use strict";
    const root = document.getElementById("dash");
    if (!root) return;

    const vehicleId = root.dataset.vehicle;
    const refreshMs = Number(root.dataset.refresh || 2) * 1000;
    const historyMinutes = Number(root.dataset.historyMinutes || 10);
    const api = (path) => `/dash/api/${encodeURIComponent(vehicleId)}/${path}`;
    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
        ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

    let history = [];          // telemetry points, oldest first
    let lastTimestamp = null;
    let lastTelemetry = null;  // newest reading, drawn against normal ranges in the diagnosis
    const MAX_POINTS = 600;

    // ---------- gauges (SVG semicircle) ----------
    function arcPath(frac) {
        const a = Math.PI * (1 - Math.max(0, Math.min(1, frac)));
        const x = 60 + 48 * Math.cos(a), y = 62 - 48 * Math.sin(a);
        return `M12 62 A48 48 0 0 1 ${x.toFixed(2)} ${y.toFixed(2)}`;
    }
    document.querySelectorAll(".gauge").forEach((g) => {
        g.innerHTML = `<svg viewBox="0 0 120 70" aria-hidden="true">
              <path d="M12 62 A48 48 0 0 1 108 62" fill="none" stroke="#e2e8f0" stroke-width="10" stroke-linecap="round"/>
              <path class="g-arc" d="M12 62 A48 48 0 0 1 12 62" fill="none" stroke="#2563eb" stroke-width="10" stroke-linecap="round"/>
            </svg>
            <div class="g-val">–</div><div class="g-lab">${esc(g.dataset.label)} (${esc(g.dataset.unit)})</div>`;
    });
    function setGauge(g, value) {
        const min = Number(g.dataset.min || 0), max = Number(g.dataset.max || 100);
        const warn = g.dataset.warn ? Number(g.dataset.warn) : Infinity;
        const crit = g.dataset.crit ? Number(g.dataset.crit) : Infinity;
        const arc = g.querySelector(".g-arc");
        arc.setAttribute("d", arcPath((value - min) / (max - min)));
        arc.setAttribute("stroke", value >= crit ? "#dc2626" : value >= warn ? "#d97706" : "#2563eb");
        g.querySelector(".g-val").textContent = Math.round(value).toLocaleString();
    }

    // ---------- bars ----------
    document.querySelectorAll(".bar").forEach((b) => {
        b.innerHTML = `<div class="b-top"><span>${esc(b.dataset.label)}</span><strong class="b-val">–</strong></div>
                       <div class="b-track"><div class="b-fill"></div></div>`;
    });
    function setBar(b, value) {
        const pct = Math.max(0, Math.min(100, value));
        b.querySelector(".b-fill").style.width = pct + "%";
        b.querySelector(".b-val").textContent = pct.toFixed(0) + "%";
        b.classList.toggle("low", b.dataset.low !== undefined && pct <= Number(b.dataset.low));
    }

    // ---------- trend chart (plain canvas, no libraries so it works offline) ----------
    const canvas = $("chart"), metricSel = $("chart-metric");
    function drawChart() {
        const dpr = window.devicePixelRatio || 1;
        const w = canvas.clientWidth, h = 160;
        canvas.width = w * dpr; canvas.height = h * dpr;
        const ctx = canvas.getContext("2d");
        ctx.scale(dpr, dpr);
        ctx.clearRect(0, 0, w, h);
        const key = metricSel.value;
        const pts = history.map((t) => t[key]).filter((v) => typeof v === "number");
        ctx.font = "11px system-ui, sans-serif";
        ctx.fillStyle = "#64748b";
        if (pts.length < 2) { ctx.fillText("Waiting for more readings…", 8, h / 2); return; }
        let lo = Math.min(...pts), hi = Math.max(...pts);
        if (hi - lo < 1) { hi += 1; lo -= 1; }
        const pad = 22, x = (i) => pad + (i / (pts.length - 1)) * (w - pad - 6), y = (v) => 8 + (1 - (v - lo) / (hi - lo)) * (h - 26);
        ctx.strokeStyle = "#e2e8f0"; ctx.lineWidth = 1;
        [lo, (lo + hi) / 2, hi].forEach((v) => {
            ctx.beginPath(); ctx.moveTo(pad, y(v)); ctx.lineTo(w, y(v)); ctx.stroke();
            ctx.fillText(Math.round(v), 0, y(v) + 4);
        });
        ctx.strokeStyle = "#2563eb"; ctx.lineWidth = 2; ctx.beginPath();
        pts.forEach((v, i) => (i ? ctx.lineTo(x(i), y(v)) : ctx.moveTo(x(i), y(v))));
        ctx.stroke();
    }
    metricSel.addEventListener("change", drawChart);
    window.addEventListener("resize", drawChart);

    // ---------- health / alerts ----------
    function renderHealth(health) {
        const status = (health?.status || "NO_DATA").toUpperCase();
        $("banner").className = "banner banner-" + status.toLowerCase();
        $("status-text").textContent = status.replace("_", " ");
        $("score").textContent = health && status !== "NO_DATA" ? health.score : "–";
        const n = health?.alerts?.length || 0;
        $("status-sub").textContent = {
            OK: "All readings normal",
            OFFLINE: "No new data — is the adapter connected?",
            NO_DATA: "No readings received yet",
        }[status] || `${n} issue${n === 1 ? "" : "s"} found`;

        $("dtcs").innerHTML = (health?.activeDtcs || []).map((c) => `<span class="dtc">${esc(c)}</span>`).join("");
        $("alerts").innerHTML = n
            ? health.alerts.map((a) => `<li><span class="sev sev-${esc(a.severity.toLowerCase())}">${esc(a.severity)}</span>${esc(a.message)}</li>`).join("")
            : `<li class="text-muted">No alerts.</li>`;
    }

    function renderTelemetry(t) {
        document.querySelectorAll(".gauge").forEach((g) => setGauge(g, Number(t[g.dataset.key] || 0)));
        document.querySelectorAll(".bar").forEach((b) => setBar(b, Number(t[b.dataset.key] || 0)));
        $("last-seen").textContent = "updated " + new Date(t.timestamp).toLocaleTimeString();
    }

    function setConn(state, message) {
        $("conn").className = "conn conn-" + state;
        const err = $("error");
        err.classList.toggle("d-none", !message);
        err.textContent = message || "";
    }

    async function getJson(url, options) {
        const res = await fetch(url, options);
        const body = await res.json().catch(() => null);
        if (!res.ok) throw new Error(body?.detail || body?.message || `Request failed (${res.status})`);
        return body;
    }

    // ---------- polling ----------
    async function poll() {
        try {
            const snap = await getJson(api("live"));
            setConn("ok");
            renderHealth(snap.health);
            if (snap.telemetry) {
                lastTelemetry = snap.telemetry;
                renderTelemetry(snap.telemetry);
                if (snap.telemetry.timestamp !== lastTimestamp) {
                    lastTimestamp = snap.telemetry.timestamp;
                    history.push(snap.telemetry);
                    if (history.length > MAX_POINTS) history = history.slice(-MAX_POINTS);
                    drawChart();
                }
            }
        } catch (e) {
            setConn("err", e.message);
        } finally {
            setTimeout(poll, document.hidden ? refreshMs * 3 : refreshMs);
        }
    }

    async function loadHistory() {
        try {
            history = await getJson(api(`history?minutes=${historyMinutes}&limit=${MAX_POINTS}`));
            lastTimestamp = history.length ? history[history.length - 1].timestamp : null;
        } catch { history = []; }
        drawChart();
    }

    // ---------- AI diagnosis ----------
    const list = (title, items) => items?.length
        ? `<h6>${title}</h6><ul>${items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : "";

    $("diagnose").addEventListener("click", async () => {
        const btn = $("diagnose"), out = $("diagnosis");
        btn.disabled = true; btn.textContent = "Analysing…";
        out.innerHTML = "";
        try {
            const d = await getJson(api("diagnose"), {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ question: $("question").value.trim() || null }),
            });
            // Simple answer first; the text, the AI write-up and the sources sit behind "Explain more".
            out.innerHTML = `<div class="diag"><div id="viz"></div></div>`;
            const text = document.createElement("div");
            text.className = "vz-card vz-fulltext";
            text.innerHTML = `<div class="vz-title"><span>Full explanation</span></div>
                <p class="mb-0">${esc(d.summary)}</p>
                <div id="writeup" hidden></div>
                ${list("Likely causes", d.likelyCauses)}
                ${list("What to do", d.recommendedActions)}
                <div class="refs">Based on: ${d.references.map((r) => esc(r.code)).join(", ") || "—"} · ${esc(d.source)}</div>`;
            window.autodiagViz.render($("viz"), d, lastTelemetry, { detailNodes: [text] });
            window.autodiagWriteup?.($("writeup"), d.writeupId);
        } catch (e) {
            out.innerHTML = `<div class="alert alert-warning mb-0">${esc(e.message)}</div>`;
        } finally {
            btn.disabled = false; btn.textContent = "Diagnose my car";
        }
    });

    loadHistory().then(poll);
})();
