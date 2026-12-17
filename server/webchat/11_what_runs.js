// ---------------------------------------------------------------- Settings → Integrations → What do I have? (0.67)
// One look at the home network, Docker and the PCs with the helper, sorted by what you can do with each program.
function drawHave(box, scan, use) {
  if (scan.on === false) { box.innerHTML = ""; return; }
  const last = scan.last, busy = scan.running, WHY = { fits: "Fits", tight: "Tight", no: "Doesn't fit" };
  const group = (title, rows) => rows.length ? `<div style="border-top:1px solid var(--line);padding:8px 0"><b>${esc(T(title))}</b>${rows.join("")}</div>` : "";
  const line = (name, sub, extra) => `<div style="display:flex;gap:4px 8px;align-items:center;margin:4px 0;flex-wrap:wrap"><span data-notr>${esc(name)}</span> <span class="sub" data-notr style="word-break:break-word">${esc(sub)}</span>${extra || ""}</div>`;
  const place = r => [r.url || r.where || r.host, r.url && r.where, !r.running && T("stopped"), r.through].filter(Boolean).join(" · ");
  const l = last || { found: [], unsupported: [], other_containers: [], pcs: [], could_add: [] };
  const ready = l.found.filter(r => !r.configured), any = l.found.length || l.unsupported.length;
  box.innerHTML = `<div style="border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:10px 0"><b>${T("What do I have?")}</b>
    <p class="sub">${T("Looks on your home network, in Docker and on your computers for programs you already run. No passwords are tried, nothing is changed, and the list stays on your server. You can also ask Stella: “what's running here?”")}</p>
    <div class="btns" style="justify-content:flex-start"><button class="ghost" data-look ${busy ? "disabled" : ""}>${T("Look now")}</button><span class="sub">${busy ? T("Looking… this takes up to a minute.") : last ? esc(new Date(last.at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })) : ""}</span></div>
    ${l.docker_problem ? `<p class="sub" style="color:#ffb86b">Docker: <span data-notr>${esc(l.docker_problem)}</span></p>` : ""}
    ${last && !any ? `<p class="sub">${T("Nothing found. Programs at unusual addresses can still be connected below.")}</p>` : ""}
    ${group("Ready to connect", ready.map(r => line(r.label, place(r), d_has(r.id) ? `<button class="ghost" data-use="${l.found.indexOf(r)}">${esc(T(r.url ? "Use this address" : "Connect"))}</button>`
      : r.id === "home_assistant" ? `<button class="ghost" data-ha>${esc(T("Connect"))}</button>` : "")))}
    ${group("Connected", l.found.filter(r => r.configured).map(r => line(r.label, place(r))))}
    ${group("Found, but Stella can't work with them yet", l.unsupported.map(r => line(r.label, place(r))))}
    ${l.other_containers.length ? `<div style="border-top:1px solid var(--line);padding:8px 0"><b>${T("Other containers")}</b><div class="sub" data-notr>${esc(l.other_containers.join(", "))}</div></div>` : ""}
    ${group("On your computers", l.pcs.map(p => line(p.name, !p.on ? T("off") : `${p.count} ${T("programs")}` + (p.known.length ? ": " + p.known.join(", ") : ""))))}
    ${group("Worth adding", l.could_add.map(x => `<div style="margin:6px 0"><span data-notr>${esc(x.label)}</span> <span class="sub">${esc(T(x.about))}</span><div class="sub"><b>${esc(T(WHY[x.verdict]))}</b> <span data-notr>${esc(x.on)}${x.why ? ": " + esc(x.why) : ""}</span></div>
      ${x.can_install && x.verdict !== "no" && l.docker ? `<button class="ghost" data-inst="${esc(x.id)}">${esc(T("Set up"))}</button>` : ""}</div>`))}</div>`;
  function d_has(id) { const root = box.closest(".dialog"); return !!(root && root.querySelector(`[data-sid="${id}"]`)); }
  box.onclick = async e => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.use) return use(l.found[+b.dataset.use]);
    if ("ha" in b.dataset) return openHome();
    if (b.dataset.inst) { const i = document.querySelector(`#progCard [data-act="install"][data-p="${b.dataset.inst}"]`); if (i) i.click(); return; }
    if ("look" in b.dataset) {
      try {
        await api("/integrations/scan", { method: "POST", json: {} });
        drawHave(box, { ...scan, running: true }, use);
      } catch (er) { alertBox(er.message); }
    }
  };
  if (busy) setTimeout(async () => { if (box.isConnected) drawHave(box, await api("/integrations/scan").catch(() => scan), use); }, 1500);
}
