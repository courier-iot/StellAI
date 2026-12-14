// ---------------------------------------------------------------- 0.43: security, personality training, off-site backups, problems
const whenAt = ms => ms ? new Date(ms).toLocaleString() : "never";

async function openSecurity() {
  let sec, dev, people;
  try { [sec, dev, people] = await Promise.all([api("/security"), api("/devices"), api("/people").catch(() => ({ profiles: [] }))]); }
  catch (e) { alertBox(e.message); return; }
  const who = [{ id: "owner", name: "Me (everything)" }, ...people.profiles.filter(p => p.role !== "owner").map(p => ({ id: p.id, name: `${p.name} (${p.label.toLowerCase()} — chatting only)` }))];
  const d = dialog(`<h2>${icon("lock")}Security and devices</h2>
    <h3 class="hud">Devices</h3><p class="sub">Give each phone, tablet or screen its own key, so a lost one can be turned off alone. A device tied to someone else (a kid's tablet) is always them: it only sees their chats and can't change settings. Sign-ins show up here too. The main key keeps working everywhere unless sign-in is required (People and voice ID).</p>
    <div class="list" id="devs"></div>
    <div class="row" style="gap:6px;margin-top:6px"><input id="dName" placeholder="Name, e.g. Kitchen screen"><select id="dWho" style="width:auto">${who.map(w => `<option value="${w.id}">${esc(w.name)}</option>`).join("")}</select><button id="dAdd">Add</button></div>
    <div class="sub" style="margin-top:6px">Shared screen (optional): voice ID may pick these people on it; anyone else is the person above.
      ${[{ id: "owner", name: "Me" }, ...people.profiles.filter(p => p.role !== "owner")].map(p => `<label style="display:inline-flex;gap:4px;align-items:center;margin-right:10px"><input type="checkbox" data-sh="${p.id}" style="width:auto">${esc(p.name)}</label>`).join("")}</div>
    <div id="dNew" class="sub" style="margin-top:8px"></div>
    <h3 class="hud" style="margin-top:14px">HTTPS over Tailscale</h3>
    <p class="sub">${sec.https.available ? (sec.https.on ? `On: <b>${esc(sec.https.url)}</b>. In the phone app, use that address (no port).` : `Off. Turning it on gives this server a real HTTPS address on your tailnet${sec.https.url ? ` (${esc(sec.https.url)})` : ""}.`) : esc(sec.https.note)}${sec.https.note && sec.https.available ? `<br>${esc(sec.https.note)}` : ""}</p>
    ${sec.https.available ? `<button class="ghost" id="https">${sec.https.on ? "Turn HTTPS off" : "Turn HTTPS on"}</button>` : ""}
    <h3 class="hud" style="margin-top:14px">Signed updates</h3>
    <p class="sub">${sec.release_key ? `Only releases signed with this key are installed: <code>${esc(sec.release_key.slice(0, 16))}…</code>` : "Updates are checked against GitHub's checksums but not signed. Make a release key: its secret goes into the repo's GitHub secrets (RELEASE_SIGNING_KEY, e.g. with AutoHub), and from then on this server only installs releases signed with it."}</p>
    <div class="btns" style="justify-content:flex-start">${sec.release_key ? `<button class="ghost" id="rkOff">Stop requiring signatures</button>` : `<button class="ghost" id="rkMake">Make a release key</button><button class="ghost" id="rkPin">Use an existing public key</button>`}</div>
    <div id="rkOut" class="sub"></div>
    <p class="sub" style="margin-top:10px">Stored passwords (email, MCP servers, sign-ins, voiceprints) are encrypted; the key is in <code>${esc(sec.secrets_dir)}</code>, outside the data folder.${sec.secrets_error ? ` <b style="color:var(--gold)">${esc(sec.secrets_error)}</b>` : ""}</p>
    <div class="btns"><button id="close">Close</button></div>`);
  const draw = list => { d.querySelector("#devs").innerHTML = list.length ? list.map(x => `<div class="row"><span class="t"><b>${esc(x.name)}</b> <span class="sub">${esc(x.person)}${x.kind === "session" ? " · " + T("signed in") : ""}${x.people && x.people.length ? " · " + T("shared screen") : ""} · last used ${esc(whenAt(x.last_used))}${x.last_ip ? " from " + esc(x.last_ip) : ""}</span></span><button class="ghost" data-rm="${x.id}">${icon("trash", "solo")}</button></div>`).join("") : `<p class="sub">No device keys yet.</p>`; };
  draw(dev.devices);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#dAdd").onclick = async () => {
    try {
      const shared = [...d.querySelectorAll("[data-sh]:checked")].map(x => x.dataset.sh);
      const r = await api("/devices", { method: "POST", json: { name: d.querySelector("#dName").value.trim(), profile: d.querySelector("#dWho").value, people: shared } });
      const link = `${location.origin}/${r.restricted ? "avatar" : "chat"}?key=${encodeURIComponent(r.key)}`;
      const pair = `stellai://pair?url=${encodeURIComponent(location.protocol + "//" + location.hostname + ":8080")}&key=${encodeURIComponent(r.key)}`;
      d.querySelector("#dNew").innerHTML = `Key for <b>${esc(r.name)}</b> (shown once): <code style="word-break:break-all">${esc(r.key)}</code><br>
        A screen or browser: open <a href="${esc(link)}" target="_blank" rel="noopener">${esc(link.replace(/key=.*/, "key=…"))}</a> on it.<br>
        A phone: Settings → Connection, paste the key (or open this link on the phone: <code style="word-break:break-all">${esc(pair)}</code>).`;
      d.querySelector("#dName").value = ""; draw((await api("/devices")).devices);
    } catch (e) { alertBox(e.message); }
  };
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return;
    try {
      if (b.dataset.rm) { if (!(await confirmBox("Turn this device's key off? It stops working at once."))) return; await api("/devices/" + b.dataset.rm, { method: "DELETE" }); draw((await api("/devices")).devices); }
      else if (b.id === "https") { b.disabled = true; await api("/security/https", { method: "POST", json: { on: !sec.https.on } }); d.remove(); openSecurity(); }
      else if (b.id === "rkMake") { if (!(await confirmBox("Make a release key? After this, this server only installs releases signed with it, so add the secret to GitHub before the next upload."))) return;
        const r = await api("/security/release-key", { method: "POST", json: { make: true } });
        d.querySelector("#rkOut").innerHTML = `<b>Secret (shown once):</b> <code style="word-break:break-all">${esc(r.secret)}</code><br>Public key: <code>${esc(r.public)}</code><br>${esc(r.how)}`; }
      else if (b.id === "rkPin") { const v = prompt("The release key's public half (44 characters):"); if (!v) return; await api("/security/release-key", { method: "POST", json: { public: v.trim() } }); d.remove(); openSecurity(); }
      else if (b.id === "rkOff") { if (!(await confirmBox("Install unsigned releases again?"))) return; await api("/security/release-key", { method: "POST", json: { remove: true } }); d.remove(); openSecurity(); }
    } catch (er) { alertBox(er.message); } };
}

