// ---------------------------------------------------------------- Settings → Integrations (0.46)
// The outside services Stella can use: phone notifications by ntfy, the Proxmox host, the Immich photo library and
// the firmware tools (arduino-cli). Keys and secrets are stored encrypted on the server and never shown again.
async function openIntegrations() {
  const get = p => api(p).catch(e => ({ error: e.message }));
  const [nt, px, im, fw] = await Promise.all([get("/integrations/ntfy"), get("/integrations/proxmox"), get("/integrations/immich"), get("/firmware")]);
  const card = (title, body) => `<div style="border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:10px 0"><b>${title}</b>${body}</div>`;
  const d = dialog(`<h2>${icon("link")}Integrations</h2>
    ${card("Phone notifications (ntfy)", `<p class="sub">Alerts, requests for your OK and reminders ring on your phone even when the StellAI app is closed, without Google's push service. Install the ntfy app (F-Droid or your app store) and subscribe to the topic below.</p>
      <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="ntOn" style="width:auto" ${nt.on ? "checked" : ""}>Send notifications</label>
      <label class="sub">Server</label><input id="ntSrv" value="${esc(nt.server || "https://ntfy.sh")}">
      <label class="sub">Topic (works like a password on a public server)</label><input id="ntTopic" value="${esc(nt.topic || "")}" data-notr>
      <div class="sub" data-notr>Subscribe: <a href="${esc((nt.subscribe || {}).web || "#")}" target="_blank" rel="noopener">${esc((nt.subscribe || {}).web || "")}</a></div>
      <label class="sub">Access token (optional, for a protected topic)</label><input id="ntTok" type="password" placeholder="${nt.has_token ? "saved" : ""}">
      <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="ntShort" style="width:auto" ${nt.detail === "short" ? "checked" : ""}>Short notifications (no details on the lock screen or the ntfy server)</label>
      <div class="btns" style="justify-content:flex-start"><button class="ghost" id="ntNew">New topic</button><button class="ghost" id="ntTest">Save and send a test</button></div>`)}
    ${card("Proxmox", `<p class="sub">Stella checks the host and its VMs and containers, and can start, shut down, snapshot or back them up after asking you. Create an API token in Proxmox (Datacenter → Permissions → API Tokens; role PVEVMAdmin, or PVEAuditor to look only).</p>
      <label class="sub">Address</label><input id="pxUrl" placeholder="https://192.168.1.10:8006" value="${esc(px.url || "")}">
      <label class="sub">Token ID</label><input id="pxTok" placeholder="stellai@pve!stella" value="${esc(px.token_id || "")}" data-notr>
      <label class="sub">Secret</label><input id="pxSec" type="password" placeholder="${px.has_secret ? "saved" : ""}">
      ${px.fingerprint ? `<div class="sub" data-notr>Trusted certificate: ${esc(px.fingerprint.slice(0, 23))}…</div>` : ""}
      ${px.error ? `<div class="sub" style="color:#ff6b6b">${esc(px.error)}</div>` : px.guests ? `<div class="sub" data-notr>${px.guests.filter(g => g.status === "running").length} of ${px.guests.length} guests running</div>` : ""}
      <div class="btns" style="justify-content:flex-start"><button class="ghost" id="pxSave">Test and save</button>${px.url ? `<button class="ghost" id="pxForget">Forget</button>` : ""}</div>`)}
    ${card("Immich photos", `<p class="sub">Stella searches your photo library ("the lake trip", "photos of Mom in 2024") and shows them on the screens as a slideshow. Create an API key in Immich (Account Settings → API Keys).</p>
      <label class="sub">Address</label><input id="imUrl" placeholder="http://192.168.1.20:2283" value="${esc(im.url || "")}">
      <label class="sub">API key</label><input id="imKey" type="password" placeholder="${im.has_key ? "saved" : ""}">
      <div class="btns" style="justify-content:flex-start"><button class="ghost" id="imSave">Test and save</button>${im.url ? `<button class="ghost" id="imForget">Forget</button>` : ""}</div>`)}
    ${card("Firmware (arduino-cli)", `<p class="sub">Stella writes, compiles and flashes firmware for ESP32 and Arduino boards plugged into the server. Flashing always asks you first.</p>
      <div class="sub" data-notr>${fw.installed ? `arduino-cli ${esc(fw.version || "")} · ${(fw.sketches || []).length} sketch(es) · ${(fw.boards || []).map(b => esc(b.port + " " + b.name)).join(", ") || "no boards plugged in"}` : "Not installed yet."}</div>
      <div class="btns" style="justify-content:flex-start">${fw.installed ? "" : `<button class="ghost" id="fwInstall">Install arduino-cli</button>`}</div>`)}
    <div id="svcCards"></div>
    <div class="btns"><button id="close">Close</button></div>`);
  const q = s => d.querySelector(s);
  // the rest come from the server's list (0.47): one card each, the same way
  const svc = await get("/integrations");
  for (const x of svc.services || []) {
    const el = document.createElement("div");
    el.innerHTML = card(esc(x.label) + (x.configured ? ` <span class="sub">· connected</span>` : ""), `<p class="sub">${esc(x.about)}</p>
      ${x.fields.map(f => `<label class="sub">${esc(f.label)}</label>` + (f.options
        ? `<select data-f="${esc(f.name)}">${f.options.map(o => `<option ${o === f.value ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`
        : `<input data-f="${esc(f.name)}" ${f.secret ? 'type="password"' : ""} placeholder="${esc(f.secret && f.saved ? "saved" : f.placeholder || "")}" value="${esc(f.value || "")}">`)).join("")}
      <div class="btns" style="justify-content:flex-start;flex-wrap:wrap"><button class="ghost" data-save>Test and save</button>${x.configured ? `<button class="ghost" data-forget>Forget</button>` : ""}
      ${x.id === "printer" ? `<button class="ghost" data-profile>Upload slicer profile (.ini)</button><input type="file" accept=".ini" hidden data-pfile>` : ""}</div>`);
    const c = el.firstElementChild;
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
  q("#close").onclick = () => d.remove();
  const ntBody = extra => ({ on: q("#ntOn").checked, server: q("#ntSrv").value.trim(), topic: q("#ntTopic").value.trim(),
    detail: q("#ntShort").checked ? "short" : "full", ...(q("#ntTok").value ? { token: q("#ntTok").value } : {}), ...extra });
  q("#ntOn").onchange = () => api("/integrations/ntfy", { method: "POST", json: ntBody({}) }).catch(e => alertBox(e.message));
  q("#ntNew").onclick = async () => { try { await api("/integrations/ntfy", { method: "POST", json: ntBody({ new_topic: true }) }); again(); } catch (e) { alertBox(e.message); } };
  q("#ntTest").onclick = async () => { try { await api("/integrations/ntfy", { method: "POST", json: ntBody({ test: true }) }); notice(T("Saved.")); } catch (e) { alertBox(e.message); } };
  q("#pxSave").onclick = async () => { try { await api("/integrations/proxmox", { method: "POST", json: { url: q("#pxUrl").value, token_id: q("#pxTok").value, secret: q("#pxSec").value } }); again(); } catch (e) { alertBox(e.message); } };
  if (q("#pxForget")) q("#pxForget").onclick = async () => { await api("/integrations/proxmox", { method: "POST", json: { forget: true } }).catch(() => {}); again(); };
  q("#imSave").onclick = async () => { try { await api("/integrations/immich", { method: "POST", json: { url: q("#imUrl").value, key: q("#imKey").value } }); again(); } catch (e) { alertBox(e.message); } };
  if (q("#imForget")) q("#imForget").onclick = async () => { await api("/integrations/immich", { method: "POST", json: { forget: true } }).catch(() => {}); again(); };
  if (q("#fwInstall")) q("#fwInstall").onclick = async () => { try { await api("/setup/arduino_cli/install", { method: "POST", json: {} }); notice(T("Saved.")); d.remove(); } catch (e) { alertBox(e.message); } };
}
