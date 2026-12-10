// ---- Settings → Crew (0.55): Stella's crew of simpler models, their jobs, where they run and where they may publish
const CREW_STATE = { waiting: "waiting", running: "working", done: "done", passed: "passed", failed: "failed", needs_you: "needs you",
  asking: "asking you", skipped: "skipped", proposed: "waiting for your OK", planned: "planned", cancelled: "cancelled" };
async function openCrew() {
  let r; try { r = await api("/crew"); } catch (e) { return alertBox(e.message); }
  const e = r.engine, s = r.settings;
  const d = dialog(`<h2>${icon("people")}${T("Crew")}</h2>
    <p class="sub">For jobs bigger than one answer, ${esc(NAME())} writes a plan and hands the steps to simpler workers: scouts find and read, makers build, a calculator does the sums in code, checkers send work back until it's right, and a publisher puts the result in one of your places, after asking. Just ask her ("have your crew compare…"), or start one here.</p>
    <div class="row" style="gap:6px"><input id="cGoal" placeholder="${T("The whole job, in plain words")}"><button class="primary" id="cStart">${T("Start")}</button></div>
    <div id="cJobs" class="list" style="margin-top:8px"></div>
    <h3 class="hud" style="margin-top:12px">${T("Where the crew works")}</h3>
    <p class="sub">${esc(e.note)} · ${e.parallel} ${T("at a time")} · ${T("rating")}: <b>${esc(e.rating)}</b></p>
    ${e.fix ? `<p class="sub" data-notr>${esc(e.fix)}</p>` : ""}
    <select id="cWhere">${[["auto", "Automatic"], ["host", "A crew host (another llama-server)"], ["helper", "The helper model"], ["main", "The main model, taking turns"]].map(([k, l]) => `<option value="${k}" ${s.where === k ? "selected" : ""}>${T(l)}</option>`).join("")}</select>
    ${inp("cUrl", "Crew host address (optional)", s.url, "http://192.168.1.20:8097")}
    <div class="row" style="gap:6px">${inp("cMin", "Minutes per job", s.minutes, "30", "number")}${inp("cPages", "Pages per job", s.pages, "60", "number")}${inp("cRounds", "Rounds before asking you", s.rounds, "2", "number")}</div>
    <h3 class="hud" style="margin-top:12px">${T("Where it may publish")}</h3>
    <p class="sub">${T("Only these places. Each publish asks you first, unless you trust that place.")}</p>
    <div id="cDest" class="list"></div>
    <div class="row" style="gap:6px"><input id="dName" placeholder="${T("Name")}"><select id="dKind" style="width:auto"><option value="folder">${T("A folder on the server")}</option><option value="forgejo">Forgejo</option><option value="notify">${T("My phone")}</option></select>
      <input id="dTarget" placeholder="/srv/share/designs · me/designs"><button id="dAdd">${T("Add")}</button></div>
    <div class="btns"><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  const q = x => d.querySelector(x);
  let dests = s.destinations.slice();
  const drawDest = () => { q("#cDest").innerHTML = dests.map((x, i) => `<div class="row"><span class="t" data-notr><b>${esc(x.name)}</b> <span class="sub">${esc(x.kind)}${x.target ? " · " + esc(x.target) : ""}</span></span>
      <label class="sub" style="display:flex;gap:4px;align-items:center"><input type="checkbox" data-trust="${i}" style="width:auto" ${x.trusted ? "checked" : ""}>${T("Trusted")}</label><button class="ghost" data-dd="${i}">${icon("trash", "solo")}</button></div>`).join("") || `<p class="sub">${T("None yet: the crew can't publish anywhere.")}</p>`; };
  const drawJobs = jobs => { q("#cJobs").innerHTML = jobs.map(j => `<div class="row" style="flex-wrap:wrap"><span class="t" style="flex:1 1 60%"><b data-notr>${esc(j.goal)}</b>
      <div class="sub">${T(CREW_STATE[j.state] || j.state)} · ${j.steps.map(x => `${x.id} ${T(x.role)}: ${T(CREW_STATE[x.state] || x.state)}${x.round > 1 ? ` (${T("round")} ${x.round})` : ""}`).join(" · ")}</div></span>
      <button class="ghost" data-open="${j.id}">${T("Open")}</button>
      ${j.state === "proposed" ? `<button class="ghost" data-act="approve" data-j="${j.id}">${T("Start it")}</button>` : ""}
      ${j.state === "needs_you" ? `<button class="ghost" data-act="accept" data-j="${j.id}">${T("Accept as it is")}</button><button class="ghost" data-act="send_back" data-j="${j.id}">${T("One more round")}</button>` : ""}
      ${["running", "proposed", "needs_you", "planned"].includes(j.state) ? `<button class="ghost" data-act="cancel" data-j="${j.id}">${T("Cancel")}</button>` : ""}</div>`).join("") || `<p class="sub">${T("No crew jobs yet.")}</p>`; };
  drawDest(); drawJobs(r.jobs);
  const refresh = async () => { try { drawJobs((await api("/crew")).jobs); } catch {} };
  const timer = setInterval(() => { if (!document.body.contains(d)) return clearInterval(timer); refresh(); }, 4000);
  q("#close").onclick = () => d.remove();
  q("#cStart").onclick = async ev => { const g = q("#cGoal").value.trim(); if (!g) return; ev.target.disabled = true;
    try { await api("/crew", { method: "POST", json: { goal: g } }); q("#cGoal").value = ""; refresh(); } catch (er) { alertBox(er.message); } ev.target.disabled = false; };
  q("#dAdd").onclick = () => { const n = q("#dName").value.trim(); if (!n) return; dests.push({ name: n, kind: q("#dKind").value, target: q("#dTarget").value.trim(), trusted: false }); q("#dName").value = q("#dTarget").value = ""; drawDest(); };
  d.onclick = async ev => {
    const b = ev.target.closest("[data-dd],[data-act],[data-open]"); if (!b) return;
    if (b.dataset.dd) { dests.splice(+b.dataset.dd, 1); drawDest(); return; }
    if (b.dataset.open) return openCrewJob(b.dataset.open);
    try { await api(`/crew/${b.dataset.j}/${b.dataset.act}`, { method: "POST", json: {} }); refresh(); } catch (er) { alertBox(er.message); }
  };
  d.onchange = ev => { if (ev.target.dataset.trust !== undefined) dests[+ev.target.dataset.trust].trusted = ev.target.checked; };
  q("#save").onclick = async () => {
    try { await api("/crew", { method: "POST", json: { settings: { where: q("#cWhere").value, url: q("#cUrl").value.trim(), minutes: +q("#cMin").value || 30, pages: +q("#cPages").value || 60, rounds: +q("#cRounds").value || 2, destinations: dests } } }); notice(T("Saved.")); }
    catch (e) { alertBox(e.message); }
  };
}
async function openCrewJob(id) {
  let j; try { j = await api("/crew/" + id); } catch (e) { return alertBox(e.message); }
  const d = dialog(`<h2>${icon("people")}<span data-notr>${esc(j.goal)}</span></h2>
    <p class="sub">${T(CREW_STATE[j.state] || j.state)} · ${T("budget")}: ${j.budget.minutes} min, ${j.used.pages}/${j.budget.pages} ${T("pages")}${j.plan_note ? " · " + esc(j.plan_note) : ""}</p>
    ${j.report ? `<h3 class="hud">${T("Report")}</h3><div class="sub" data-notr style="white-space:pre-wrap">${esc(j.report)}</div>` : ""}
    <h3 class="hud" style="margin-top:10px">${T("Steps")}</h3>
    ${j.steps.map(x => `<div style="border:1px solid var(--line);border-radius:10px;padding:8px 10px;margin:6px 0">
      <b>${x.id} · ${T(x.role)}</b> <span class="sub">${T(CREW_STATE[x.state] || x.state)}${x.round > 1 ? ` · ${T("round")} ${x.round}` : ""}${x.to ? " → " + esc(x.to) : ""}</span>
      <div class="sub" data-notr>${esc(x.brief || "")}</div>
      ${x.notes ? `<div class="sub" data-notr style="color:#ffb020">${esc(x.notes)}</div>` : ""}
      ${x.output ? `<div class="sub" data-notr style="white-space:pre-wrap;margin-top:4px">${esc(x.output)}</div>` : ""}
      ${(x.files || []).length ? `<div class="sub" data-notr>${T("On the board")}: ${x.files.map(esc).join(", ")}</div>` : ""}</div>`).join("")}
    <div class="btns"><button class="primary" id="close">Close</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
}