async function openTraining() {
  let t, mc;
  try { [t, mc] = await Promise.all([api("/training"), api("/server/model-check")]); } catch (e) { alertBox(e.message); return; }
  const job = t.job, running = job && !job.finished;
  const d = dialog(`<h2>${icon("sparkle")}Personality training</h2>
    <p class="sub">Replies you gave a thumbs up, and her answers after you corrected her, teach her your way of working. A small adapter is trained on this server's graphics card and kept only if her test set says it helps. Private chats and chats with other people are never used.</p>
    <p><b>${t.examples}</b> example(s) so far <span class="sub">(at least ${t.minimum}; ${t.recommended}+ is better)</span> · test set: <b>${mc.cases}</b> case(s)</p>
    ${t.adapter.active ? `<p class="sub">Her trained personality is on (${esc(t.adapter.file)}). <button class="ghost" id="off">Turn it off</button></p>` : ""}
    <p class="sub">${icon("sparkle", "solo")}<button class="ghost" id="packs">Packs</button> everything she wears, each with its own strength · <button class="ghost" id="chara">Character graft</button> who she is, in the model itself</p>
    ${t.can_train ? "" : `<p class="sub" style="color:var(--gold)">${icon("warn")}${esc(t.why_not)}</p>`}
    ${inp("tBase", "Her model on Hugging Face (the original, not the GGUF)", t.base, t.base_guess || "Qwen/Qwen3-8B")}
    <p class="sub">Running now: ${esc(t.model_file || "unknown")}${t.base_guess && !t.base ? ` — probably <b>${esc(t.base_guess)}</b>` : ""}</p>
    ${t.plan && t.plan.cards.length ? `<p class="sub">${t.plan.ok ? icon("check", "solo") : icon("warn", "solo")} This server ${esc(t.plan.text)}.</p>
      <p class="sub">${t.plan.cards.map(c => `GPU ${c.index}: ${esc(c.name)}, ${Math.round(c.total_mb / 1024)} GB — trains models up to about ${c.max_b}B${c.cap && c.cap < 8 ? " (float16)" : ""}`).join("<br>")}</p>` : ""}
    <div class="row" style="gap:8px"><label class="sub">Passes <select id="tEp" style="width:auto">${[1, 2, 3].map(n => `<option ${t.epochs === n ? "selected" : ""}>${n}</option>`).join("")}</select></label>
      <label class="sub">Strength <select id="tRank" style="width:auto">${[[8, "light"], [16, "normal"], [32, "strong"]].map(([n, l]) => `<option value="${n}" ${t.rank === n ? "selected" : ""}>${l}</option>`).join("")}</select></label></div>
    ${chk("tAll", "Also learn from every reply in your chats you didn't mark bad", t.include_all)}
    ${chk("tPairs", `Also learn her tone from your corrections (${t.pairs || 0} tone pair(s))`, t.tone_pairs)}
    <label class="sub">Trainer <select id="tEng" style="width:auto"><option value="standard" ${t.engine !== "fast" ? "selected" : ""}>Standard</option><option value="fast" ${t.engine === "fast" ? "selected" : ""}>Faster (Unsloth)${t.fast_installed ? "" : " — install it first"}</option></select></label>
    <div id="tJob" class="sub" style="margin-top:10px">${job ? `${running ? "Now" : "Last run"}: ${esc(job.text)}${job.progress != null && running ? ` (${Math.round(job.progress * 100)}%)` : ""}` : ""}</div>
    ${mc.job ? `<p class="sub">Last model switch: ${esc(mc.job.text)}</p>` : ""}
    <p class="sub">Take this set elsewhere: <button class="ghost" id="expS">For Starseed (.txt)</button> <button class="ghost" id="expC">Chat format (.jsonl)</button> <button class="ghost" id="expP">Tone pairs (.jsonl)</button></p>
    ${job && job.kind === "selftest" && job.checks ? `<div class="list">${job.checks.map(c => `<div class="row"><span>${c.ok ? icon("check") : c.ok === null ? icon("dot") : icon("cross")}</span><span class="t"><b>${esc(c.check)}</b> <span class="sub">${esc(c.detail || "")}${c.peak_mb ? ` · ${c.peak_mb} MB` : ""}</span></span></div>`).join("")}</div>` : ""}
    <div class="btns"><button id="peek">See examples</button><button id="stest" ${t.installed && !running ? "" : "disabled"} title="Every step training uses, on a tiny model, on this card: a minute or two">Test the trainer</button><button id="close">Close</button>${running ? `<button id="cancel">Stop training</button>` : `<button class="primary" id="go" ${t.can_train && t.installed ? "" : "disabled"}>Save and train</button>`}</div>
    ${t.installed ? "" : `<p class="sub">Install the trainer first: Settings → Setup checklist → Personality trainer (about 5 GB).</p>`}
    ${t.engine === "fast" && !t.fast_installed ? `<p class="sub">The faster trainer installs from Settings → Setup checklist → Faster personality trainer (Unsloth, about 6 GB). Until then the standard one is used.</p>` : ""}`);
  const save = () => api("/training", { method: "POST", json: { base: d.querySelector("#tBase").value.trim(), epochs: +d.querySelector("#tEp").value, rank: +d.querySelector("#tRank").value, include_all: d.querySelector("#tAll").checked, tone_pairs: d.querySelector("#tPairs").checked, engine: d.querySelector("#tEng").value } });
  d.querySelector("#close").onclick = async () => { try { await save(); } catch {} d.remove(); };
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return;
    try {
      if (b.id === "go") { await save(); if (!(await confirmBox("Train now? Her model pauses while the graphics card trains (minutes to an hour); she's back as soon as it's done."))) return; await api("/training/start", { method: "POST", json: {} }); d.remove(); notice("Training started; you'll get an alert when it's checked."); }
      else if (b.id === "cancel") { await api("/training/cancel", { method: "POST", json: {} }); d.remove(); }
      else if (b.id === "stest") { await api("/training/selftest", { method: "POST", json: {} }); d.remove(); notice("Testing the trainer: about a minute. Open Personality training again to see each check."); }
      else if (b.id === "packs") { d.remove(); openPacks(); }
      else if (b.id === "chara") { d.remove(); openCharacter(); }
      else if (b.id === "off") { await api("/training/off", { method: "POST", json: {} }); d.remove(); notice("Her trained personality is off; her model is reloading."); }
      else if (b.id === "expS" || b.id === "expC" || b.id === "expP") { const r = await fetch("/training/export?format=" + ({ expS: "starseed", expC: "chat", expP: "pairs" })[b.id], { headers: { Authorization: "Bearer " + KEY } });
        if (!r.ok) { let msg = "HTTP " + r.status; try { msg = (await r.json()).error || msg; } catch {} throw new Error(msg); }
        const name = ((r.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/) || [])[1] || "stella-export.txt";
        const url = URL.createObjectURL(await r.blob()), a = Object.assign(document.createElement("a"), { href: url, download: name });
        document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 5000);
        notice(`Saved ${name} (${r.headers.get("X-Examples") || 0} example(s)).`); }
      else if (b.id === "peek") { const r = await api("/training/examples");
        dialog(`<h2>What she'd learn from (${r.total})</h2>${r.examples.map(x => `<div class="row" style="display:block"><p class="sub">${esc(x.messages.filter(m => m.role === "user").slice(-1)[0]?.content.slice(0, 200) || "")}</p><p>${esc(x.messages.slice(-1)[0].content.slice(0, 400))}</p></div>`).join("") || "<p class='sub'>Nothing yet.</p>"}<div class="btns"><button onclick="this.closest('.overlay').remove()">Close</button></div>`); }
    } catch (er) { alertBox(er.message); } };
}

