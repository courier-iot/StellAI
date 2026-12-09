// ---------------------------------------------------------------- languages, welcome, bug reports, legal (0.44)
// Menus in the chosen language: every text on the page that matches a line of the language's file (server/i18n/)
// is shown translated, as it appears (a MutationObserver catches dialogs as they open). Chat messages, documents
// and anything typed are never touched. English is the default: no file, nothing changes.
const I18 = { lang: "en", map: {}, orig: new WeakMap() };
const I18_SKIP = "#wrap, #docBody, #docOutline, textarea, pre, code, [contenteditable], [data-notr]";
function uiLang() { return I18.lang; }
function T(s) { return (I18.map && I18.map[s]) || s; }
function i18nText(node) {
  const el = node.parentElement;
  if (!el || el.closest(I18_SKIP)) return;
  const raw = I18.orig.has(node) ? I18.orig.get(node) : node.nodeValue;
  const key = raw.trim();
  if (!key || !I18.map[key]) return;
  if (!I18.orig.has(node)) I18.orig.set(node, raw);
  const next = raw.replace(key, I18.map[key]);
  if (node.nodeValue !== next) node.nodeValue = next;
}
function i18nAttrs(el) {
  for (const a of ["title", "placeholder", "aria-label"]) {
    const v = el.getAttribute(a); if (!v) continue;
    const src = el.dataset["i18n" + a.replace("-", "")] || v;
    if (I18.map[src]) { el.dataset["i18n" + a.replace("-", "")] = src; if (v !== I18.map[src]) el.setAttribute(a, I18.map[src]); }
  }
}
function i18nApply(root) {
  if (I18.lang === "en" || !root) return;
  if (root.nodeType === 3) return i18nText(root);
  if (root.nodeType !== 1 || root.closest(I18_SKIP)) return;
  i18nAttrs(root);
  root.querySelectorAll("[title],[placeholder],[aria-label]").forEach(el => { if (!el.closest(I18_SKIP)) i18nAttrs(el); });
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let n = w.nextNode(); n; n = w.nextNode()) i18nText(n);
}
async function i18nStart() {
  let lang = store.get("lang", "");          // this browser's own pick; empty = the server's language
  if (!lang) { try { lang = (await fetch("/i18n").then(r => r.json())).current || "en"; } catch { lang = "en"; } }
  I18.lang = lang;
  document.documentElement.lang = lang;
  if (lang === "en") return;
  try { I18.map = await fetch(`/i18n/${encodeURIComponent(lang)}.json`).then(r => r.ok ? r.json() : {}); } catch { I18.map = {}; }
  i18nApply(document.body);
  new MutationObserver(list => { for (const m of list) {
    if (m.type === "characterData") { i18nText(m.target); continue; }
    for (const n of m.addedNodes) i18nApply(n);
  } }).observe(document.body, { childList: true, subtree: true, characterData: true });
}
i18nStart();

