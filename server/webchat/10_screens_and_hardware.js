// ---------------------------------------------------------------- show on screen, the STOP button, hardware (0.45)
// Avatar screens (TVs, projectors, the CM5 display) show what Stella puts on them full-screen, over her avatar, and go
// back to her when it's done. Every screen, the web chat included, gets a STOP button while a robot arm or other
// hardware is connected.
const SHOW = { el: null, cur: null, timers: [] };
function showRoomMatches(room) {
  const mine = store.get("room", "");
  return !room || !mine || room.toLowerCase() === mine.toLowerCase();
}
function screenShowEvent(ev, now) {
  if (!AVATAR_MODE || !showRoomMatches(ev.room)) return;
  if (ev.state === "media") {              // pause, next, volume 40… for whatever this screen is playing
    if (SHOW.media && (!now || !ev.ts || now - ev.ts < 30)) { const [cmd, value] = (ev.text || "").split(" "); SHOW.media.control(cmd, value); }
    return;
  }
  if (ev.state === "show_end") return showClose();
  if (ev.show && (!now || !ev.ts || now - ev.ts < 60)) showOpen(ev.show);
}
async function screenCatchUp() {
  if (!AVATAR_MODE) return;
  try {
    const r = await api("/screens");
    const mine = store.get("room", "").toLowerCase();
    const s = Object.entries(r.showing || {}).find(([room]) => room.toLowerCase() === mine) || (r.showing || {})[""] && ["", r.showing[""]];
    if (s) showOpen(s[1]);
  } catch {}
}
const withKey = src => src.startsWith("/") ? src + (src.includes("?") ? "&" : "?") + "key=" + encodeURIComponent(KEY) : src;
function showClose() {
  SHOW.timers.forEach(t => clearInterval(t)); SHOW.timers = [];
  SHOW.media = null;
  if (SHOW.el) SHOW.el.remove();
  SHOW.el = null; SHOW.cur = null;
}
function showOpen(s) {
  showClose();
  SHOW.cur = s;
  const el = document.createElement("div");
  el.id = "showLayer";
  el.style.cssText = "position:fixed;inset:0;z-index:60;background:#05060c;display:flex;flex-direction:column;color:#e8ecff";
  el.innerHTML = `<div style="display:flex;align-items:center;gap:10px;padding:10px 16px;font-size:clamp(14px,2vw,26px);opacity:.85" data-notr>
      <b style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(s.title || "")}</b>
      <button class="ghost" id="showX" title="Back to Stella">${icon("close", "solo")}</button></div>
    <div id="showBody" style="flex:1;min-height:0;display:flex;align-items:center;justify-content:center;overflow:auto" data-notr></div>`;
  document.body.appendChild(el);
  SHOW.el = el;
  el.querySelector("#showX").onclick = showClose;
  const body = el.querySelector("#showBody");
  if (s.kind === "image" || s.kind === "camera") {
    const img = document.createElement("img");
    img.style.cssText = "max-width:100%;max-height:100%;object-fit:contain";
    img.src = withKey(s.src);
    body.appendChild(img);
    if (s.refresh) {         // a live camera: a fresh picture each second, swapped in once it's loaded
      let busy = false;
      SHOW.timers.push(setInterval(() => { if (busy) return; busy = true; const n = new Image();
        n.onload = () => { img.src = n.src; busy = false; }; n.onerror = () => { busy = false; };
        n.src = withKey(s.src) + "&t=" + Date.now(); }, Math.max(500, s.refresh * 1000)));
    }
  } else if (s.kind === "media") {          // music or video from Navidrome/Jellyfin, one after the other
    let i = 0, vol = 1, ducked = false;
    const level = () => vol * (ducked ? 0.2 : 1);     // quieter while Stella listens, thinks or talks (0.50)
    const report = (m, extra = {}) => {      // what's playing and where, for "what's playing?" and Jellyfin's resume
      const it = s.items[i]; if (!it) return;
      api("/media/now", { method: "POST", json: Object.assign({ room: store.get("room", ""), src: it.src, title: it.title, index: i,
        count: s.items.length, seconds: m ? Math.floor(m.currentTime || 0) : 0, paused: m ? m.paused : false }, extra) }).catch(() => {});
    };
    const play = () => {
      const it = s.items[i];
      body.innerHTML = it.kind === "video"
        ? `<video autoplay controls style="max-width:100%;max-height:100%"></video>`
        : `<div style="text-align:center">${it.art ? `<img src="${esc(withKey(it.art))}" style="max-width:min(60vw,60vh);max-height:60vh;border-radius:18px;box-shadow:0 10px 40px rgba(0,0,0,.6)">` : ""}
           <div style="font-size:clamp(18px,2.6vw,40px);margin-top:3vh">${esc(it.title)}</div>
           <div class="sub" style="margin-top:6px">${i + 1} / ${s.items.length}</div><audio autoplay controls style="margin-top:2vh;width:min(600px,80vw)"></audio></div>`;
      const m = body.querySelector("video, audio");
      m.volume = level();
      m.src = withKey(it.src);
      if (it.start) m.addEventListener("loadedmetadata", () => { try { m.currentTime = it.start; } catch {} }, { once: true });
      m.onended = () => { report(m, { ended: true, next: i + 1 < s.items.length }); i++; if (i < s.items.length) play(); else showClose(); };
      m.onpause = () => report(m);
      m.onplay = () => report(m);
      m.play().catch(() => {});
      SHOW.media = { el: m, control(cmd, value) {
        if (cmd === "pause") m.pause();
        else if (cmd === "resume") m.play().catch(() => {});
        else if (cmd === "next") { report(m, { ended: true, next: true }); if (i + 1 < s.items.length) { i++; play(); } else showClose(); }
        else if (cmd === "previous") { if (m.currentTime > 5 || i === 0) m.currentTime = 0; else { i--; play(); } }
        else if (cmd === "volume") { vol = Math.max(0, Math.min(1, Number(value) / 100)); m.volume = level(); }
      }, duck(on) { if (on !== ducked) { ducked = on; m.volume = level(); } } };
    };
    play();
    SHOW.timers.push(setInterval(() => SHOW.media && report(SHOW.media.el), 10000));
  } else if (s.kind === "slideshow") {
    const a = document.createElement("img"), b = document.createElement("img");
    for (const im of [a, b]) { im.style.cssText = "position:absolute;max-width:100%;max-height:100%;object-fit:contain;transition:opacity 1.2s;opacity:0"; body.appendChild(im); }
    body.style.position = "relative";
    let i = 0, front = a;
    const next = () => { const back = front === a ? b : a; back.onload = () => { back.style.opacity = 1; front.style.opacity = 0; front = back; };
      back.src = withKey(s.srcs[i % s.srcs.length]); i++; };
    next();
    if (s.srcs.length > 1) SHOW.timers.push(setInterval(next, (s.interval || 8) * 1000));
  } else if (s.kind === "chart") {
    const c = document.createElement("canvas");
    c.style.cssText = "width:94%;height:86%";
    body.appendChild(c);
    requestAnimationFrame(() => drawChart(c, s));
  } else if (s.kind === "text" || s.kind === "document") {
    const box = document.createElement("div");
    box.className = "mdoc";
    box.style.cssText = "max-width:1100px;width:92%;font-size:clamp(16px,2.2vw,34px);line-height:1.45;align-self:flex-start;padding:2vh 0";
    box.innerHTML = s.code ? `<pre style="font-size:.7em;white-space:pre-wrap">${esc(s.text)}</pre>` : md(s.text);
    body.appendChild(box);
  } else if (s.kind === "web" || s.kind === "video") {
    if (s.kind === "video" && /\.(mp4|webm|ogv|mov)(\?|$)/i.test(s.src)) {
      body.innerHTML = `<video src="${esc(s.src)}" autoplay controls style="max-width:100%;max-height:100%"></video>`;
    } else {
      body.innerHTML = `<iframe src="${esc(s.src)}" style="width:100%;height:100%;border:0;background:#fff" allow="autoplay; fullscreen" referrerpolicy="no-referrer"></iframe>
        <a href="${esc(s.src)}" target="_blank" rel="noopener" style="position:absolute;bottom:12px;right:16px;opacity:.7">Open</a>`;
    }
  } else if (s.kind === "dashboard") {
    body.style.alignItems = "stretch";
    const draw = async () => {
      let d = { sections: [] }; try { d = await api("/screens/dashboard"); } catch {}
      body.innerHTML = `<div style="width:100%;padding:3vh 4vw;display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:2.5vw;align-content:start">
        <div style="grid-column:1/-1"><div id="dashClock" style="font-size:clamp(48px,10vw,160px);font-weight:200;line-height:1"></div>
          <div style="font-size:clamp(16px,2.4vw,36px);opacity:.7">${esc(d.date || "")}</div></div>
        ${d.sections.map(x => `<div style="background:rgba(255,255,255,.05);border-radius:18px;padding:18px 22px">
          <div class="hud" style="font-size:clamp(12px,1.4vw,20px);opacity:.7;margin-bottom:8px">${esc(x.title)}</div>
          ${x.lines.map(l => `<div style="font-size:clamp(15px,1.8vw,28px);margin:4px 0">${esc(l)}</div>`).join("")}</div>`).join("")}</div>`;
      tick();
    };
    const tick = () => { const c = document.getElementById("dashClock"); if (c) c.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); };
    draw();
    SHOW.timers.push(setInterval(tick, 1000), setInterval(draw, (s.refresh || 60) * 1000));
  }
  if (s.seconds) {
    const left = s.seconds * 1000 - (s.at ? Date.now() - s.at * 1000 : 0);
    SHOW.timers.push(setTimeout(showClose, Math.max(1000, left)));
  }
}
function drawChart(c, s) {
  const dpr = window.devicePixelRatio || 1, W = c.clientWidth, H = c.clientHeight;
  c.width = W * dpr; c.height = H * dpr;
  const g = c.getContext("2d"); g.scale(dpr, dpr);
  const all = s.series.flatMap(x => x.values), max = Math.max(0, ...all), min = Math.min(0, ...all);
  const pad = { l: 70, r: 20, t: 40, b: 60 }, w = W - pad.l - pad.r, h = H - pad.t - pad.b;
  const y = v => pad.t + h - (v - min) / ((max - min) || 1) * h;
  const n = Math.max(...s.series.map(x => x.values.length)), cols = ["#7aa2ff", "#ff9bd2", "#7ee0b0", "#ffd27a", "#b69cff", "#7fe7ff"];
  g.font = `${Math.max(12, H / 40)}px sans-serif`; g.fillStyle = "#aab"; g.strokeStyle = "rgba(255,255,255,.15)";
  for (let i = 0; i <= 4; i++) { const v = min + (max - min) * i / 4; g.beginPath(); g.moveTo(pad.l, y(v)); g.lineTo(W - pad.r, y(v)); g.stroke();
    g.fillText(Math.round(v * 100) / 100 + (s.unit ? " " + s.unit : ""), 4, y(v) + 4); }
  const step = w / Math.max(1, n);
  (s.labels || []).forEach((l, i) => { if (n <= 16 || i % Math.ceil(n / 16) === 0) g.fillText(l, pad.l + step * i + 4, H - pad.b + 24); });
  s.series.forEach((ser, k) => {
    g.fillStyle = g.strokeStyle = cols[k % cols.length];
    if (s.chart_type === "line") {
      g.lineWidth = 4; g.beginPath();
      ser.values.forEach((v, i) => { const X = pad.l + step * i + step / 2; i ? g.lineTo(X, y(v)) : g.moveTo(X, y(v)); }); g.stroke();
    } else {
      const bw = step * 0.8 / s.series.length;
      ser.values.forEach((v, i) => { const X = pad.l + step * i + step * 0.1 + bw * k; g.fillRect(X, Math.min(y(v), y(0)), bw - 2, Math.abs(y(v) - y(0))); });
    }
    if (ser.name) g.fillText("■ " + ser.name, pad.l + k * 180, 24);
  });
}