// ---- Packs and the character graft (0.62) ----
async function openPacks() {
  let p; try { p = await api("/packs"); } catch (e) { alertBox(e.message); return; }
  const row = k => `<div class="row" style="display:block" data-id="${k.id}">
      <label><input type="checkbox" class="pkOn" ${k.on ? "checked" : ""} ${k.fits ? "" : "disabled"}> <b>${esc(k.name)}</b></label>
      <span class="sub"> · ${esc(k.kind_label)} · ${k.size_mb} MB${k.packed ? ` (compressed to ${Math.round(k.packed * 100)}%)` : ""}${k.fits ? "" : ` · made for ${esc(k.model)}, not the model running now`}${k.missing ? " · its file is missing" : ""}</span>
      <div class="row" style="gap:8px"><span class="sub">Strength</span><input type="range" class="pkDose" min="0" max="${p.max_dose}" step="0.05" value="${k.dose}" ${k.fits ? "" : "disabled"} style="flex:1"><b class="pkVal">${k.dose}</b>
      <button class="ghost pkDel">Delete</button></div>
      ${k.note ? `<p class="sub">${esc(k.note)}</p>` : ""}</div>`;
  const d = dialog(`<h2>${icon("sparkle")}Her packs</h2>
    <p class="sub">Each pack is a small file of changes on top of her model: her trained personality, her character graft, or a skill from someone else's fine-tune. Strength 1 is as trained, 0 is off; changing it doesn't restart her. A pack only fits the model it was made for (now: ${esc(p.model_file || "unknown")}).</p>
    ${p.packs.length ? p.packs.map(row).join("") : `<p class="sub">No packs yet. Train her personality, graft her character, or import one.</p>`}
    <div class="btns"><button id="imp">Import from a fine-tune…</button><button id="chara">Character graft…</button><button class="primary" id="close">Close</button></div>`);
  const send = async (el, json) => { const id = el.closest("[data-id]").dataset.id;
    try { const r = await api("/packs/" + id, { method: "POST", json }); if (!r.live) notice("Her model is reloading with the change."); } catch (e) { alertBox(e.message); } };
  d.querySelectorAll(".pkDose").forEach(el => { el.oninput = () => { el.parentElement.querySelector(".pkVal").textContent = el.value; };
    el.onchange = () => send(el, { dose: +el.value }); });
  d.querySelectorAll(".pkOn").forEach(el => { el.onchange = () => send(el, { on: el.checked }); });
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return;
    if (b.id === "close") d.remove();
    else if (b.id === "imp") { d.remove(); openImportPack(); }
    else if (b.id === "chara") { d.remove(); openCharacter(); }
    else if (b.classList.contains("pkDel")) { if (!(await confirmBox("Delete this pack? Its file goes too."))) return;
      try { await api("/packs/" + b.closest("[data-id]").dataset.id, { method: "DELETE" }); d.remove(); openPacks(); } catch (er) { alertBox(er.message); } } };
}

