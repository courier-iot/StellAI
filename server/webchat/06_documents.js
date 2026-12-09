// ---------------------------------------------------------------- documents beside the chat
// Long code and chapters live here, not in the chat: Stella edits them a section at a time and the chat keeps a
// one-line reference. Every change is a version; you can edit too (the server refuses if Stella changed it meanwhile).
const D = { list: [], cur: null, doc: null, editing: false, conv: null };
async function refreshDocs(focus, show) {
  const conv = S.current; if (!conv) { D.list = []; D.doc = null; drawDocs(); return; }
  try { D.list = (await api(`/chats/${encodeURIComponent(conv)}/docs`)).docs || []; } catch { D.list = []; }
  if (conv !== D.conv) { D.conv = conv; D.cur = null; D.editing = false; if (!focus) document.body.classList.remove("docs"); }
  if (focus) D.cur = focus; if (!D.list.some(d => d.id === D.cur)) D.cur = D.list.length ? D.list[D.list.length - 1].id : null;
  if (show && D.cur) document.body.classList.add("docs");
  if (D.cur && !D.editing) { try { D.doc = await api(`/docs/${D.cur}`); } catch { D.doc = null; } } else if (!D.cur) D.doc = null;
  drawDocs();
}
function openDocs(id) { document.body.classList.add("docs"); D.editing = false; refreshDocs(id); }
function drawDocs() {
  $("#docsChip").innerHTML = icon("doc", D.list.length ? "" : "solo") + (D.list.length || "");
  $("#docSel").innerHTML = D.list.map(d => `<option value="${d.id}" ${d.id === D.cur ? "selected" : ""}>${esc(d.title)} · v${d.version}</option>`).join("") || `<option>No documents</option>`;
  const d = D.doc;
  if (!d) { $("#docBody").innerHTML = `<p class="sub">No documents in this chat yet. Ask ${esc(NAME())} to write something long (“draft chapter 1 in a document”) or press ＋.</p>`;
    $("#docOutline").innerHTML = ""; $("#docInfo").textContent = ""; $("#docVer").innerHTML = ""; return; }
  $("#docInfo").textContent = `v${d.version} · ${d.text.split("\n").length} lines${d.language ? " · " + d.language : ""}`;
  $("#docVer").innerHTML = `<option value="">Versions…</option>` + d.versions.map(v => `<option value="${v.version}">v${v.version} · ${v.by === "user" ? "you" : esc(NAME())}${v.note ? " · " + esc(v.note) : ""}</option>`).join("");
  $("#docEdit").textContent = D.editing ? "Save" : "Edit";
  if (D.editing) { $("#docOutline").innerHTML = ""; $("#docBody").innerHTML = `<textarea id="docText"></textarea>`; $("#docText").value = d.text; $("#docText").focus(); return; }
  const heads = d.kind === "code" ? [] : d.text.split("\n").map((l, i) => [l.match(/^(#{1,3})\s+(.+)/), i]).filter(x => x[0]);
  $("#docOutline").innerHTML = heads.slice(0, 40).map(([m, i]) => `<button class="ghost" data-h="${i}">${esc(m[2])}</button>`).join("");
  $("#docBody").innerHTML = d.kind === "code" ? `<pre class="code"><code>${esc(d.text)}</code></pre>` : `<div class="md">${md(d.text)}</div>`;
}
$("#docsChip").onclick = () => { if (!S.current) return notice("Start a chat first."); document.body.classList.toggle("docs"); refreshDocs(); };
$("#docClose").onclick = () => { document.body.classList.remove("docs"); D.editing = false; };
$("#docSel").onchange = e => { D.editing = false; refreshDocs(e.target.value); };
$("#docOutline").onclick = e => { const h = e.target.dataset.h; if (h == null || !D.doc) return;
  const title = D.doc.text.split("\n")[+h].replace(/^#+\s+/, "").trim();
  const el = [...$("#docBody").querySelectorAll("h1,h2,h3,h4")].find(x => x.textContent.trim() === title); if (el) el.scrollIntoView({ block: "start" }); };
$("#docCopy").onclick = () => D.doc && navigator.clipboard.writeText(D.editing ? $("#docText").value : D.doc.text);
$("#docDl").onclick = () => { if (!D.doc) return; const ext = { python: "py", kotlin: "kt", javascript: "js", typescript: "ts", cpp: "cpp", c: "c", java: "java", rust: "rs", go: "go", bash: "sh", html: "html", css: "css", json: "json", yaml: "yaml" }[D.doc.language] || (D.doc.kind === "code" ? "txt" : "md");
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([D.doc.text], { type: "text/plain" }));
  a.download = /\.[a-z0-9]{1,5}$/i.test(D.doc.title) ? D.doc.title : D.doc.title.replace(/[^\w .-]+/g, "_") + "." + ext; a.click(); URL.revokeObjectURL(a.href); };
$("#docEdit").onclick = async () => {
  if (!D.doc) return;
  if (!D.editing) { D.editing = true; drawDocs(); return; }
  try { D.doc = await api(`/docs/${D.doc.id}`, { method: "POST", json: { text: $("#docText").value, base_version: D.doc.version } }); D.editing = false; refreshDocs(D.doc.id); }
  catch (e) { notice(/changed meanwhile/.test(e.message) ? `${NAME()} changed this document while you were editing. Copy your text, reopen it and add your change again.` : "Couldn't save: " + e.message); }
};
$("#docVer").onchange = async e => { const v = e.target.value; if (!v || !D.doc) return;
  if (!confirm(`Go back to version ${v}? The current text stays in the version list.`)) { e.target.value = ""; return; }
  try { D.doc = await api(`/docs/${D.doc.id}`, { method: "POST", json: { revert: +v } }); D.editing = false; refreshDocs(D.doc.id); } catch (err) { notice("Couldn't go back: " + err.message); } };
$("#docNew").onclick = async () => { if (!S.current) return notice("Start a chat first."); const t = prompt("Document title (end it in .py, .kt, … for code):"); if (!t) return;
  const ext = (t.match(/\.([a-z0-9]{1,5})$/i) || [])[1] || ""; const lang = { py: "python", kt: "kotlin", js: "javascript", ts: "typescript", cpp: "cpp", c: "c", h: "c", java: "java", rs: "rust", go: "go", sh: "bash", ino: "cpp" }[ext.toLowerCase()] || "";
  try { const d = await api(`/chats/${encodeURIComponent(S.current)}/docs`, { method: "POST", json: { title: t, text: "", language: lang } }); D.editing = true; await refreshDocs(d.id, true); D.doc = d; drawDocs(); } catch (e) { notice("Couldn't create it: " + e.message); } };
// Pinned notes: facts for one chat (goals, decisions, names, story facts), always included, never summarized away
async function openNotes(convId) {
  const d = dialog(`<h2>${icon("pin")}Pinned notes</h2><p class="sub">${esc(NAME())} always keeps these in mind in this chat, however long it gets. She pins decisions, names and facts herself; add your own or remove ones that changed.</p>
    <div class="list" id="nl"><p class="sub">Loading…</p></div>
    <textarea id="nt" rows="2" placeholder="Pin a fact for this chat"></textarea>
    <div class="btns"><button id="close">Close</button><button class="primary" id="pin">Pin</button></div>`);
  const draw = notes => { d.querySelector("#nl").innerHTML = notes.length ? notes.map(n => `<div class="row"><span class="t">${n.source === "stella" ? icon("sparkle") : "• "}${esc(n.text)}</span><button class="ghost" data-un="${esc(n.id)}" title="Unpin">${icon("close", "solo")}</button></div>`).join("") : `<p class="sub">Nothing pinned yet.</p>`; };
  const run = async p => { try { draw((await p).notes || []); } catch (e) { d.querySelector("#nl").innerHTML = `<p class="sub" style="color:var(--red)">${esc(e.message)}</p>`; } };
  run(api(`/chats/${encodeURIComponent(convId)}/notes`));
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#pin").onclick = () => { const t = d.querySelector("#nt").value.trim(); if (!t) return; d.querySelector("#nt").value = "";
    run(api(`/chats/${encodeURIComponent(convId)}/notes`, { method: "POST", json: { text: t } })); };
  d.querySelector("#nl").onclick = e => { const id = e.target.dataset && e.target.dataset.un;
    if (id) run(api(`/chats/${encodeURIComponent(convId)}/notes/${encodeURIComponent(id)}`, { method: "DELETE" })); };
}
$("#meter").onclick = () => {
  const i = S.context; if (!i) return;
  const d = dialog(`<h2>${esc(NAME())}'s memory for this chat</h2><p>${i.used} of ${i.limit} tokens used (${Math.round(Math.min(1, i.used / i.limit) * 100)}%).</p>
    <p class="sub">Long chats don't fill up: while ${esc(NAME())} is idle, the server folds the oldest part of the chat into a summary (from about 60% full), and the newest part stays word for word. She can look up the exact earlier words when she needs them, and pinned notes are never summarized. Every message stays here and on your other devices.</p>
    <div class="btns"><button id="close">Close</button><button id="cont" ${S.busy ? "disabled" : ""}>Continue in a new chat</button><button class="primary" id="ref" ${S.busy ? "disabled" : ""}>Refresh now</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#cont").onclick = async () => { d.remove(); S.busy = true; S.status = "Carrying this chat over…"; renderBar();
    try { const r = await api(`/chats/${encodeURIComponent(S.current)}/continue`, { method: "POST", json: {} });
      await sync(); S.current = r.conversation_id; store.set("current", S.current); renderSide(); renderMsgs(); updateMeter();
    } catch (e) { notice("Couldn't continue in a new chat: " + e.message); }
    S.busy = false; S.status = ""; renderBar(); };
  d.querySelector("#ref").onclick = async () => { d.remove(); S.busy = true; S.status = "Refreshing context…"; renderBar();
    try { if (!(await compact(S.current, 0))) notice("Nothing new to summarize yet."); } catch (e) { notice("Couldn't refresh: " + e.message); }
    S.busy = false; S.status = ""; renderMsgs(); renderBar(); sync().then(updateMeter); };
};
$("#send").onclick = send;
$("#attach").onclick = () => $("#file").click();
$("#file").onchange = () => { addPhotos([...$("#file").files]); $("#file").value = ""; };
$("#notice").onclick = () => { $("#notice").style.display = "none"; };
$("#input").addEventListener("input", autosize);
$("#input").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
$("#input").addEventListener("paste", e => { const files = [...(e.clipboardData || {}).files || []].filter(f => f.type.startsWith("image/")); if (files.length) { e.preventDefault(); addPhotos(files); } });
$("#menuBtn").onclick = () => $("#side").classList.toggle("open");
if (matchMedia("(max-width:760px)").matches) $("#menuBtn").style.display = "";
$("#projects").onclick = e => { const el = e.target.closest("[data-p]"); if (el) openProject(el.dataset.p); };
$("#chats").onclick = e => {
  const del = e.target.closest("[data-del]");
  if (del) { const c = S.convs.get(del.dataset.del); if (c && confirm(`Delete “${c.title}” on all your devices?`)) {
    saveConv({ ...c, deleted: true, updated_at: nextTs() }); S.msgs.delete(c.id); if (S.current === c.id) newChat(); renderSide(); sync(); } return; }
  const el = e.target.closest("[data-c]"); if (el) openChat(el.dataset.c);
};
$("#wrap").onchange = e => {
  const t = e.target; if (!t.dataset || !t.dataset.redo || !t.value || !S.current) return;
  if (t.value.startsWith("pin:")) { const id = t.value.slice(4); saveConv({ ...curConv(), mode: id === "general" ? "" : id, updated_at: nextTs() }); sync().then(updateMeter); renderBar(); renderMsgs(); return; }
  S.forced.set(S.current, t.value); retry();
};
// Thumbs up/down on her replies: a thumbs-down (with what was wrong) becomes a test case and a lesson
async function loadRatings(conv) {
  if (!conv) return;
  try { const r = (await api(`/chats/${encodeURIComponent(conv)}/ratings`)).ratings || {}; for (const [k, v] of Object.entries(r)) RATINGS.set(k, v); if (conv === S.current) renderMsgs(false); } catch {}
}
async function rateMsg(mid, rating) {
  const now = RATINGS.get(mid) || 0; if (now === rating) rating = 0;
  let note = "";
  if (rating < 0) {
    note = await new Promise(res => {
      const d = dialog(`<h2>${icon("down")}What was wrong?</h2><p class="sub">Optional, but it's how ${esc(NAME())} learns: it becomes a lesson she reads next time, and a test her answers must pass.</p>
        <textarea id="rn" rows="3" placeholder="e.g. M3 clearance holes are 3.2 mm, not 3 mm"></textarea>
        <div class="btns"><button id="skip">Skip</button><button class="primary" id="ok">Save</button></div>`, () => res(""));
      d.querySelector("#rn").focus();
      d.querySelector("#skip").onclick = () => { d.remove(); res(""); };
      d.querySelector("#ok").onclick = () => { const v = d.querySelector("#rn").value.trim(); d.remove(); res(v); };
    });
  }
  try { await api(`/messages/${encodeURIComponent(mid)}/rate`, { method: "POST", json: { rating, note } }); RATINGS.set(mid, rating); renderMsgs(false);
    notice(rating > 0 ? "Kept as a good answer in her test set." : rating < 0 ? "Thanks: added to her test set" + (note ? " and she'll learn from it." : ".") : "Rating removed."); }
  catch (er) { notice(er.message); }
}
$("#wrap").onclick = e => {
  const t = e.target;
  const rb = t.closest && t.closest("[data-rate]"); if (rb) { rateMsg(rb.dataset.mid, +rb.dataset.rate); return; }
  if (t.dataset.doc) { openDocs(t.dataset.doc); return; }
  if (t.classList.contains("cp")) { navigator.clipboard.writeText(t.nextElementSibling.textContent); t.textContent = "Copied"; setTimeout(() => t.textContent = "Copy", 1200); return; }
  if (t.dataset.copy) { const m = msgsOf(S.current).find(x => x.id === t.dataset.copy); if (m) navigator.clipboard.writeText(m.text.replace(/!\[[^\]]*\]\((image|diagram):[0-9a-f]+\)/g, "").trim()); return; }
  if (t.dataset.retry) { retry(); return; }
  if (t.dataset.edit) { const m = msgsOf(S.current).find(x => x.id === t.dataset.edit); if (!m) return; S.editing = m.id;
    $("#input").value = m.text.replace(PHOTO, "").trim(); autosize(); $("#input").focus(); notice("Editing a message: sending replaces it and the replies after it."); return; }
  if (t.hasAttribute("data-think")) { const b = t.nextElementSibling; b.style.display = b.style.display === "none" ? "block" : "none"; b.className = "think"; return; }
  const sum = t.closest("[data-sum]"); if (sum) { const m = msgsOf(S.current).find(x => x.id === sum.dataset.sum); const b = sum.querySelector(".sumbody");
    if (b.classList.contains("md")) { b.className = "sumbody sub"; b.textContent = NAME() + " continues from a summary of the messages above. Click to read it."; } else { b.className = "sumbody md"; b.innerHTML = md(m.text); } return; }
  if (t.tagName === "IMG") { const z = document.createElement("div"); z.className = "zoom"; z.innerHTML = `<img src="${t.src}">`; z.onclick = () => z.remove(); document.body.appendChild(z); }
};