// ---- the STOP button: on every screen while hardware is connected
const HWS = { on: false, any: false, el: null, t: 0 };
async function hwStopPoll() {
  if (HWS.t) return;
  const look = async () => { try { const r = await api("/peripherals"); HWS.any = (r.devices || []).some(d => d.connected); hwStopShow(!!r.estop); } catch {} };
  HWS.t = setInterval(look, 5000); look();
}
function hwStopShow(on) {
  HWS.on = on;
  if (!HWS.any && !on) { if (HWS.el) HWS.el.remove(); HWS.el = null; return; }
  if (!HWS.el) {
    HWS.el = document.createElement("button");
    HWS.el.id = "hwStop";
    HWS.el.style.cssText = "position:fixed;z-index:80;right:14px;bottom:84px;border-radius:999px;padding:12px 18px;font-weight:700;border:2px solid #fff;box-shadow:0 4px 18px rgba(0,0,0,.5)";
    HWS.el.onclick = async () => {
      if (!HWS.on) { try { await api("/peripherals/stop", { method: "POST", json: {} }); hwStopShow(true); } catch (e) { alertBox(e.message); } return; }
      if (!confirm(T("Release the emergency stop? Make sure nothing and no one is in the arm's way."))) return;
      try { await api("/peripherals/release", { method: "POST", json: { by: store.get("name", "") || "web chat" } }); hwStopShow(false); } catch (e) { alertBox(e.message); }
    };
    document.body.appendChild(HWS.el);
  }
  HWS.el.style.background = on ? "#4a4a4a" : "#d81f2a";
  HWS.el.style.color = "#fff";
  HWS.el.textContent = on ? T("Stopped · Release") : T("STOP");
}
if (!AVATAR_MODE) hwStopPoll();