async function openCharacter() {
  let c; try { c = await api("/character"); } catch (e) { alertBox(e.message); return; }
  const job = c.job, running = job && !job.finished;
  const d = dialog(`<h2>${icon("sparkle")}Her character graft</h2>
    <p class="sub">Who she is goes into the model itself. Her own model writes stories, notes and answers from the sheet below; two packs are trained on the <b>Base</b> version of her model (before chat training) and added onto the one she runs, so she keeps everything chat training taught her. Then her test set picks the strongest setting that doesn't make her worse at anything. About an hour or two on a 16 GB card.</p>
    <label class="sub">Her character sheet: who she is, what she cares about, how she talks</label>
    <textarea id="cSheet" rows="8" style="width:100%">${esc(c.sheet)}</textarea>
    ${inp("cBase", "The Base model on Hugging Face (same family and size as hers)", c.graft_base, c.graft_base_guess || "Qwen/Qwen3-8B-Base")}
    <p class="sub">She runs: ${esc(c.instruct || "not set yet")}${c.graft_base_guess && !c.graft_base ? ` — Base is probably <b>${esc(c.graft_base_guess)}</b>` : ""}</p>
    <div class="row" style="gap:8px"><label class="sub">Documents <select id="cDocs" style="width:auto">${[80, 150, 300].map(n => `<option ${c.docs === n ? "selected" : ""}>${n}</option>`).join("")}</select></label>
      <label class="sub">Answers <select id="cChats" style="width:auto">${[100, 200, 400].map(n => `<option ${c.chats === n ? "selected" : ""}>${n}</option>`).join("")}</select></label></div>
    ${chk("cSweep", "Pick the strength with her test set (recommended)", c.sweep)}
    ${c.can_graft ? "" : `<p class="sub" style="color:var(--gold)">${icon("warn")}${esc(c.why_not)}</p>`}
    <div class="sub">${job ? `${running ? "Now" : "Last run"}: ${esc(job.text)}${job.progress != null && running ? ` (${Math.round(job.progress * 100)}%)` : ""}` : ""}</div>
    ${job && job.samples && job.samples.length ? `<p class="sub">How she sounds now:</p>${job.samples.map(x => `<p class="sub"><b>${esc(x.q)}</b><br>${esc(x.a)}</p>`).join("")}` : ""}
    <div class="btns"><button id="packs">Packs</button><button id="close">Close</button>${running ? `<button id="cancel">Stop</button>` : `<button class="primary" id="go" ${c.can_graft ? "" : "disabled"}>Save and graft</button>`}</div>`);
  const save = () => api("/character", { method: "POST", json: { sheet: d.querySelector("#cSheet").value, graft_base: d.querySelector("#cBase").value.trim(), docs: +d.querySelector("#cDocs").value, chats: +d.querySelector("#cChats").value, sweep: d.querySelector("#cSweep").checked } });
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return;
    try {
      if (b.id === "close") { try { await save(); } catch {} d.remove(); }
      else if (b.id === "packs") { try { await save(); } catch {} d.remove(); openPacks(); }
      else if (b.id === "cancel") { await api("/training/cancel", { method: "POST", json: {} }); d.remove(); }
      else if (b.id === "go") { await save(); if (!(await confirmBox("Graft her character now? She writes the material first (she keeps answering), then her model may pause while the card trains."))) return;
        await api("/character/graft", { method: "POST", json: {} }); d.remove(); notice("The character graft started; you'll get an alert when it's done."); }
    } catch (er) { alertBox(er.message); } };
}

