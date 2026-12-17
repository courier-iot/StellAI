// ---------------------------------------------------------------- Settings → Integrations (0.46; 0.48: one card per service from the server's list)
// The outside services Stella can use: phone notifications by ntfy, the Proxmox host, the Immich photo library and
// the firmware tools (arduino-cli). Keys and secrets are stored encrypted on the server and never shown again.
async function openIntegrations() {
  const get = p => api(p).catch(e => ({ error: e.message }));
  const [nt, fw] = await Promise.all([get("/integrations/ntfy"), get("/firmware")]);
  const card = (title, body) => `<div style="border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:10px 0"><b>${title}</b>${body}</div>`;
  const d = dialog(`<h2>${icon("link")}Integrations</h2>
    <div id="progCard"></div>
    ${card("Phone notifications (ntfy)", `<p class="sub">Alerts, requests for your OK and reminders ring on your phone even when the StellAI app is closed, without Google's push service. Install the ntfy app (F-Droid or your app store) and subscribe to the topic below.</p>
      <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="ntOn" style="width:auto" ${nt.on ? "checked" : ""}>Send notifications</label>
      <label class="sub">Server</label><input id="ntSrv" value="${esc(nt.server || "https://ntfy.sh")}">
      <label class="sub">Topic (works like a password on a public server)</label><input id="ntTopic" value="${esc(nt.topic || "")}" data-notr>
      <div class="sub" data-notr>Subscribe: <a href="${esc((nt.subscribe || {}).web || "#")}" target="_blank" rel="noopener">${esc((nt.subscribe || {}).web || "")}</a></div>
      <label class="sub">Access token (optional, for a protected topic)</label><input id="ntTok" type="password" placeholder="${nt.has_token ? "saved" : ""}">
      <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="ntShort" style="width:auto" ${nt.detail === "short" ? "checked" : ""}>Short notifications (no details on the lock screen or the ntfy server)</label>
      <div class="btns" style="justify-content:flex-start"><button class="ghost" id="ntNew">New topic</button><button class="ghost" id="ntTest">Save and send a test</button></div>`)}
    ${card("Firmware (arduino-cli)", `<p class="sub">Stella writes, compiles and flashes firmware for ESP32 and Arduino boards plugged into the server. Flashing always asks you first.</p>
      <div class="sub" data-notr>${fw.installed ? `arduino-cli ${esc(fw.version || "")} · ${(fw.sketches || []).length} sketch(es) · ${(fw.boards || []).map(b => esc(b.port + " " + b.name)).join(", ") || "no boards plugged in"}` : "Not installed yet."}</div>
      <div class="btns" style="justify-content:flex-start">${fw.installed ? "" : `<button class="ghost" id="fwInstall">Install arduino-cli</button>`}</div>`)}
    ${card("Find programs on my network", `<p class="sub">Looks for programs Stella can work with on this home network, at their usual addresses. No passwords are tried. You choose what to connect.</p>
      <div id="scanOut" class="sub"></div><div class="btns" style="justify-content:flex-start"><button class="ghost" id="scanGo">Look now</button></div>`)}
    <input id="svcFind" placeholder="Search the programs below…">
    <div id="svcCards"></div>
    ${card("All devices", `<p class="sub">Home Assistant, MQTT and the robot arms in one list, each device once.</p><div id="allDevs"><button class="ghost" id="devShow">Show</button></div>`)}
    <div class="btns"><button id="close">Close</button></div>`);
  const q = s => d.querySelector(s);
  // the rest come from the server's list (0.47): one card each, the same way
  const [svc, scan] = await Promise.all([get("/integrations"), get("/integrations/scan")]);
  const rank = x => (scan.wanted || []).includes(x.id) ? 0 : x.configured ? 1 : 2;      // the setup's picks first, then what's connected
  for (const x of (svc.services || []).filter(x => !x.card).sort((a, b) => rank(a) - rank(b))) {   // ntfy has its own card above
    const el = document.createElement("div");
    el.innerHTML = card(esc(T(x.label)) + (x.configured ? ` <span class="sub">· ${T("connected")}</span>` : ""), `<p class="sub">${esc(T(x.about))}</p>
      ${x.fields.map(f => `<label class="sub">${esc(T(f.label))}</label>` + (f.options
        ? `<select data-f="${esc(f.name)}">${f.options.map(o => `<option ${o === f.value ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`
        : `<input data-f="${esc(f.name)}" ${f.secret ? 'type="password"' : ""} placeholder="${esc(f.secret && f.saved ? "saved" : f.placeholder || "")}" value="${esc(f.value || "")}">`)).join("")}
      <div class="btns" style="justify-content:flex-start;flex-wrap:wrap"><button class="ghost" data-save>Test and save</button>${x.configured ? `<button class="ghost" data-forget>Forget</button>` : ""}
      ${x.id === "printer" ? `<button class="ghost" data-profile>Upload slicer profile (.ini)</button><input type="file" accept=".ini" hidden data-pfile>` : ""}</div>`);
    const c = el.firstElementChild;
    c.dataset.sid = x.id; c.dataset.words = (T(x.label) + " " + x.label + " " + T(x.about)).toLowerCase();
    c.querySelector("[data-save]").onclick = async () => {
      const body = {}; c.querySelectorAll("[data-f]").forEach(i => { body[i.dataset.f] = i.value; });
      try { await api(`/integrations/${x.id}`, { method: "POST", json: body }); again(); } catch (e) { alertBox(e.message); }
    };
    if (c.querySelector("[data-forget]")) c.querySelector("[data-forget]").onclick = async () => { await api(`/integrations/${x.id}`, { method: "POST", json: { forget: true } }).catch(() => {}); again(); };
    if (c.querySelector("[data-profile]")) {
      c.querySelector("[data-profile]").onclick = () => c.querySelector("[data-pfile]").click();
      c.querySelector("[data-pfile]").onchange = async e => { const f = e.target.files[0]; if (!f) return;
        try { await api("/printer/profile", { method: "POST", body: await f.arrayBuffer(), headers: { "Content-Type": "text/plain" } }); notice(T("Saved.")); } catch (er) { alertBox(er.message); } };
    }
    q("#svcCards").appendChild(c);
  }
  const again = () => { d.remove(); openIntegrations(); };
  drawPrograms(q("#progCard"), again);
  q("#svcFind").oninput = e => { const w = e.target.value.trim().toLowerCase(); d.querySelectorAll("[data-sid]").forEach(c => { c.style.display = c.dataset.words.includes(w) ? "" : "none"; }); };
  const found = r => {
    if (!r || !q("#scanOut")) return;
    q("#scanOut").innerHTML = r.found.length ? "" : esc(T("Nothing found. Programs at unusual addresses can still be connected below."));
    for (const f of r.found) {
      const row = document.createElement("div"); row.style.cssText = "display:flex;gap:8px;align-items:center;margin:4px 0;flex-wrap:wrap";
      row.innerHTML = `<b>${esc(T(f.label))}</b> <span data-notr>${esc(f.url)}</span> ${f.configured ? `<span>· ${esc(T("connected"))}</span>` : `<button class="ghost">${esc(T("Use this address"))}</button>`}`;
      if (row.querySelector("button")) row.querySelector("button").onclick = () => {
        const c = d.querySelector(`[data-sid="${f.id}"]`); if (!c) return;
        q("#svcFind").value = ""; q("#svcFind").oninput({ target: q("#svcFind") });
        const u = c.querySelector('[data-f="url"]'), k = c.querySelector('[data-f="kind"]');
        if (u) u.value = f.url;
        if (k && f.kind) k.value = f.kind;
        c.scrollIntoView({ behavior: "smooth", block: "center" });
        const next = [...c.querySelectorAll("input")].find(i => !i.value && i !== u); if (next) next.focus({ preventScroll: true });
      };
      q("#scanOut").appendChild(row);
    }
  };
  found(scan.last);
  q("#scanGo").onclick = async e => {
    e.target.disabled = true; q("#scanOut").textContent = T("Looking… this takes up to a minute.");
    try {
      await api("/integrations/scan", { method: "POST", json: {} });
      for (let i = 0; i < 90 && d.isConnected; i++) { await new Promise(r => setTimeout(r, 1000)); const s = await get("/integrations/scan"); if (!s.running) { found(s.last); break; } }
    } catch (er) { alertBox(er.message); }
    e.target.disabled = false;
  };
  q("#close").onclick = () => d.remove();
  const ntBody = extra => ({ on: q("#ntOn").checked, server: q("#ntSrv").value.trim(), topic: q("#ntTopic").value.trim(),
    detail: q("#ntShort").checked ? "short" : "full", ...(q("#ntTok").value ? { token: q("#ntTok").value } : {}), ...extra });
  q("#devShow").onclick = async () => {
    try {
      const r = await get("/home/devices");
      q("#allDevs").innerHTML = (r.devices || []).length ? `<table style="width:100%;font-size:13px" data-notr>${r.devices.map(x =>
        `<tr><td>${esc(x.name)}</td><td class="sub">${esc(x.kind || "")}</td><td><b>${esc(String(x.state ?? ""))}${x.unit ? " " + esc(x.unit) : ""}</b></td><td class="sub">${esc(x.sources.join(" + ").replace("home_assistant", "Home Assistant").replace("mqtt", "MQTT").replace("hardware", "arm"))}</td></tr>`).join("")}</table>`
        : `<p class="sub">${T("No devices yet.")}</p>`;
    } catch (e) { alertBox(e.message); }
  };
  q("#ntOn").onchange = () => api("/integrations/ntfy", { method: "POST", json: ntBody({}) }).catch(e => alertBox(e.message));
  q("#ntNew").onclick = async () => { try { await api("/integrations/ntfy", { method: "POST", json: ntBody({ new_topic: true }) }); again(); } catch (e) { alertBox(e.message); } };
  q("#ntTest").onclick = async () => { try { await api("/integrations/ntfy", { method: "POST", json: ntBody({ test: true }) }); notice(T("Saved.")); } catch (e) { alertBox(e.message); } };
  if (q("#fwInstall")) q("#fwInstall").onclick = async () => { try { await api("/setup/arduino_cli/install", { method: "POST", json: {} }); notice(T("Saved.")); d.remove(); } catch (e) { alertBox(e.message); } };
}