// ---- Settings → Hardware: arms and other devices, their limits and poses, jogging
async function openHardware() {
  let r;
  try { r = await api("/peripherals"); } catch (e) { return alertBox(e.message); }
  const dev = r.devices || [];
  const d = dialog(`<h2>${icon("wrench")}Hardware</h2>
    <p class="sub">Robot arms and other devices plugged into the server by USB, or on the network. Stella moves them on her own, within each joint's limits and the speed cap.</p>
    ${r.estop ? `<div class="sub" style="color:#ff6b6b;margin:6px 0"><b>Emergency stop is on</b> (${esc(r.estop_by || "")})</div>` : ""}
    <div id="hwList">${dev.length ? "" : `<p class="sub">Nothing connected yet.</p>`}</div>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap"><button class="ghost" id="hwScan">${icon("refresh")}Scan USB</button>
      <input id="hwAddr" placeholder="Add by address, e.g. 192.168.1.60:7777" style="flex:1;min-width:200px"><button class="ghost" id="hwAdd">Connect</button></div>
    <label class="sub" style="display:block;margin-top:10px">Speed cap (% of each joint's top speed): <b id="hwCapV">${r.speed_cap}</b></label>
    <input type="range" id="hwCap" min="5" max="100" step="5" value="${r.speed_cap}">
    <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="hwAuto" style="width:auto" ${r.auto_usb ? "checked" : ""}>Connect microcontroller boards when they're plugged in</label>
    <label class="sub" style="display:block;margin-top:10px">Safety sensors: the arms stop and stay still while one is on (device names or Home Assistant entity ids, comma-separated)</label>
    <input id="hwSafety" placeholder="Workshop motion, binary_sensor.workshop_door" value="${esc((r.safety_sensors || []).join(", "))}">
    ${r.safety_blocked_by ? `<div class="sub" style="color:#ffb020">${T("Holding still:")} ${esc(r.safety_blocked_by)}</div>` : ""}
    <h3 class="hud" style="margin-top:12px">Cameras</h3>
    <p class="sub">StellAI cameras (firmware/stellai-cam) show up here when they connect. Each one is off until you turn it on; then ${esc(NAME())} can look through it when you ask, and watch for motion in your jobs.</p>
    <div id="hwCams" class="list"><p class="sub">…</p></div>
    <div class="btns"><button id="close">Close</button>${r.estop ? `<button class="primary" id="hwRel">Release the stop</button>` : `<button class="primary" id="hwStopNow" style="background:#d81f2a">STOP everything</button>`}</div>`);
  const q = s => d.querySelector(s);
  q("#close").onclick = () => d.remove();
  const list = q("#hwList");
  for (const x of dev) {
    const info = x.info || {}, pos = (x.position || {}).joints || {};
    const card = document.createElement("div");
    card.style.cssText = "border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:8px 0";
    card.innerHTML = `<div style="display:flex;gap:8px;align-items:center"><b style="flex:1" data-notr>${esc(x.name)}</b>
        <span class="sub">${esc(x.kind || "")} · ${x.connected ? "connected" : "not connected"}</span></div>
      <div class="sub" data-notr>${esc(x.address)}${info.firmware ? " · " + esc(info.firmware) : ""}</div>
      ${x.connected ? (info.joints || []).map(j => { const lim = (x.limits || {})[j.name] || [j.min, j.max];
        return `<div style="display:grid;grid-template-columns:90px 1fr 54px;gap:8px;align-items:center;margin-top:6px" data-notr>
          <span>${esc(j.name)}</span><input type="range" data-j="${esc(j.name)}" min="${lim[0]}" max="${lim[1]}" step="1" value="${pos[j.name] ?? j.home}">
          <span class="sub" data-v="${esc(j.name)}">${Math.round(pos[j.name] ?? j.home)}°</span></div>
          <div class="sub" style="margin-left:98px">limits <input data-lo="${esc(j.name)}" value="${lim[0]}" style="width:64px"> to <input data-hi="${esc(j.name)}" value="${lim[1]}" style="width:64px"> (the device allows ${j.min}…${j.max})</div>`; }).join("") : ""}
      ${x.connected && info.gripper ? `<div class="btns" style="justify-content:flex-start;margin-top:6px"><button class="ghost" data-g="open">Open gripper</button><button class="ghost" data-g="close">Close gripper</button></div>` : ""}
      ${x.connected && (info.joints || []).length ? `<div class="btns" style="justify-content:flex-start;flex-wrap:wrap;margin-top:6px"><button class="ghost" data-home>Home</button>
        ${Object.keys(x.poses || {}).map(p => `<button class="ghost" data-pose="${esc(p)}" data-notr>${esc(p)}</button>`).join("")}
        <input data-pname placeholder="Pose name" style="width:120px"><button class="ghost" data-psave>Save this pose</button>
        ${x.kind !== "camera" ? `<button class="ghost" data-teach>${icon("eye")}Teach the camera</button>` : ""}</div>` : ""}
      <div class="btns" style="justify-content:flex-start;margin-top:6px"><button class="ghost" data-save>Save limits</button><button class="ghost" data-forget>Forget</button></div>`;
    const cq = s => card.querySelector(s), cqa = s => card.querySelectorAll(s);
    const base = `/peripherals/${x.id}`;
    cqa("input[data-j]").forEach(sl => {
      sl.oninput = () => { cq(`[data-v="${sl.dataset.j}"]`).textContent = sl.value + "°"; };
      sl.onchange = async () => { try { await api(base + "/move", { method: "POST", json: { joints: { [sl.dataset.j]: +sl.value } } }); } catch (e) { alertBox(e.message); } };
    });
    cqa("[data-g]").forEach(b => b.onclick = async () => { try { await api(base + "/grip", { method: "POST", json: { value: b.dataset.g } }); } catch (e) { alertBox(e.message); } });
    if (cq("[data-home]")) cq("[data-home]").onclick = async () => { try { await api(base + "/home", { method: "POST", json: {} }); } catch (e) { alertBox(e.message); } };
    cqa("[data-pose]").forEach(b => b.onclick = async () => { try { await api(base + "/move", { method: "POST", json: { joints: x.poses[b.dataset.pose] } }); } catch (e) { alertBox(e.message); } });
    if (cq("[data-psave]")) cq("[data-psave]").onclick = async () => {
      const name = cq("[data-pname]").value.trim(); if (!name) return;
      const joints = {}; cqa("input[data-j]").forEach(sl => joints[sl.dataset.j] = +sl.value);
      try { await api(base, { method: "POST", json: { poses: { ...(x.poses || {}), [name]: joints } } }); d.remove(); openHardware(); } catch (e) { alertBox(e.message); }
    };
    if (cq("[data-teach]")) cq("[data-teach]").onclick = () => openArmEyes(x);
    cq("[data-save]").onclick = async () => {
      const limits = {}; cqa("input[data-lo]").forEach(i => { limits[i.dataset.lo] = [+i.value, +cq(`[data-hi="${i.dataset.lo}"]`).value]; });
      try { await api(base, { method: "POST", json: { limits } }); notice(T("Saved.")); } catch (e) { alertBox(e.message); }
    };
    cq("[data-forget]").onclick = async () => { try { await api(base, { method: "POST", json: { forget: true } }); d.remove(); openHardware(); } catch (e) { alertBox(e.message); } };
    list.appendChild(card);
  }
  q("#hwScan").onclick = async e => { e.target.disabled = true; try { const s = await api("/peripherals/scan", { method: "POST", json: {} }); d.remove(); openHardware(); if (!s.found.length) notice(T("No new devices found.")); } catch (er) { alertBox(er.message); e.target.disabled = false; } };
  q("#hwAdd").onclick = async () => { try { await api("/peripherals/connect", { method: "POST", json: { address: q("#hwAddr").value.trim() } }); d.remove(); openHardware(); } catch (e) { alertBox(e.message); } };
  q("#hwCap").oninput = () => { q("#hwCapV").textContent = q("#hwCap").value; };
  q("#hwCap").onchange = () => api("/peripherals/settings", { method: "POST", json: { speed_cap: +q("#hwCap").value } }).catch(e => alertBox(e.message));
  const drawCams = async () => {
    const box = q("#hwCams"); if (!box) return;
    const cams = ((await api("/cameras").catch(() => ({ cameras: [] }))).cameras || []).filter(c => c.source === "device");
    box.innerHTML = cams.length ? cams.map(c => `<div class="row" style="gap:6px;flex-wrap:wrap"><label style="display:flex;gap:6px;align-items:center;flex:1"><input type="checkbox" data-cam="${esc(c.device)}" style="width:auto" ${c.on ? "checked" : ""}><b>${esc(c.name)}</b>
      <span class="sub">${c.turns ? T("turns") + " · " : ""}${c.motion ? T("motion sensor") : ""}</span></label><input data-camroom="${esc(c.device)}" placeholder="${T("Room")}" value="${esc(c.room || "")}" style="width:140px"></div>`).join("")
      : `<p class="sub">${T("No StellAI cameras connected.")}</p>`;
    box.querySelectorAll("[data-cam]").forEach(el => el.onchange = () => api("/cameras/device", { method: "POST", json: { device: el.dataset.cam, on: el.checked } }).catch(e => alertBox(e.message)));
    box.querySelectorAll("[data-camroom]").forEach(el => el.onchange = () => api("/cameras/device", { method: "POST", json: { device: el.dataset.camroom, room: el.value.trim() } }).catch(e => alertBox(e.message)));
  };
  drawCams();
  q("#hwSafety").onchange = () => api("/peripherals/settings", { method: "POST", json: { safety_sensors: q("#hwSafety").value.split(",").map(x => x.trim()).filter(Boolean) } }).then(() => notice(T("Saved."))).catch(e => alertBox(e.message));
  q("#hwAuto").onchange = () => api("/peripherals/settings", { method: "POST", json: { auto_usb: q("#hwAuto").checked } }).catch(e => alertBox(e.message));
  if (q("#hwRel")) q("#hwRel").onclick = async () => { if (!confirm(T("Release the emergency stop? Make sure nothing and no one is in the arm's way."))) return;
    try { await api("/peripherals/release", { method: "POST", json: { by: "web chat" } }); d.remove(); openHardware(); hwStopShow(false); } catch (e) { alertBox(e.message); } };
  if (q("#hwStopNow")) q("#hwStopNow").onclick = async () => { try { await api("/peripherals/stop", { method: "POST", json: {} }); d.remove(); openHardware(); hwStopShow(true); } catch (e) { alertBox(e.message); } };
}