async function openImportPack() {
  let t; try { t = await api("/training"); } catch (e) { alertBox(e.message); return; }
  const d = dialog(`<h2>${icon("diamond")}A pack from a fine-tune</h2>
    <p class="sub">Someone fine-tuned the same model she runs and shared it on Hugging Face? MergeKit works out what they changed and makes it a pack she can wear, at any strength. It starts switched off at half strength so you can try it. Both models download once; it runs on the processor.</p>
    ${inp("iModel", "The fine-tune on Hugging Face", "", "someone/Qwen3-8B-something")}
    ${inp("iBase", "The model it was made from (should be hers)", t.base || "", "Qwen/Qwen3-8B")}
    <label class="sub">Detail <select id="iRank" style="width:auto">${[[16, "small"], [32, "normal"], [64, "detailed"]].map(([n, l]) => `<option value="${n}" ${n === 32 ? "selected" : ""}>${l}</option>`).join("")}</select></label>
    <p class="sub">Needs MergeKit: Settings → Setup checklist → MergeKit (about 3 GB).</p>
    <div class="btns"><button id="close">Close</button><button class="primary" id="go">Import</button></div>`);
  d.onclick = async e => { const b = e.target.closest("button"); if (!b) return;
    if (b.id === "close") return d.remove();
    if (b.id === "go") try { const j = await api("/packs/import", { method: "POST", json: { model: d.querySelector("#iModel").value.trim(), base: d.querySelector("#iBase").value.trim(), rank: +d.querySelector("#iRank").value } });
      d.remove(); notice("Importing" + (j.warning ? ": careful, " + j.warning : "; you'll get an alert when the pack is ready.")); } catch (er) { alertBox(er.message); } };
}

