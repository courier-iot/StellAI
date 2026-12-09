"use strict";
// ---------------------------------------------------------------- basics
const $ = s => document.querySelector(s);
// ---------------------------------------------------------------- line icons (instead of emoji; same style as the phone app)
// 24×24 outlines drawn with the current text colour. icon(name) gives the SVG; elements with data-ic get theirs at start.
const ICON_PATHS = {
  sparkle: "M12 2.5C12.9 8.2 15.8 11.1 21.5 12C15.8 12.9 12.9 15.8 12 21.5C11.1 15.8 8.2 12.9 2.5 12C8.2 11.1 11.1 8.2 12 2.5Z M19 3v3 M17.5 4.5h3",
  search: "M10.5 4a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13Z M15.3 15.3L20 20",
  library: "M4 5h4v14H4Z M8 7h4v12H8Z M13.2 6.6l3.8-1 3.4 12.6-3.8 1Z",
  alarm: "M12 6.5a6.5 6.5 0 1 0 0 13a6.5 6.5 0 1 0 0-13Z M12 9.5V13l2.2 1.6 M4 6.2L7 3.6 M20 6.2L17 3.6 M7.5 18.5L6 20.5 M16.5 18.5L18 20.5",
  memory: "M9.5 4.5C7 4.5 5 6.4 5 8.8c-1.2.6-2 1.8-2 3.2 0 1.5.9 2.8 2.2 3.3.2 2.2 2 3.7 4.3 3.7h.5V4.5Z M14.5 4.5C17 4.5 19 6.4 19 8.8c1.2.6 2 1.8 2 3.2 0 1.5-.9 2.8-2.2 3.3-.2 2.2-2 3.7-4.3 3.7H14V4.5Z M10 4.5h4 M10 19h4 M7.5 10.5c1 0 2 .6 2.5 1.5 M16.5 10.5c-1 0-2 .6-2.5 1.5",
  server: "M4 4.5h16v6H4Z M4 13.5h16v6H4Z M7.5 7.5h.01 M7.5 16.5h.01 M11 7.5h5 M11 16.5h5",
  settings: "M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6Z M12 2.8l1.4 2.4 2.7-.6.6 2.7 2.4 1.4-1.2 2.5 1.2 2.5-2.4 1.4-.6 2.7-2.7-.6L12 21.2l-1.4-2.4-2.7.6-.6-2.7-2.4-1.4 1.2-2.5-1.2-2.5 2.4-1.4.6-2.7 2.7.6Z",
  menu: "M4 7h16 M4 12h16 M4 17h16",
  pin: "M9 3.5h6 M10 3.5v6l-3.5 4h11L14 9.5v-6 M12 13.5V21",
  doc: "M6 3h8l4 4v14H6Z M14 3v4h4 M9 12h6 M9 15.5h6 M9 9h2.5",
  chat: "M4 5h16v11H9l-5 4Z M8 9.5h8 M8 12.5h5",
  fullscreen: "M4 9V4h5 M15 4h5v5 M20 15v5h-5 M9 20H4v-5",
  camera: "M3.5 8h4l1.5-2.5h6L16.5 8h4v11h-17Z M12 10.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7Z",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Z M6 11.5a6 6 0 0 0 12 0 M12 17.5V21 M9 21h6",
  close: "M6 6l12 12 M18 6L6 18",
  trash: "M4.5 6.5h15 M9.5 6.5V4h5v2.5 M6.5 6.5l1 13.5h9l1-13.5 M10.2 10v6.5 M13.8 10v6.5",
  keyboard: "M3 6.5h18v11H3Z M6.5 10h.01 M9.5 10h.01 M12.5 10h.01 M15.5 10h.01 M18 10h-.5 M6.5 13h.01 M17.5 13h.01 M9 14.5h6",
  pen: "M15.5 4.5l4 4L9 19l-5 1 1-5Z M13.5 6.5l4 4",
  bolt: "M13.5 2.5L5 13.5h6l-1 8 8.5-11H12.5Z",
  cube: "M12 3l8 4.5v9L12 21l-8-4.5v-9Z M4 7.5l8 4.5 8-4.5 M12 12v9",
  ruler: "M4 20V4l16 16Z M8 16v-3.5l3.5 3.5Z M4 8h2 M4 12h2",
  plug: "M9 3v5 M15 3v5 M6.5 8h11v3a5.5 5.5 0 0 1-11 0Z M12 16.5V21",
  school: "M2.5 9.5L12 5l9.5 4.5L12 14Z M6.5 11.5v4.5c1.5 1.5 3.5 2.2 5.5 2.2s4-.7 5.5-2.2v-4.5 M21.5 9.5v5",
  bulb: "M9 17.5h6 M10 20.5h4 M12 3a6 6 0 0 0-3.6 10.8c.4.3.6.8.6 1.3v.4h6v-.4c0-.5.2-1 .6-1.3A6 6 0 0 0 12 3Z",
  scroll: "M7 4h11a2 2 0 0 1 0 4H17v10a2 2 0 0 1-2 2H5a2 2 0 0 1 0-4h1V6a2 2 0 0 1 2-2Z M5 16h9a2 2 0 0 0 2 2 M9.5 9h4 M9.5 12h4",
  game: "M7 8h10a4 4 0 0 1 3.9 4.8l-.8 3.6a2 2 0 0 1-3.4.9L14.5 15h-5l-2.2 2.3a2 2 0 0 1-3.4-.9l-.8-3.6A4 4 0 0 1 7 8Z M8 10.5v3 M6.5 12h3 M15.5 11h.01 M17 13h.01",
  food: "M6 3v7a2 2 0 0 0 4 0V3 M8 3v18 M16.5 3c-1.7 1-2.5 3.2-2.5 6v4h2.5v8",
  flask: "M9.5 3h5 M10 3v6.5L4.8 18.3A1.8 1.8 0 0 0 6.4 21h11.2a1.8 1.8 0 0 0 1.6-2.7L14 9.5V3 M7.5 14.5h9",
  music: "M9 18V5.5l11-2V16 M6.5 15.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5Z M17.5 13.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5Z",
  chart: "M4 4v16h16 M7 15l4-4 3 3 5-6",
  map: "M9 4L3.5 6v14L9 18l6 2 5.5-2V4L15 6Z M9 4v14 M15 6v14",
  wrench: "M14.7 6.3a4 4 0 0 0 5 5L21 10a5.5 5.5 0 0 1-7-7l-1.3 1.3Z M13.2 8.8L4 18a1.4 1.4 0 0 0 2 2l9.2-9.2",
  heart: "M12 20s-7.5-4.5-7.5-10A4.3 4.3 0 0 1 12 7.3 4.3 4.3 0 0 1 19.5 10c0 5.5-7.5 10-7.5 10Z",
  moon: "M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10Z",
  star: "M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9Z",
  code: "M8.5 7.5L4 12l4.5 4.5 M15.5 7.5L20 12l-4.5 4.5 M13.5 5l-3 14",
  image: "M3.5 5h17v14h-17Z M3.5 16l5-5 4 4 2.5-2.5 5.5 5.5 M15.5 8.5h.01",
  note: "M5 4h14v16H5Z M8.5 8.5h7 M8.5 12h7 M8.5 15.5h4",
  folder: "M3.5 6.5h6l2 2h9v10h-17Z",
  play: "M8 5.5v13l10.5-6.5Z",
  check: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18Z M8 12.3l2.7 2.7L16 9.7",
  cross: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18Z M9 9l6 6 M15 9l-6 6",
  warn: "M12 4L2.8 19.5h18.4Z M12 10v4.5 M12 17.2h.01",
  swap: "M4 8.5h14 M14.5 5L18 8.5 14.5 12 M20 15.5H6 M9.5 12L6 15.5 9.5 19",
  redo: "M5 5v6a4 4 0 0 0 4 4h10 M15.5 11.5L19 15l-3.5 3.5",
  diamond: "M12 3.5L20.5 12 12 20.5 3.5 12Z",
  thought: "M12 4.5a7.5 7.5 0 1 0 0 15a7.5 7.5 0 1 0 0-15Z M9 12h.01 M12 12h.01 M15 12h.01",
  dot: "M12 7a5 5 0 1 0 0 10a5 5 0 1 0 0-10Z",
  info: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18Z M12 11v5.5 M12 7.8h.01",
  plan: "M3.5 6.5l1.5 1.5 2.5-3 M10 6.5h10.5 M3.5 12.5l1.5 1.5 2.5-3 M10 12.5h10.5 M4 18h3 M10 18h10.5",
  book: "M4 5.5c2.5-1 5.5-1 8 .5v13.5c-2.5-1.5-5.5-1.5-8-.5Z M20 5.5c-2.5-1-5.5-1-8 .5v13.5c2.5-1.5 5.5-1.5 8-.5Z",
  up: "M7 10.5V20H4v-9.5Z M7 10.5L11 3.5c1.5 0 2.5 1 2.2 2.6L12.6 9.5H18.5a2 2 0 0 1 2 2.3l-1.2 6.5a2 2 0 0 1-2 1.7H7",
  down: "M7 13.5V4H4v9.5Z M7 13.5L11 20.5c1.5 0 2.5-1 2.2-2.6l-.6-3.4H18.5a2 2 0 0 0 2-2.3l-1.2-6.5a2 2 0 0 0-2-1.7H7",
  brain: "M12 5a3 3 0 0 0-5.8-1A3 3 0 0 0 4 9a3 3 0 0 0 0 5 3 3 0 0 0 2.2 5A3 3 0 0 0 12 19Z M12 5a3 3 0 0 1 5.8-1A3 3 0 0 1 20 9a3 3 0 0 1 0 5 3 3 0 0 1-2.2 5A3 3 0 0 1 12 19Z M12 5v14",
  clock: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18Z M12 7.5V12l3 2",
  lock: "M6.5 11h11v9h-11Z M8.5 11V8a3.5 3.5 0 0 1 7 0v3 M12 14.5v2.5",
  home: "M3.5 11.5L12 4l8.5 7.5 M6 10v10h12V10 M10 20v-5h4v5",
  eye: "M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12s-3.5 6.5-9.5 6.5S2.5 12 2.5 12Z M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6Z",
  people: "M9 11a3.5 3.5 0 1 0 0-7a3.5 3.5 0 1 0 0 7Z M2.5 20c.5-3.5 3.2-5.5 6.5-5.5s6 2 6.5 5.5 M16 4.5a3.2 3.2 0 0 1 0 6.2 M18 14.5c2 .6 3.3 2.5 3.5 5.5",
  mail: "M3.5 6h17v12h-17Z M3.5 6.5l8.5 6.5 8.5-6.5",
  sun: "M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8Z M12 2.5v2.5 M12 19v2.5 M2.5 12H5 M19 12h2.5 M5.3 5.3l1.8 1.8 M16.9 16.9l1.8 1.8 M5.3 18.7l1.8-1.8 M16.9 7.1l1.8-1.8",
};
function icon(name, cls = "") {
  return `<svg class="li${cls ? " " + cls : ""}" viewBox="0 0 24 24" aria-hidden="true"><path d="${ICON_PATHS[name] || ICON_PATHS.sparkle}"/></svg>`;
}
// A mode's icon: modes store a symbol (shared with the phone app), drawn here as a line icon
const MODE_ICON = { "⌨": "keyboard", "✒": "pen", "✍": "pen", "✏": "pen", "⚡": "bolt", "🎓": "school", "💡": "bulb", "📜": "scroll",
  "🎮": "game", "🍳": "food", "🧪": "flask", "🎵": "music", "🎶": "music", "📈": "chart", "🗺": "map", "🛠": "wrench", "🔧": "wrench",
  "❤": "heart", "♥": "heart", "🌙": "moon", "★": "star", "⭐": "star", "💻": "code", "◆": "cube", "🧊": "cube", "📐": "ruler", "🔌": "plug" };