// ---- Settings → Screens: put something on the screens by hand (the same as asking Stella)
async function openScreensDialog() {
  let cams = [];
  try { cams = (await api("/home")).cameras || []; } catch {}
  const d = dialog(`<h2>${icon("image")}Screens</h2>
    <p class="sub">Put something on the avatar screens (TVs, projectors, displays). You can also just ask Stella: "show my calendar on the living room TV".</p>
    <label class="sub">Room (empty = every screen)</label><input id="scRoom" value="${esc(store.get("room", ""))}">
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap"><button class="ghost" id="scDash">Dashboard</button>
      ${cams.map(c => `<button class="ghost" data-cam="${esc(c.name)}" data-notr>${esc(c.name)}</button>`).join("")}</div>
    <input id="scUrl" placeholder="A web page or video address"><div class="btns" style="justify-content:flex-start"><button class="ghost" id="scWeb">Show the page</button></div>
    <div class="btns"><button id="scBack">Back to Stella</button><button id="close">Close</button></div>`);
  const q = s => d.querySelector(s), room = () => q("#scRoom").value.trim();
  const show = async body => { try { await api("/screens/show", { method: "POST", json: { room: room(), ...body } }); notice(T("Saved.")); } catch (e) { alertBox(e.message); } };
  q("#close").onclick = () => d.remove();
  q("#scDash").onclick = () => show({ what: "dashboard" });
  d.querySelectorAll("[data-cam]").forEach(b => b.onclick = () => show({ what: "camera", camera: b.dataset.cam }));
  q("#scWeb").onclick = () => show({ what: /youtu|\.(mp4|webm)/i.test(q("#scUrl").value) ? "video" : "web", url: q("#scUrl").value.trim() });
  q("#scBack").onclick = async () => { try { await api("/screens/back", { method: "POST", json: { room: room() } }); } catch (e) { alertBox(e.message); } };
}
