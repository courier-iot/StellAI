// ---------------------------------------------------------------- Settings → Integrations → Programs Stella can set up (0.66)
// The short tested list: set up, open, sign-in, back up, put back, update, remove. The server does the work in the
// background (a task); each question here says what will happen, and OK is the permission.
async function drawPrograms(box, again) {
  let r; try { r = await api("/programs"); } catch { return; }
  if (!r.on) return;
  const btn = (act, label, p) => `<button class="ghost" data-act="${act}" data-p="${p.id}" ${p.busy ? "disabled" : ""}>${esc(T(label))}</button>`;
  const when = b => `${b.at.slice(0, 4)}-${b.at.slice(4, 6)}-${b.at.slice(6, 8)} ${b.at.slice(9, 11)}:${b.at.slice(11, 13)}`;
  box.innerHTML = `<div style="border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:10px 0"><b>${T("Programs Stella can set up")}</b>
    <p class="sub">${T("She installs them on your own Docker computer, gives them a sign-in, connects herself and looks after backups and updates. You can also just ask her: “set up Mealie”.")}</p>
    ${r.docker ? "" : `<div id="dkAdd"><button class="ghost" data-act="docker">${T("Set up Docker")}</button></div>`}
    ${r.programs.map(p => `<div style="border-top:1px solid var(--line);padding:8px 0"><b data-notr>${esc(p.label)}</b> <span class="sub">${esc(T(p.about))}</span>
      ${p.installed ? `<div class="sub" data-notr><a href="${esc(p.open)}" target="_blank" rel="noopener">${esc(p.open)}</a> · ${esc(p.version)} · ${esc(p.host)}</div>` : ""}
      ${p.busy ? `<div class="sub">${T("Working on it…")}</div>` : ""}
      ${p.connected_elsewhere ? `<div class="sub">${T("You already have one connected.")}</div>` : ""}
      ${!p.installed && p.data_kept ? `<div class="sub">${T("Its data from before is still there.")}</div>` : ""}
      <div class="btns" style="justify-content:flex-start;flex-wrap:wrap">${p.installed
        ? (p.update ? btn("update", "Update", p) : "") + btn("signin", "Show sign-in", p) + btn("backup", "Back up now", p) + (p.backups.length ? btn("restore", "Put a backup back", p) : "") + btn("remove", "Remove", p)
        : r.docker && !p.connected_elsewhere ? btn("install", "Set up", p) : ""}</div><div data-out="${p.id}"></div></div>`).join("")}</div>`;
  if (r.programs.some(p => p.busy)) setTimeout(() => box.isConnected && drawPrograms(box, again), 4000);
  const ask = (text, body) => new Promise(res => {                  // like confirmBox, with line breaks and a choice
    const d = dialog(`<p style="white-space:pre-line">${esc(text)}</p>${body || ""}<div class="btns"><button data-no>${T("Cancel")}</button><button class="primary" data-yes>OK</button></div>`, () => res(null));
    d.querySelector("[data-no]").onclick = () => { d.remove(); res(null); };
    d.querySelector("[data-yes]").onclick = () => { const s = d.querySelector("select,input"); const v = s ? (s.type === "checkbox" ? s.checked : s.value) : true; d.remove(); res({ v }); };
  });
  const go = async (p, act, body) => {
    const { task } = await api(`/programs/${p.id}/${act}`, { method: "POST", json: body || {} });
    notice(T("Started. It carries on if you close this page."));
    drawPrograms(box, again);
    for (let i = 0; i < 600 && box.isConnected; i++) {
      await new Promise(x => setTimeout(x, 2000));
      const t = ((await api("/tasks").catch(() => ({}))).tasks || []).find(x => x.id === task);
      if (!t || t.state === "running") continue;
      if (t.state === "done") { notice(t.summary); if (box.isConnected) again(); } else { alertBox(t.error || T("It didn't work.")); if (box.isConnected) drawPrograms(box, again); }
      return;
    }
  };
  box.onclick = async e => {
    const b = e.target.closest("[data-act]"); if (!b) return;
    const act = b.dataset.act, p = r.programs.find(x => x.id === b.dataset.p);
    try {
      if (act === "docker") {
        const k = await api("/programs/code", { method: "POST", json: {} }), here = location.origin;
        const cmd = `curl -fsS ${here}/programs/setup.sh -o /tmp/stellai-portainer.sh && bash /tmp/stellai-portainer.sh ${here} ${k.code}`;
        box.querySelector("#dkAdd").innerHTML = `<p class="sub">${T("Once, on the Linux computer the programs should run on: paste this into a terminal. It installs Docker and Portainer if they're missing and connects Stella. The code works once, for an hour.")}</p>
          <pre data-notr style="white-space:pre-wrap;word-break:break-all;user-select:all">${esc(cmd)}</pre>
          <p class="sub">${T("Already have Portainer? Connect it with the Docker card below instead.")}</p>
          ${/^https?:\/\/(127\.|localhost)/.test(here) ? `<p class="sub" style="color:#ffb86b">${T("This page is open at an address that only works on the server itself. For another computer, open StellAI there first (its Tailscale or home network address), then add it from that page.")}</p>` : ""}`;
      } else if (act === "signin") {
        const s = await api(`/programs/${p.id}/signin`);
        box.querySelector(`[data-out="${p.id}"]`).innerHTML = `<pre data-notr style="user-select:text;white-space:pre-wrap">${esc(s.user)}\n${esc(s.password)}</pre>`;
      } else if (act === "install") {
        let plan, where = "";
        try { plan = await api(`/programs/${p.id}/plan`); } catch (er) {
          const list = ((await api("/programs/hosts").catch(() => ({}))).computers || []);
          if (list.length < 2) throw er;
          const a = await ask(T("On which computer?"), `<select data-notr>${list.map(x => `<option>${esc(x)}</option>`).join("")}</select>`); if (!a) return;
          where = a.v; plan = await api(`/programs/${p.id}/plan?computer=${encodeURIComponent(where)}`);
        }
        if (await ask(plan.text)) await go(p, "install", { computer: where });
      } else if (act === "update") {
        if (await ask(`${p.label} ${p.version} → ${p.tested_version}\n` + T("A backup is made first. If the new version doesn't work, the old one comes back with your data."))) await go(p, act);
      } else if (act === "backup") await go(p, act);
      else if (act === "restore") {
        const a = await ask(T("Which backup? What changed since then is gone from the program, but kept as a backup."), `<select data-notr>${p.backups.map(x => `<option value="${esc(x.file)}">${when(x)} · ${esc(x.version)} · ${x.mb} MB</option>`).join("")}</select>`);
        if (a) await go(p, act, { file: a.v });
      } else if (act === "remove") {
        const a = await ask(T("Remove it? A last backup is made on Stella's server first."), `<label style="display:flex;gap:8px;align-items:center"><input type="checkbox" style="width:auto">${T("Delete its data too")}</label>`);
        if (a) await go(p, act, { data: a.v ? "delete" : "keep" });
      }
    } catch (er) { alertBox(er.message); }
  };
}