const modeIc = sym => icon(MODE_ICON[String(sym || "").trim()] || "sparkle");
// Stored marks at the start of a line ("✓ Saved", "⇄ Auto: CAD") drawn as icons
const MARKS = { "✓": ["check", "ok"], "✗": ["cross", "bad"], "⚠": ["warn", "bad"], "⇄": ["swap", ""], "↪": ["redo", ""], "☰": ["plan", ""] };
// The phone saves a Cancel/Undo button at the end of an action line ("[[button:Undo|tool|{…}]]"); only it can press it
const stripButton = text => String(text || "").replace(/\n?\[\[button:[^\]\n]*\]\]\s*$/, "");
function markedLine(text) {
  const t = stripButton(text).trimStart(); const m = MARKS[t[0]];
  return m ? icon(m[0], m[1]) + esc(t.slice(1).trim()).replace(/\n/g, "<br>") : esc(t);
}
const fileIc = kind => icon(kind === "pdf" ? "doc" : kind === "image" ? "image" : kind === "code" ? "code" : "note");
document.querySelectorAll("[data-ic]").forEach(el => { el.outerHTML = icon(el.dataset.ic, el.hasAttribute("data-solo") ? "solo" : ""); });
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, c => {
  const r = Math.random() * 16 | 0; return (c === "x" ? r : (r & 3 | 8)).toString(16); }));
