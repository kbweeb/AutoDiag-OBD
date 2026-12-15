// Shows the fine-tuned RAG writer's version of a diagnosis once it is ready (it is written in the background).
window.autodiagWriteup = function (el, writeupId) {
    if (!el || !writeupId) return;
    const started = Date.now();
    el.hidden = false;
    el.innerHTML = '<div class="small text-muted">AI writer (fine-tuned model) is drafting its explanation…</div>';
    const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    const tick = async () => {
        let w = null;
        try {
            const r = await fetch(`/dash/api/writeup/${encodeURIComponent(writeupId)}`, { cache: "no-store" });
            if (r.ok) w = await r.json();
        } catch { /* keep trying */ }
        const secs = Math.round((Date.now() - started) / 1000);
        if (w && w.status === "done") {
            el.innerHTML = `<h6 class="mt-3">AI write-up <span class="small text-muted">(${esc(w.model)}, ${esc(w.seconds)} s)</span></h6>
                <p class="mb-0">${esc(w.text)}</p>`;
        } else if (w && (w.status === "rejected" || w.status === "failed")) {
            el.innerHTML = `<div class="small text-muted mt-2">AI write-up not shown: ${esc(w.reason || w.status)}. The explanation above stands.</div>`;
        } else if (secs > 360) {
            el.innerHTML = '<div class="small text-muted mt-2">AI write-up is taking too long; the explanation above stands.</div>';
        } else {
            el.innerHTML = `<div class="small text-muted mt-2">AI writer (fine-tuned model) is drafting its explanation… ${secs} s</div>`;
            setTimeout(tick, 4000);
        }
    };
    setTimeout(tick, 2000);
};
