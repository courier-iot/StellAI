// ---------------------------------------------------------------- Settings → Computers (0.64): programs on your own PCs
// Adding a PC (a one-time code and a command), what Stella may do there, testing her aim, and STOP.
async function openComputers() {
  let r;
  try { r = await api("/computers"); } catch (e) { return alertBox(e.message); }
  const pcs = r.computers || [];
  const d = dialog(`<h2>${icon("server")}Computers</h2>
    <p class="sub">Stella can open and use programs on your own PCs when you ask her to. A small helper runs on each one. A red sign shows there while she uses it, with a STOP button. Password managers, password boxes and permission prompts are always off limits, and sending, buying, deleting and commands always ask you first.</p>
    <div id="pcCards"></div>
    <div id="pcAdd"></div>
    <div class="btns">${pcs.length ? `<button class="ghost" id="pcStop" style="color:#ff6b6b">STOP on every computer</button>` : ""}<button class="ghost" id="pcNew">Add a computer</button><button id="close">Close</button></div>`);
  const q = s => d.querySelector(s), again = () => { d.remove(); openComputers(); };
  q("#close").onclick = () => d.remove();
  for (const p of pcs) {
    const el = document.createElement("div");
    el.style.cssText = "border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:10px 0";
    const state = !p.online ? T("not connected") : p.stopped ? T("stopped") : p.busy ? T("in use by Stella") : T("connected");
    const trouble = p.online ? [p.caps.sign ? "" : T("The sign can't be shown there, so she can't use it yet. Run the setup again."),
      p.caps.read ? "" : T("Buttons can't be read by name there. Run the setup again."), p.caps.input === false ? p.caps.note || "" : ""].filter(Boolean) : [];
    el.innerHTML = `<b data-notr>${esc(p.name)}</b> <span class="sub">· ${esc(state)}</span>
      ${trouble.map(t => `<p class="sub" style="color:#ffb86b">${esc(t)}</p>`).join("")}
      ${p.update ? `<p class="sub">${T("A newer helper is ready: add this computer again to update it.")}</p>` : ""}
      <label class="sub" style="display:block;margin-top:6px">${T("What she may do")}</label>
      <select data-level>${[["look", T("Only look: she sees what's open, and never acts")], ["ask", T("Ask first: one OK per task, and for each new program")],
        ["free", T("Free: ordinary steps without asking (risky ones still ask)")]].map(([v, l]) => `<option value="${v}" ${p.level === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>
      <label class="sub">${T("Programs she may use without asking about them again (separated by commas)")}</label>
      <input data-programs data-notr value="${esc((p.programs || []).join(", "))}">
      <label class="sub">${T("Also off limits: words from a window's title or program (separated by commas)")}</label>
      <input data-blocked data-notr value="${esc((p.blocked || []).join(", "))}" placeholder="bank, paypal">
      <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" data-sight style="width:auto" ${p.sight ? "checked" : ""}>${T("Click by sight when a button has no name (test her aim first)")}</label>
      <p class="sub" data-aim>${p.aim ? `${T("Her aim")}: ${p.aim.right} / ${p.aim.of} (${p.aim.percent}%) · ${new Date(p.aim.at).toLocaleDateString()}${p.aim.misses && p.aim.misses.length ? " · " + T("missed") + ": " + esc(p.aim.misses.slice(0, 5).join("; ")) : ""}` : T("Her aim hasn't been tested here yet.")}</p>
      <div class="btns" style="justify-content:flex-start;flex-wrap:wrap"><button class="ghost" data-save>${T("Save")}</button>
        ${p.online ? `<button class="ghost" data-test>${T("Test her aim")}</button>` : ""}
        ${p.stopped && p.online ? `<button class="ghost" data-resume>${T("Let her continue")}</button>` : p.online ? `<button class="ghost" data-stop>${T("STOP")}</button>` : ""}
        <button class="ghost" data-remove>${T("Remove")}</button></div>`;
    const c = s => el.querySelector(s), url = "/computers/" + p.id;
    const list = s => c(s).value.split(",").map(x => x.trim()).filter(Boolean);
    c("[data-save]").onclick = async () => {
      try { await api(url, { method: "POST", json: { level: c("[data-level]").value, programs: list("[data-programs]"), blocked: list("[data-blocked]"), sight: c("[data-sight]").checked } }); notice(T("Saved.")); again(); }
      catch (e) { alertBox(e.message); }
    };
    if (c("[data-test]")) c("[data-test]").onclick = async () => {
      if (!confirm(T("Open two or three ordinary programs on that computer first. She looks at them and says where their buttons are; nothing is clicked. Start?"))) return;
      try { await api(url + "/aim", { method: "POST", json: {} }); notice(T("Testing in the background; the result shows here and as an alert.")); d.remove(); } catch (e) { alertBox(e.message); }
    };
    if (c("[data-resume]")) c("[data-resume]").onclick = async () => { try { await api(url + "/resume", { method: "POST", json: {} }); again(); } catch (e) { alertBox(e.message); } };
    if (c("[data-stop]")) c("[data-stop]").onclick = async () => { try { await api("/computers/stop", { method: "POST", json: { id: p.id } }); again(); } catch (e) { alertBox(e.message); } };
    c("[data-remove]").onclick = async () => {
      if (!confirm(T("Remove this computer? The helper there stops working until you add it again."))) return;
      try { await api(url, { method: "DELETE" }); again(); } catch (e) { alertBox(e.message); }
    };
    q("#pcCards").appendChild(el);
  }
  if (q("#pcStop")) q("#pcStop").onclick = async () => { try { await api("/computers/stop", { method: "POST", json: {} }); again(); } catch (e) { alertBox(e.message); } };
  q("#pcNew").onclick = async () => {
    let k; try { k = await api("/computers/code", { method: "POST", json: {} }); } catch (e) { return alertBox(e.message); }
    const here = location.origin, box = q("#pcAdd");
    const cmd = `curl -fsS ${here}/pc/setup.sh -o /tmp/stellai-pc-setup.sh && bash /tmp/stellai-pc-setup.sh ${here} ${k.code}`;
    box.innerHTML = `<div style="border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:10px 0">
      <p class="sub">${T("The code works once, for 15 minutes.")}</p>
      <b>Linux</b><p class="sub">${T("Paste this into a terminal on that computer's own desktop:")}</p>
      <pre data-notr style="white-space:pre-wrap;word-break:break-all;user-select:all">${esc(cmd)}</pre><button class="ghost" id="pcCopy">${T("Copy")}</button>
      <p style="margin:12px 0 0"><b>Windows</b></p><p class="sub">${T("Start “StellAI PC helper” from the Start menu (it comes with the StellAI installer; StellAI itself doesn't have to run there) and enter:")}</p>
      <pre data-notr style="user-select:all">${esc(here)}\n${esc(k.code)}</pre>
      ${/^https?:\/\/(127\.|localhost)/.test(here) ? `<p class="sub" style="color:#ffb86b">${T("This page is open at an address that only works on the server itself. For another computer, open StellAI there first (its Tailscale or home network address), then add it from that page.")}</p>` : ""}</div>`;
    box.querySelector("#pcCopy").onclick = () => navigator.clipboard.writeText(cmd).then(() => notice(T("Copied."))).catch(() => {});
    box.scrollIntoView({ behavior: "smooth" });
  };
}

// The STOP pill: in the web chat while she's using a computer
const PCS = { el: null };
async function pcStopPoll() {
  let busy = [];
  try { busy = ((await api("/computers")).computers || []).filter(p => p.busy && !p.stopped); } catch {}
  if (!busy.length) { if (PCS.el) PCS.el.remove(); PCS.el = null; return; }
  if (!PCS.el) {
    PCS.el = document.createElement("button");
    PCS.el.id = "pcStopPill";
    PCS.el.style.cssText = "position:fixed;z-index:80;right:14px;bottom:140px;border-radius:999px;padding:12px 18px;font-weight:700;border:2px solid #fff;background:#d81f2a;color:#fff;box-shadow:0 4px 18px rgba(0,0,0,.5)";
    PCS.el.onclick = async () => { try { await api("/computers/stop", { method: "POST", json: {} }); pcStopPoll(); } catch (e) { alertBox(e.message); } };
    document.body.appendChild(PCS.el);
  }
  PCS.el.textContent = T("STOP") + ": " + busy.map(p => p.name).join(", ");
}
if (!AVATAR_MODE) setInterval(() => { if (KEY && !document.hidden) pcStopPoll(); }, 4000);