const hex16 = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), b => b.toString(16).padStart(2, "0")).join("");
let lastTs = 0;
const nextTs = () => { const n = Date.now(); lastTs = n > lastTs ? n : lastTs + 1; return lastTs; };
const store = { get(k, d) { try { const v = localStorage.getItem("stellai." + k); return v === null ? d : JSON.parse(v); } catch { return d; } },
                set(k, v) { try { localStorage.setItem("stellai." + k, JSON.stringify(v)); } catch {} } };

// Key from the link the server app opens: a one-time code (#code=..., swapped for the key here, so the key never
// lands in the browser's history), or the key itself (#key=..., older servers and Stella moving), or saved earlier
const OPEN_AT = (location.hash.match(/(?:^#|&)open=(\w+)/) || [])[1] || "";   // e.g. #key=…&open=report (the Windows tray)
(function () {
  const c = location.hash.match(/code=([A-Za-z0-9]+)/);
  if (c) {
    try {   // synchronous on purpose: everything below needs the key
      const x = new XMLHttpRequest();
      x.open("POST", "/pair/redeem", false);
      x.setRequestHeader("Content-Type", "application/json");
      x.send(JSON.stringify({ code: c[1] }));
      if (x.status === 200) { const k = JSON.parse(x.responseText).key; if (k) store.set("key", k); }
    } catch {}
    history.replaceState(null, "", location.pathname + location.search);
    return;
  }
  const m = location.hash.match(/key=([^&]+)/);
  if (m) { store.set("key", decodeURIComponent(m[1])); history.replaceState(null, "", location.pathname + location.search); }
})();
const AVATAR_MODE = location.pathname === "/avatar";
if (AVATAR_MODE) { document.body.classList.add("avatar"); if (new URLSearchParams(location.search).get("app") === "1") document.body.classList.add("inapp"); }
// In the phone app's avatar screen, tell the app about errors that stop the page (it shows them)
if (window.StellaiApp) {
  window.addEventListener("error", e => { try { StellaiApp.error(String(e.message || e)); } catch {} });
  window.addEventListener("unhandledrejection", e => { try { StellaiApp.error(String((e.reason && e.reason.message) || e.reason)); } catch {} });
}
let KEY = store.get("key", "");
const NAME = () => store.get("name", "Stella");

async function api(path, opts = {}) {
  const headers = Object.assign({ Authorization: "Bearer " + KEY }, opts.headers || {});
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
  const r = await fetch(path, Object.assign({}, opts, { headers }));
  const text = await r.text();
  let data = null; try { data = text ? JSON.parse(text) : {}; } catch { data = { raw: text }; }
  if (r.status === 410 && data && data.moved_to) followMove(data.moved_to, data.moved_from);
  if (!r.ok) { const e = new Error((data && data.error) || ("HTTP " + r.status)); e.status = r.status; throw e; }
  return data;
}
// Stella moved to another server: this page follows her there (the key travels in the #fragment, as always)
let MOVING_TO = null;
function followMove(to, from) {
  if (MOVING_TO || !to || !to.hub_url) return;
  MOVING_TO = to.hub_url;
  const q = new URLSearchParams(location.search); if (from) q.set("moved_from", from);
  setTimeout(() => location.replace(to.hub_url + location.pathname + "?" + q.toString() + "#key=" + encodeURIComponent(KEY)), 1500);
}
const MOVED_FROM = new URLSearchParams(location.search).get("moved_from");
if (MOVED_FROM !== null) { const q = new URLSearchParams(location.search); q.delete("moved_from");
  history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q.toString() : "")); }
function movedHello() {     // the first thing on the new server: say so, on this screen only
  if (MOVED_FROM === null) return;
  const text = `I'm here now${MOVED_FROM ? `: I moved over from ${MOVED_FROM}` : ""}, and everything came with me.`;
  if (AVATAR_MODE) { avatarCaption(text, "stella"); if (AV.cfg && AV.cfg.speak) { try { SPEAK.say(text); } catch {} } }
  else if (typeof notice === "function") notice(text);
}
const media = ref => { const [k, id] = ref.split(":"); return (k === "image" ? `/images/${id}.jpg` : `/diagrams/${id}.png`) + "?key=" + encodeURIComponent(KEY); };

// ---------------------------------------------------------------- modes (same as the phone app)
// Stella's instructions and the built-in modes come from the server (GET /prompts), cached in the browser; until the
// first answer, only the General mode with a short fallback.
const FALLBACK_PROMPTS = { instructions: { web: "You are {name}, the user's private AI assistant (StellAI), running on their own computer. Concise and practical." },
  mode_note: "", summary_intro: "The start of this conversation was summarized to free up memory; continue naturally from it.", voice_style: "Voice conversation: answer in one to three short spoken sentences, no markdown.",
  modes: [{ id: "general", name: "General", icon: "✦", desc: "Everyday help and quick answers", prompt: "" }] };
let PROMPTS = store.get("prompts", null) || FALLBACK_PROMPTS;
let MODES = PROMPTS.modes && PROMPTS.modes.length ? PROMPTS.modes : FALLBACK_PROMPTS.modes;
function setPrompts(p) {
  if (!p || !p.instructions || !Array.isArray(p.modes) || !p.modes.length) return;
  PROMPTS = p; MODES = p.modes.map(m => ({ ...m, temperature: m.temperature == null ? undefined : m.temperature })); store.set("prompts", p);
}
setPrompts(PROMPTS);
const COLORS = { cyan: "#5CE1E6", blue: "#5AA9FF", red: "#FF5C6C", green: "#4DE8A0", purple: "#A77BFF", pink: "#FF7AC6", orange: "#FFA552", yellow: "#FFD84D" };

// ---------------------------------------------------------------- state
const RATINGS = new Map();   // message id -> 1 / -1 (thumbs on her replies)
const S = {
  convs: new Map(), msgs: new Map(), dirtyC: new Set(), dirtyM: new Map(),
  cursor: 0, serverId: "", current: null, pendingProject: "", pendingMode: "",
  projects: [], customModes: [], memories: [], tools: [], approval: new Set(),
  busy: false, abort: null, attachments: [], context: null, lastSync: 0, syncError: "", sticky: new Map(), auto: new Map(), forced: new Map(),
};
const allModes = () => MODES.concat(S.customModes.map(m => ({ ...m, desc: "Your mode", thinking: m.thinking || "default", tools: m.tools || "all" })));
const modeById = id => allModes().find(m => m.id === id) || MODES[0];
const curConv = () => S.current ? S.convs.get(S.current) : null;
const curMode = () => modeById(curConv() ? curConv().mode : S.pendingMode);
const curProjectId = () => curConv() ? (curConv().project_id || "") : S.pendingProject;
const project = id => S.projects.find(p => p.id === id);
const msgsOf = id => (S.msgs.get(id) || []).filter(m => !m.deleted).sort((a, b) => a.created_at - b.created_at || (a.id < b.id ? -1 : 1));

function saveConv(c) { S.convs.set(c.id, c); S.dirtyC.add(c.id); }
function saveMsg(m, dirty = true) {
  if (!S.msgs.has(m.conv_id)) S.msgs.set(m.conv_id, []);
  const list = S.msgs.get(m.conv_id); const i = list.findIndex(x => x.id === m.id);
  if (i >= 0) list[i] = m; else list.push(m);
  if (dirty) S.dirtyM.set(m.id, m); else lastTs = Math.max(lastTs, m.updated_at || 0, m.created_at || 0);
}

// ---------------------------------------------------------------- sync (same protocol as the phone)
let syncing = null;
async function sync() {
  if (syncing) return syncing;
  syncing = (async () => {
    try {
      for (let page = 0; page < 200; page++) {
        const convs = [...S.dirtyC].map(id => S.convs.get(id)).filter(Boolean);
        const msgs = [...S.dirtyM.values()].slice(0, 1500);
        const resp = await api("/sync", { method: "POST", json: { since: S.cursor, conversations: convs, messages: msgs } });
        if (S.serverId && resp.server_id !== S.serverId) { S.cursor = 0; }
        S.serverId = resp.server_id;
        convs.forEach(c => { if (S.convs.get(c.id) === c) S.dirtyC.delete(c.id); });
        msgs.forEach(m => { if (S.dirtyM.get(m.id) === m) S.dirtyM.delete(m.id); });
        let changed = false;
        for (const c of resp.conversations) {
          const local = S.convs.get(c.id);
          if (local && local.updated_at >= c.updated_at) continue;
          S.convs.set(c.id, c); changed = true;
          if (c.deleted) S.msgs.delete(c.id);
        }
        for (const m of resp.messages) {
          const list = S.msgs.get(m.conv_id) || []; const local = list.find(x => x.id === m.id);
          if (local && local.updated_at >= m.updated_at) continue;
          if (local) Object.assign(local, m); else list.push(m);
          S.msgs.set(m.conv_id, list); changed = true;
        }
        S.cursor = resp.cursor;
        if (changed && !S.busy) { renderSide(); renderMsgs(); }
        if (!resp.more && S.dirtyM.size === 0 && S.dirtyC.size === 0) break;
      }
      S.lastSync = Date.now(); S.syncError = "";
    } catch (e) {
      S.syncError = e.status === 401 ? (/sign in/i.test(e.message) ? "Sign in to continue" : "Wrong API key") : "Sync failed: " + e.message;
      if (e.status === 401) askKey();
    } finally { syncing = null; renderSyncState(); }
  })();
  return syncing;
}
function renderSyncState() {
  $("#syncState").textContent = S.syncError || (S.lastSync ? "Synced " + new Date(S.lastSync).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "Syncing…");
  $("#dot").classList.toggle("on", S.busy);
}

async function loadMeta() {
  const [t, p, md, mem, pr] = await Promise.allSettled([api("/tools"), api("/projects"), api("/modes"), api("/memories"), api("/prompts")]);
  if (pr.status === "fulfilled") setPrompts(pr.value);
  if (t.status === "fulfilled") { S.tools = t.value.tools || []; S.approval = new Set(t.value.approval || []); }
  if (p.status === "fulfilled") S.projects = p.value.projects || [];
  if (md.status === "fulfilled") S.customModes = md.value.modes || [];
  if (mem.status === "fulfilled") S.memories = mem.value.memories || [];
  try { S.privateChats = new Set((await api("/private")).private || []); } catch { S.privateChats = S.privateChats || new Set(); }
  renderSide(); renderBar();
}

