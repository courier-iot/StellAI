// ---------------------------------------------------------------- the avatar screen (/avatar)
const AV = { avatar: null, cfg: { style: "orb", voice: "", speed: 1, speak: true, speak_others: true, camera: "upper", voices: [] },
  remote: null, remoteUntil: 0, since: 0, micLevel: 0, captionTimer: 0 };
function avatarStatus(text) { const el = $("#avStatus"); if (el) { el.textContent = text || ""; el.style.display = text ? "" : "none"; } }
function avatarCaption(text, who = "stella") {
  const el = $("#caption"); if (!el) return;
  clearTimeout(AV.captionTimer);
  const t = String(text || "").replace(/```[\s\S]*?(```|$)/g, " [code] ").replace(/!\[[^\]]*\]\([^)]*\)/g, "").replace(/[*#`>]|(^|\s)_+|_+(\s|$)/g, "$1$2").replace(/\s+/g, " ").trim();
  const over = captionAt() === "over", max = over ? 260 : 3000;     // the window scrolls, so it can hold the whole answer
  el.innerHTML = t ? `<span class="who">${who === "you" ? "YOU" : esc(NAME().toUpperCase())}</span>${esc(t.length > max ? "…" + t.slice(-max) : t)}` : "";
  el.classList.toggle("on", !!t);
  if (t) el.scrollTop = el.scrollHeight;
  if (t && who === "stella" && !S.busy) AV.captionTimer = setTimeout(() => { if (!SPEAK.speaking && !S.busy) el.classList.remove("on"); }, 12000);
}
function updateAvatarState() {
  if (!AV.avatar) return;
  let st = "idle";
  if (MIC.rec) st = "listening";
  else if (SPEAK.speaking && (SPEAK.playing || SPEAK.queue.length)) st = "talking";
  else if (S.busy) st = S.streaming && S.streaming.text ? "talking" : "thinking";
  else if (AV.remote && Date.now() < AV.remoteUntil) st = AV.remote;
  AV.avatar.setState(st);
  if (typeof SHOW !== "undefined" && SHOW.media && SHOW.media.duck) SHOW.media.duck(st !== "idle");   // music dips while she's on
  const dotTxt = { idle: WAKE.det ? `Say “${wakeLabel()}”` : "", listening: "Listening…", thinking: "Thinking…", talking: "" }[st];
  const s = $("#avState"); if (s) s.textContent = dotTxt || "";
}
function animUrl(a) { return "/avatar/bin/animations/" + encodeURIComponent(a.file) + "?key=" + encodeURIComponent(KEY); }
const neonOf = c => ({ on: !!c.neon, glow: c.neon_glow || "#3dff9e", haze: c.neon_haze || "#ff3fb4", crowd: c.neon_crowd !== false });
function lightOn() { return AV.cfg.light === "on" || (AV.cfg.light === "auto" && (AV.slow || AV.autoLight)); }
// Phones, tablets and light-mode screens load a copy of the character with smaller textures (the server makes it once)
function liteChar() { return lightOn() || matchMedia("(pointer: coarse)").matches || new URLSearchParams(location.search).get("app") === "1"; }
async function loadAvatarConfig() {
  try { AV.cfg = await api("/avatar/config"); } catch (e) { avatarStatus("Couldn't load avatar settings: " + e.message); return; }
  AV.rev = AV.cfg.rev;
  SPEAK.enabled = AV.cfg.speak;
  const st = AV.cfg.status || {}, vs = st.voice || "", libs = st.libs || "";
  avatarStatus(vs && vs !== "ready" ? "Voice: " + vs + (vs.startsWith("failed") ? "" : "…")
    : libs.startsWith("failed") ? "Avatar files: " + libs : libs === "downloading" ? "Downloading avatar files…" : "");
  if ((vs && vs !== "ready" && !vs.startsWith("failed")) || libs === "downloading") setTimeout(loadAvatarConfig, 4000);
  if (!AV.avatar) return;
  AV.avatar.setCamera(AV.cfg.camera); AV.avatar.setHeight(AV.cfg.height_cm); AV.avatar.setLight(lightOn());
  AV.avatar.setGestures(AV.cfg.gestures);
  AV.avatar.setNeon(neonOf(AV.cfg));
  AV.avatar.setAnimations((AV.cfg.animations || []).map(a => ({ ...a, url: animUrl(a) })));
  if (AV.lite === undefined) AV.lite = liteChar();   // decided once per page, so she isn't reloaded mid-session
  const lite = AV.lite;
  await AV.avatar.setStyle(AV.cfg.style, "/avatar/bin/characters/" + encodeURIComponent(AV.cfg.character || "") + "?key=" + encodeURIComponent(KEY) + (lite ? "&lite=1" : ""),
    (AV.cfg.character || "") + "@" + (AV.cfg.model_v || "") + (lite ? "@lite" : ""));
  if (AV.loadingMsg && $("#avStatus").textContent === AV.loadingMsg) avatarStatus("");
  AV.loadingMsg = "";
  AV.avatar.setAnimations((AV.cfg.animations || []).map(a => ({ ...a, url: animUrl(a) })));
  if (libs !== "downloading") startWake();
}

// ---- wake word on this screen (the phone app's avatar screen uses the app's own)
const WAKE = { det: null, sig: "", error: "" };
function chime() {
  try { const ctx = SPEAK.audio(), now = ctx.currentTime;
    for (const [f, d] of [[880, 0], [1320, 0.09]]) { const o = ctx.createOscillator(), g = ctx.createGain(); o.frequency.value = f;
      g.gain.setValueAtTime(0, now + d); g.gain.linearRampToValueAtTime(0.12, now + d + 0.02); g.gain.exponentialRampToValueAtTime(0.001, now + d + 0.25);
      o.connect(g); g.connect(ctx.destination); o.start(now + d); o.stop(now + d + 0.3); } } catch {}
}
function wakeLabel() { const w = (AV.cfg.wake_words || []).find(x => x.id === AV.cfg.wake_word); return w ? w.label : "Hey Jarvis"; }
async function startWake() {
  const want = AV.cfg.wake && !document.body.classList.contains("inapp") && window.isSecureContext && !!navigator.mediaDevices;
  const sig = want ? AV.cfg.wake_word + "|" + AV.cfg.wake_sensitivity : "";
  if (sig === WAKE.sig) return;
  if (WAKE.det) { WAKE.det.stop(); WAKE.det = null; }
  WAKE.sig = sig; WAKE.error = "";
  if (!want) return;
  const id = AV.cfg.wake_word || "hey_jarvis";
  const custom = id.startsWith("custom:");
  try {
    const mod = await import("/avatar/avatar.js");
    WAKE.det = await mod.createWakeWord({
      modelUrl: custom ? "/wakewords/" + encodeURIComponent(id.slice(7)) + ".onnx" : "/avatar/lib/oww/" + id + "_v0.1.onnx",
      headers: custom ? { Authorization: "Bearer " + KEY } : {},
      threshold: 1 - AV.cfg.wake_sensitivity,
      isBusy: () => !!MIC.rec, isSpeaking: () => SPEAK.speaking,
      onWake: async (score) => {
        // several screens in different rooms: only the one that heard it best answers
        if (store.get("room", "")) { try { const w = await api("/avatar/wake", { method: "POST", json: { screen: CLIENT_ID, level: score || 0, room: store.get("room", "") } }); if (!w.answer) return; } catch {} }
        chime(); if (SPEAK.speaking) SPEAK.cancel(); if (!MIC.rec) micToggle(); },
      bargeIn: () => !!AV.cfg.barge_in, onBargeIn: () => { SPEAK.cancel(); if (S.busy) stop(); if (!MIC.rec) micToggle({ followup: true }); },
      onError: e => { WAKE.error = e.message; },
    });
  } catch (e) { WAKE.error = e.message; WAKE.sig = ""; avatarStatus("Wake word: " + e.message + " (use the microphone button or Space)"); }
}
// Which replies this screen says out loud (saved on this screen only): by default only conversations held
// on this screen, so a reply isn't spoken twice by the phone and the computer at the same time.
const SPEAK_FROM = [["this", "Only conversations on this screen"], ["phone", "This screen and the StellAI phone app"], ["all", "Every device (phone app, desktop chat, other avatar screens)"]];
const OWN_SOURCE = new URLSearchParams(location.search).get("src") || "";   // the phone app that shows this page
const CAPTION_AT = [["below", "In a small window below her"], ["side", "In a small window beside her"], ["over", "Over her, like film subtitles"], ["off", "Off"]];
function captionAt() { const v = store.get("avatarCaption", "below"); return CAPTION_AT.some(c => c[0] === v) ? v : "below"; }
function applyCaptionAt() { document.body.dataset.cap = captionAt(); }
function speakFrom() { return store.get("avatarSpeakFrom", OWN_SOURCE ? "this" : "this"); }
function speaksFor(ev) {
  if (OWN_SOURCE && ev.source === OWN_SOURCE) return true;          // the phone this screen runs in
  const f = speakFrom();
  return f === "all" || (f === "phone" && ev.device === "phone");
}
// The morning briefing on an avatar screen: said section by section. While she talks, say (after the wake word)
// "skip" / "next", "repeat", "more on that" (asks her about that part in the chat) or "stop".
const BRIEF = { active: false, sections: [], i: 0 };
const BRIEF_WORDS = /^\s*(skip|next|repeat|again|say that again|more on that|tell me more|more about that|stop|that'?s enough|enough)\b/i;
function briefingStart(sections) {
  if (!sections.length) return;
  BRIEF.active = true; BRIEF.sections = sections; BRIEF.i = 0; briefingPlay();
}
function briefingPlay() {
  if (!BRIEF.active) return;
  const sec = BRIEF.sections[BRIEF.i];
  if (!sec) return briefingStop();
  avatarCaption(sec.text, "stella"); avatarStatus(sec.id === "hello" ? "Morning briefing" : sec.title);
  SPEAK.enabled = true; SPEAK.cancel();
  SPEAK.onIdle = () => { if (!BRIEF.active || MIC.rec) return; BRIEF.i++; setTimeout(briefingPlay, 600); };
  SPEAK.say(sec.text);
}
function briefingStop() { BRIEF.active = false; SPEAK.onIdle = null; avatarStatus(""); }
function briefingCommand(text) {
  const t = text.toLowerCase();
  if (/stop|enough/.test(t)) { SPEAK.cancel(); briefingStop(); return; }
  if (/repeat|again/.test(t)) return briefingPlay();
  if (/more/.test(t)) {
    const sec = BRIEF.sections[BRIEF.i] || {}; briefingStop();
    $("#input").value = `Tell me more about this from my morning briefing: ${sec.text || ""}`; S.voiceNext = !!AV.cfg.speak; return send();
  }
  BRIEF.i++; briefingPlay();      // skip / next
}
// Game detect mode: an avatar screen on the gaming PC itself (opened from this computer) pauses its 3D character and
// wake word while the game runs, so the game gets the graphics card; screens elsewhere (the CM5 display) carry on.
const ON_THIS_PC = ["127.0.0.1", "localhost", "[::1]", "::1"].includes(location.hostname);
function gamePause(on) {
  if (!AVATAR_MODE || !ON_THIS_PC || !!AV.gamePaused === on) return;
  AV.gamePaused = on;
  if (on) { try { AV.avatar && AV.avatar.destroy && AV.avatar.destroy(); } catch {} AV.avatar = null;
    if (WAKE.det) { WAKE.det.stop(); WAKE.det = null; } WAKE.sig = ""; avatarStatus("Paused while you play"); }
  else { avatarStatus(""); startAvatarScreen().catch(e => avatarStatus("Avatar: " + e.message)); }
}
async function pollAvatarEvents() {
  try {
    const r = await api("/avatar/events?since=" + AV.since);
    const first = !AV.polled; AV.polled = true; AV.since = r.seq;
    // something changed in the shared bin or the settings (on any screen, or files dropped on the server): reload
    if (r.avatar_rev && AV.rev && r.avatar_rev !== AV.rev && AV.avatar && !document.querySelector(".overlay")) { AV.rev = r.avatar_rev; loadAvatarConfig(); }
    gamePause(!!r.game);
    if (first) { screenCatchUp(); hwStopPoll(); return; }      // don't replay what happened before this screen opened (but show what's on)
    for (const ev of r.events) {
      if (ev.source === CLIENT_ID) continue;
      if (ev.state === "reply") {
        AV.remote = null; avatarCaption(ev.text, "stella"); AV.avatar && AV.avatar.react(ev.text);
        // a screen that was asleep (phone app in the background) catches up quietly instead of reading out old replies
        const fresh = !document.hidden && (!r.now || !ev.ts || r.now - ev.ts < 25);
        if (AV.cfg.speak && ev.text && fresh && speaksFor(ev)) { SPEAK.cancel(); SPEAK.say(ev.text); }
      } else if (ev.state === "announce" || ev.state === "briefing") {
        if (ev.room && store.get("room", "") && ev.room.toLowerCase() !== store.get("room", "").toLowerCase()) continue;   // another room's
        if (!AVATAR_MODE || !(!r.now || !ev.ts || r.now - ev.ts < 60)) continue;
        if (ev.state === "announce") { avatarCaption(ev.text, "stella"); SPEAK.enabled = true; SPEAK.cancel(); SPEAK.say(ev.text); }
        else briefingStart(ev.sections || []);
      } else if (ev.state === "show" || ev.state === "show_end" || ev.state === "media") { screenShowEvent(ev, r.now); }
      else if (ev.state === "look") { if (!r.now || !ev.ts || r.now - ev.ts < 15) screenLook(ev); }
      else if (ev.state === "estop") { hwStopShow(ev.text === "on"); }
      else if (ev.state === "idle") { AV.remote = null; }
      else if (ev.state === "gesture") { AV.avatar && AV.avatar.queue && AV.avatar.queue(ev.text); }
      else { if (ev.state === "listening" || ev.state === "thinking") morningCheck();
        AV.remote = ev.state; AV.remoteUntil = Date.now() + (ev.state === "thinking" ? 120000 : 15000);
        if (ev.state === "listening") avatarCaption("…", "you"); }
    }
  } catch {}
}
// ---- wake-ups: her wake-up animation (the jumpscare) when the screen opens (avatar.js), when it comes back after
// 5+ minutes asleep or in the background, and on the first chat of the morning (4 am to noon), once a day per screen
const WOKE = { hiddenAt: 0 };
function localDay() { const d = new Date(); return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`; }
function isMorning() { const h = new Date().getHours(); return h >= 4 && h < 12; }
function avatarWake() {
  if (!AV.avatar || !AV.avatar.queue) return;
  if (isMorning()) store.set("avatarMorning", localDay());
  AV.avatar.queue("wake");
}
function morningCheck() { if (AVATAR_MODE && isMorning() && store.get("avatarMorning", "") !== localDay()) avatarWake(); }
document.addEventListener("visibilitychange", () => {
  if (!AVATAR_MODE) return;
  if (document.hidden) WOKE.hiddenAt = Date.now();
  else if (WOKE.hiddenAt && Date.now() - WOKE.hiddenAt > 5 * 60_000) { WOKE.hiddenAt = 0; avatarWake(); }
  else WOKE.hiddenAt = 0;
});

// ---- Stella's wake-up alarms (set_wake_alarm): she rings them herself on every avatar screen with a beeping tone,
// her wake-up animation and her voice, until you tap "I'm up" or "Snooze" (or say it). They also ring on the
// phones as reminders, so you're woken even with no screen on. An alarm missed by more than 30 minutes is skipped.
const ALARM = { ringing: null, beep: 0, check: 0, talk: 0, scare: 0, stopAt: 0, answered: new Set() };
const ALARM_WORDS = /\b(i'?m (up|awake)|i am (up|awake)|stop( the alarm)?|turn (it )?off|snooze|five more|5 more|ok(ay)?,? i'?m)\b/i;
async function checkAlarms() {
  if (!AVATAR_MODE || !KEY || KIOSK.on) return;
  let r; try { r = await api("/reminders"); } catch { return; }
  const now = r.now || Date.now(), list = r.reminders || [];
  if (ALARM.ringing) {        // answered on another screen or a phone: stop here too
    const a = list.find(x => x.id === ALARM.ringing.id);
    if (!a || a.done || a.due_at !== ALARM.ringing.due_at) alarmStop();
    return;
  }
  const due = list.find(x => x.alarm && !x.done && x.due_at <= now && now - x.due_at < 30 * 60_000 && !ALARM.answered.has(x.id + ":" + x.due_at));
  if (due) alarmRing(due);
}
function alarmBeep() {
  if (SPEAK.speaking) return;                      // quiet while she talks
  const ctx = SPEAK.audio(); if (ctx.state === "suspended") { ctx.resume().catch(() => {}); }
  const t0 = ctx.currentTime;
  for (const [at, f] of [[0, 880], [0.18, 880], [0.36, 1175]]) {
    const o = ctx.createOscillator(), g = ctx.createGain();
    o.type = "square"; o.frequency.value = f; g.gain.setValueAtTime(0.0001, t0 + at);
    g.gain.exponentialRampToValueAtTime(0.18, t0 + at + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t0 + at + 0.14);
    o.connect(g); g.connect(ctx.destination); o.start(t0 + at); o.stop(t0 + at + 0.16);
  }
}
function alarmSay() {
  const a = ALARM.ringing; if (!a) return;
  const time = new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  const extra = a.text && !/^wake up$/i.test(a.text) ? ` ${a.text}.` : "";
  const line = `Wake up! It's ${time}.${extra}`;
  avatarCaption(line, "stella");
  if (AV.cfg && AV.cfg.speak !== false) { SPEAK.enabled = true; SPEAK.say(line); }
}
function alarmRing(a) {
  ALARM.ringing = a; ALARM.stopAt = Date.now() + 15 * 60_000;
  $("#alarmTime").textContent = new Date(a.due_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  $("#alarmWhat").textContent = a.text || "Wake up";
  $("#alarm").classList.add("on");
  if (AV.avatar && AV.avatar.queue) AV.avatar.queue("wake");
  alarmSay();
  ALARM.beep = setInterval(alarmBeep, 1100);
  ALARM.talk = setInterval(alarmSay, 45_000);
  ALARM.scare = setInterval(() => AV.avatar && AV.avatar.queue && AV.avatar.queue("wake"), 90_000);
  ALARM.check = setInterval(() => { if (Date.now() > ALARM.stopAt) alarmStop(); else checkAlarms(); }, 5000);
}
function alarmStop() {
  const a = ALARM.ringing; if (!a) return;
  ALARM.answered.add(a.id + ":" + a.due_at); ALARM.ringing = null;
  for (const k of ["beep", "talk", "scare", "check"]) { clearInterval(ALARM[k]); ALARM[k] = 0; }
  $("#alarm").classList.remove("on"); SPEAK.cancel();
}
async function alarmAnswer(snooze) {
  const a = ALARM.ringing; if (!a) return;
  alarmStop();
  try { await api("/reminders/" + a.id, { method: "POST", json: snooze ? { snooze_minutes: 9 } : { done: true } }); } catch {}
  const line = snooze ? "Okay, nine more minutes." : ["Good morning!", "Morning, sleepyhead!", "Rise and shine!"][Math.floor(Math.random() * 3)];
  avatarCaption(line, "stella"); if (AV.cfg && AV.cfg.speak !== false) SPEAK.say(line);
  if (!snooze && AV.avatar && AV.avatar.queue) AV.avatar.queue("greeting");
}
const cmToFtIn = cm => { const inches = Math.round(cm / 2.54); return `${Math.floor(inches / 12)}′${inches % 12}″`; };
const WHEN = [["idle", "While idle"], ["wake", "Waking up (opens, mornings, alarms)"], ["greeting", "Saying hello"], ["farewell", "Saying goodbye"],
  ["greeting+farewell", "Hello and goodbye"], ["quiet", "Bored (10 quiet minutes)"], ["happy", "When she's happy"],
  ["surprise", "When she's surprised"], ["kiss", "Love / goodnight"], ["dance", "When asked to dance"],
  ["sleep", "Sleeping: settling down (20 min)"], ["sleeping", "Sleeping: the loop"],
  ["sleepend", "Sleeping: getting back up"], ["off", "Off"]];
const whenOptions = cur => (WHEN.some(w => w[0] === cur) || !cur ? WHEN : WHEN.concat([[cur, cur.split("+").map(x => (WHEN.find(w => w[0] === x) || [0, x])[1]).join(" + ")]]))
  .map(([v, l]) => `<option value="${v}" ${cur === v ? "selected" : ""}>${l}</option>`).join("");
function openAvatarSettings() {
  const c = AV.cfg;
  const anims = c.animations || [];
  const d = dialog(`<h2>${icon("sparkle")}Avatar</h2>
    <label class="sub">Look</label>
    <div style="display:flex;gap:8px;margin:4px 0 10px"><button id="stOrb" class="${c.style === "orb" ? "primary" : ""}">Space orb</button>
      <button id="stVrm" class="${c.style === "vrm" ? "primary" : ""}">3D character</button></div>
    ${(c.characters || []).length ? `<label class="sub">Character</label><div style="display:flex;gap:8px;margin:4px 0 6px"><select id="chr">${c.characters.map(ch =>
      `<option value="${esc(ch.file)}" ${c.character === ch.file ? "selected" : ""}>${esc(ch.name)} (${Math.round(ch.size / 1e6)} MB)</option>`).join("")}</select></div>` : ""}
    <div class="sub">${c.has_model ? "" : "No character yet."} Use a female <b>.vrm</b> character: make one free in
      <a href="https://vroid.com/en/studio" target="_blank" rel="noopener">VRoid Studio</a>, or download one whose license allows it from
      <a href="https://hub.vroid.com/en" target="_blank" rel="noopener">VRoid Hub</a>.
      <div style="display:flex;gap:8px;margin-top:6px"><button id="upl">${c.has_model ? "Add another character…" : "Upload character…"}</button>${c.has_model ? `<button class="ghost" id="rm">Remove this one</button>` : ""}</div>
      <input type="file" id="vrmFile" accept=".vrm" hidden><div id="uplState"></div>
      <p class="sub" style="margin-top:8px">${icon("folder")}<b>Shared folder</b> on the server: <code>${esc(c.bin || "")}</code><br>Drop <code>.vrm</code> files in <code>characters</code> and
      <code>.vrma</code>/<code>.fbx</code> in <code>animations</code> (add <code>@wake</code>, <code>@greeting</code>, <code>@farewell</code>, <code>@quiet</code>, <code>@happy</code> or <code>@dance</code> to a file name to choose when it plays; join several with <code>+</code>). Every screen picks up new, changed and deleted files within seconds.</p></div>
    <label class="sub" style="display:block;margin-top:10px">Height: <b id="hv">${cmToFtIn(c.height_cm)}</b> <span id="hcm">(${(+c.height_cm).toFixed(0)} cm)</span></label>
    <input id="ht" type="range" min="140" max="200" step="0.5" value="${c.height_cm}">
    <label class="sub" style="display:block;margin-top:10px">Camera</label>
    <select id="cam">${[["face", "Face close-up"], ["upper", "Head and shoulders"], ["full", "Whole body"]].map(([v, l]) => `<option value="${v}" ${c.camera === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    <h3 class="hud" style="margin-top:16px">Neon glow</h3>
    <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="neon" style="width:auto" ${c.neon ? "checked" : ""}> Neon look: glowing edges, coloured back lights and a dark stage</label>
    <div style="display:flex;gap:16px;align-items:center;margin:6px 0">
      <label class="sub" style="display:flex;gap:6px;align-items:center">Glow <input type="color" id="ng" value="${esc(neonOf(c).glow)}" style="width:52px;height:32px;padding:2px"></label>
      <label class="sub" style="display:flex;gap:6px;align-items:center">Haze <input type="color" id="nh" value="${esc(neonOf(c).haze)}" style="width:52px;height:32px;padding:2px"></label></div>
    <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="ncr" style="width:auto" ${neonOf(c).crowd ? "checked" : ""}> Dancing silhouettes behind her</label>
    <p class="sub">Glowing edges and the outline work best on toon-shaded characters (VRoid ones are). Changes show straight away; Save keeps them.</p>
    <h3 class="hud" style="margin-top:16px">Animations</h3>
    <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="ges" style="width:auto" ${c.gestures ? "checked" : ""}> Built-in gestures (wave, look around, head tilt, stretch…)</label>
    <div class="sub" style="margin:4px 0">Try: ${["Wave", "Look around", "Head tilt", "Weight shift", "Shoulder roll", "Stretch", "Bounce", "Blow a kiss", "Hip sway"].map(g => `<button class="ghost" data-try="${g}" style="padding:3px 8px;margin:2px">${g}</button>`).join("")}</div>
    <div class="list" id="animList">${anims.map(a => `<div class="row" data-id="${a.id}"><span class="t">${esc(a.name)} <span class="sub">.${a.type}</span></span>
      <select data-when="${a.id}" style="width:auto">${whenOptions(a.when)}</select>
      <button class="ghost" data-play="${a.id}" title="Play">${icon("play", "solo")}</button><button class="ghost" data-adel="${a.id}" title="Delete">${icon("close", "solo")}</button></div>`).join("")
      || `<p class="sub">No uploaded animations yet. Add <b>.vrma</b> files (VRoid Hub, BOOTH) or Mixamo <b>.fbx</b> files (download "Without Skin").</p>`}</div>
    <div style="display:flex;gap:8px;align-items:center;margin-top:6px"><button id="anUp">Add animation…</button>
      <select id="anWhen" style="width:auto">${WHEN.filter(w => w[0] !== "off").map(([v, l]) => `<option value="${v}">${l}</option>`).join("")}</select>
      <input type="file" id="anFile" accept=".vrma,.fbx" multiple hidden></div><div id="anState" class="sub"></div>
    <h3 class="hud" style="margin-top:16px">Voice</h3>
    <select id="eng" style="margin-bottom:6px"><option value="piper" ${c.engine !== "kokoro" ? "selected" : ""}>Piper: fast, works everywhere</option>
      ${c.kokoro_available ? `<option value="kokoro" ${c.engine === "kokoro" ? "selected" : ""}>Kokoro: more natural (one-time download ~175 MB)</option>` : ""}</select>
    ${c.engine === "kokoro" && (c.status || {}).kokoro && c.status.kokoro !== "ready" ? `<p class="sub">Kokoro: ${esc(c.status.kokoro)}… (Piper speaks until it's ready)</p>` : ""}
    <div id="kokBox" style="display:${c.engine === "kokoro" ? "flex" : "none"};gap:8px;margin-bottom:6px"><select id="kv">${(c.kokoro_voices || []).map(v => `<option value="${v.id}" ${c.kokoro_voice === v.id ? "selected" : ""}>${esc(v.label)}</option>`).join("")}</select></div>
    <div id="piperBox" style="display:${c.engine === "kokoro" ? "none" : "flex"};gap:8px"><select id="vc">${(c.voices || []).map(v => `<option value="${v.id}" ${c.voice === v.id ? "selected" : ""}>${esc(v.label)}</option>`).join("")}</select></div>
    <button id="hear" style="margin-top:6px">${icon("play")}Hear this voice</button>
    <label class="sub" style="display:block;margin-top:10px">Speaking speed: <span id="spv">${(+c.speed).toFixed(2)}×</span></label>
    <input id="sp" type="range" min="0.7" max="1.4" step="0.05" value="${c.speed}">
    <label style="display:flex;gap:8px;align-items:center;margin-top:10px"><input type="checkbox" id="spk" style="width:auto" ${c.speak ? "checked" : ""}> Speak replies out loud</label>
    <label class="sub" style="display:block;margin-top:8px">Which replies this screen speaks (this screen only)</label>
    <select id="oth">${SPEAK_FROM.map(([v, l]) => `<option value="${v}" ${speakFrom() === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    <label class="sub" style="display:block;margin-top:8px">Subtitles (this screen only)</label>
    <select id="capAt">${CAPTION_AT.map(([v, l]) => `<option value="${v}" ${captionAt() === v ? "selected" : ""}>${l}</option>`).join("")}</select>
    <h3 class="hud" style="margin-top:16px">Conversation</h3>
    <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="fu" style="width:auto" ${c.followup ? "checked" : ""}> Keep listening after she answers, so you can reply without the wake word ("thanks" or "that's all" ends it)</label>
    <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="bi" style="width:auto" ${c.barge_in ? "checked" : ""}> Interrupt her by talking (best with a speakerphone that cancels echo)</label>
    <h3 class="hud" style="margin-top:16px">Wake word</h3>
    <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="wk" style="width:auto" ${c.wake ? "checked" : ""}> Listen for a wake word on this screen</label>
    <div style="display:flex;gap:8px;margin-top:6px"><select id="ww">${(c.wake_words || []).map(w => `<option value="${esc(w.id)}" ${c.wake_word === w.id ? "selected" : ""}>${esc(w.label)}</option>`).join("")}</select></div>
    <label class="sub" style="display:block;margin-top:8px">Sensitivity: <span id="wsv">${Math.round(c.wake_sensitivity * 100)}%</span> (higher hears you more easily, but triggers by mistake more often)</label>
    <input id="ws" type="range" min="0.2" max="0.9" step="0.05" value="${c.wake_sensitivity}">
    <p class="sub">${WAKE.det ? "Listening for the wake word now." : WAKE.error ? "Wake word unavailable: " + esc(WAKE.error) : !window.isSecureContext ? "Needs a secure page for the microphone (see the microphone button)." : ""}</p>
    <h3 class="hud" style="margin-top:16px">Performance</h3>
    <select id="lt"><option value="auto" ${c.light === "auto" ? "selected" : ""}>Light mode: automatic${AV.slow || AV.autoLight ? " (on for this device)" : ""}</option>
      <option value="on" ${c.light === "on" ? "selected" : ""}>Light mode: on (Raspberry Pi, old phones)</option><option value="off" ${c.light === "off" ? "selected" : ""}>Light mode: off (best quality)</option></select>
    <p class="sub">Running at ${Math.round(AV.avatar ? AV.avatar.fps() : 0)} frames a second. Settings are saved on the server, so every avatar screen uses them.</p>
    <div class="btns"><button id="close">Close</button><button class="primary" id="save">Save</button></div>`);
  let style = c.style;
  const $d = q => d.querySelector(q);
  const neonNow = () => ({ on: $d("#neon").checked, glow: $d("#ng").value, haze: $d("#nh").value, crowd: $d("#ncr").checked });
  for (const id of ["#neon", "#ng", "#nh", "#ncr"]) $d(id).addEventListener("input", () => AV.avatar && AV.avatar.setNeon(neonNow()));
  const mark = () => { $d("#stOrb").className = style === "orb" ? "primary" : ""; $d("#stVrm").className = style === "vrm" ? "primary" : ""; };
  $d("#stOrb").onclick = () => { style = "orb"; mark(); };
  $d("#stVrm").onclick = () => { style = "vrm"; mark(); if (!c.has_model) $d("#vrmFile").click(); };
  $d("#sp").oninput = e => { $d("#spv").textContent = (+e.target.value).toFixed(2) + "×"; };
  $d("#ws").oninput = e => { $d("#wsv").textContent = Math.round(e.target.value * 100) + "%"; };
  $d("#ht").oninput = e => { $d("#hv").textContent = cmToFtIn(+e.target.value); $d("#hcm").textContent = `(${(+e.target.value).toFixed(0)} cm)`;
    if (AV.avatar) AV.avatar.setHeight(+e.target.value); };
  $d("#upl").onclick = () => $d("#vrmFile").click();
  $d("#vrmFile").onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    $d("#uplState").textContent = `Uploading ${Math.round(f.size / 1e6)} MB…`;
    try { AV.cfg = await api("/avatar/model?name=" + encodeURIComponent(f.name), { method: "PUT", body: f, headers: { "Content-Type": "model/gltf-binary" } });
      d.remove(); if (AV.avatar) await AV.avatar.setStyle("orb"); loadAvatarConfig(); }
    catch (err) { $d("#uplState").textContent = "Couldn't upload: " + err.message; }
  };
  if ($d("#rm")) $d("#rm").onclick = async () => { const ch = $d("#chr") ? $d("#chr").value : true;
    AV.cfg = await api("/avatar/config", { method: "POST", json: { remove_model: ch } }); d.remove(); loadAvatarConfig(); };
  d.querySelectorAll("[data-try]").forEach(b => b.onclick = () => { if (!AV.avatar || AV.avatar.style !== "vrm") return alertBox("Gestures are for the 3D character."); AV.avatar.play(b.dataset.try); });
  d.querySelectorAll("[data-play]").forEach(b => b.onclick = () => { if (AV.avatar && !AV.avatar.play(b.dataset.play)) alertBox("That animation couldn't be loaded on this character (or the 3D character isn't showing)."); });
  d.querySelectorAll("[data-when]").forEach(sel => sel.onchange = async () => {
    try { await api("/avatar/anims/" + sel.dataset.when, { method: "POST", json: { when: sel.value } }); } catch (e) { alertBox(e.message); } });
  d.querySelectorAll("[data-adel]").forEach(b => b.onclick = async () => {
    try { await api("/avatar/anims/" + b.dataset.adel, { method: "POST", json: { delete: true } }); b.closest(".row").remove(); } catch (e) { alertBox(e.message); } });
  $d("#anUp").onclick = () => $d("#anFile").click();
  $d("#anFile").onchange = async e => {
    for (const f of e.target.files) {
      const ext = (f.name.split(".").pop() || "").toLowerCase(), name = f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ");
      $d("#anState").textContent = `Uploading ${f.name}…`;
      try { await api(`/avatar/anims?type=${ext}&when=${$d("#anWhen").value}&name=${encodeURIComponent(name)}`, { method: "PUT", body: f, headers: { "Content-Type": "application/octet-stream" } }); }
      catch (err) { $d("#anState").textContent = `${f.name}: ${err.message}`; return; }
    }
    d.remove(); await loadAvatarConfig(); openAvatarSettings();
  };
  $d("#eng").onchange = e => { const k = e.target.value === "kokoro"; $d("#kokBox").style.display = k ? "flex" : "none"; $d("#piperBox").style.display = k ? "none" : "flex"; };
  $d("#hear").onclick = () => {
    const was = SPEAK.enabled; SPEAK.enabled = true; SPEAK.cancel();
    const prev = { voice: AV.cfg.voice, speed: AV.cfg.speed, engine: AV.cfg.engine, kokoro_voice: AV.cfg.kokoro_voice };
    Object.assign(AV.cfg, { voice: $d("#vc").value, speed: +$d("#sp").value, engine: $d("#eng").value, kokoro_voice: $d("#kv") ? $d("#kv").value : prev.kokoro_voice });
    SPEAK.say(`Hi, I'm ${NAME()}. It's 3:30 and the board is running at 5V. This is how I sound.`);
    Object.assign(AV.cfg, prev); SPEAK.enabled = was;
  };
  $d("#close").onclick = () => { d.remove(); if (AV.avatar) { AV.avatar.setHeight(AV.cfg.height_cm); AV.avatar.setNeon(neonOf(AV.cfg)); } };
  $d("#save").onclick = async () => {
    try {
      AV.cfg = await api("/avatar/config", { method: "POST", json: { style, character: $d("#chr") ? $d("#chr").value : undefined, camera: $d("#cam").value, voice: $d("#vc").value,
        speed: +$d("#sp").value, speak: $d("#spk").checked, height_cm: +$d("#ht").value,
        gestures: $d("#ges").checked, wake: $d("#wk").checked, engine: $d("#eng").value, kokoro_voice: $d("#kv") ? $d("#kv").value : undefined,
        followup: $d("#fu").checked, barge_in: $d("#bi").checked, wake_word: $d("#ww").value, wake_sensitivity: +$d("#ws").value, light: $d("#lt").value,
        neon: $d("#neon").checked, neon_glow: $d("#ng").value, neon_haze: $d("#nh").value, neon_crowd: $d("#ncr").checked } });
      store.set("avatarSpeakFrom", $d("#oth").value);
      store.set("avatarCaption", $d("#capAt").value); applyCaptionAt();
      d.remove(); loadAvatarConfig();
    } catch (e) { alertBox(e.message); }
  };
}
async function startAvatarScreen() {
  document.body.classList.add("avatar");
  $("#input").placeholder = "Message " + NAME() + "…  (or press Space to talk)";
  if (new URLSearchParams(location.search).get("app") === "1") document.body.classList.add("inapp");
  applyCaptionAt();
  await pollAvatarEvents();      // remember where the event list is now, so nothing that happens while loading is missed
  const mod = await import("/avatar/avatar.js");
  AV.slow = mod.looksLikeSlowDevice();
  try { AV.cfg = await api("/avatar/config"); } catch {}
  AV.avatar = mod.createAvatar($("#avatarHost"), { camera: AV.cfg.camera, height: AV.cfg.height_cm, light: lightOn(), gestures: AV.cfg.gestures,
    neon: neonOf(AV.cfg), stageHost: $("#stage"),
    onError: e => avatarStatus("3D character: " + e.message + " (showing the orb)"), onInfo: m => avatarStatus(m),
    onProgress: (got, total) => { AV.loadingMsg = total ? `Loading ${NAME()}'s 3D character… ${Math.round(got / 1e6)} of ${Math.round(total / 1e6)} MB`
      : `Loading ${NAME()}'s 3D character… ${Math.round(got / 1e6)} MB`; avatarStatus(AV.loadingMsg); } });
  await AV.avatar.setStyle("orb");
  // The page is running: tell the phone app now. The 3D character can take a while longer on mobile data;
  // the orb shows (with download progress) until she's ready.
  try { window.StellaiApp && window.StellaiApp.ready(); } catch {}
  loadAvatarConfig().catch(e => avatarStatus("Avatar: " + e.message));
  // Automatic light mode: switch on if this device draws too slowly
  setTimeout(() => { if (AV.avatar && AV.cfg.light === "auto" && !AV.slow && AV.avatar.fps() < 32) { AV.autoLight = true; AV.avatar.setLight(true); } }, 8000);
  // Browsers only allow sound after a tap: ask once if needed
  const ctx = SPEAK.audio();
  if (ctx.state === "suspended") {
    $("#tapStart").style.display = "flex";
    const go = async () => { try { await ctx.resume(); } catch {} $("#tapStart").style.display = "none"; };
    $("#tapStart").onclick = go; document.addEventListener("keydown", go, { once: true });
  }
  setInterval(pollAvatarEvents, 1000); pollAvatarEvents();
  $("#alarmUp").onclick = () => alarmAnswer(false); $("#alarmSnooze").onclick = () => alarmAnswer(true);
  if (isMorning()) store.set("avatarMorning", localDay());      // opening the screen in the morning was the wake-up
  setInterval(checkAlarms, 20_000); setTimeout(checkAlarms, 3000);
  (function loop() {
    if (AV.avatar) { AV.avatar.setLevel(MIC.rec ? AV.micLevel * 0.6 : SPEAK.level()); if (!MIC.rec) { const v = SPEAK.visemes(); if (v) AV.avatar.setVisemes(v); } updateAvatarState(); }
    requestAnimationFrame(loop);
  })();
  $("#avChat").onclick = () => document.body.classList.toggle("showchat");
  $("#avNew").onclick = () => { newChat(); avatarCaption(""); };
  $("#avSet").onclick = openAvatarSettings;
  $("#avFull").onclick = () => { document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen().catch(() => {}); };
  // Space bar: push to talk (when not typing)
  document.addEventListener("keydown", e => { if (e.code === "Space" && document.activeElement !== $("#input") && !e.repeat && !document.querySelector(".overlay")) { e.preventDefault(); micToggle(); } });
}

$("#mic").onclick = micToggle;

// ---- Kiosk screens (0.54): a shop counter or front desk. No settings button, no household alarms; a fresh
// conversation (and the greeting) after a few quiet minutes, so the next customer never sees the last one's chat.
const KIOSK = { on: false, reset: 5, greeting: "", last: Date.now() };
async function kioskCheck() {
  if (!AVATAR_MODE) return;
  let me; try { me = (await api("/devices/me")).device; } catch { return; }
  if (!me || !me.kiosk) return;
  Object.assign(KIOSK, { on: true, reset: me.kiosk.reset_minutes || 5, greeting: me.kiosk.greeting || "", last: Date.now() });
  document.body.classList.add("kiosk");
  kioskFresh();
}
function kioskFresh() { newChat(); avatarCaption(KIOSK.greeting || ""); KIOSK.last = Date.now(); }
setInterval(() => {
  if (!KIOSK.on) return;
  if (S.busy) { KIOSK.last = Date.now(); return; }
  if (S.current && Date.now() - KIOSK.last > KIOSK.reset * 60000) kioskFresh();
}, 15000);
document.addEventListener("pointerdown", () => { KIOSK.last = Date.now(); }, true);
document.addEventListener("keydown", () => { KIOSK.last = Date.now(); }, true);

async function start() {
  if (!KEY) { askKey(); return; }
  S.current = store.get("current", "") || null;
  renderBar(); renderMsgs();
  // The avatar starts straight away: the chat history below can take a while on a new device or a slow connection
  if (AVATAR_MODE && !AV.avatar) {
    $("#avName").textContent = NAME().toUpperCase();
    startAvatarScreen().then(() => { try { window.StellaiApp && window.StellaiApp.ready(); } catch {} movedHello(); })
      .catch(e => { avatarStatus("Avatar: " + e.message); try { window.StellaiApp && window.StellaiApp.error(String(e.message || e)); } catch {} });
  }
  if (!AVATAR_MODE) movedHello();
  await kioskCheck();
  try { await sync(); } catch (e) { console.warn("sync", e); }
  if (S.current && !S.convs.has(S.current)) S.current = null;
  try { await loadMeta(); } catch (e) { console.warn("meta", e); }
  renderSide(); renderMsgs(); updateMeter(); if (!AVATAR_MODE) { refreshDocs(); loadRatings(S.current); maybeWelcome(); }
  if (AVATAR_MODE) $("#avName").textContent = NAME().toUpperCase();
}
setInterval(() => { if (KEY && !S.busy) sync(); if (KEY && !S.busy && document.body.classList.contains("docs") && !D.editing) refreshDocs(); }, 20000);
setInterval(() => { if (KEY) loadMeta(); }, 300000);
start();