async function openData() {
  let o, rc, mg;
  try { [o, rc, mg] = await Promise.all([api("/backups/offsite"), api("/backups/restore-check"), api("/migrations")]); } catch (e) { alertBox(e.message); return; }
  const d = dialog(`<h2>${icon("clock")}Backups off-site</h2>
    <p class="sub">After each nightly backup, an encrypted copy goes somewhere else: a folder (a NAS or USB drive mounted on this computer) or another StellAI server on your tailnet. Only the passphrase opens it (<code>tools/decrypt_backup.py</code> on any computer), so keep it somewhere safe.</p>
    ${o.crypto ? "" : `<p class="sub" style="color:var(--gold)">${icon("warn")}Needs the encryption library: Settings → Setup checklist → Encryption library.</p>`}
    <select id="oKind"><option value="" ${!o.kind ? "selected" : ""}>Off</option><option value="folder" ${o.kind === "folder" ? "selected" : ""}>A folder on this computer</option><option value="server" ${o.kind === "server" ? "selected" : ""}>Another StellAI server</option></select>
    ${inp("oFolder", "Folder", o.folder, "/mnt/nas/stellai")}
    ${inp("oServer", "Other server's address", o.server, "http://100.101.1.2:8092")}${inp("oKey", "Its API key (or a device key made there)", "", o.server_key_set ? "•••••••• (leave empty to keep)" : "", "password")}
    ${inp("oPass", "Passphrase (12+ characters; a few words)", "", o.passphrase_set ? "•••••••• (leave empty to keep)" : "", "password")}
    <p class="sub">Last copy: ${o.last_name ? esc(o.last_name) + " · " + esc(whenAt(o.last_at)) : "none yet"}${o.error ? ` · <b style="color:var(--gold)">${esc(o.error)}</b>` : ""}</p>
    <h3 class="hud" style="margin-top:14px">Restore test</h3>
    <p class="sub">Once a week the newest backup is restored into a scratch folder and checked. Last: ${rc.at ? `${rc.ok ? icon("check", "solo") : icon("cross", "solo")} ${esc(rc.backup)} — ${esc(rc.detail)} (${esc(whenAt(rc.at))})` : "not yet"}</p>
    <p class="sub">Database: step ${mg.version} of ${mg.latest}.</p>
    <div class="btns"><button id="test">Restore test now</button><button id="now">Copy now</button><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  const v = id => d.querySelector(id).value.trim();
  const save = () => api("/backups/offsite", { method: "POST", json: { kind: v("#oKind"), folder: v("#oFolder"), server: v("#oServer"), ...(v("#oKey") ? { server_key: v("#oKey") } : {}), ...(v("#oPass") ? { passphrase: v("#oPass") } : {}) } });
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#save").onclick = async () => { try { await save(); d.remove(); notice("Saved."); } catch (e) { alertBox(e.message); } };
  d.querySelector("#now").onclick = async e => { try { await save(); e.target.textContent = "Copying…"; await api("/backups/offsite/now", { method: "POST", json: {} }); d.remove(); notice("Off-site copy done."); } catch (er) { alertBox(er.message); e.target.textContent = "Copy now"; } };
  d.querySelector("#test").onclick = async e => { e.target.textContent = "Restoring…"; try { const r = await api("/backups/restore-check", { method: "POST", json: {} }); d.remove(); alertBox(r.ok ? `Restored fine: ${r.detail}.` : `It didn't restore: ${r.detail}`); } catch (er) { alertBox(er.message); } };
}

async function openProblems() {
  let p, o;
  try { [p, o] = await Promise.all([api("/problems?days=30"), api("/outdated")]); } catch (e) { alertBox(e.message); return; }
  const days = Object.entries(p.by_day).sort().slice(-30), max = Math.max(1, ...days.map(x => x[1]));
  const d = dialog(`<h2>${icon("warn")}Problems</h2>
    <p class="sub">What went wrong in the last 30 days: phone app crashes, tools that failed, health-check warnings, backups. ${p.problems.length ? "" : "Nothing so far."}</p>
    ${days.length ? `<div style="display:flex;gap:2px;align-items:flex-end;height:40px;margin:6px 0">${days.map(([day, n]) => `<div title="${day}: ${n}" style="flex:1;background:var(--accent);opacity:.7;height:${Math.max(4, n / max * 40)}px"></div>`).join("")}</div>` : ""}
    <div class="list" style="max-height:320px;overflow:auto">${p.problems.map(x => `<div class="row" style="display:block"><b>${esc(x.title)}</b>${x.count > 1 ? ` <span class="sub">×${x.count}</span>` : ""} <span class="sub">${esc(x.source)} · ${esc(whenAt(x.at))}</span>${x.id ? ` <button class="ghost" data-clear="${x.id}">Clear</button>` : ""}<div class="sub" style="white-space:pre-wrap;max-height:80px;overflow:auto">${esc((x.detail || "").slice(0, 600))}</div></div>`).join("")}</div>
    <h3 class="hud" style="margin-top:14px">What's outdated</h3>
    <p class="sub">${o.at ? `Checked ${esc(whenAt(o.at))}.` : "Not checked yet (it runs once a month)."}</p>
    <div class="list">${(o.items || []).map(i => `<div class="row" style="display:block">${i.behind ? icon("warn", "solo") : icon("check", "solo")} <b>${esc(i.name)}</b> <span class="sub">${esc(i.have || "")}${i.latest ? " → " + esc(i.latest) : ""}</span><div class="sub">${esc(i.note)}</div></div>`).join("")}${(o.errors || []).map(e => `<div class="sub">${esc(e)}</div>`).join("")}</div>
    <div class="btns"><button id="check">Check what's outdated now</button><button id="report">Ask ${esc(NAME())} about these</button><button id="close">Close</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#check").onclick = async e => { e.target.textContent = "Checking…"; try { await api("/outdated/check", { method: "POST", json: {} }); d.remove(); openProblems(); } catch (er) { alertBox(er.message); } };
  d.querySelector("#report").onclick = () => { d.remove(); const text = "Here are the recent problems on my StellAI server. What's the likely cause of each, and what should I do?\n\n" +
    p.problems.slice(0, 15).map(x => `- ${x.title} (${x.source}, ×${x.count}): ${(x.detail || "").slice(0, 300)}`).join("\n");
    newChat(); $("#input").value = text; $("#input").focus(); };
  d.onclick = async e => { const b = e.target.closest("button[data-clear]"); if (!b) return; await api(`/problems/${b.dataset.clear}/clear`, { method: "POST", json: {} }); b.closest(".row").remove(); };
}

