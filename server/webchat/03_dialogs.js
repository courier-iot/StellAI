// ---------------------------------------------------------------- dialogs
function dialog(html, onClose) {
  const o = document.createElement("div"); o.className = "overlay";
  o.innerHTML = `<div class="dialog">${html}</div>`;
  o.addEventListener("mousedown", e => { if (e.target === o) { o.remove(); onClose && onClose(); } });
  document.body.appendChild(o); return o;
}
function notice(text) { const n = $("#notice"); n.innerHTML = icon("sparkle") + esc(text + "  (click to dismiss)"); n.style.display = "block"; }
async function askKey() {
  if (document.querySelector("#keyDlg") || askKey.busy) return;
  askKey.busy = true;
  let st = { accounts: false };
  try { st = await fetch("/auth/status").then(r => r.json()); } catch {}
  askKey.busy = false;
  if (document.querySelector("#keyDlg")) return;
  // 0.49: people sign in with a user name and password; the API key is still there for your own devices
  const d = dialog(`<h2 id="keyDlg">Connect to Stella</h2>
    <div id="siBox" ${st.accounts ? "" : "hidden"}><p class="sub">Sign in with your user name and password.</p>
      <input id="su" autocomplete="username" autocapitalize="none" placeholder="User name">
      <input id="sp" type="password" autocomplete="current-password" placeholder="Password" style="margin-top:6px">
      <div id="siMsg" class="sub" style="margin-top:6px"></div>
      <div class="btns"><button class="ghost" id="useKey">Use an API key instead</button><button class="primary" id="siGo">Sign in</button></div></div>
    <div id="keyBox" ${st.accounts ? "hidden" : ""}><p class="sub">Enter the API key shown by StellAI Server (Windows: the server window; Linux: the StellAI Server terminal).${st.require ? " This server asks for a sign-in: the main key only works on the server's own computer; a device key from Settings → Security works anywhere." : ""}</p>
      <input id="k" type="password" placeholder="API key" autocomplete="off"><div class="btns">${st.accounts ? `<button class="ghost" id="useSi">Sign in instead</button>` : ""}<button class="primary" id="ok">Connect</button></div></div>`);
  const q = s => d.querySelector(s);
  const go = () => { KEY = q("#k").value.trim(); store.set("key", KEY); d.remove(); start(); };
  const signIn = async () => {
    q("#siMsg").textContent = T("Signing in…");
    try {
      const r = await fetch("/auth/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: q("#su").value.trim(), password: q("#sp").value, device: (AVATAR_MODE ? "Screen" : "Web chat") + " · " + (navigator.platform || "browser") }) });
      const x = await r.json();
      if (!r.ok) { q("#siMsg").textContent = x.error || ("HTTP " + r.status); return; }
      KEY = x.key; store.set("key", KEY); store.set("signedIn", x.person); d.remove(); start();
    } catch (e) { q("#siMsg").textContent = e.message; }
  };
  q("#ok").onclick = go; q("#k").onkeydown = e => { if (e.key === "Enter") go(); };
  q("#siGo").onclick = signIn; q("#sp").onkeydown = e => { if (e.key === "Enter") signIn(); };
  q("#useKey").onclick = () => { q("#siBox").hidden = true; q("#keyBox").hidden = false; q("#k").focus(); };
  if (q("#useSi")) q("#useSi").onclick = () => { q("#keyBox").hidden = true; q("#siBox").hidden = false; q("#su").focus(); };
  setTimeout(() => (st.accounts ? q("#su") : q("#k")).focus(), 50);
}
function pickMode() {
  const cur = curMode();
  const d = dialog(`<h2>${S.current ? "Switch mode" : "Mode for this chat"}</h2><p class="sub">Changes how ${esc(NAME())} thinks and writes in this chat, from her next reply on.</p>` +
    allModes().map(m => `<div class="pick${m.id === cur.id ? " sel" : ""}" data-m="${esc(m.id)}"><span class="ic">${modeIc(m.icon)}</span><div style="flex:1"><div>${esc(m.name)}</div><div class="sub">${esc(m.desc)}</div></div>${m.id === cur.id ? icon("check", "solo") : ""}</div>`).join("") +
    `<div class="btns"><span class="sub" style="flex:1">Create your own modes in the phone app (Manage modes).</span><button id="close">Close</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelectorAll("[data-m]").forEach(el => el.onclick = () => {
    const id = el.dataset.m === "general" ? "" : el.dataset.m;
    if (S.current) { saveConv({ ...curConv(), mode: id, updated_at: nextTs() }); sync().then(updateMeter); } else S.pendingMode = id;
    d.remove(); renderBar(); renderSide(); renderMsgs();
  });
}
async function openProject(id) {
  const isNew = id === "new", isLib = id === "library";
  let p = isNew ? { id: "", name: "", color: "cyan", instructions: "", notes: [], files: [] } : isLib ? await api("/library") : await api("/projects").then(r => r.projects.find(x => x.id === id));
  if (!p) return;
  const fileRows = files => files.map(f => `<div class="row"><span>${fileIc(f.kind)}</span><div class="t">${esc(f.name)}<div class="sub">${f.size > 1e6 ? (f.size / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(f.size / 1000)) + " KB"} · ~${f.tokens} tokens${f.note ? " · " + esc(f.note) : ""}</div></div><button class="ghost" data-view="${f.id}">View</button><button class="ghost" data-delf="${f.id}">${icon("trash", "solo")}</button></div>`).join("") || `<div class="sub">No files yet.</div>`;
  const d = dialog(`<h2>${isLib ? icon("library") + "Library" : isNew ? "New project" : icon("diamond") + esc(p.name)}</h2>
    ${isLib ? `<p class="sub">Documents ${esc(NAME())} can search from any chat: datasheets, manuals, reference notes.</p>` : `
    <label class="sub">Name</label><input id="pn" value="${esc(p.name)}" maxlength="60">
    <div style="display:flex;gap:8px;margin:10px 0">${Object.entries(COLORS).map(([k, v]) => `<span data-col="${k}" style="width:24px;height:24px;border-radius:50%;background:${v};cursor:pointer;outline:${k === p.color ? "3px solid #fff" : "none"}"></span>`).join("")}</div>
    <label class="sub">Instructions for ${esc(NAME())}</label><textarea id="pi" rows="4">${esc(p.instructions)}</textarea>
    <div class="btns" style="justify-content:flex-start"><button class="primary" id="psave">${isNew ? "Create project" : "Save changes"}</button>${isNew ? "" : `<button id="pchat">+ New chat in this project</button>`}</div>`}
    ${isNew ? "" : `${isLib ? "" : `<h3 class="hud" style="margin-top:16px">Notes</h3><div class="list" id="notes">${p.notes.map(n => `<div class="row"><div class="t">${esc(n.text)}</div><button class="ghost" data-deln="${n.id}">${icon("trash", "solo")}</button></div>`).join("") || `<div class="sub">No notes yet.</div>`}</div>
      <div style="display:flex;gap:8px;margin-top:6px"><input id="nn" placeholder="e.g. Input is 12–24 V, output 5 V 3 A"><button id="nadd">Add</button></div>`}
    <h3 class="hud" style="margin-top:16px">Files</h3><div class="list" id="files">${fileRows(p.files)}</div>
    <div style="margin-top:8px"><button id="fadd">+ Add files</button> <span class="sub" id="fstat">PDF, Word, code, text or images, up to 25 MB each. You can also drop files here.</span><input type="file" id="fin" multiple hidden></div>
    ${isLib ? "" : `<div class="btns"><button class="ghost" id="pdel" style="color:var(--red)">Delete project</button></div>`}`}
    <div class="btns"><button id="close">Close</button></div>`, loadMeta);
  const q = s => d.querySelector(s);
  q("#close").onclick = () => { d.remove(); loadMeta(); };
  let color = p.color;
  d.querySelectorAll("[data-col]").forEach(el => el.onclick = () => { color = el.dataset.col; d.querySelectorAll("[data-col]").forEach(x => x.style.outline = x === el ? "3px solid #fff" : "none"); });
  if (q("#psave")) q("#psave").onclick = async () => {
    try { const saved = await api("/projects", { method: "POST", json: { id: p.id || undefined, name: q("#pn").value, color, instructions: q("#pi").value } });
      d.remove(); await loadMeta(); if (isNew) openProject(saved.id); } catch (e) { alertBox(e.message); } };
  if (q("#pchat")) q("#pchat").onclick = () => { d.remove(); newChat(p.id); };
  if (q("#nadd")) q("#nadd").onclick = async () => { const t = q("#nn").value.trim(); if (!t) return; await api(`/projects/${p.id}/notes`, { method: "POST", json: { text: t } }); d.remove(); openProject(id); };
  d.querySelectorAll("[data-deln]").forEach(el => el.onclick = async () => { await api(`/projects/${p.id}/notes/${el.dataset.deln}`, { method: "DELETE" }); d.remove(); openProject(id); });
  d.querySelectorAll("[data-delf]").forEach(el => el.onclick = async () => { await api(`/projects/${p.id}/files/${el.dataset.delf}`, { method: "DELETE" }); d.remove(); openProject(id); });
  d.querySelectorAll("[data-view]").forEach(el => el.onclick = async () => {
    const r = await fetch(`/projects/${p.id}/files/${el.dataset.view}.txt?key=${encodeURIComponent(KEY)}`); const t = await r.text();
    dialog(`<h2>What ${esc(NAME())} reads from this file</h2><pre style="white-space:pre-wrap;font-size:12px">${esc(t.slice(0, 30000))}${t.length > 30000 ? "\n[…]" : ""}</pre>`); });
  const upload = async files => {
    for (const f of files) {
      if (f.size > 25e6) { q("#fstat").textContent = f.name + " is over 25 MB"; continue; }
      q("#fstat").textContent = "Reading " + f.name + "…";
      try { await api(`/projects/${p.id}/files?name=${encodeURIComponent(f.name)}`, { method: "PUT", body: f, headers: { "Content-Type": "application/octet-stream" } }); }
      catch (e) { alertBox("Couldn't add " + f.name + ": " + e.message); }
    }
    d.remove(); openProject(id);
  };
  if (q("#fadd")) { q("#fadd").onclick = () => q("#fin").click(); q("#fin").onchange = () => upload([...q("#fin").files]);
    q(".dialog").addEventListener("dragover", e => e.preventDefault()); q(".dialog").addEventListener("drop", e => { e.preventDefault(); upload([...e.dataTransfer.files]); }); }
  if (q("#pdel")) q("#pdel").onclick = async () => { if (!confirm(`Delete “${p.name}”? Its notes and files are deleted; its chats are kept.`)) return;
    await api(`/projects/${p.id}`, { method: "DELETE" }); d.remove(); await loadMeta(); sync(); };
}
function confirmBox(text) {
  return new Promise(res => { const d = dialog(`<p>${esc(text)}</p><div class="btns"><button id="no">Cancel</button><button class="primary" id="yes">OK</button></div>`, () => res(false));
    d.querySelector("#yes").onclick = () => { d.remove(); res(true); }; d.querySelector("#no").onclick = () => { d.remove(); res(false); }; });
}
function alertBox(text) { const d = dialog(`<p>${esc(text)}</p><div class="btns"><button id="ok">OK</button></div>`); d.querySelector("#ok").onclick = () => d.remove(); }
async function openTasks() {
  const [r, l] = await Promise.all([api("/reminders"), api("/lists")]);
  const fmt = ms => new Date(ms).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  const up = r.reminders.filter(x => !x.done);
  const d = dialog(`<h2>${icon("alarm")}Reminders & lists</h2>
    <div class="list">${up.map(x => `<div class="row"><div class="t">${x.alarm ? icon("alarm") : ""}${esc(x.text)}<div class="sub">${fmt(x.due_at)}${x.repeat !== "none" ? " · " + x.repeat : ""}${x.alarm ? ` · wake-up alarm (${esc(NAME())} rings it on her screen)` : ""}</div></div><button class="ghost" data-cancel="${x.id}">Cancel</button></div>`).join("") || `<div class="sub">No upcoming reminders. Ask ${esc(NAME())}: “remind me to…”.</div>`}</div>
    <div style="display:flex;gap:8px;margin-top:8px"><input id="rt" placeholder="New reminder"><input id="rw" type="datetime-local" style="max-width:220px"><button id="radd">Add</button></div>
    ${Object.entries(l.lists).map(([name, items]) => `<h3 class="hud" style="margin-top:16px">${esc(name)} <button class="ghost" data-clear="${esc(name)}">Clear ticked</button></h3>
      <div class="list">${items.map(i => `<div class="row"><input type="checkbox" style="width:auto" data-tick="${i.id}" ${i.done ? "checked" : ""}><div class="t" style="${i.done ? "text-decoration:line-through;color:var(--muted)" : ""}">${esc(i.text)}</div><button class="ghost" data-deli="${i.id}">${icon("trash", "solo")}</button></div>`).join("")}</div>
      <div style="display:flex;gap:8px;margin-top:4px"><input data-newin="${esc(name)}" placeholder="Add to ${esc(name)}"></div>`).join("")}
    <div style="display:flex;gap:8px;margin-top:16px"><input id="ln" placeholder="New list, e.g. parts" style="max-width:200px"><input id="li" placeholder="First item"><button id="ladd">Add</button></div>
    <div class="btns"><button id="close">Close</button></div>`);
  const again = () => { d.remove(); openTasks(); };
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelectorAll("[data-cancel]").forEach(el => el.onclick = async () => { await api(`/reminders/${el.dataset.cancel}`, { method: "POST", json: { cancel: true } }); again(); });
  d.querySelector("#radd").onclick = async () => { const t = d.querySelector("#rt").value.trim(), w = d.querySelector("#rw").value; if (!t || !w) return;
    try { await api("/reminders", { method: "POST", json: { text: t, due_at: new Date(w).getTime() } }); again(); } catch (e) { alertBox(e.message); } };
  d.querySelectorAll("[data-tick]").forEach(el => el.onchange = async () => { await api(`/lists/items/${el.dataset.tick}`, { method: "POST", json: { done: el.checked } }); again(); });
  d.querySelectorAll("[data-deli]").forEach(el => el.onclick = async () => { await api(`/lists/items/${el.dataset.deli}`, { method: "DELETE" }); again(); });
  d.querySelectorAll("[data-clear]").forEach(el => el.onclick = async () => { await api(`/lists/${encodeURIComponent(el.dataset.clear)}/clear`, { method: "POST", json: {} }); again(); });
  d.querySelectorAll("[data-newin]").forEach(el => el.onkeydown = async e => { if (e.key === "Enter" && el.value.trim()) { await api(`/lists/${encodeURIComponent(el.dataset.newin)}`, { method: "POST", json: { items: [el.value.trim()] } }); again(); } });
  d.querySelector("#ladd").onclick = async () => { const n = d.querySelector("#ln").value.trim(), i = d.querySelector("#li").value.trim(); if (!n || !i) return;
    await api(`/lists/${encodeURIComponent(n)}`, { method: "POST", json: { items: [i] } }); again(); };
}
// 0.59: Starseed, her own small model — off, shadow (compare quietly) or router (it answers its kind of message)
async function openStarseed() {
  let st, lg; try { [st, lg] = await Promise.all([api("/starseed"), api("/starseed/log")]); } catch (e) { alertBox(e.message); return; }
  const when = ms => new Date(ms).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  const h = st.health, pr = st.process;
  const week = Object.entries(lg.week || {}).map(([k, v]) => `${esc(k)}: ` + Object.entries(v).map(([o, n]) => `${n} ${esc(o)}`).join(", ")).join(" · ");
  const d = dialog(`<h2>${icon("star")}Starseed</h2>
    <p class="sub">Her own model, trained from scratch on your hardware (the Starseed project). <b>Shadow</b> lets it answer quietly beside her main model so you can compare; <b>Router</b> lets it answer small talk and quick personal replies, and hands everything else (tools, facts, code, photos, projects, long messages, anything it's unsure of) to her main model. Its replies are marked "⇄ Starseed answered".</p>
    <select id="ssMode">${[["off", "Off"], ["shadow", "Shadow: answer quietly, compare"], ["router", "Router: answer its kind of message"]].map(([v, l]) => `<option value="${v}" ${st.mode === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    <p class="sub">${h ? `${icon("check", "solo")} Running: ${(h.params / 1e6).toFixed(0)}M parameters, step ${esc(String(h.step ?? "?"))}, on ${esc(h.device)} (loaded ${esc(h.loaded_at)})` : `${icon("warn", "solo")} Not answering at ${esc(st.url)}`}${pr.error ? ` · ${esc(pr.error)}` : ""}${pr.restarts ? ` · restarted ${pr.restarts}×` : ""}</p>
    ${st.open ? `<p><a class="btn" id="ssOpen" target="_blank" rel="noopener" href="http://${location.hostname}:${st.open.port}/#key=${encodeURIComponent(st.open.key)}"><button class="primary" type="button">${icon("star")}Open Starseed</button></a> <span class="sub">its own page: ladder, training, data, chat (your network and Tailscale only)</span></p>` : ""}
    ${st.install && st.install.update ? `<p class="sub">${icon("info", "solo")}Starseed ${esc(st.install.latest)} is out (you have ${esc(st.install.installed)}): <button class="ghost" id="ssUpd">Update Starseed</button> <span class="sub">your data, runs, ladder and configs stay</span></p>` : ""}
    ${st.install && st.install.task && st.install.task.state === "running" ? `<p class="sub">${icon("clock", "solo")}${esc(st.install.task.status || "Installing Starseed…")}</p>` : ""}
    ${!st.installed && !st.folder ? `<p class="sub">${icon("info", "solo")}Not installed yet: Settings → Setup checklist → <b>Starseed (her own model)</b> installs it in one click, connects it and starts it.</p>` : ""}
    ${inp("ssUrl", "Address", st.url, "http://127.0.0.1:8093")}
    ${inp("ssFolder", "Starseed's folder on this computer (StellAI starts it for you; leave empty to run it yourself)", st.folder, "/home/you/Starseed")}
    ${chk("ssAuto", "Start Starseed with StellAI and restart it if it stops (StellAI also connects it for nightly training sync)", st.autostart)}
    ${chk("ssNet", "Its page reachable from your other computers and phone (your network and Tailscale, never the open internet)", st.network)}
    <div class="row" style="gap:8px;flex-wrap:wrap"><label class="sub">Runs on <select id="ssDev" style="width:auto"><option value="cpu" ${st.device === "cpu" ? "selected" : ""}>CPU (leaves the graphics card to her main model)</option><option value="cuda" ${st.device === "cuda" ? "selected" : ""}>Graphics card</option></select></label>
      <label class="sub">Longest message it takes (words) <input id="ssWords" type="number" min="3" max="200" value="${st.max_words}" style="width:5em"></label>
      <label class="sub">How sure it must be <input id="ssConf" type="number" step="0.1" max="0" min="-20" value="${st.min_confidence}" style="width:5em"></label></div>
    ${chk("ssRew", "Voice rewrite: Starseed rewords her main model's short, plain answers in her voice (kept only if every number and name survived)", st.rewrite)}
    ${inp("ssKey", "API key (only if you started Starseed with --key)", "", st.has_key ? "(saved)" : "")}
    <h3 style="margin-top:14px">Recent replies${week ? ` <span class="sub">· this week: ${week}</span>` : ""}</h3>
    <div style="max-height:260px;overflow:auto">${lg.entries.map(e => `<div class="row" style="display:block"><p class="sub">${esc(when(e.at))} · ${esc(e.kind)} · ${esc(e.outcome)}${e.confidence != null ? ` · sure ${Number(e.confidence).toFixed(2)}` : ""}</p>
      <p><b>You:</b> ${esc(e.user.slice(0, 200))}</p>${e.starseed ? `<p><b>Starseed:</b> ${esc(e.starseed.slice(0, 300))}</p>` : ""}${e.main ? `<p class="sub"><b>Main model:</b> ${esc(e.main.slice(0, 300))}</p>` : ""}</div>`).join("") || "<p class='sub'>Nothing yet.</p>"}</div>
    <div class="btns"><button id="ssRestart">Restart it</button><button id="ssClose">Close</button><button class="primary" id="ssSave">Save</button></div>`);
  const val = id => d.querySelector(id).value.trim();
  d.querySelector("#ssClose").onclick = () => d.remove();
  const up = d.querySelector("#ssUpd"); if (up) up.onclick = async () => { try { await api("/starseed/install", { method: "POST", json: { by: "the web chat" } }); d.remove(); notice("Updating Starseed in the background."); } catch (e) { alertBox(e.message); } };
  d.querySelector("#ssRestart").onclick = async () => { try { await api("/starseed/restart", { method: "POST", json: {} }); d.remove(); notice("Starseed is restarting."); } catch (e) { alertBox(e.message); } };
  d.querySelector("#ssSave").onclick = async () => {
    const body = { mode: val("#ssMode"), url: val("#ssUrl"), folder: val("#ssFolder"), autostart: d.querySelector("#ssAuto").checked, device: val("#ssDev"),
      max_words: +val("#ssWords"), min_confidence: +val("#ssConf"), rewrite: d.querySelector("#ssRew").checked, network: d.querySelector("#ssNet").checked };
    if (val("#ssKey")) body.key = val("#ssKey");
    try { await api("/starseed", { method: "POST", json: body }); d.remove(); notice("Saved: Starseed."); } catch (e) { alertBox(e.message); }
  };
}

// 0.58: Sites she visits — one gate for every web page she reads
async function openSites() {
  let st; try { st = await api("/sites"); } catch (e) { alertBox(e.message); return; }
  const when = ms => new Date(ms).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  const d = dialog(`<h2>${icon("map")}Sites she visits</h2>
    <p class="sub">Every web page she reads (reading pages, the browser, the crew, website monitors) passes this gate first. Web search itself only lists links. Pages on your own network stay blocked either way.</p>
    <select id="sMode">${[["open", "Open: any public site (each visit is logged)"], ["ask", "Ask: a new site waits for your OK in the inbox"], ["list", "List only: just the sites below"]].map(([v, l]) => `<option value="${v}" ${st.mode === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    <label class="sub" style="display:block;margin-top:10px">Allowed sites, one per line (a site covers its subdomains)</label>
    <textarea id="sAllow" rows="5" placeholder="wikipedia.org">${esc(st.allow.join("\n"))}</textarea>
    <label class="sub" style="display:block;margin-top:10px">Blocked sites (always refused)</label>
    <textarea id="sBlock" rows="3">${esc(st.block.join("\n"))}</textarea>
    <h3 style="margin-top:14px">Recent visits</h3>
    <div class="sub" style="max-height:220px;overflow:auto">${st.log.map(r => `<div>${esc(when(r.at))} · <b>${esc(r.host)}</b> · ${esc(r.tool)} · ${esc(r.outcome)}</div>`).join("") || "None since the server started."}</div>
    <div class="btns"><button id="sClose">Close</button><button class="primary" id="sSave">Save</button></div>`);
  const lines = id => d.querySelector(id).value.split(/[\s,]+/).map(x => x.trim()).filter(Boolean);
  d.querySelector("#sClose").onclick = () => d.remove();
  d.querySelector("#sSave").onclick = async () => {
    try { await api("/sites", { method: "POST", json: { mode: d.querySelector("#sMode").value, allow: lines("#sAllow"), block: lines("#sBlock") } }); d.remove(); notice("Saved: Sites she visits."); }
    catch (e) { alertBox(e.message); }
  };
}

// 0.57: a few example exchanges that show how she talks (her tone only; they're never treated as facts)
function openPersonaExamples(pers) {
  const max = pers.examples_max || 6, chars = pers.example_chars || 300;
  let rows = (pers.examples || []).map(e => ({ user: e.user, stella: e.stella }));
  const d = dialog(`<h2>${icon("sparkle")}How she talks</h2>
    <p class="sub">Up to ${max} short exchanges in the tone you want: soft-spoken, bold, playful… ${esc(NAME())} reads them as a sample of her manner on every device, not as things that happened.</p>
    <div id="exRows"></div>
    <div class="btns"><button class="ghost" id="exAdd">Add one</button><button id="exClose">Close</button><button class="primary" id="exSave">Save</button></div>`);
  const box = d.querySelector("#exRows");
  const draw = () => {
    box.innerHTML = rows.map((r, i) => `<div class="row" style="display:block;margin-bottom:10px">
      <textarea data-i="${i}" data-k="user" rows="2" maxlength="${chars}" placeholder="You say…">${esc(r.user)}</textarea>
      <textarea data-i="${i}" data-k="stella" rows="2" maxlength="${chars}" placeholder="She answers…">${esc(r.stella)}</textarea>
      <button class="ghost" data-del="${i}">Remove</button></div>`).join("") || "<p class='sub'>None yet.</p>";
    d.querySelector("#exAdd").disabled = rows.length >= max;
  };
  draw();
  box.oninput = e => { const t = e.target; if (t.dataset.k) rows[+t.dataset.i][t.dataset.k] = t.value; };
  box.onclick = e => { const b = e.target.closest("[data-del]"); if (b) { rows.splice(+b.dataset.del, 1); draw(); } };
  d.querySelector("#exAdd").onclick = () => { if (rows.length < max) { rows.push({ user: "", stella: "" }); draw(); } };
  d.querySelector("#exClose").onclick = () => d.remove();
  d.querySelector("#exSave").onclick = async () => {
    try {
      const r = await api("/personality", { method: "POST", json: { examples: rows.filter(x => x.user.trim() && x.stella.trim()) } });
      pers.examples = r.examples; setPrompts(await api("/prompts")); d.remove(); notice(`Saved ${r.examples.length} example(s) for every device.`);
    } catch (e) { alertBox(e.message); }
  };
}

async function openSettings() {
  let gh = {}, pers = { text: "", default: "", max: 600 }, selfCheck = {}; try { gh = await api("/github"); } catch {}
  try { pers = await api("/personality"); } catch {}
  try { selfCheck = await api("/self-check"); } catch {}
  const d = dialog(`<h2>${icon("settings")}Settings</h2>
    <label class="sub">Assistant name (this browser)</label><input id="nm" value="${esc(NAME())}">
    <label class="sub" style="display:block;margin-top:10px">Personality (every device): describe her in your own words; empty = the default</label>
    <textarea id="pers" rows="3" maxlength="${pers.max || 600}" placeholder="${esc(pers.default || "")}">${esc(pers.text || "")}</textarea>
    <div class="row" style="gap:8px;flex-wrap:wrap"><select id="persPreset" style="width:auto"><option value="">Start from a preset…</option>${(pers.presets || []).map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join("")}</select>
      <button class="ghost" id="persEx">Example exchanges (${(pers.examples || []).length})</button></div>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap"><button class="ghost" id="skillsBtn">${icon("book")}Skills and lessons</button>
      <button class="ghost" id="deepBtn">${icon("brain")}Bigger brain</button><button class="ghost" id="evalBtn">${icon("check")}Test set</button>
      <button class="ghost" id="jobsBtn">${icon("clock")}Background jobs</button><button class="ghost" id="crewBtn">${icon("people")}Crew</button></div>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap;margin-top:0"><button class="ghost" id="mcpBtn">${icon("plug")}MCP servers</button><button class="ghost" id="sitesBtn">${icon("map")}Sites she visits</button><button class="ghost" id="seedBtn">${icon("star")}Starseed</button><button class="ghost" id="adminBtn">${icon("server")}Admin page</button>
      <button class="ghost" id="setupBtn">${icon("wrench")}Setup checklist</button><button class="ghost" id="featBtn">${icon("bolt")}Features</button>
      <button class="ghost" id="tlBtn">${icon("scroll")}Activity timeline</button><button class="ghost" id="gameBtn">${icon("game")}Game mode</button>
      <button class="ghost" id="foBtn">${icon("server")}Backup servers</button></div>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap;margin-top:0"><button class="ghost" id="homeBtn">${icon("home")}Home</button>
      <button class="ghost" id="briefBtn">${icon("sun")}Morning briefing</button><button class="ghost" id="monBtn">${icon("eye")}Monitors</button>
      <button class="ghost" id="enBtn">${icon("bolt")}Energy</button><button class="ghost" id="learnBtn">${icon("brain")}Learning</button>
      <button class="ghost" id="keepBtn">${icon("clock")}Keep records</button></div>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap;margin-top:0"><button class="ghost" id="peopleBtn">${icon("people")}People and voice ID</button>
      <button class="ghost" id="mailBtn">${icon("mail")}Email and calendar</button></div>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap;margin-top:0"><button class="ghost" id="secBtn">${icon("lock")}Security and devices</button>
      <button class="ghost" id="trainBtn">${icon("sparkle")}Personality training</button>
      <button class="ghost" id="dataBtn">${icon("clock")}Backups off-site</button>
      <button class="ghost" id="probBtn">${icon("warn")}Problems</button></div>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap;margin-top:0"><button class="ghost" id="langBtn">${icon("chat")}Language</button>
      <button class="ghost" id="bugBtn">${icon("warn")}Report a bug</button><button class="ghost" id="legalBtn">${icon("book")}Privacy and licences</button>
      <button class="ghost" id="welBtn">${icon("sparkle")}Welcome</button><button class="ghost" id="hwBtn">${icon("wrench")}Hardware</button>
      <button class="ghost" id="scrBtn">${icon("chart")}Screens</button><button class="ghost" id="intBtn">${icon("link")}Integrations</button><button class="ghost" id="pcBtn">${icon("server")}Computers</button></div>
    <label class="sub" style="display:block;margin-top:10px">Who uses this screen</label>
    <select id="screenUser"><option value="owner" ${store.get("screenUser", "owner") !== "shared" ? "selected" : ""}>Me: it's mine (voice ID only changes it for people it knows)</option>
      <option value="shared" ${store.get("screenUser", "owner") === "shared" ? "selected" : ""}>Shared: voice ID decides; typing and unknown voices are guests</option></select>
    <label class="sub" style="display:block;margin-top:10px">This screen's room (for "turn off the lights", announcements and several screens hearing the wake word)</label>
    <input id="roomIn" placeholder="e.g. Kitchen (leave empty if there's only one screen)" value="${esc(store.get("room", ""))}">
    <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="lookCam" style="width:auto" ${store.get("lookCam", false) ? "checked" : ""}>Let ${esc(NAME())} look through this screen's camera when you ask (one picture at a time; a sign shows while she looks; avatar screens only)</label>
    <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="selfCheck" style="width:auto" ${selfCheck.enabled !== false ? "checked" : ""}>Check long answers once before they stand (a few seconds longer)</label>
    <label class="sub" style="display:block;margin-top:10px">Thinking before answering</label>
    <select id="th">${[["auto", "Auto: only for hard questions"], ["on", "Always"], ["off", "Never"]].map(([v, l]) => `<option value="${v}" ${thinkPref({}) === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    <p class="sub" style="margin-top:12px">Switching modes by herself: in General chats ${esc(NAME())} picks the mode that fits each message and shows a chip you can change.</p>
    <select id="am">${[["relaxed", "Auto, relaxed: only when I ask for something on that topic"], ["auto", "Auto: when I ask, or the topic is clear"],
      ["eager", "Auto, eager: on any mention"], ["ask", "Ask first: only suggest"], ["off", "Off: only the mode I pick"]].map(([v, l]) => `<option value="${v}" ${store.get("autoModes", "auto") === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    <h3 class="hud" style="margin-top:18px">GitHub</h3>
    <p class="sub">${gh.token_set ? (gh.user ? "Connected as <b>" + esc(gh.user) + "</b>." : "Token saved" + (gh.error ? ": " + esc(gh.error) : ".")) : "Not connected: public repositories only, read-only."}
    For private repos and commits, create a fine-grained token on GitHub (Settings → Developer settings → Fine-grained tokens) with access to your repos and permissions: Contents read/write, Pull requests read/write, Actions read, Issues read.</p>
    <input id="tok" type="password" placeholder="${gh.token_set ? "•••••••• (leave empty to keep)" : "GitHub token"}" autocomplete="off">
    <input id="repo" style="margin-top:8px" placeholder="Default repository, e.g. owner/repo" value="${esc(gh.default_repo || "")}">
    <div class="btns" style="justify-content:flex-start">${gh.token_set ? `<button class="ghost" id="untok">Remove token</button>` : ""}</div>
    <h3 class="hud" style="margin-top:18px">This browser</h3>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap;margin-top:0"><button class="ghost" id="acctBtn">${icon("people")}My account</button></div>
    <button id="logout">${store.get("signedIn", null) ? "Sign out here" : "Forget the API key here"}</button>
    <div class="btns"><button id="close">Cancel</button><button class="primary" id="save">Save</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#persPreset").onchange = e => { const p = (pers.presets || []).find(x => x.id === e.target.value); if (p) d.querySelector("#pers").value = p.text; };
  d.querySelector("#persEx").onclick = () => openPersonaExamples(pers);
  d.querySelector("#adminBtn").onclick = () => window.open("/admin#key=" + encodeURIComponent(KEY), "_blank", "noopener");
  d.querySelector("#skillsBtn").onclick = () => { d.remove(); openSkills(); };
  d.querySelector("#deepBtn").onclick = () => { d.remove(); openDeep(); };
  d.querySelector("#evalBtn").onclick = () => { d.remove(); openEvals(); };
  d.querySelector("#jobsBtn").onclick = () => { d.remove(); openJobs(); };
  for (const [id, fn] of [["#seedBtn", openStarseed], ["#sitesBtn", openSites], ["#mcpBtn", openMcp], ["#setupBtn", openSetup], ["#featBtn", openFeatures], ["#tlBtn", openTimeline], ["#gameBtn", openGame], ["#foBtn", openFailover],
                          ["#homeBtn", openHome], ["#briefBtn", openBriefing], ["#monBtn", openMonitors], ["#enBtn", openEnergy], ["#learnBtn", openLearning], ["#keepBtn", openKeep],
                          ["#peopleBtn", openPeople], ["#mailBtn", openMail],
                          ["#secBtn", openSecurity], ["#trainBtn", openTraining], ["#dataBtn", openData], ["#probBtn", openProblems],
                          ["#langBtn", openLanguage], ["#bugBtn", openBugReport], ["#legalBtn", openLegal], ["#welBtn", () => openWelcome(true)],
                          ["#hwBtn", openHardware], ["#crewBtn", openCrew], ["#acctBtn", openAccount], ["#scrBtn", openScreensDialog], ["#intBtn", openIntegrations], ["#pcBtn", openComputers]])
    d.querySelector(id).onclick = () => { d.remove(); fn(); };
  d.querySelector("#roomIn").onchange = e => { store.set("room", e.target.value.trim()); screenHello(); };
  d.querySelector("#lookCam").onchange = e => { store.set("lookCam", e.target.checked); screenHello(); };
  d.querySelector("#screenUser").onchange = e => store.set("screenUser", e.target.value);
  d.querySelector("#selfCheck").onchange = async e => { try { await api("/self-check", { method: "POST", json: { enabled: e.target.checked } }); } catch (er) { notice(er.message); } };
  d.querySelector("#logout").onclick = async () => {
    if (store.get("signedIn", null)) await api("/auth/logout", { method: "POST", json: {} }).catch(() => {});   // the key stops working everywhere
    store.set("key", ""); store.set("signedIn", null); location.reload();
  };
  if (d.querySelector("#untok")) d.querySelector("#untok").onclick = async () => { await api("/github", { method: "POST", json: { token: "" } }); d.remove(); openSettings(); };
  d.querySelector("#save").onclick = async () => {
    store.set("name", d.querySelector("#nm").value.trim() || "Stella"); store.set("thinkingMode", d.querySelector("#th").value); store.set("autoModes", d.querySelector("#am").value);
    const pt = d.querySelector("#pers").value.trim();
    if (pt !== (pers.text || "")) { try { await api("/personality", { method: "POST", json: { text: pt } }); setPrompts(await api("/prompts")); } catch (e) { alertBox("Personality: " + e.message); return; } }
    const body = { default_repo: d.querySelector("#repo").value.trim() }; const t = d.querySelector("#tok").value.trim(); if (t) body.token = t;
    try { const st = await api("/github", { method: "POST", json: body }); d.remove(); if (st.error) alertBox("GitHub: " + st.error); renderBar(); renderMsgs(); }
    catch (e) { alertBox(e.message); }
  };
}

// Skills: step-by-step guides Stella reads before a kind of task. Built-in ones can be replaced by yours of the same name.
async function openSkills(editName) {
  let list = []; try { list = (await api("/skills")).skills || []; } catch (e) { alertBox(e.message); return; }
  const who = s => s.source === "built-in" ? " (built-in)" : s.source === "stella" ? ` (saved by ${esc(NAME())})` : "";
  const d = dialog(`<h2>${icon("book")}Skills</h2><p class="sub">Short how-to guides ${esc(NAME())} reads before that kind of task, so a small model follows steps that work. Add your own, or ask her to “save how we did this as a skill”.</p>
    <div class="list">${list.map(s => `<div class="row"><span class="t"><b>${esc(s.name)}</b>${who(s)}<br><span class="sub">${esc(s.description)}</span></span>
      <button class="ghost" data-edit="${esc(s.name)}">${s.source === "built-in" ? "View / replace" : "Edit"}</button>${s.source !== "built-in" ? `<button class="ghost" data-del="${esc(s.name)}">${s.replaces_built_in ? "Back to built-in" : "Delete"}</button>` : ""}</div>`).join("")}</div>
    <h3 class="hud" style="margin-top:14px">Lessons from your corrections</h3><div class="list" id="lessonList"><p class="sub">Loading…</p></div>
    <h3 class="hud" id="formTitle" style="margin-top:14px">Add a skill</h3>
    <input id="sn" placeholder="Name, e.g. solder-smd"><input id="sd" style="margin-top:6px" placeholder="When to use it (one line)">
    <input id="st" style="margin-top:6px" placeholder="Words that suggest it (optional), e.g. solder, smd, reflow">
    <textarea id="sb" rows="9" style="margin-top:6px" placeholder="1. …&#10;2. …"></textarea>
    <div class="btns"><button id="close">Close</button><button class="primary" id="save">Save skill</button></div>`);
  const fill = name => { const s = list.find(x => x.name === name); if (!s) return;
    d.querySelector("#formTitle").textContent = s.source === "built-in" ? "Replace " + s.name : "Edit " + s.name;
    d.querySelector("#sn").value = s.name; d.querySelector("#sd").value = s.description; d.querySelector("#st").value = s.source === "built-in" ? "" : (s.triggers || ""); d.querySelector("#sb").value = s.body; d.querySelector("#sb").focus(); };
  if (editName) fill(editName);
  const drawLessons = async () => { let ls = []; try { ls = (await api("/lessons")).lessons || []; } catch {}
    d.querySelector("#lessonList").innerHTML = ls.length ? ls.slice().reverse().map(l => `<div class="row"><span class="t">${esc(l.text)}<br><span class="sub">${l.skill === "general" ? "Every chat" : "With the " + esc(l.skill) + " skill"}</span></span><button class="ghost" data-dell="${l.id}" title="Forget this lesson">${icon("close", "solo")}</button></div>`).join("")
      : `<p class="sub">None yet. When you correct her (“no, that's wrong…”) or give a reply a thumbs-down with a note, she writes a one-line lesson here.</p>`; };
  drawLessons();
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#save").onclick = async () => {
    const body = { name: d.querySelector("#sn").value.trim().toLowerCase().replace(/\s+/g, "-"), description: d.querySelector("#sd").value.trim(), triggers: d.querySelector("#st").value.trim(), body: d.querySelector("#sb").value.trim() };
    try { await api("/skills", { method: "POST", json: body }); d.remove(); openSkills(); } catch (e) { alertBox(e.message); }
  };
  d.onclick = async e => { const t = e.target.closest("button")?.dataset || {};
    if (t.dell) { try { await api("/lessons/" + t.dell, { method: "DELETE" }); } catch (er) { notice(er.message); } drawLessons(); return; }
    if (t.edit) fill(t.edit);
    else if (t.del) { try { await api("/skills/" + encodeURIComponent(t.del), { method: "DELETE" }); d.remove(); openSkills(); } catch (er) { alertBox(er.message); } } };
}

// The bigger model: a mixture-of-experts model in system RAM for design work and hard problems
async function openDeep() {
  const d = dialog(`<h2>${icon("brain")}Bigger brain</h2><div id="dd"><p class="sub">Loading…</p></div><div class="btns"><button id="close">Close</button></div>`);
  let timer = 0;
  const draw = async () => {
    let st; try { st = await api("/deep"); } catch (e) { d.querySelector("#dd").innerHTML = `<p class="sub" style="color:var(--red)">${esc(e.message)}</p>`; return; }
    const f = st.finding, finding = f && f.state === "running";
    const lanes = [["auto", "Auto: design work, plans and hard problems"], ["design", "Design work only (CAD, Blender, PCB)"], ["always", "Every reply"], ["off", "Off"]];
    d.querySelector("#dd").innerHTML = `<p class="sub">A bigger model that runs from the computer's memory instead of the graphics card: slower to answer, but it reasons better. ${esc(NAME())} uses it for design work, multi-step plans, anything the quick model fails at twice, or when you ask her to “think harder”. It loads when it's needed and leaves memory after a quiet spell.</p>
      <p>${st.available ? `<b>${esc(st.label || st.model_file || st.url)}</b>${st.tok_s ? ` · ${st.tok_s} tokens/s` : ""} · ${st.running ? "loaded now" : "loads when needed"}` : "<b>Not set up.</b>"}
      ${st.free_ram_gb != null ? `<br><span class="sub">Free memory right now: ${st.free_ram_gb} GB${st.note ? " · " + esc(st.note) : ""}</span>` : ""}</p>
      ${f ? `<p class="sub" style="${f.state === "failed" ? "color:var(--red)" : ""}">${esc(f.text)}${finding && f.total ? ` (${Math.round(100 * f.done / f.total)}%)` : ""}</p>` : ""}
      <div class="btns" style="justify-content:flex-start"><button class="primary" id="find" ${finding || !st.exe_found ? "disabled" : ""}>${st.available ? "Find a better fit again" : "Find one that fits"}</button></div>
      ${st.exe_found ? "" : `<p class="sub">This server can't start a second model by itself; point it at one on another computer below.</p>`}
      <label class="sub" style="display:block;margin-top:10px">When to use it</label><select id="lane">${lanes.map(([v, l]) => `<option value="${v}" ${st.lane === v ? "selected" : ""}>${l}</option>`).join("")}</select>
      <label class="sub" style="display:block;margin-top:10px">Leave memory after this many quiet minutes (0 = keep it loaded)</label><input id="idle" type="number" min="0" max="240" value="${st.idle_min}">
      <label class="sub" style="display:block;margin-top:10px">Or use a llama-server on another computer (optional)</label><input id="durl" placeholder="http://192.168.1.50:8096" value="${esc(st.url || "")}">
      <div class="btns" style="justify-content:flex-start"><button id="saveDeep">Save</button></div>`;
    d.querySelector("#find").onclick = async () => { if (!await confirmBox(`This checks the free memory, downloads the best model that fits (often 10–15 GB) and loads it to measure it. It can take a while; ${NAME()} keeps working meanwhile. Go ahead?`)) return;
      try { await api("/deep/find", { method: "POST", json: {} }); } catch (e) { notice(e.message); } draw(); };
    d.querySelector("#saveDeep").onclick = async () => { const url = d.querySelector("#durl").value.trim();
      try { await api("/deep", { method: "POST", json: { lane: d.querySelector("#lane").value, idle_min: +d.querySelector("#idle").value || 0, url, ...(url ? { enabled: true } : {}) } }); notice("Saved."); } catch (e) { alertBox(e.message); } draw(); };
    clearTimeout(timer); if (finding) timer = setTimeout(() => { if (document.body.contains(d)) draw(); }, 3000);
  };
  draw();
  d.querySelector("#close").onclick = () => { clearTimeout(timer); d.remove(); };
}
// Her test set: rated and corrected replies, replayed against the current model with a score
async function openEvals() {
  const d = dialog(`<h2>${icon("check")}Test set</h2><div id="ev"><p class="sub">Loading…</p></div><div class="btns"><button id="close">Close</button></div>`);
  let timer = 0;
  const draw = async () => {
    let r; try { r = await api("/evals"); } catch (e) { d.querySelector("#ev").innerHTML = `<p class="sub" style="color:var(--red)">${esc(e.message)}</p>`; return; }
    const run = r.running, busy = run && run.state === "running", last = r.runs[0], prev = r.runs[1];
    const kind = { bad: "thumbs-down", good: "thumbs-up", correction: "corrected" };
    d.querySelector("#ev").innerHTML = `<p class="sub">Replies you rated or corrected. Each run asks the model the same requests again and a strict reviewer scores the new answers, so you can see whether a change made ${esc(NAME())} better or worse. It also runs by itself at night when the cases or the model changed.</p>
      ${last ? `<p><b>Last run: ${last.passed} of ${last.total} passed</b> · ${esc(last.model)} · ${new Date(last.at).toLocaleString()}${prev ? ` <span class="sub">(before: ${prev.passed} of ${prev.total})</span>` : ""}</p>` : "<p>No runs yet.</p>"}
      ${busy ? `<p class="sub">Running… ${run.done} of ${run.total}</p>` : run && run.state === "failed" ? `<p class="sub" style="color:var(--red)">${esc(run.error || "")}</p>` : ""}
      <div class="btns" style="justify-content:flex-start"><button class="primary" id="runFast" ${busy || !r.cases.length ? "disabled" : ""}>Run now</button><button id="runDeep" ${busy || !r.cases.length ? "disabled" : ""}>Run on the bigger model</button></div>
      <h3 class="hud" style="margin-top:12px">Cases (${r.cases.length})</h3><div class="list">${r.cases.map(c => { const res = last && last.details.find(x => x.case === c.id);
        return `<div class="row"><span class="t">${res ? icon(res.pass ? "check" : "cross", res.pass ? "ok" : "bad") : ""}<b>${esc(kind[c.kind] || c.kind)}</b> · ${esc(c.request)}${c.note ? `<br><span class="sub">${esc(c.note)}</span>` : ""}${res && !res.pass ? `<br><span class="sub">Reviewer: ${esc(res.why)}</span>` : ""}</span><button class="ghost" data-delc="${c.id}" title="Remove from the test set">${icon("close", "solo")}</button></div>`; }).join("") || `<p class="sub">Give a reply a thumbs-up or thumbs-down (hover over it) to add it here.</p>`}</div>`;
    d.querySelector("#runFast").onclick = async () => { await api("/evals/run", { method: "POST", json: { lane: "fast" } }); draw(); };
    d.querySelector("#runDeep").onclick = async () => { await api("/evals/run", { method: "POST", json: { lane: "deep" } }); draw(); };
    clearTimeout(timer); if (busy) timer = setTimeout(() => { if (document.body.contains(d)) draw(); }, 4000);
  };
  draw();
  d.querySelector("#close").onclick = () => { clearTimeout(timer); d.remove(); };
  d.onclick = async e => { const b = e.target.closest("[data-delc]"); if (!b) return; try { await api("/evals/" + b.dataset.delc, { method: "DELETE" }); } catch (er) { notice(er.message); } draw(); };
}
// Background jobs: things she does by herself at set times
async function openJobs() {
  const d = dialog(`<h2>${icon("clock")}Background jobs</h2><p class="sub">Things ${esc(NAME())} does by herself at set times (this server's clock). Each run goes into the job's own chat and a reminder rings on your phones when it's done. You can also just ask her: “every weekday at 7:30, summarize last night's GitHub builds”.</p>
    <div class="list" id="jl"><p class="sub">Loading…</p></div>
    <h3 class="hud" style="margin-top:12px">Add a job</h3><input id="jn" placeholder="Name, e.g. Morning briefing">
    <textarea id="jp" rows="3" style="margin-top:6px" placeholder="What to do each time, e.g. Check my GitHub builds and summarize any failures"></textarea>
    <div style="display:flex;gap:8px;margin-top:6px"><select id="jr">${[["daily", "Every day"], ["weekdays", "Weekdays"], ["weekly", "Once a week"], ["hourly", "Every hour"], ["minutes", "Every 15 minutes"], ["once", "Once"]].map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>
      <input id="jt" type="time" value="07:30"><select id="jw">${["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"].map((n, i) => `<option value="${i}">${n}</option>`).join("")}</select></div>
    <p class="sub">${T("Ask her for the rest: “in 20 minutes…”, “turn the desk plug off at 11pm”, “when the print finishes, turn the workshop lights off”, “when the front door opens after 10pm, tell me”.")}</p>
    <div class="btns"><button id="close">Close</button><button class="primary" id="addJob">Add job</button></div>`);
  const rep = { daily: "every day", weekdays: "weekdays", weekly: "weekly", hourly: "every hour", once: "once", minutes: "every few minutes", event: "when it happens" };
  const whenOf = j => j.repeat === "event" && j.on ? `${T("when")} ${esc(j.on.name || j.on.kind)} ${esc(j.on.state || "")}${j.on.after || j.on.before ? ` (${esc(j.on.after || "00:00")}–${esc(j.on.before || "24:00")})` : ""}`
    : j.repeat === "minutes" ? `${T("every")} ${j.every} min` : `${rep[j.repeat] || j.repeat} ${j.repeat === "hourly" || j.at ? "" : esc(j.time)}`;
  const kindOf = j => j.kind === "action" ? ` · ${T("action")}` : j.kind === "notify" ? ` · ${T("message")}` : "";
  const draw = async () => { let js = []; try { js = (await api("/jobs")).jobs || []; } catch (e) { notice(e.message); }
    d.querySelector("#jl").innerHTML = js.map(j => `<div class="row"><span class="t"><b>${esc(j.name)}</b> · ${whenOf(j)}${kindOf(j)}${j.running ? " · running now" : j.next_run ? ` · next ${new Date(j.next_run * 1000).toLocaleString([], { weekday: "short", hour: "2-digit", minute: "2-digit" })}` : " · off"}<br><span class="sub">${esc(j.prompt.slice(0, 140))}</span>${j.last_result ? `<br><span class="sub">Last: ${esc(j.last_result)}</span>` : ""}</span>
      <button class="ghost" data-runj="${j.id}">Run now</button>${j.conv_id ? `<button class="ghost" data-openj="${esc(j.conv_id)}">Open</button>` : ""}<button class="ghost" data-delj="${j.id}" title="Delete">${icon("close", "solo")}</button></div>`).join("") || `<p class="sub">No jobs yet.</p>`; };
  draw();
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#addJob").onclick = async () => {
    try { await api("/jobs", { method: "POST", json: { name: d.querySelector("#jn").value, prompt: d.querySelector("#jp").value, repeat: d.querySelector("#jr").value, time: d.querySelector("#jt").value, weekday: +d.querySelector("#jw").value, every: 15 } });
      d.querySelector("#jn").value = ""; d.querySelector("#jp").value = ""; draw(); } catch (e) { alertBox(e.message); } };
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return; const t = b.dataset;
    try {
      if (t.runj) { await api(`/jobs/${t.runj}/run`, { method: "POST", json: {} }); notice("Started: it runs in its own chat."); setTimeout(draw, 1500); }
      else if (t.delj) { if (await confirmBox("Delete this job?")) { await api("/jobs/" + t.delj, { method: "DELETE" }); draw(); } }
      else if (t.openj) { d.remove(); await sync(); openChat(t.openj); }
    } catch (er) { notice(er.message); } };
}

