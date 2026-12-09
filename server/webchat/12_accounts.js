// ---------------------------------------------------------------- 0.49: accounts (user name and password per person)
async function openAccount() {
  let me; try { me = await api("/auth/me"); } catch (e) { alertBox(e.message); return; }
  const d = dialog(`<h2>${icon("people")}My account</h2>
    <p class="sub">${T("Signed in as")} <b>${esc(me.person.name)}</b> (${esc(me.person.role)})${me.username ? ` · ${T("user name")} <b>${esc(me.username)}</b>` : ""}${me.signed_in ? "" : ` · ${T("this device uses a key, not a sign-in")}`}</p>
    ${me.username ? `<h3 class="hud" style="margin-top:12px">Change password</h3>
      <input id="aOld" type="password" autocomplete="current-password" placeholder="Current password">
      <input id="aNew" type="password" autocomplete="new-password" placeholder="New password (8 characters or more)" style="margin-top:6px">
      <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="aAll" style="width:auto">Sign out everywhere else</label>
      <div class="btns" style="justify-content:flex-start"><button class="ghost" id="aPw">Change password</button></div>`
      : `<p class="sub">${T("You don't have a sign-in yet: the owner sets one in Settings → People and voice ID.")}</p>`}
    <div id="aMsg" class="sub"></div>
    <div class="btns">${me.signed_in ? `<button id="aOut">Sign out here</button>` : ""}<button id="close">Close</button></div>`);
  const q = s => d.querySelector(s);
  q("#close").onclick = () => d.remove();
  if (q("#aPw")) q("#aPw").onclick = async () => {
    try {
      const r = await api("/auth/password", { method: "POST", json: { old: q("#aOld").value, new: q("#aNew").value, everywhere: q("#aAll").checked } });
      q("#aMsg").textContent = T("Password changed.") + (r.signed_out ? ` ${r.signed_out} ${T("other sign-in(s) ended.")}` : "");
      q("#aOld").value = q("#aNew").value = "";
    } catch (e) { q("#aMsg").textContent = e.message; }
  };
  if (q("#aOut")) q("#aOut").onclick = async () => {
    await api("/auth/logout", { method: "POST", json: {} }).catch(() => {});
    store.set("key", ""); store.set("signedIn", null); location.reload();
  };
}

// Settings → People: who can sign in, and whether everyone must (the owner's view)
async function drawSignIns(box) {
  let a; try { a = await api("/accounts"); } catch (e) { box.innerHTML = `<p class="sub">${esc(e.message)}</p>`; return; }
  const owner = a.people.find(p => p.id === "owner");
  box.innerHTML = `<h3 class="hud" style="margin-top:14px">Sign-in</h3>
    <p class="sub">Give each person a user name and password. Signing in ties that phone or browser to them: the server decides who's talking, so a kid stays a kid whatever the device says. Passwords are stored as hashes and never shown.</p>
    <div class="list">${a.people.map(p => `<div class="row" style="flex-wrap:wrap;gap:6px"><span class="t"><b>${esc(p.name)}</b> <span class="sub">${p.username ? esc(p.username) + ` · ${p.sessions.length} ${T("signed in")}` : T("no sign-in")}</span></span>
      <button class="ghost" data-acc="${p.id}">${p.username ? "Change" : "Set up"}</button>
      ${p.sessions.length ? `<button class="ghost" data-out="${p.id}">Sign out everywhere</button>` : ""}
      ${p.username && !(p.id === "owner" && a.require) ? `<button class="ghost" data-rmacc="${p.id}">${icon("trash", "solo")}</button>` : ""}</div>`).join("")}</div>
    <label style="display:flex;gap:8px;align-items:center;margin-top:10px"><input type="checkbox" id="accReq" style="width:auto" ${a.require ? "checked" : ""} ${owner && owner.username ? "" : "disabled"}>Sign-in required (the main API key then works only on the server's own computer)</label>
    ${owner && owner.username ? "" : `<p class="sub">${T("Set up your own sign-in first, so you can't lock yourself out.")}</p>`}
    <p class="sub">Screens and phones that use the main key stop working when sign-in is required: sign them in, or give them a device key in Security and devices.</p>`;
  box.querySelector("#accReq").onchange = async e => {
    if (e.target.checked && !(await confirmBox("Require sign-in? Phones, browsers and screens using the main API key will have to sign in (or get a device key)."))) { e.target.checked = false; return; }
    try { await api("/accounts", { method: "POST", json: { require: e.target.checked } }); } catch (er) { alertBox(er.message); }
    drawSignIns(box);
  };
  box.onclick = async e => { const b = e.target.closest("button"); if (!b) return;
    try {
      if (b.dataset.acc) {
        const p = a.people.find(x => x.id === b.dataset.acc);
        const f = dialog(`<h2>Sign-in for ${esc(p.name)}</h2>
          <label class="sub">User name</label><input id="fu" autocapitalize="none" value="${esc(p.username)}" placeholder="e.g. sam">
          <label class="sub" style="display:block;margin-top:8px">${p.username ? "New password (empty: keep it)" : "Password"}</label><input id="fp" type="password" autocomplete="new-password" placeholder="${a.password_min} characters or more">
          <div class="btns"><button id="fc">Cancel</button><button class="primary" id="fs">Save</button></div>`);
        f.querySelector("#fc").onclick = () => f.remove();
        f.querySelector("#fs").onclick = async () => {
          try { await api("/accounts", { method: "POST", json: { profile: p.id, username: f.querySelector("#fu").value.trim(), password: f.querySelector("#fp").value } }); f.remove(); drawSignIns(box); }
          catch (er) { alertBox(er.message); }
        };
      } else if (b.dataset.out) { await api("/accounts", { method: "POST", json: { profile: b.dataset.out, sign_out: true } }); drawSignIns(box); }
      else if (b.dataset.rmacc) { if (!(await confirmBox("Remove this sign-in? They're signed out everywhere."))) return; await api("/accounts", { method: "POST", json: { profile: b.dataset.rmacc, remove: true } }); drawSignIns(box); }
    } catch (er) { alertBox(er.message); }
  };
}