async function openLanguage() {
  let info = { languages: [{ code: "en", name: "English" }], current: "en" };
  try { info = await fetch("/i18n").then(r => r.json()); } catch {}
  const mine = store.get("lang", "");
  const d = dialog(`<h2>${icon("chat")}Language</h2><p class="sub">Language of the menus and of Stella's replies</p>
    <label class="sub">This browser</label><select id="lgMine"><option value="">Follow the server</option>
      ${info.languages.map(l => `<option value="${l.code}" ${mine === l.code ? "selected" : ""}>${esc(l.name)}</option>`).join("")}</select>
    <label class="sub" style="display:block;margin-top:10px">Server</label><select id="lgSrv">
      ${info.languages.map(l => `<option value="${l.code}" ${info.current === l.code ? "selected" : ""}>${esc(l.name)}</option>`).join("")}</select>
    <div class="btns"><button id="close">Cancel</button><button class="primary" id="save">Save</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
  d.querySelector("#save").onclick = async () => {
    try { await api("/language", { method: "POST", json: { lang: d.querySelector("#lgSrv").value } }); } catch (e) { return alertBox(e.message); }
    store.set("lang", d.querySelector("#lgMine").value);
    location.reload();
  };
}

// ---- first-run welcome
async function maybeWelcome() {
  if (OPEN_AT === "report") return openBugReport();
  if (OPEN_AT === "legal") return openLegal();
  if (store.get("welcomed", false)) return;
  try { const w = await api("/welcome"); if (w.done) { store.set("welcomed", true); return; } openWelcome(false, w); } catch {}
}
async function openWelcome(again, w) {
  if (document.querySelector("#welDlg")) return;
  try { w = w || await api("/welcome"); } catch (e) { return alertBox(e.message); }
  const r = w.rating || {};
  const tierCol = { great: "#5fd38d", good: "var(--accent)", slow: "var(--gold)", poor: "var(--red)" }[r.tier] || "var(--muted)";
  const d = dialog(`<h2 id="welDlg">${icon("sparkle")}Welcome to StellAI</h2>
    <p class="sub">Your private assistant runs on your own computer. What you say stays there unless you connect an outside service yourself.</p>
    <label class="sub">Language</label><select id="wLang">${w.languages.map(l => `<option value="${l.code}" ${w.language === l.code ? "selected" : ""}>${esc(l.name)}</option>`).join("")}</select>
    <label class="sub" style="display:block;margin-top:10px">What should she call you?</label><input id="wOwner" placeholder="Your name" value="${esc(w.owner_name || "")}" maxlength="40">
    <label class="sub" style="display:block;margin-top:10px">Her name</label><input id="wName" value="${esc(NAME())}" maxlength="30">
    <h3 class="hud" style="margin-top:16px">What to expect on this computer</h3>
    ${r.tier ? `<div style="border:1px solid var(--line);border-left:3px solid ${tierCol};border-radius:10px;padding:8px 10px"><b>${esc(r.label)}</b><div class="sub">${esc(r.summary)}</div>
      ${r.model ? `<div class="sub" style="margin-top:4px" data-notr>${esc(r.model)} · ~${r.words_per_s} words/s</div>` : ""}
      ${(r.notes || []).map(n => `<div class="sub" data-notr>• ${esc(n)}</div>`).join("")}</div>` : `<p class="sub">${esc(r.summary || "")}</p>`}
    <h3 class="hud" style="margin-top:16px">Connect your phone</h3>
    <p class="sub">Scan the QR code in the StellAI window on the server, or enter its address and API key in the phone app.</p>
    <h3 class="hud" style="margin-top:16px">Privacy</h3>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap;margin-top:0"><button class="ghost" data-legal="privacy">Privacy</button>
      <button class="ghost" data-legal="terms">Terms</button><button class="ghost" data-legal="licences">Third-party licences</button></div>
    <div class="btns">${again ? `<button id="close">Close</button>` : `<button id="skip">Skip</button>`}<button class="primary" id="go">Get started</button></div>`);
  const q = s => d.querySelector(s);
  d.querySelectorAll("[data-legal]").forEach(b => b.onclick = () => openLegal(b.dataset.legal));
  const finish = async (save) => {
    const body = { done: true };
    if (save) { body.language = q("#wLang").value; body.owner_name = q("#wOwner").value.trim(); }
    try { await api("/welcome", { method: "POST", json: body }); } catch (e) { return alertBox(e.message); }
    store.set("welcomed", true);
    if (save) { const n = q("#wName").value.trim(); if (n) store.set("name", n); }
    d.remove();
    if (save && (body.language !== I18.lang) && !store.get("lang", "")) location.reload(); else { renderBar(); }
  };
  if (q("#skip")) q("#skip").onclick = () => finish(false);
  if (q("#close")) q("#close").onclick = () => d.remove();
  q("#go").onclick = () => finish(true);
}

// ---- legal pages
async function openLegal(which) {
  if (!which) {
    const d = dialog(`<h2>${icon("book")}Privacy and licences</h2>
      <div class="pick" data-l="privacy"><div>Privacy</div></div><div class="pick" data-l="terms"><div>Terms</div></div>
      <div class="pick" data-l="licences"><div>Third-party licences</div></div><div class="btns"><button id="close">Close</button></div>`);
    d.querySelector("#close").onclick = () => d.remove();
    d.querySelectorAll("[data-l]").forEach(el => el.onclick = () => { d.remove(); openLegal(el.dataset.l); });
    return;
  }
  let doc; try { doc = await fetch(`/legal/${which}`).then(r => r.json()); } catch (e) { return alertBox(String(e.message || e)); }
  const d = dialog(`<div data-notr class="mdoc" style="max-height:65vh;overflow:auto">${md(doc.text)}</div>
    <div class="btns"><a class="ghost" href="/legal/${which}.md" target="_blank" rel="noopener" style="margin-right:auto">${esc(doc.title)} (text)</a><button id="close">Close</button></div>`);
  d.querySelector("#close").onclick = () => d.remove();
}

// ---- bug reports: a zip made by the server, then the device's own email app (nothing is sent by StellAI)
function fileToData(f) { return new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = () => rej(r.error); r.readAsDataURL(f); }); }
async function openBugReport() {
  const shots = [];
  const d = dialog(`<h2>${icon("warn")}Report a bug</h2>
    <label class="sub">What happened?</label><textarea id="bugText" rows="6" placeholder="What did you do, what did you expect, and what happened instead?"></textarea>
    <label class="sub" style="display:block;margin-top:10px">Screenshots (optional)</label>
    <div id="bugShots" class="sub" data-notr></div><button class="ghost" id="bugAdd">${icon("image")}Add screenshots</button><input type="file" id="bugIn" accept="image/*" multiple hidden>
    <label style="display:flex;gap:8px;align-items:center;margin-top:10px"><input type="checkbox" id="bugDiag" style="width:auto" checked>Include diagnostics (health check and recent log, keys removed)</label>
    <p class="sub" style="margin-top:10px">Your email app opens with the report addressed to the StellAI team. Attach the downloaded file (stellai-report.zip) and press Send.</p>
    <p class="sub">Nothing is sent until you press Send in your email app.</p>
    <div class="btns"><button id="close">Cancel</button><button class="primary" id="bugGo">Make the report</button></div>`);
  const q = s => d.querySelector(s);
  const show = () => { q("#bugShots").innerHTML = shots.map((s, i) => `<div>${esc(s.name)} <button class="ghost" data-rm="${i}">${icon("close", "solo")}</button></div>`).join("");
    q("#bugShots").querySelectorAll("[data-rm]").forEach(b => b.onclick = () => { shots.splice(+b.dataset.rm, 1); show(); }); };
  q("#close").onclick = () => d.remove();
  q("#bugAdd").onclick = () => q("#bugIn").click();
  q("#bugIn").onchange = async () => { for (const f of [...q("#bugIn").files].slice(0, 6 - shots.length)) shots.push({ name: f.name, data: await fileToData(f) }); show(); };
  d.querySelector(".dialog").addEventListener("paste", async e => {      // a screenshot pasted straight in
    for (const it of e.clipboardData.items) if (it.type.startsWith("image/") && shots.length < 6) { const f = it.getAsFile(); shots.push({ name: "pasted.png", data: await fileToData(f) }); }
    show(); });
  q("#bugGo").onclick = async () => {
    const description = q("#bugText").value.trim();
    if (!description && !shots.length) return alertBox(T("What happened?"));
    q("#bugGo").disabled = true;
    try {
      const r = await fetch("/support/report", { method: "POST", headers: { Authorization: "Bearer " + KEY, "Content-Type": "application/json" },
        body: JSON.stringify({ description, shots, diagnostics: q("#bugDiag").checked, device: "web chat · " + navigator.userAgent.slice(0, 90) }) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "HTTP " + r.status);
      const blob = await r.blob();
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "stellai-report.zip"; document.body.appendChild(a); a.click(); a.remove();
      const to = r.headers.get("X-Report-Email") || "stellai.blank036@passfwd.com";
      const subject = decodeURIComponent(r.headers.get("X-Report-Subject") || "StellAI bug");
      const body = decodeURIComponent(r.headers.get("X-Report-Body") || description);
      location.href = `mailto:${to}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
      d.remove();
    } catch (e) { q("#bugGo").disabled = false; alertBox(e.message); }
  };
}
