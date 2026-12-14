// ---------------------------------------------------------------- server: status, models, health check, backups
async function openServer() {
  const d = dialog(`<h2>${icon("server")}Server</h2><div id="sv">Loading…</div>
    <h3 class="hud" style="margin-top:18px">Health check</h3><button id="doc">Check everything</button> <button id="spd">Speed test</button><div id="docOut"></div>
    <h3 class="hud" style="margin-top:18px">Backups</h3><div id="bk">Loading…</div>
    <h3 class="hud" style="margin-top:18px">Something wrong?</h3><p class="sub">Report a problem bundles the health check, recent log and last build error (keys removed) into a Programmer chat where ${esc(NAME())} works out the cause. Going back undoes the last update.</p>
    <button id="report">${icon("warn")}Report a problem</button> <button id="rollback">${icon("redo")}Go back to the previous version</button><p class="sub" id="rbInfo"></p>
    <div class="btns"><button id="close">Close</button></div>`);
  let timer = 0, closed = false;
  api("/rollback").then(r => { d.querySelector("#rbInfo").textContent = r.note || ""; d.querySelector("#rollback").disabled = !r.possible; }).catch(() => {});
  d.querySelector("#report").onclick = async () => {
    const note = prompt("What went wrong? (optional)") ;
    if (note === null) return;
    try { const r = await api("/report", { method: "POST", json: { note, name: NAME() } }); d.remove(); await sync(); openChat(r.conversation_id); notice(`${NAME()} is looking at the report.`); }
    catch (e) { alertBox(e.message); } };
  d.querySelector("#rollback").onclick = async () => {
    if (!(await confirmBox("Go back to the version before the last update? Chats and settings stay; this version is skipped until a newer one comes out."))) return;
    try { const r = await api("/rollback", { method: "POST", json: {} }); alertBox(r.note || "Going back…"); } catch (e) { alertBox(e.message); } };
  d.querySelector("#close").onclick = () => { closed = true; clearTimeout(timer); d.remove(); };
  const msg = (t, bad) => { const n = document.createElement("p"); n.className = "sub"; n.style.color = bad ? "var(--red)" : "var(--gold)"; n.textContent = t; d.querySelector("#sv").prepend(n); };
  const fmtUp = s => s < 3600 ? Math.floor(s / 60) + " min" : s < 86400 ? Math.floor(s / 3600) + " h " + Math.floor(s % 3600 / 60) + " min" : Math.floor(s / 86400) + " days";
  async function loadServer() {
    if (closed || !d.isConnected) return;
    let st; try { st = await api("/server"); } catch (e) { d.querySelector("#sv").innerHTML = `<p class="err">Couldn't reach the server: ${esc(e.message)}</p>`; return; }
    const rows = [["Model", st.model || st.model_path || "unknown"], ["Context", st.context ? st.context + " tokens" : "–"],
      ["Runs on", (st.backend || "").toUpperCase() || "–"], ["Memory", st.ram_gb + " GB RAM" + (st.vram_gb ? " · " + st.vram_gb + " GB GPU" : "")], ["Up for", fmtUp(st.uptime_s || 0)]];
    const models = st.models || [];
    d.querySelector("#sv").innerHTML = `<p><span class="status${st.loaded ? " on" : ""}"></span> ${st.loaded ? "Running" : "Loading the model…"}</p>
      <div class="list">${rows.map(([k, v]) => `<div class="row"><span class="sub" style="width:90px">${k}</span><span class="t">${esc(v)}</span></div>`).join("")}</div>
      ${models.length ? `<h3 class="hud" style="margin-top:18px">Model</h3><p class="sub">Switching takes about a minute while the new model loads.</p>
      <div class="list">${models.map(m => { const dl = m.download || null; const pct = dl && dl.total ? Math.floor(dl.done * 100 / dl.total) : 0;
        return `<div class="row" style="flex-wrap:wrap"><div class="t"><b style="${m.current ? "color:var(--accent)" : ""}">${esc(m.label)}${m.current ? " · in use" : ""}</b>
          <div class="sub">${esc(m.about || "")} ${m.size_gb} GB, ${Math.round((m.context || 0) / 1024)}K context.</div>
          ${dl && dl.state === "downloading" ? `<div class="bar2"><div style="width:${pct}%"></div></div><div class="sub">Downloading… ${pct}%</div>` : ""}
          ${dl && dl.state === "failed" ? `<div class="sub" style="color:var(--red)">Download failed: ${esc(dl.error)}</div>` : ""}</div>
          ${m.current ? "" : m.installed ? `<button data-sw="${esc(m.key)}">Switch</button>` : dl && dl.state === "downloading" ? "" : `<button data-dl="${esc(m.key)}">Download</button>`}</div>`; }).join("")}</div>`
      : `<p class="sub">This server can't switch models from here yet (re-run its setup to enable it).</p>`}`;
    d.querySelectorAll("[data-sw]").forEach(b => b.onclick = async () => {
      const m = models.find(x => x.key === b.dataset.sw); if (!confirm(`Switch to ${m.label}? ${NAME()} is unavailable for about a minute while it loads.`)) return;
      try { const r = await api("/server/model", { method: "POST", json: { key: m.key } }); await loadServer(); msg(r.message || "Switching…"); } catch (e) { msg(e.message, true); } });
    d.querySelectorAll("[data-dl]").forEach(b => b.onclick = async () => {
      try { const r = await api("/server/download", { method: "POST", json: { key: b.dataset.dl } }); await loadServer(); msg(r.message || "Downloading…"); } catch (e) { msg(e.message, true); } });
    const busy = !st.loaded || models.some(m => m.download && m.download.state === "downloading");
    clearTimeout(timer); if (busy) timer = setTimeout(loadServer, 2500);
  }
  // 0.63: her packs and Starseed's ladder, mirrored to the copy folder
  async function loadBig() {
    const el = d.querySelector("#bbig"); if (!el) return;
    let g; try { g = await api("/backups/big"); } catch (e) { el.innerHTML = ""; return; }
    const mb = n => (n / 1048576 >= 1024 ? (n / 1073741824).toFixed(1) + " GB" : Math.round(n / 1048576) + " MB");
    el.innerHTML = `<h3 style="margin-top:14px">The big things</h3>
      <p class="sub">Her packs and Starseed's ladder (with its champion model) take days to make. They're mirrored to the copy folder above, in <b>stellai-big</b>, after each backup: only what changed is copied. Now: ${g.files} file(s), ${mb(g.bytes)}.</p>
      ${g.ready ? "" : `<p class="sub" style="color:var(--gold)">${icon("warn")}Set "Also copy to" (a folder on another drive) to protect them.</p>`}
      ${chk("bgOn", "Mirror the big things", g.big)}${chk("bgAll", "Also every model ever on the ladder (not just the champion)", g.big_ladder_all)}${chk("bgRuns", "Also unfinished training runs (to resume elsewhere)", g.big_runs)}
      <p class="sub">${g.last ? `Last: ${new Date(g.last.time).toLocaleString()} (${g.last.copied} copied)` : "Not mirrored yet"}${g.error ? ` · <span class="err">${esc(g.error)}</span>` : ""}</p>
      <div class="btns"><button id="bgNow" ${g.ready ? "" : "disabled"}>Mirror now</button><button id="bgBack" ${g.ready ? "" : "disabled"}>Restore them</button></div>`;
    ["bgOn", "bgAll", "bgRuns"].forEach((id, i) => { el.querySelector("#" + id).onchange = async ev => {
      try { await api("/backups/big", { method: "POST", json: { [["big", "big_ladder_all", "big_runs"][i]]: ev.target.checked } }); loadBig(); } catch (er) { alertBox(er.message); } }; });
    el.querySelector("#bgNow").onclick = async ev => { ev.target.disabled = true; ev.target.textContent = "Mirroring…";
      try { await api("/backups/big", { method: "POST", json: { run: true } }); } catch (er) { alertBox(er.message); } loadBig(); };
    el.querySelector("#bgBack").onclick = async () => { if (!(await confirmBox("Copy her packs and Starseed's ladder back from the copy folder? Files that are the same are left alone."))) return;
      try { const r = await api("/backups/big/restore", { method: "POST", json: {} }); notice(`Restored ${r.packs} pack file(s) and ${r.starseed} Starseed file(s).`); loadBig(); } catch (er) { alertBox(er.message); } };
  }
  async function loadBackups() {
    let b; try { b = await api("/backups"); } catch (e) { d.querySelector("#bk").innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
    d.querySelector("#bk").innerHTML = `<p class="sub">Every night the server saves your chats, memories, projects, photos and wake words. It keeps the last ${b.keep}.</p>
      <p>${b.last ? "Last backup: " + new Date(b.last).toLocaleString() : "No backup yet"}</p>${b.error ? `<p class="err">${esc(b.error)}</p>` : ""}
      <button class="primary" id="bnow">Back up now</button>
      <label class="sub" style="display:block;margin-top:10px">Also copy to (folder on the server, e.g. a USB drive)</label>
      <div style="display:flex;gap:8px"><input id="bcopy" value="${esc(b.copy_to || "")}" placeholder="/media/you/USB/stellai"><input id="bkeep" type="number" min="2" max="60" value="${b.keep}" style="width:80px" title="How many to keep"><button id="bsave">Save</button></div>
      <p class="sub">To restore: Linux: run stellai-restore.sh on the server. Windows: StellAI app → Restore a backup.</p>
      <div id="bbig"></div>
      <div class="list">${(b.backups || []).slice(0, 14).map(f => `<div class="row"><span class="t sub">${esc(f.name)}</span><span class="sub">${Math.round(f.size / 1e6)} MB</span></div>`).join("")}</div>`;
    loadBig();
    d.querySelector("#bnow").onclick = async e => { e.target.disabled = true; e.target.textContent = "Backing up…";
      try { await api("/backups", { method: "POST", json: {} }); } catch (err) { alertBox(err.message); } loadBackups(); };
    d.querySelector("#bsave").onclick = async () => {
      try { await api("/backups/config", { method: "POST", json: { copy_to: d.querySelector("#bcopy").value.trim(), keep: +d.querySelector("#bkeep").value || 14 } }); loadBackups(); }
      catch (err) { alertBox(err.message); } };
  }
  d.querySelector("#doc").onclick = async e => {
    e.target.disabled = true; d.querySelector("#docOut").innerHTML = `<p class="sub">Checking… (takes a few seconds)</p>`;
    try { const r = await api("/doctor"); const ic = { ok: [icon("check"), "var(--accent)"], warn: [icon("warn"), "var(--gold)"], fail: [icon("cross"), "var(--red)"] };
      d.querySelector("#docOut").innerHTML = (r.checks || []).map(c => { const [i, col] = ic[c.state] || ic.fail;
        return `<div class="check"><span class="ic" style="color:${col}">${i}</span><div><b>${esc(c.name)}</b>: ${esc(c.detail)}${c.fix && c.state !== "ok" ? `<div class="sub">→ ${esc(c.fix)}</div>` : ""}</div></div>`; }).join(""); }
    catch (err) { d.querySelector("#docOut").innerHTML = `<p class="err">${esc(err.message)}</p>`; }
    e.target.disabled = false;
  };
  // Real numbers for this server: reading, writing, waking, hearing and speaking, compared with the last run
  d.querySelector("#spd").onclick = async e => {
    e.target.disabled = true; d.querySelector("#docOut").innerHTML = `<p class="sub">Measuring… (up to a minute; ${esc(NAME())} can't chat meanwhile)</p>`;
    try { const r = await api("/speedtest", { method: "POST", json: {} });
      d.querySelector("#docOut").innerHTML = (r.results || []).map(x => {
        if (x.error) return `<div class="check"><span class="ic" style="color:var(--red)">${icon("cross")}</span><div><b>${esc(x.name)}</b>: ${esc(x.error)}</div></div>`;
        const up = x.unit.endsWith("/s"), ch = x.change_pct;
        const diff = ch ? ` <span style="color:${(ch > 0) === up ? "var(--accent)" : "var(--gold)"}">(${ch > 0 ? "+" : ""}${ch}% vs last time)</span>` : "";
        return `<div class="check"><span class="ic" style="color:var(--accent)">${icon("diamond")}</span><div><b>${esc(x.name)}</b>: ${x.value} ${esc(x.unit)}${diff}<div class="sub">${esc(x.detail || "")}</div></div></div>`; }).join("")
        + `<p class="sub">${esc(r.model || "")} · took ${r.took_s} s</p>`;
      const pm = await api("/stats/prompt").catch(() => null);      // 0.50: how big each request is
      if (pm && pm.replies) d.querySelector("#docOut").innerHTML += `<div class="check"><span class="ic" style="color:var(--accent)">${icon("diamond")}</span><div><b>${T("Request size")}</b>: ~${pm.avg_system + pm.avg_tools + pm.avg_history} tokens
        <div class="sub">${T("instructions")} ${pm.avg_system} · ${T("tools")} ${pm.avg_tools} (${pm.avg_tool_count}) · ${T("chat so far")} ${pm.avg_history} · ${pm.replies} ${T("replies")}</div></div></div>`; }
    catch (err) { d.querySelector("#docOut").innerHTML = `<p class="err">${esc(err.message)}</p>`; }
    e.target.disabled = false;
  };
  loadServer(); loadBackups();
}

// ---------------------------------------------------------------- photos
async function addPhotos(files) {
  for (const f of files) {
    if (!f.type.startsWith("image/")) continue;
    const img = await createImageBitmap(f); const scale = Math.min(1, 1280 / Math.max(img.width, img.height));
    const c = document.createElement("canvas"); c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    const blob = await new Promise(r => c.toBlob(r, "image/jpeg", 0.85));
    S.attachments.push({ id: hex16(), blob, dataUrl: c.toDataURL("image/jpeg", 0.85) });
  }
  renderAtts();
}
function renderAtts() {
  $("#atts").innerHTML = S.attachments.map((a, i) => `<div class="a"><img src="${a.dataUrl}"><button data-ra="${i}">${icon("close", "solo")}</button></div>`).join("");
  $("#atts").querySelectorAll("[data-ra]").forEach(b => b.onclick = () => { S.attachments.splice(+b.dataset.ra, 1); renderAtts(); });
}

// ---------------------------------------------------------------- wiring
function newChat(projectId = "") { if (S.busy) stop(); S.current = null; S.pendingProject = projectId; S.pendingMode = ""; S.context = null; S.error = null; S.editing = null; store.set("current", ""); renderSide(); renderBar(); renderMsgs(); $("#input").focus(); }
function openChat(id) { if (S.busy) stop(); S.current = id; S.context = null; S.error = null; S.editing = null; store.set("current", id); renderSide(); renderBar(); renderMsgs(); updateMeter(); $("#side").classList.remove("open"); refreshDocs(); loadRatings(id); }
function autosize() { const t = $("#input"); t.style.height = "auto"; t.style.height = Math.min(240, t.scrollHeight) + "px"; }
$("#newChat").onclick = () => newChat();
$("#newProject").onclick = () => openProject("new");
$("#openLibrary").onclick = () => openProject("library");
$("#openTasks").onclick = openTasks;
$("#openSettings").onclick = openSettings;
$("#openServer").onclick = openServer;
$("#openInbox").onclick = openInbox;
$("#privChip").onclick = async () => {
  const c = curConv(); if (!c) return; const on = !(S.privateChats && S.privateChats.has(c.id));
  try { await api(`/chats/${encodeURIComponent(c.id)}/private`, { method: "POST", json: { private: on } }); S.privateChats = S.privateChats || new Set();
    on ? S.privateChats.add(c.id) : S.privateChats.delete(c.id); renderBar(); notice(on ? "Private: nothing in this chat is learned from." : "No longer private."); }
  catch (e) { alertBox(e.message); } };
$("#search").addEventListener("input", onSearch);
$("#search").addEventListener("keydown", e => { if (e.key === "Escape") { $("#search").value = ""; onSearch(); } });
$("#searchResults").onclick = e => { const el = e.target.closest("[data-c]"); if (el) { $("#search").value = ""; onSearch(); openChat(el.dataset.c); } };
$("#modeChip").onclick = pickMode;
$("#projectChip").onclick = () => openProject(curProjectId());
$("#openMemory").onclick = () => openMemory();
// Memory: what Stella remembers about you, and facts she suggests from quiet chats (keep or drop them)
async function openMemory() {
  const d = dialog(`<h2>${icon("memory")}Memory</h2><p class="sub">${esc(NAME())} uses these facts in every conversation, on all your devices. A few minutes after a chat goes quiet she reads it and suggests facts to keep (only things you said).</p>
    <label class="sub">Learning from quiet chats</label>
    <select id="mm"><option value="review">Suggest, I review</option><option value="auto">Save by itself</option><option value="off">Off</option></select>
    <div id="ms"></div><h3 class="hud" style="margin-top:12px">Remembered</h3><div class="list" id="ml"><p class="sub">Loading…</p></div>
    <div style="display:flex;gap:8px;margin-top:8px"><input id="mn" placeholder="e.g. I use KiCad for PCB design"><button id="madd">Add</button></div>
    <div class="btns"><button id="close">Close</button></div>`);
  const draw = async () => {
    try {
      const [sg, mem] = await Promise.all([api("/memories/suggestions"), api("/memories")]);
      S.memories = mem.memories || [];
      d.querySelector("#mm").value = sg.mode || "review";
      const sug = sg.suggestions || [];
      d.querySelector("#ms").innerHTML = sug.length ? `<h3 class="hud" style="margin-top:12px;color:var(--accent)">Suggested from your chats (${sug.length})</h3><div class="list">` +
        sug.map(x => `<div class="row"><span class="t">${esc(x.text)}${x.replaces_text ? `<br><span class="sub">Replaces: ${esc(x.replaces_text)}</span>` : ""}</span><button data-keep="${x.id}">Keep</button><button class="ghost" data-drop="${x.id}">Drop</button></div>`).join("") + "</div>" : "";
      d.querySelector("#ml").innerHTML = S.memories.length ? S.memories.map(m => `<div class="row"><span class="t">${esc(m.text)}</span><button class="ghost" data-forget="${m.id}" title="Forget">${icon("close", "solo")}</button></div>`).join("") : `<p class="sub">Nothing yet.</p>`;
    } catch (e) { d.querySelector("#ml").innerHTML = `<p class="sub" style="color:var(--red)">${esc(e.message)}</p>`; }
  };
  draw();
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#mm").onchange = async e => { try { await api("/memories/settings", { method: "POST", json: { mode: e.target.value } }); } catch (er) { notice(er.message); } };
  d.querySelector("#madd").onclick = async () => { const t = d.querySelector("#mn").value.trim(); if (!t) return; d.querySelector("#mn").value = "";
    try { await api("/memories", { method: "POST", json: { text: t } }); } catch (e) { notice(e.message); } draw(); };
  d.onclick = async e => {
    const t = e.target.dataset || {};
    try {
      if (t.keep || t.drop) await api("/memories/suggestions/" + (t.keep || t.drop), { method: "POST", json: { accept: !!t.keep } });
      else if (t.forget) await api("/memories/" + t.forget, { method: "DELETE" });
      else return;
    } catch (er) { notice(er.message); }
    draw();
  };
}
$("#notesChip").onclick = () => S.current ? openNotes(S.current) : notice("Start a chat first.");
