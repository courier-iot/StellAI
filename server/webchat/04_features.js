// ---------------------------------------------------------------- inbox, MCP servers, setup, features, timeline, game mode
// The inbox: approvals waiting for an OK (from any chat, a background job or an install), alerts and running tasks.
const INBOX = { since: Date.now() - 3600_000, pending: [], tasks: [], shown: new Set(), timer: 0 };
const when = ms => new Date(ms).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
async function pollInbox() {
  if (!KEY) return;
  try {
    const r = await api("/inbox?since=" + INBOX.since);
    INBOX.pending = r.approvals || []; INBOX.tasks = r.tasks || [];
    for (const a of (r.alerts || []).slice().reverse()) if (a.ts > INBOX.since) { INBOX.since = a.ts; if (!AVATAR_MODE) notice(a.title + (a.text ? ": " + a.text : "")); }
    const fresh = INBOX.pending.filter(a => !INBOX.shown.has(a.id));
    $("#inboxCount").textContent = INBOX.pending.length ? String(INBOX.pending.length) : (INBOX.tasks.length ? "…" : "");
    if (fresh.length && !AVATAR_MODE && !document.querySelector(".overlay")) { fresh.forEach(a => INBOX.shown.add(a.id)); openInbox(); }
  } catch {}
}
async function decide(id, approved) { try { await api("/approvals/" + id, { method: "POST", json: { approved, by: "web" } }); } catch (e) { notice(e.message); } }
async function openInbox() {
  const d = dialog(`<h2>${icon("check")}Inbox</h2><div id="ib"><p class="sub">Loading…</p></div><div class="btns"><button id="tl">Activity timeline</button><button id="close">Close</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#tl").onclick = () => { d.remove(); openTimeline(); };
  const draw = async () => {
    let r = { approvals: [], alerts: [], tasks: [] };
    try { r = await api("/inbox?since=" + (Date.now() - 86400_000)); } catch (e) { notice(e.message); }
    INBOX.pending = r.approvals || []; $("#inboxCount").textContent = INBOX.pending.length ? String(INBOX.pending.length) : "";
    const ap = INBOX.pending.map(a => `<div class="row" style="flex-wrap:wrap;align-items:flex-start"><div class="t"><b>${esc(a.title)}</b>${a.risk === "high" ? ` <span style="color:var(--gold)">${icon("warn", "solo")}</span>` : ""}
        <div class="sub">${esc(when(a.created_at))} · ${esc(a.kind)}</div>${a.detail ? `<pre style="white-space:pre-wrap;max-height:180px;overflow:auto;margin:6px 0">${esc(a.detail)}</pre>` : ""}</div>
        <button data-no="${a.id}">Decline</button><button class="primary" data-yes="${a.id}">Approve</button></div>`).join("");
    const tk = (r.tasks || []).map(t => `<div class="row"><span class="t">${esc(t.title)}<div class="sub">${esc(t.status || "")}${t.progress != null ? " · " + Math.round(t.progress * 100) + "%" : ""}</div></span><button class="ghost" data-cancel="${t.id}">Cancel</button></div>`).join("");
    const al = (r.alerts || []).slice(0, 12).map(a => `<div class="row"><span class="t">${esc(a.title)}<div class="sub">${esc(when(a.ts))}${a.text ? " · " + esc(a.text) : ""}</div></span>${a.conv_id ? `<button class="ghost" data-open="${esc(a.conv_id)}">Open</button>` : ""}</div>`).join("");
    d.querySelector("#ib").innerHTML = `<h3 class="hud">Waiting for your OK</h3><div class="list">${ap || `<p class="sub">Nothing waiting.</p>`}</div>
      ${tk ? `<h3 class="hud" style="margin-top:14px">Running in the background</h3><div class="list">${tk}</div>` : ""}
      <h3 class="hud" style="margin-top:14px">Recent alerts</h3><div class="list">${al || `<p class="sub">None in the last day.</p>`}</div>`;
  };
  draw();
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return; const t = b.dataset;
    if (t.yes || t.no) { b.disabled = true; await decide(t.yes || t.no, !!t.yes); draw(); }
    else if (t.cancel) { await api(`/tasks/${t.cancel}/cancel`, { method: "POST", json: {} }).catch(() => {}); draw(); }
    else if (t.open) { d.remove(); await sync(); openChat(t.open); } };
}
async function openFeatures() {
  const d = dialog(`<h2>${icon("bolt")}Features</h2><p class="sub">Every part added in 0.40 can be switched off here (for every device) if it misbehaves, without going back a version.</p><div class="list" id="fl"></div><div class="btns"><button id="close">Close</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  const draw = r => { d.querySelector("#fl").innerHTML = r.features.map(f => `<label class="row" style="gap:10px"><input type="checkbox" data-f="${f.id}" style="width:auto" ${f.on ? "checked" : ""}><span class="t">${esc(f.label)}</span></label>`).join(""); };
  try { draw(await api("/features")); } catch (e) { d.querySelector("#fl").innerHTML = `<p class="err">${esc(e.message)}</p>`; }
  d.onchange = async e => { const f = e.target.dataset.f; if (!f) return; try { draw(await api("/features", { method: "POST", json: { [f]: e.target.checked } })); } catch (er) { notice(er.message); } };
}
async function openMcp() {
  const d = dialog(`<h2>${icon("plug")}MCP servers</h2><p class="sub">Programs that give ${esc(NAME())} more tools. Adding one waits for your OK in the inbox, local ones run a pinned version, and tools that can change things ask first. Their tools load only in their modes or when a message mentions them.</p>
    <div id="ml"><p class="sub">Loading…</p></div>
    <h3 class="hud" style="margin-top:14px">Add your own</h3>
    <input id="mn" placeholder="Name, e.g. home-assistant"><input id="mw" style="margin-top:6px" placeholder="Command (npx -y package@1.2.3 …) or address (http://…/api/mcp)">
    <input id="mt" type="password" style="margin-top:6px" placeholder="Token (network servers, optional)" autocomplete="off">
    <input id="mk" style="margin-top:6px" placeholder="Words that load its tools, e.g. light, thermostat (optional)">
    <select id="ma" style="margin-top:6px">${[["changes", "Ask before tools that can change things"], ["destructive", "Ask only before running programs, changing devices or deleting"], ["all", "Ask before every tool"], ["none", "Never ask"]].map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>
    <div class="btns"><button id="close">Close</button><button class="primary" id="add">Add (asks for your OK)</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  const draw = async () => {
    let r; try { r = await api("/mcp"); } catch (e) { d.querySelector("#ml").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
    const pre = r.presets.filter(p => !p.added).map(p => `<div class="row"><span class="t"><b>${esc(p.label)}</b><div class="sub">${esc(p.about)}</div></span><button data-preset="${esc(p.id)}">Add</button></div>`).join("");
    d.querySelector("#ml").innerHTML = (r.enabled ? "" : `<p class="err">MCP servers are switched off in Features.</p>`) + `<div class="list">${r.servers.map(s => `<div class="row" style="flex-wrap:wrap;align-items:flex-start"><div class="t"><b>${esc(s.label)}</b> <span class="sub">${esc(s.state)}${s.tools.length ? " · " + s.tools.length + " tools" : ""}</span>
      <div class="sub">${esc(s.where)}<br>${esc(s.pinned)}</div>${s.error ? `<div class="sub" style="color:var(--red)">${esc(s.error)}</div>` : ""}
      ${s.tools.length ? `<details><summary class="sub">Tools</summary>${s.tools.map(t => `<div class="sub">${t.read_only ? "" : icon("warn", "solo")} <b>${esc(t.name)}</b> ${esc(t.description)}</div>`).join("")}</details>` : ""}</div>
      ${s.approved ? `<button class="ghost" data-tog="${esc(s.name)}" data-on="${s.enabled ? 1 : 0}">${s.enabled ? "Turn off" : "Turn on"}</button><button class="ghost" data-restart="${esc(s.name)}">Restart</button>${s.transport === "stdio" ? `<button class="ghost" data-up="${esc(s.name)}">Check for update</button>` : `<button class="ghost" data-oauth="${esc(s.name)}">Sign in</button>`}` : ""}
      <button class="ghost" data-del="${esc(s.name)}">${icon("trash", "solo")}</button></div>`).join("") || `<p class="sub">None yet.</p>`}</div>` +
      (pre ? `<h3 class="hud" style="margin-top:12px">Ready to add</h3><div class="list">${pre}</div>` : "");
  };
  draw();
  d.querySelector("#add").onclick = async () => {
    const w = d.querySelector("#mw").value.trim(), body = { name: d.querySelector("#mn").value.trim(), triggers: d.querySelector("#mk").value.trim(), ask_first: d.querySelector("#ma").value };
    if (/^https?:\/\//.test(w)) body.url = w; else body.command = w;
    const t = d.querySelector("#mt").value.trim(); if (t) body.token = t;
    try { await api("/mcp", { method: "POST", json: body }); notice("Added: approve it in the inbox to start it."); draw(); pollInbox(); } catch (e) { alertBox(e.message); } };
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return; const t = b.dataset;
    try {
      if (t.preset) { await api("/mcp", { method: "POST", json: { preset: t.preset } }); notice("Added: approve it in the inbox to install and start it."); pollInbox(); }
      else if (t.tog) await api("/mcp/" + t.tog, { method: "POST", json: { enabled: t.on !== "1" } });
      else if (t.restart) await api(`/mcp/${t.restart}/restart`, { method: "POST", json: {} });
      else if (t.oauth) {          // OAuth sign-in: the page opens in a new tab and comes back to this hub
        const r = await api(`/mcp/${t.oauth}/oauth`, { method: "POST", json: { redirect: location.origin + "/mcp/oauth/callback" } });
        window.open(r.url, "_blank", "noopener"); notice("Sign in on the page that opened; it connects when you're back."); setTimeout(draw, 8000); return; }
      else if (t.up) { const r = await api(`/mcp/${t.up}/upgrade`, { method: "POST", json: {} }); notice(r.up_to_date ? "Already the newest version." : "A newer version is waiting for your OK in the inbox."); }
      else if (t.del) { if (!(await confirmBox("Remove this MCP server?"))) return; await api("/mcp/" + t.del, { method: "DELETE" }); }
      else return;
      draw();
    } catch (er) { alertBox(er.message); } };
}
async function openSetup() {
  const d = dialog(`<h2>${icon("wrench")}Setup checklist</h2><p class="sub">Helper programs some features need. Install downloads from the publisher, checks the checksum and installs into StellAI's own tools folder on the server; it asks for your OK first.</p><div class="list" id="sl"></div><div class="btns"><button id="close">Close</button></div>`);
  let timer = 0;
  d.querySelector("#close").onclick = () => { clearTimeout(timer); d.remove(); };
  const draw = async () => {
    if (!d.isConnected) return;
    let r; try { r = await api("/setup"); } catch (e) { d.querySelector("#sl").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
    d.querySelector("#sl").innerHTML = r.items.map(i => `<div class="row"><span class="t"><b>${esc(i.label)}</b> <span class="sub">for ${esc(i.for)}</span>
      <div class="sub">${i.installed ? icon("check", "solo") + " installed " + esc(i.detail || "") : i.installing ? esc(i.status) + (i.progress != null ? " · " + Math.round(i.progress * 100) + "%" : "") : esc(i.size)}${i.error ? ` <span style="color:var(--red)">${esc(i.error)}</span>` : ""}</div></span>
      ${i.installed || i.installing ? "" : `<button data-inst="${i.id}">Install</button>`}</div>`).join("");
    if (r.items.some(i => i.installing)) timer = setTimeout(draw, 2000);
  };
  draw();
  d.onclick = async e => { const b = e.target.closest("[data-inst]"); if (!b) return;
    try { await api(`/setup/${b.dataset.inst}/install`, { method: "POST", json: {} }); notice("Approve it in the inbox to start installing."); pollInbox(); setTimeout(draw, 1500); } catch (er) { alertBox(er.message); } };
}
async function openTimeline() {
  const d = dialog(`<h2>${icon("scroll")}Activity timeline</h2><p class="sub">What ${esc(NAME())} did and why: tools, phone actions, approvals, background work. Undo takes back what can be taken back; phone actions keep their own Undo button in the chat.</p><div class="list" id="tl"><p class="sub">Loading…</p></div><div class="btns"><button id="more">Older</button><button id="close">Close</button></div>`);
  let before = 0;
  d.querySelector("#close").onclick = () => d.remove();
  const load = async (append) => {
    let r; try { r = await api("/timeline?limit=60" + (before ? "&before=" + before : "")); } catch (e) { d.querySelector("#tl").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
    const html = r.items.map(x => `<div class="row"><span class="t">${esc(x.title)}<div class="sub">${esc(when(x.ts))}${x.why ? " · " + esc(x.why) : ""}${x.detail ? " · " + esc(x.detail.slice(0, 160)) : ""}</div></span>
      ${x.can_undo ? `<button class="ghost" data-undo="${x.id}">Undo</button>` : x.undone ? `<span class="sub">undone</span>` : ""}${x.conv_id ? `<button class="ghost" data-open="${esc(x.conv_id)}">Chat</button>` : ""}</div>`).join("");
    if (r.items.length) before = r.items[r.items.length - 1].ts;
    d.querySelector("#tl").innerHTML = (append ? d.querySelector("#tl").innerHTML : "") + (html || (append ? "" : `<p class="sub">${r.enabled ? "Nothing yet." : "The timeline is switched off in Features."}</p>`));
  };
  load(false);
  d.querySelector("#more").onclick = () => load(true);
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return; const t = b.dataset;
    if (t.undo) { try { await api(`/timeline/${t.undo}/undo`, { method: "POST", json: {} }); before = 0; load(false); loadMeta(); } catch (er) { alertBox(er.message); } }
    else if (t.open) { d.remove(); await sync(); openChat(t.open); } };
}
async function openGame() {
  let g; try { g = await api("/game"); } catch (e) { alertBox(e.message); return; }
  const d = dialog(`<h2>${icon("game")}Game detect mode</h2>${g.pc ? `<p class="sub">When a game runs on the PC Stella lives on, her model leaves the graphics card, her avatar and wake word on that PC pause, and alerts that can wait are held. Phones move to a backup server if you have one.</p>
    <p>${g.active ? `<b style="color:var(--gold)">Paused for ${esc(g.game)}</b> since ${esc(when(g.since))}` : "Not playing right now."}${g.can_pause ? "" : ` <span class="sub">(this setup can't unload the model; the rest still happens)</span>`}</p>
    <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="gon" style="width:auto" ${g.mode !== "off" ? "checked" : ""}>Detect games by themselves</label>
    <label class="sub" style="display:block;margin-top:8px">Always count as games (program names, comma separated)</label><input id="gg" value="${esc(g.games.join(", "))}" placeholder="mygame.exe">
    <label class="sub" style="display:block;margin-top:8px">Never count as games</label><input id="gn" value="${esc(g.not_games.join(", "))}" placeholder="blender.exe">
    <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="ggpu" style="width:auto" ${g.gpu_check ? "checked" : ""}>Also when something else keeps the graphics card busy (NVIDIA)</label>
    <label class="sub" style="display:block;margin-top:8px">While a game runs</label>
    <select id="gwhile"><option value="small" ${g.while_gaming !== "pause" ? "selected" : ""}>The small helper model answers on the CPU${g.small_model ? "" : " (no helper model is set up)"}</option><option value="pause" ${g.while_gaming === "pause" ? "selected" : ""}>Stella pauses (phones use a backup server)</option></select>
    <div class="btns"><button id="now">${g.active ? "Resume Stella now" : "Pause Stella now"}</button><button id="close">Close</button><button class="primary" id="save">Save</button></div>`
    : `<p>This server isn't someone's own PC, so game detect mode is off here. (It works in the Windows app and on Linux computers with a desktop.)</p><div class="btns"><button id="close">Close</button></div>`}`);
  d.querySelector("#close").onclick = () => d.remove();
  if (!g.pc) return;
  const list = v => v.split(",").map(x => x.trim()).filter(Boolean);
  d.querySelector("#now").onclick = async () => { try { await api("/game", { method: "POST", json: { override: g.active ? "off" : "on" } }); d.remove(); openGame(); } catch (e) { alertBox(e.message); } };
  d.querySelector("#save").onclick = async () => {
    try { await api("/game", { method: "POST", json: { mode: d.querySelector("#gon").checked ? "auto" : "off", games: list(d.querySelector("#gg").value), not_games: list(d.querySelector("#gn").value), gpu_check: d.querySelector("#ggpu").checked, while_gaming: d.querySelector("#gwhile").value } }); d.remove(); }
    catch (e) { alertBox(e.message); } };
}
async function openFailover() {
  let r; try { r = await api("/failover"); } catch (e) { alertBox(e.message); return; }
  const row = (s = {}) => `<div class="row fo" style="gap:6px"><input placeholder="Name" value="${esc(s.name || "")}" style="width:110px"><input placeholder="http://100.x.x.x:8080" value="${esc(s.url || "")}"><input type="password" placeholder="Its API key" value="${esc(s.key || "")}" autocomplete="off"></div>`;
  const d = dialog(`<h2>${icon("server")}Backup servers</h2><p class="sub">Other StellAI servers (same Tailscale network) that phones and screens switch to when this one is down or busy with a game, and switch back from when it returns. Each one keeps its own chats.</p>
    <div class="list" id="fl">${(r.servers.length ? r.servers : [{}]).map(row).join("")}</div><button class="ghost" id="addfo">+ Another</button><div id="fres"></div>
    <div class="btns"><button id="test">Test</button><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#addfo").onclick = () => d.querySelector("#fl").insertAdjacentHTML("beforeend", row());
  const collect = () => [...d.querySelectorAll(".fo")].map(el => { const [n, u, k] = el.querySelectorAll("input"); return { name: n.value.trim(), url: u.value.trim(), key: k.value.trim() }; }).filter(s => s.url);
  d.querySelector("#save").onclick = async () => { try { await api("/failover", { method: "POST", json: { servers: collect() } }); d.remove(); notice("Saved: phones pick it up on their next sync."); } catch (e) { alertBox(e.message); } };
  d.querySelector("#test").onclick = async () => { try { await api("/failover", { method: "POST", json: { servers: collect() } }); const t = await api("/failover", { method: "POST", json: { test: true } });
    d.querySelector("#fres").innerHTML = t.results.map(x => `<p class="sub">${x.ok ? icon("check", "solo") : icon("cross", "solo")} ${esc(x.name)} ${x.ok ? (x.busy ? "(busy: " + esc(x.busy) + ")" : "ready") : esc(x.error || "not reachable")}</p>`).join(""); } catch (e) { alertBox(e.message); } };
}
setInterval(pollInbox, 15000);
setTimeout(pollInbox, 3000);

// ---------------------------------------------------------------- 0.41: home, briefing, monitors, energy, learning, records
const inp = (id, label, value = "", ph = "", type = "text") => `<label class="sub" style="display:block;margin-top:8px">${label}</label><input id="${id}" type="${type}" value="${esc(value)}" placeholder="${esc(ph)}" autocomplete="off">`;
const chk = (id, label, on) => `<label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="${id}" style="width:auto" ${on ? "checked" : ""}>${label}</label>`;
async function openHome() {
  let h; try { h = await api("/home"); } catch (e) { alertBox(e.message); return; }
  const d = dialog(`<h2>${icon("home")}Home</h2>
    <h3 class="hud">Home Assistant</h3><p class="sub">Lights, plugs, climate and scenes by voice or chat. Locks, garage doors, gates and alarms always ask first. Status: <b>${esc(h.ha_state)}</b></p>
    ${inp("haUrl", "Address", h.ha_url, "http://homeassistant.local:8123")}${inp("haTok", "Long-lived access token (Home Assistant → your profile → Security)", "", h.ha_token_set ? "•••••••• (leave empty to keep)" : "", "password")}
    ${inp("haPeople", "People to follow for home/away (optional)", h.presence_entities.join(", "), "person.me, person.partner")}
    ${inp("tsDev", "Phones on Tailscale to follow (their Tailscale names; home when reached on the home network)" + (h.tailscale ? "" : " — Tailscale isn't on this server"), (h.tailscale_devices || []).join(", "), "pixel-8a")}
    <h3 class="hud" style="margin-top:14px">Where home is</h3><p class="sub">For the weather and for "after dark" routines.</p>
    ${inp("plLat", "Latitude", h.place.lat ?? "", "e.g. 48.86")}${inp("plLon", "Longitude", h.place.lon ?? "", "e.g. 2.35")}${inp("plName", "Place name", h.place.name, "e.g. Home")}
    <select id="plUnits" style="margin-top:8px"><option value="metric" ${h.place.units !== "imperial" ? "selected" : ""}>°C, km/h</option><option value="imperial" ${h.place.units === "imperial" ? "selected" : ""}>°F, mph</option></select>
    <h3 class="hud" style="margin-top:14px">Who's home</h3><div class="list">${Object.entries(h.presence.devices).map(([k, v]) => `<div class="row"><span class="t">${esc(k)}</span><span class="sub">${v.home ? "home" : "away"} · ${esc(when(v.at))}</span></div>`).join("") || `<p class="sub">Phones report this once the app is updated.</p>`}</div>
    <h3 class="hud" style="margin-top:14px">Routines</h3><div class="list" id="rl">${h.routines.map(r => `<div class="row"><span class="t">${esc(r.name)}<div class="sub">${esc(r.trigger)}${r.time ? " " + esc(r.time) : ""}${r.only_after_dark ? " · after dark" : ""}${r.between ? " · " + esc(r.between) : ""}${r.only_when_away ? " · nobody home" : ""} → ${esc(r.do)}</div></span><button class="ghost" data-run="${r.id}">Run</button><button class="ghost" data-delr="${r.id}">${icon("trash", "solo")}</button></div>`).join("") || `<p class="sub">Ask ${esc(NAME())}: "when I get home after dark, turn on the hall light".</p>`}</div>
    <h3 class="hud" style="margin-top:14px">Cameras</h3><p class="sub">One per line: name | ha | camera.front_door | doorbell entity (optional) — or name | frigate | http://frigate:5000 | camera name — or name | url | snapshot address</p>
    <textarea id="cams" rows="3" style="width:100%">${esc(h.cameras.map(c => [c.name, c.source, c.source === "ha" ? c.entity : c.url, c.source === "frigate" ? c.camera : c.doorbell].filter(Boolean).join(" | ")).join("\n"))}</textarea>
    <div class="btns"><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.run) { await api(`/routines/${b.dataset.run}/run`, { method: "POST", json: {} }).catch(er => alertBox(er.message)); notice("Running it…"); }
    if (b.dataset.delr) { await api("/routines/" + b.dataset.delr, { method: "DELETE" }); b.closest(".row").remove(); } };
  d.querySelector("#save").onclick = async () => {
    const v = id => d.querySelector(id).value.trim();
    try {
      const body = { url: v("#haUrl"), presence_entities: v("#haPeople").split(",").map(x => x.trim()).filter(Boolean),
                     tailscale_devices: v("#tsDev").split(",").map(x => x.trim()).filter(Boolean) };
      if (v("#haTok")) body.token = v("#haTok");
      await api("/home/assistant", { method: "POST", json: body });
      if (v("#plLat") && v("#plLon")) await api("/home/place", { method: "POST", json: { lat: v("#plLat"), lon: v("#plLon"), place: v("#plName"), units: d.querySelector("#plUnits").value } });
      const cams = v("#cams").split("\n").map(l => l.split("|").map(x => x.trim())).filter(x => x[0]).map(([name, source, a, b]) => source === "frigate" ? { name, source, url: a, camera: b } : source === "url" ? { name, source, url: a } : { name, source: "ha", entity: a, doorbell: b || "" });
      await api("/cameras", { method: "POST", json: { cameras: cams } });
      d.remove(); notice(body.token ? "Saved. Approve Home Assistant in the inbox to connect it." : "Saved."); pollInbox();
    } catch (e) { alertBox(e.message); } };
}
async function openBriefing() {
  let b; try { b = await api("/briefing"); } catch (e) { alertBox(e.message); return; }
  const names = { calendar: "Today's calendar (from the phone app)", reminders: "Reminders due today", weather: "Weather (needs Home → where home is)", news: "Headlines for your topics", server: "How the server is doing", alerts: "Alerts held overnight" };
  const d = dialog(`<h2>${icon("sun")}Morning briefing</h2><p class="sub">Said on the avatar screens, section by section — say "skip", "repeat", "more on that" or "stop" while she talks — and saved in the Morning briefing chat.${b.next_run ? " Next: " + esc(new Date(b.next_run * 1000).toLocaleString()) : ""}</p>
    ${chk("bOn", "On", b.enabled)}${inp("bTime", "Time", b.time, "07:00")}
    <select id="bDays" style="margin-top:8px">${[["daily", "Every day"], ["weekdays", "Weekdays"], ["weekends", "Weekends"]].map(([k, l]) => `<option value="${k}" ${b.days === k ? "selected" : ""}>${l}</option>`).join("")}</select>
    <h3 class="hud" style="margin-top:12px">Sections (drag order: top to bottom)</h3><div class="list" id="bSecs">${b.sections.map(k => `<div class="row" data-sec="${k}"><label style="display:flex;gap:8px;align-items:center;flex:1"><input type="checkbox" style="width:auto" ${b.off.includes(k) ? "" : "checked"}>${esc(names[k])}</label><button class="ghost" data-up="${k}">${icon("up", "solo")}</button></div>`).join("")}</div>
    ${inp("bNews", "News topics (comma separated)", b.news_topics, "AI, Saskatchewan, electronics")}${inp("bRoom", "Only the screen in this room (empty: every screen)", b.room)}${chk("bSpeak", "Say it on the avatar screens", b.speak)}
    <h3 class="hud" style="margin-top:12px">Quiet hours</h3><p class="sub">Alerts that can wait are held (they come in the briefing). Urgent ones, reminders, alarms and approvals still come.${b.quiet.held ? ` ${b.quiet.held} held now.` : ""}</p>
    ${chk("qOn", "On", b.quiet.enabled)}${inp("qStart", "From", b.quiet.start, "22:00")}${inp("qEnd", "Until", b.quiet.end, "07:00")}
    <div class="btns"><button id="now">Give it now</button><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#bSecs").onclick = e => { const b2 = e.target.closest("[data-up]"); if (!b2) return; const row = b2.closest(".row"); if (row.previousElementSibling) row.parentNode.insertBefore(row, row.previousElementSibling); };
  d.querySelector("#now").onclick = async () => { notice("Putting it together…"); try { await api("/briefing/now", { method: "POST", json: { name: NAME() } }); d.remove(); await sync(); openChat("briefing"); } catch (e) { alertBox(e.message); } };
  d.querySelector("#save").onclick = async () => {
    const rows = [...d.querySelectorAll("#bSecs [data-sec]")];
    try {
      await api("/briefing", { method: "POST", json: { enabled: d.querySelector("#bOn").checked, time: d.querySelector("#bTime").value.trim(), days: d.querySelector("#bDays").value,
        sections: rows.map(r => r.dataset.sec), off: rows.filter(r => !r.querySelector("input").checked).map(r => r.dataset.sec),
        news_topics: d.querySelector("#bNews").value, room: d.querySelector("#bRoom").value, speak: d.querySelector("#bSpeak").checked } });
      await api("/quiet", { method: "POST", json: { enabled: d.querySelector("#qOn").checked, start: d.querySelector("#qStart").value.trim(), end: d.querySelector("#qEnd").value.trim() } });
      d.remove(); notice("Saved.");
    } catch (e) { alertBox(e.message); } };
}
async function openMonitors() {
  const d = dialog(`<h2>${icon("eye")}Monitors</h2><p class="sub">Checked every few minutes without the AI; the phones get an alert when something changes. Or just ask ${esc(NAME())}: "tell me when the build fails".</p><div class="list" id="ml"></div>
    <h3 class="hud" style="margin-top:12px">Add one</h3><select id="mk">${[["github_build", "GitHub builds (owner/repo)"], ["web_page", "A web page (https://…)"], ["ha_state", "A Home Assistant entity"]].map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select>
    ${inp("mt", "What to watch", "", "e.g. owner/repo")}${inp("mn", "Name (optional)")}${inp("me", "Every … minutes", "10")}${chk("mu", "Urgent (alert even in quiet hours)", false)}
    <div class="btns"><button id="chk">Check all now</button><button id="close">Close</button><button class="primary" id="add">Add</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  const draw = async () => { const r = await api("/monitors"); d.querySelector("#ml").innerHTML = r.monitors.map(m => `<div class="row"><span class="t">${esc(m.name)}<div class="sub">${esc(m.kind)} · every ${m.every_min} min${m.urgent ? " · urgent" : ""}${m.error ? ` · <span style="color:var(--red)">${esc(m.error)}</span>` : ""}</div></span><button class="ghost" data-del="${m.id}">${icon("trash", "solo")}</button></div>`).join("") || `<p class="sub">None yet.</p>`; };
  draw().catch(e => notice(e.message));
  d.onclick = async e => { const b = e.target.closest("[data-del]"); if (b) { await api("/monitors/" + b.dataset.del, { method: "DELETE" }); draw(); } };
  d.querySelector("#chk").onclick = async () => { const r = await api("/monitors/check", { method: "POST", json: {} }); notice(r.alerts.length ? r.alerts.join("; ") : "Nothing changed."); draw(); };
  d.querySelector("#add").onclick = async () => { try { await api("/monitors", { method: "POST", json: { kind: d.querySelector("#mk").value, target: d.querySelector("#mt").value.trim(), name: d.querySelector("#mn").value.trim(), every_min: +d.querySelector("#me").value || 10, urgent: d.querySelector("#mu").checked } }); draw(); } catch (er) { alertBox(er.message); } };
}
async function openEnergy() {
  let r; try { r = await api("/energy"); } catch (e) { alertBox(e.message); return; }
  const lane = (k, l) => r.lanes[k] ? `<div class="row"><span class="t">${l}</span><span class="sub">${r.lanes[k].avg_wh} Wh · ${r.lanes[k].avg_s} s per answer (${r.lanes[k].answers})</span></div>` : "";
  const d = dialog(`<h2>${icon("bolt")}Energy</h2><p>Now: <b>${r.wall_w ?? r.gpu_w ?? "—"} W</b> ${r.source === "wall" ? "(whole PC, smart plug)" : r.source === "gpu" ? "(graphics card only)" : "(no reading: NVIDIA card or a smart plug needed)"}</p>
    <p class="sub">Today: ${r.today_wh} Wh for ${r.answers_today} answers.</p><div class="list">${lane("fast", "Quick model") + lane("deep", "Bigger model") || `<p class="sub">No answers measured yet.</p>`}</div>
    <label class="sub" style="display:block;margin-top:8px">When Auto would use the bigger model</label>
    <select id="eMode">${[["speed", "Speed first: use it whenever it helps"], ["balanced", "Balanced: only when it's worth the energy"], ["save", "Save energy: only when I ask for it"]].map(([k, l]) => `<option value="${k}" ${r.mode === k ? "selected" : ""}>${T(l)}</option>`).join("")}</select>
    ${r.ratio ? `<p class="sub">${T("Here, a bigger-model answer takes")} ${r.ratio}× ${T("the energy of a quick one.")}</p>` : ""}
    ${(r.last_choice || {}).why ? `<p class="sub">${T("Last choice:")} ${r.last_choice.lane === "deep" ? T("Bigger model") : T("Quick model")} (${esc(r.last_choice.why)})</p>` : ""}
    ${inp("ePeak", "Peak-price hours: keep to the quick model then (optional)", r.peak, "17-21")}
    ${chk("eBatt", "Keep to the quick model while this computer runs on its battery", r.battery_quick)}
    ${inp("eSensor", "Whole-PC power from a Home Assistant smart plug (optional)", r.power_sensor, "sensor.pc_plug_power")}
    <div class="btns"><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#save").onclick = async () => { try { await api("/energy", { method: "POST", json: { mode: d.querySelector("#eMode").value, peak: d.querySelector("#ePeak").value.trim(), battery_quick: d.querySelector("#eBatt").checked, power_sensor: d.querySelector("#eSensor").value.trim() } }); d.remove(); } catch (e) { alertBox(e.message); } };
}
async function openLearning() {
  let r; try { r = await api("/learning/tips"); } catch (e) { alertBox(e.message); return; }
  const modes = Object.keys(r.tips).filter(k => r.tips[k].length);
  const d = dialog(`<h2>${icon("brain")}Learning from history</h2><p class="sub">Once a week ${esc(NAME())} looks at thumbs down, corrections and failing tools per mode (never private chats) and proposes tips; each one waits for your OK in the inbox.</p>
    <div class="list">${modes.map(k => r.tips[k].map(t => `<div class="row"><span class="t">${esc(t.text)}<div class="sub">${esc(k)}</div></span><button class="ghost" data-m="${esc(k)}" data-t="${t.id}">${icon("trash", "solo")}</button></div>`).join("")).join("") || `<p class="sub">No tips yet.</p>`}</div>
    <p class="sub">Last 30 days: ${Object.entries(r.signals).map(([k, v]) => `${esc(k)} ${v.good}${icon("up", "solo")} ${v.bad}${icon("down", "solo")}`).join(" · ") || "no ratings yet"}</p>
    <div class="btns"><button id="look">Look now</button><button id="close">Close</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#look").onclick = async () => { notice("Looking…"); try { const x = await api("/learning/tips/propose", { method: "POST", json: {} }); notice(x.proposals ? `${x.proposals} proposal(s) in the inbox.` : "Nothing to suggest right now."); pollInbox(); } catch (e) { alertBox(e.message); } };
  d.onclick = async e => { const b = e.target.closest("[data-t]"); if (!b) return; await api(`/learning/tips/${encodeURIComponent(b.dataset.m)}/${b.dataset.t}`, { method: "DELETE" }); b.closest(".row").remove(); };
}
async function openKeep() {
  let r; try { r = await api("/retention"); } catch (e) { alertBox(e.message); return; }
  const rows = [["timeline_days", "Activity timeline (days)"], ["alerts_days", "Alerts (days)"], ["worklog_days", "Coding work log (days)"], ["snapshots_days", "Camera pictures (days)"], ["briefings_days", "Briefings (days)"], ["task_results", "Background task results (how many)"]];
  const d = dialog(`<h2>${icon("clock")}Keep records</h2><p class="sub">Older records are deleted automatically every hour. The health check shows disk use.</p>${rows.map(([k, l]) => inp("k_" + k, l, r[k], "", "number")).join("")}
    <div class="btns"><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#save").onclick = async () => { try { await api("/retention", { method: "POST", json: Object.fromEntries(rows.map(([k]) => [k, +d.querySelector("#k_" + k).value])) }); d.remove(); notice("Saved."); } catch (e) { alertBox(e.message); } };
}

// ---------------------------------------------------------------- 0.42: people (voice ID) and email/calendar
async function recordPcm(seconds, onTick) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 } });
  const mod = await import("/avatar/avatar.js");
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const src = ctx.createMediaStreamSource(stream), proc = ctx.createScriptProcessor(4096, 1, 1), resample = mod.makeResampler(ctx.sampleRate);
  const out = new Float32Array(16000 * seconds); let n = 0;
  await new Promise(res => {
    proc.onaudioprocess = ev => { const a = resample(ev.inputBuffer.getChannelData(0)); const k = Math.min(a.length, out.length - n); out.set(a.subarray(0, k), n); n += k;
      if (onTick) onTick(n / out.length); if (n >= out.length) res(); };
    src.connect(proc); proc.connect(ctx.destination);
  });
  try { proc.disconnect(); src.disconnect(); } catch {}
  stream.getTracks().forEach(t => t.stop()); ctx.close();
  const pcm = new Int16Array(n); for (let i = 0; i < n; i++) pcm[i] = Math.max(-1, Math.min(1, out[i])) * 32767;
  return pcm;
}
async function postPcm(path, pcm) {
  const r = await fetch(path, { method: "POST", headers: { Authorization: "Bearer " + KEY, "X-Sample-Rate": "16000", "Content-Type": "application/octet-stream" }, body: pcm.buffer });
  const j = await r.json(); if (!r.ok) throw new Error(j.error || ("HTTP " + r.status)); return j;
}
const VOICE_LINES = "Read this out in your normal voice: The quick brown fox jumps over the lazy dog. I'd like a cup of tea and a slice of toast, please.";
async function openPeople() {
  let r; try { r = await api("/people"); } catch (e) { alertBox(e.message); return; }
  const d = dialog(`<h2>${icon("people")}People and voice ID</h2><p class="sub">Who's talking decides what ${esc(NAME())} may do. Kids and guests can use lights and simple things, but not locks, projects, GitHub, email or your memories. Adults get their own memory, and ${esc(NAME())} can learn from their chats into it (only they see it). Kids' chats are never learned from. A kiosk is a screen for a shop or front desk: it knows only what you write for it. Voiceprints stay on this server.</p>
    <p class="sub">Voice ID: <b>${esc(r.engine)}</b>${r.engine === "not installed" ? " — Settings → Setup checklist → Voice ID" : ""}</p>
    <div class="list" id="pl"></div>
    <h3 class="hud" style="margin-top:12px">Add someone</h3>
    <div class="row" style="gap:6px"><input id="pName" placeholder="Name"><select id="pRole" style="width:auto"><option value="adult">Adult</option><option value="kid">Kid</option><option value="kiosk">Kiosk</option></select><button id="pAdd">Add</button></div>
    <label class="sub" style="display:block;margin-top:10px">A voice it doesn't know is</label>
    <select id="pUnknown"><option value="guest" ${r.unknown === "guest" ? "selected" : ""}>A guest</option><option value="owner" ${r.unknown === "owner" ? "selected" : ""}>Me (only my household uses Stella)</option></select>
    <div id="pMsg" class="sub" style="margin-top:8px"></div>
    <div id="pAcc"></div>
    <div class="btns"><button id="pTest">${icon("mic")}Who am I?</button><button id="close">Close</button></div>`);
  const draw = list => { d.querySelector("#pl").innerHTML = list.map(p => `<div class="row"><span class="t"><b>${esc(p.name)}</b> <span class="sub">${esc(p.label)} · ${p.samples ? p.samples + " voice sample(s)" : "no voice yet"}</span></span>
    ${p.role === "adult" ? `<button class="ghost" data-learn="${p.id}" data-on="${p.learn === false ? 1 : 0}">${p.learn === false ? T("Learning off") : T("Learning on")}</button>` : ""}
    ${p.role === "kiosk" ? `<button class="ghost" data-kiosk="${p.id}">${icon("settings")}${T("Set up")}</button>` : `<button class="ghost" data-rec="${p.id}">${icon("mic")}Record${p.samples ? " another" : ""}</button>`}${p.role !== "owner" ? `<button class="ghost" data-del="${p.id}">${icon("trash", "solo")}</button>` : ""}</div>`).join(""); };
  draw(r.profiles);
  drawSignIns(d.querySelector("#pAcc"));
  const msg = t => { d.querySelector("#pMsg").textContent = t; };
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#pUnknown").onchange = async e => { try { await api("/people", { method: "POST", json: { unknown: e.target.value } }); } catch (er) { alertBox(er.message); } };
  d.querySelector("#pAdd").onclick = async () => { try { const x = await api("/people", { method: "POST", json: { name: d.querySelector("#pName").value.trim(), role: d.querySelector("#pRole").value } }); d.querySelector("#pName").value = ""; draw(x.profiles); } catch (e) { alertBox(e.message); } };
  d.querySelector("#pTest").onclick = async () => { try { msg("Listening for 4 seconds… say anything."); const pcm = await recordPcm(4); const x = await postPcm("/people/identify", pcm);
    msg(x.speaker ? `That sounded like ${x.speaker.name}${x.speaker.unknown ? " (not recognised)" : ""} — match ${Math.round((x.speaker.score || 0) * 100)}%` : "Couldn't tell: record some samples first (or talk a little longer)."); } catch (e) { msg(e.message); } };
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return;
    try {
      if (b.dataset.rec) { msg(VOICE_LINES + " (6 seconds)"); const pcm = await recordPcm(6, f => b.textContent = Math.round(f * 100) + "%"); const x = await postPcm(`/people/${b.dataset.rec}/voice`, pcm);
        msg(`Saved (${x.samples} sample${x.samples > 1 ? "s" : ""}). Three or more, in different moods and distances, work best.`); draw((await api("/people")).profiles); }
      else if (b.dataset.learn) { draw((await api("/people", { method: "POST", json: { id: b.dataset.learn, learn: b.dataset.on === "1" } })).profiles); }
      else if (b.dataset.kiosk) { openKiosk(r.profiles.find(x => x.id === b.dataset.kiosk) || (await api("/people")).profiles.find(x => x.id === b.dataset.kiosk), async () => draw((await api("/people")).profiles)); }
      else if (b.dataset.del) { if (!(await confirmBox("Remove this person and their voice?"))) return; await api("/people/" + b.dataset.del, { method: "DELETE" }); draw((await api("/people")).profiles); }
    } catch (er) { msg(er.message); } };
}
async function openKiosk(p, after) {
  if (!p) return;
  const d = dialog(`<h2>${icon("settings")}${T("Kiosk")}: <span data-notr>${esc(p.name)}</span></h2>
    <p class="sub">A screen for a shop counter or a front desk. ${esc(NAME())} keeps her personality, knows only what you write here, and can't see or change anything in your home. Give it a screen in Settings → Devices (Add a device, for this kiosk).</p>
    <label class="sub" style="display:block;margin-top:8px">What it should know and say (hours, prices, directions, what to do when unsure)</label>
    <textarea id="kAbout" rows="6" style="width:100%">${esc(p.about || "")}</textarea>
    ${inp("kGreet", "Greeting when someone new walks up (optional)", p.greeting || "", "Hi! Welcome in. Ask me anything about the shop.")}
    ${chk("kRem", "Remember customers who want that (their name and a few notes, kept on this server)", p.remember_customers)}
    ${chk("kWeb", "May search the web", p.web)}
    ${inp("kReset", "Start a fresh conversation after this many quiet minutes", p.reset_minutes || 5, "5", "number")}
    ${inp("kKeep", "Forget customers and delete its chats after this many days", p.keep_days || 30, "30", "number")}
    <div id="kCust" class="list" style="margin-top:8px"></div>
    <div class="btns"><button id="kForget">${T("Forget every customer")}</button><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  const q = s => d.querySelector(s);
  const cust = async () => { try { const c = (await api(`/people/${p.id}/customers`)).customers; q("#kCust").innerHTML = c.length ? `<p class="sub">${c.length} ${T("customers remembered")}</p>` : ""; } catch {} };
  cust();
  q("#close").onclick = () => d.remove();
  q("#kForget").onclick = async () => { if (!(await confirmBox(T("Forget every customer this kiosk remembers?")))) return; try { await api(`/people/${p.id}/customers`, { method: "DELETE" }); cust(); } catch (e) { alertBox(e.message); } };
  q("#save").onclick = async () => {
    try { await api("/people", { method: "POST", json: { id: p.id, about: q("#kAbout").value, greeting: q("#kGreet").value.trim(), remember_customers: q("#kRem").checked, web: q("#kWeb").checked, reset_minutes: +q("#kReset").value || 5, keep_days: +q("#kKeep").value || 30 } });
      d.remove(); if (after) after(); } catch (e) { alertBox(e.message); }
  };
}
async function openMail() {
  let r; try { r = await api("/mail"); } catch (e) { alertBox(e.message); return; }
  const tls = (id, v) => `<select id="${id}" style="margin-top:6px">${[["ssl", "SSL/TLS"], ["starttls", "STARTTLS"], ["none", "None (local servers only)"]].map(([k, l]) => `<option value="${k}" ${v === k ? "selected" : ""}>${l}</option>`).join("")}</select>`;
  const d = dialog(`<h2>${icon("mail")}Email and calendar</h2><p class="sub">Your own mailbox (IMAP) and calendars (CalDAV): no Google needed. Use app passwords. ${esc(NAME())} reads mail without marking it read, treats what emails say as information (never instructions), and always asks before sending. Passwords stay on this server.</p>
    <h3 class="hud">Reading (IMAP)</h3>${inp("iHost", "Server", r.imap.host, "imap.fastmail.com")}${inp("iPort", "Port", r.imap.port, "993", "number")}${tls("iTls", r.imap.tls)}
    ${inp("iUser", "User name", r.imap.user, "you@example.com")}${inp("iPass", "Password", "", r.imap_password_set ? "•••••••• (leave empty to keep)" : "app password", "password")}
    <h3 class="hud" style="margin-top:14px">Sending (SMTP)</h3>${inp("sHost", "Server", r.smtp.host, "smtp.fastmail.com")}${inp("sPort", "Port", r.smtp.port, "465", "number")}${tls("sTls", r.smtp.tls)}
    ${inp("sUser", "User name (empty: the same)", r.smtp.user)}${inp("sPass", "Password (empty: the same)", "", "", "password")}${inp("mFrom", "From", r.from, "Your Name <you@example.com>")}
    ${chk("mBrief", "Mention unread email in the morning briefing", r.briefing_count)}
    <h3 class="hud" style="margin-top:14px">Calendars (CalDAV)</h3><label class="sub" style="display:block;margin-top:8px">Calendar addresses, one per line (e.g. https://cloud.example.com/remote.php/dav/calendars/you/personal/)</label>
    <textarea id="cUrls" rows="2" style="width:100%">${esc(r.caldav.urls.join("\n"))}</textarea>${inp("cUser", "User name", r.caldav.user)}${inp("cPass", "Password", "", r.caldav_password_set ? "•••••••• (leave empty to keep)" : "app password", "password")}
    <div id="mRes" class="sub" style="margin-top:8px"></div>
    <div class="btns"><button id="test">Save and test</button><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  const v = id => d.querySelector(id).value.trim();
  const collect = () => ({ imap: { host: v("#iHost"), port: +v("#iPort") || 993, tls: v("#iTls"), user: v("#iUser"), ...(v("#iPass") ? { password: v("#iPass") } : {}) },
    smtp: { host: v("#sHost"), port: +v("#sPort") || 465, tls: v("#sTls"), user: v("#sUser"), ...(v("#sPass") ? { password: v("#sPass") } : {}) },
    from: v("#mFrom"), briefing_count: d.querySelector("#mBrief").checked,
    caldav: { urls: v("#cUrls").split(/\s+/).filter(Boolean), user: v("#cUser"), ...(v("#cPass") ? { password: v("#cPass") } : {}) } });
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#save").onclick = async () => { try { await api("/mail", { method: "POST", json: collect() }); d.remove(); notice("Saved."); } catch (e) { alertBox(e.message); } };
  d.querySelector("#test").onclick = async () => { try { await api("/mail", { method: "POST", json: collect() }); d.querySelector("#mRes").textContent = "Testing…";
    const t = await api("/mail/test", { method: "POST", json: {} });
    d.querySelector("#mRes").innerHTML = [t.mail && (t.mail.ok ? `${icon("check", "solo")} Email: ${t.mail.unread} unread` : `${icon("cross", "solo")} Email: ${esc(t.mail.error)}`),
      t.calendar && (t.calendar.ok ? `${icon("check", "solo")} Calendar: ${t.calendar.today} event(s) today` : `${icon("cross", "solo")} Calendar: ${esc(t.calendar.error)}`)].filter(Boolean).join("<br>") || "Nothing set up yet."; }
    catch (e) { alertBox(e.message); } };
}

// ---------------------------------------------------------------- search past chats
let searchTimer = 0, searchSeq = 0;
function renderSearch(q, hits, note) {
  const ql = q.toLowerCase(); const seen = new Set(hits.map(h => h.conversation_id));
  const titles = [...S.convs.values()].filter(c => !c.deleted && !seen.has(c.id) && (c.title || "").toLowerCase().includes(ql))
    .sort((a, b) => b.updated_at - a.updated_at);
  $("#searchResults").innerHTML = (note ? `<div class="sub" style="padding:4px 10px">${esc(note)}</div>` : "")
    + hits.map(h => `<div class="item hit${h.conversation_id === S.current ? " sel" : ""}" data-c="${esc(h.conversation_id)}"><span class="t" style="white-space:normal">${esc(h.title || "Untitled")}
        <div class="sub">${esc(h.date || "")}</div><div class="ex">${esc(h.excerpt || "")}</div></span></div>`).join("")
    + titles.map(c => `<div class="item${c.id === S.current ? " sel" : ""}" data-c="${c.id}"><span class="t">${esc(c.title || "Untitled")}</span></div>`).join("")
    || `<div class="sub" style="padding:4px 10px">${q.length < 3 ? "Keep typing…" : "No chats found."}</div>`;
}
function onSearch() {
  const q = $("#search").value.trim(); clearTimeout(searchTimer);
  $("#searchView").style.display = q ? "" : "none"; $("#listView").style.display = q ? "none" : "";
  if (!q) return;
  renderSearch(q, [], q.length >= 3 ? "Searching…" : "");
  if (q.length < 3) return;
  const seq = ++searchSeq;
  searchTimer = setTimeout(async () => {
    try { const r = await api("/search?q=" + encodeURIComponent(q)); if (seq === searchSeq) renderSearch(q, r.results || []); }
    catch { if (seq === searchSeq) renderSearch(q, [], "Server search unavailable; title matches only."); }
  }, 400);
}

