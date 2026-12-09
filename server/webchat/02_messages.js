// ---------------------------------------------------------------- markdown
function inline(s) {
  s = esc(s);
  s = s.replace(/!\[([^\]]*)\]\((diagram|image):([0-9a-f]{16})\)/g, (_, t, k, id) => `<img alt="${t}" src="${media(k + ":" + id)}">`);
  s = s.replace(/\[doc:([0-9a-f]{10})\]/g, '<button class="docref" data-doc="$1">' + icon("doc") + 'open</button>');
  s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/(^|[^*])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>");
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  s = s.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
  return s;
}
function md(src) {
  const out = []; const lines = String(src || "").replace(/\r/g, "").split("\n"); let i = 0, list = null, para = [];
  const flush = () => { if (para.length) { out.push("<p>" + para.map(inline).join("<br>") + "</p>"); para = []; } if (list) { out.push(`</${list}>`); list = null; } };
  while (i < lines.length) {
    const l = lines[i];
    const fence = l.match(/^\s*```\s*([\w+#.-]*)/);
    if (fence) {
      flush(); const code = []; i++;
      while (i < lines.length && !/^\s*```/.test(lines[i])) code.push(lines[i++]);
      i++; out.push(`<pre><button class="cp">Copy</button><code data-lang="${esc(fence[1])}">${esc(code.join("\n"))}</code></pre>`); continue;
    }
    let m;
    if ((m = l.match(/^(#{1,4})\s+(.*)/))) { flush(); out.push(`<h${Math.min(3, m[1].length)}>${inline(m[2])}</h${Math.min(3, m[1].length)}>`); }
    else if ((m = l.match(/^\s*([-*•]|\d+[.)])\s+(.*)/))) {
      const kind = /\d/.test(m[1]) ? "ol" : "ul"; if (para.length) { out.push("<p>" + para.map(inline).join("<br>") + "</p>"); para = []; }
      if (list !== kind) { if (list) out.push(`</${list}>`); out.push(`<${kind}>`); list = kind; }
      out.push(`<li>${inline(m[2])}</li>`);
    } else if ((m = l.match(/^>\s?(.*)/))) { flush(); out.push(`<blockquote>${inline(m[1])}</blockquote>`); }
    else if (/^\s*\|.*\|\s*$/.test(l)) {
      flush(); const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) { if (!/^\s*\|[\s:|-]+\|\s*$/.test(lines[i])) rows.push(lines[i]); i++; }
      out.push("<table>" + rows.map((r, n) => "<tr>" + r.trim().slice(1, -1).split("|").map(c => n ? `<td>${inline(c.trim())}</td>` : `<th>${inline(c.trim())}</th>`).join("") + "</tr>").join("") + "</table>");
      continue;
    } else if (!l.trim()) flush();
    else { if (list) { out.push(`</${list}>`); list = null; } para.push(l); }
    i++;
  }
  flush(); return out.join("");
}

// ---------------------------------------------------------------- rendering
function renderSide() {
  const pid = curProjectId();
  $("#projects").innerHTML = S.projects.length ? S.projects.map(p => `<div class="item${p.id === pid && !S.current ? " sel" : ""}" data-p="${p.id}">
      <span style="color:${COLORS[p.color] || COLORS.cyan}">${icon("diamond")}</span><span class="t">${esc(p.name)}</span><span class="sub">${[...S.convs.values()].filter(c => !c.deleted && c.project_id === p.id).length || ""}</span></div>`).join("")
    : `<div class="sub" style="padding:2px 10px 6px">Group chats with shared instructions, notes and files.</div>`;
  const convs = [...S.convs.values()].filter(c => !c.deleted).sort((a, b) => b.updated_at - a.updated_at);
  $("#chats").innerHTML = convs.map(c => {
    const p = project(c.project_id); const m = c.mode ? modeIc(modeById(c.mode).icon) : "";
    return `<div class="item${c.id === S.current ? " sel" : ""}" data-c="${c.id}"><span class="t">${m}${esc(c.title || "Untitled")}${p ? `<div class="sub" style="color:${COLORS[p.color] || COLORS.cyan}">${icon("diamond")}${esc(p.name)}</div>` : ""}</span><button class="x" data-del="${c.id}" title="Delete chat">${icon("trash", "solo")}</button></div>`;
  }).join("") || `<div class="sub" style="padding:2px 10px">No chats yet.</div>`;
}
function renderBar() {
  const c = curConv(), m = curMode(), p = project(curProjectId());
  $("#title").textContent = NAME().toUpperCase();
  $("#subtitle").textContent = S.status || (c ? c.title : "New chat");
  $("#modeChip").innerHTML = `${modeIc(m.icon)}${esc(m.name.toUpperCase())} ▾`;
  $("#projectChip").style.display = p ? "" : "none";
  if (p) { $("#projectChip").innerHTML = icon("diamond") + esc(p.name); $("#projectChip").style.color = COLORS[p.color] || COLORS.cyan; }
  const info = S.context;
  $("#meter").style.display = info && c ? "" : "none";
  if (info) {
    const f = Math.min(1, info.used / info.limit);
    $("#meterFill").style.width = (f * 100) + "%";
    $("#meterFill").style.background = f > .85 ? "var(--red)" : f > .6 ? "var(--gold)" : "var(--accent)";
    $("#meterPct").textContent = Math.round(f * 100) + "%";
  }
  $("#send").textContent = S.busy ? "Stop" : "Send";
  const priv = !!(c && S.privateChats && S.privateChats.has(c.id));
  $("#privChip").style.display = c ? "" : "none"; $("#privChip").style.color = priv ? "var(--gold)" : "";
  $("#privChip").title = priv ? "Private: this chat is never learned from (tap to undo)" : "Make this chat private: never learned from";
  renderSyncState();
}
function renderMsgs(scroll = true) {
  const wrap = $("#wrap"); const list = S.current ? msgsOf(S.current) : [];
  if (!list.length && !S.streaming) {
    const m = curMode(), p = project(curProjectId());
    wrap.innerHTML = `<div class="empty">${p ? `<div class="hud" style="color:${COLORS[p.color]}">${icon("diamond")}${esc(p.name)}</div><div class="sub">New chat in this project. ${esc(NAME())} knows its instructions, notes and files.</div><br>` : ""}
      ${m.id !== "general" ? `<div class="hud" style="color:var(--glow)">${modeIc(m.icon)}${esc(m.name)} mode</div><div class="sub">${esc(m.desc)}</div><br>` : ""}
      <div class="star">${icon("sparkle", "solo")}</div><div class="hud" style="font-size:16px;color:var(--text);letter-spacing:5px">${esc(NAME().toUpperCase())} ONLINE</div>
      <p>Same chats as your phone. Try “Remind me to check the 3D print at 9”, or open a project and drop in a datasheet.</p></div>`;
    return;
  }
  const lastReply = [...list].reverse().find(m => m.role === "assistant");
  wrap.innerHTML = list.map(m => msgHtml(m, lastReply && m.id === lastReply.id)).join("") + (S.streaming ? msgHtml(S.streaming, false, true) : "") +
    (S.error ? `<div class="err">${icon("warn")}${esc(S.error)}</div>` : "");
  if (scroll) $("#msgs").scrollTop = $("#msgs").scrollHeight;
}
function msgHtml(m, canRetry, live) {
  const name = NAME().toUpperCase();
  if (m.role === "tool" && m.text.startsWith("⇄")) {   // Auto mode's chip: change the mode for the last reply
    const now = S.auto.get(S.current);
    const opts = AUTO_CHOICES.filter(id => id !== now).map(id => `<option value="${id}">Redo last reply in ${esc(modeById(id).name)}</option>`).join("");
    return `<div class="tool">${markedLine(m.text)}${S.busy ? "" : ` <select data-redo="1" style="margin-left:6px;max-width:240px"><option value="">Change…</option>${now ? `<option value="pin:${now}">Keep this chat in ${esc(modeById(now).name)}</option>` : ""}${opts}</select>`}</div>`;
  }
  if (m.role === "tool") {
    const lines = m.text.split("\n"); const img = lines.find(l => /^!\[[^\]]*\]\(diagram:/.test(l.trim()));
    const txt = markedLine(lines.filter(l => l !== img).join(" ")).replace(/\[doc:([0-9a-f]{10})\]/g, '<button class="docref" data-doc="$1">open</button>');
    return `<div class="tool">${txt}${img ? `<div class="md">${inline(img.trim())}</div>` : ""}</div>`;
  }
  if (m.role === "summary") return `<div class="summary" data-sum="${m.id}"><div class="hud">${icon("sparkle")}Context refreshed</div><div class="sumbody sub">${esc(NAME())} continues from a summary of the messages above. Click to read it.</div></div>`;
  if (m.role === "user") {
    const photos = [...m.text.matchAll(/!\[[^\]]*\]\(image:([0-9a-f]{16})\)/g)].map(x => x[1]);
    const text = m.text.replace(/!\[[^\]]*\]\(image:[0-9a-f]{16}\)/g, "").trim();
    return `<div class="msg user">${live ? "" : `<div class="acts"><button data-copy="${m.id}">Copy</button>${S.busy ? "" : `<button data-edit="${m.id}">Edit</button>`}</div>`}${photos.map(id => `<div class="md"><img src="${media("image:" + id)}"></div>`).join("")}${esc(text)}</div>`;
  }
  const wide = /```|\n\|/.test(m.text);
  const rated = RATINGS.get(m.id) || 0;
  const rate = `<button data-rate="1" data-mid="${m.id}" class="${rated > 0 ? "on" : ""}" title="Good answer: keep it working">${icon("up", "solo")}</button><button data-rate="-1" data-mid="${m.id}" class="${rated < 0 ? "on" : ""}" title="Bad answer: she learns from it">${icon("down", "solo")}</button>`;
  return `<div class="msg assistant${wide ? " wide" : ""}">${live ? "" : `<div class="acts">${rate}<button data-copy="${m.id}">Copy</button>${canRetry && !S.busy ? `<button data-retry="1">Retry</button>` : ""}</div>`}
    <div class="who">${icon("sparkle")}${esc(name)}</div>${m.reasoning ? `<div class="think" data-think>${icon("thought")}Thought process (click to show)</div><div class="thinkbody" style="display:none" class="think">${esc(m.reasoning)}</div>` : ""}
    <div class="md">${m.text ? md(m.text) : '<span class="sub">…</span>'}</div></div>`;
}

// ---------------------------------------------------------------- prompt building (mirrors the phone app)
function nowLine() {
  const now = new Date(); const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const off = -now.getTimezoneOffset(); const sign = off >= 0 ? "+" : "-";
  const offset = sign + String(Math.floor(Math.abs(off) / 60)).padStart(2, "0") + ":" + String(Math.abs(off) % 60).padStart(2, "0");
  const date = now.toLocaleString("en-CA", { weekday: "long", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
  return `Current time: ${date} UTC${offset} (${tz})`;
}
function oldMemorySection() {
  if (!S.memories.length) return "";
  let chars = 0; const lines = [];
  for (const m of S.memories) { const l = `- [${m.id}] ${m.text}`; if (chars + l.length > 3500) break; lines.push(l); chars += l.length; }
  return "What you remember about the user (id in brackets, for forget). Use naturally; don't recite.\n" + lines.join("\n");
}
// Time and per-message context go in front of the newest message only, so the start of the prompt stays the
// same between messages and the model server can reuse its cache (much faster on a CPU).
function withTurnContext(history, extra) {
  const i = history.map(h => h.role).lastIndexOf("user"); if (i < 0) return history;
  const block = `[Automatic context, not written by the user]\n${nowLine()}${extra ? "\n" + extra.trim() : ""}\n[End of context]\n\n`;
  const out = history.slice(); out[i] = { ...out[i], content: block + out[i].content }; return out;
}
function systemPrompt(projectText, summary, mode, memory) {
  let p = (PROMPTS.instructions.web || FALLBACK_PROMPTS.instructions.web).replaceAll("{name}", NAME());
  if (mode.prompt) p += `\n\n## Current mode: ${mode.name}\n${mode.prompt}` + (PROMPTS.mode_note ? "\n" + PROMPTS.mode_note : "");
  if (memory) p += "\n\n" + memory;
  if (projectText) p += "\n\n" + projectText;
  if (summary) p += "\n\n## Earlier in this chat\n" + PROMPTS.summary_intro + "\n" + summary;
  return p;
}
const PHOTO = /!\[[^\]]*\]\(image:([0-9a-f]{16})\)/g, DIAGRAM = /!\[[^\]]*\]\(diagram:[0-9a-f]+\)/g;
function buildHistory(list) {
  const out = []; let pending = "";
  const flush = () => { if (pending.trim()) out.push({ role: "assistant", content: pending.trim() }); pending = ""; };
  for (const m of list) {
    if (m.role === "user") { flush(); out.push({ role: "user", content: m.text.replace(PHOTO, "[photo $1]").trim(), _id: m.id, _text: m.text }); }
    else if (m.role === "assistant" && m.text.trim()) pending += m.text + "\n";
    else if (m.role === "tool" && !m.text.startsWith("⇄")) pending += "(action result: " + stripButton(m.text).replace(DIAGRAM, "[diagram shown]").trim() + ")\n";
  }
  flush(); return out;
}
async function prepare(convId, images, voice = false, override = null, auto = false) {
  const c = S.convs.get(convId); const mode = override || modeById(c.mode); const list = msgsOf(convId);
  let last = -1; list.forEach((m, i) => { if (m.role === "summary") last = i; });
  const summary = last >= 0 ? list[last].text : "";
  let history = buildHistory(list.slice(last + 1));
  const base = systemPrompt("", summary, mode, "");
  const sticky = [...(S.sticky.get(convId) || [])];
  const query = list.filter(m => m.role === "user").slice(-2).map(m => m.text.replace(PHOTO, "")).join("\n");
  let plan = null;
  try {
    plan = await api("/context", { method: "POST", json: { project_id: c.project_id || "", query, fixed: base, images, mode: mode.id,
      mode_tools: mode.tools || "all", split: true, sticky, thinking: voice ? "auto" : thinkPref(mode),
      last: (list.filter(m => m.role === "user").slice(-1)[0] || { text: "" }).text.replace(PHOTO, ""), chat_id: convId, auto, messages: history.map(h => ({ role: h.role, content: h.content })) } });
  } catch { plan = null; }
  let start = 0, info = null, needsRefresh = false, names = null, projectText = "", memory = oldMemorySection(), extra = "";
  let think = thinkPref(mode) === "on";
  if (plan) {
    const limit = plan.n_ctx - plan.reply_reserve, used = plan.fixed_tokens + plan.project_tokens + plan.history_tokens;
    info = { used, limit }; names = plan.tools; projectText = plan.project_context || "";
    if ("memory_context" in plan) memory = plan.memory_context || "";
    extra = plan.turn_context || "";
    if ("think" in plan) think = !!plan.think;
    // Auto mode: earlier topics in other modes are left out (the server sends a short note about them)
    if (plan.drop && plan.drop.length) { const drop = new Set(plan.drop); history = history.filter((_, i) => !drop.has(i)); }
    start = Math.min(plan.keep_from || 0, history.length);
    while (start < history.length && history[start].role !== "user") start++;
    if (start >= history.length) start = Math.max(0, history.map(h => h.role).lastIndexOf("user"));
    needsRefresh = history.filter(h => h.role === "user").length >= 2 && (start > 0 || used > limit * 0.85);
  } else start = Math.max(0, history.length - 24);
  const tools = S.tools.filter(t => !names || names.includes(t.function.name));
  if (voice) { extra = (extra ? extra + "\n" : "") + PROMPTS.voice_style; if (!plan) think = false; }
  const hist = withTurnContext(history.slice(start), extra);
  return { system: systemPrompt(projectText, summary, mode, memory), history: hist, info, needsRefresh, tools, mode, think };
}
// "on"/"off"/"auto": the chat's mode first, then this browser's setting (auto = think on hard questions only)
function thinkPref(mode) {
  if (mode.thinking === "on" || mode.thinking === "off") return mode.thinking;
  const v = store.get("thinkingMode", null);
  return v || (store.get("thinking", false) ? "on" : "auto");
}
async function compact(convId, keepUserTurns) {
  const c = S.convs.get(convId); const list = msgsOf(convId);
  let last = -1; list.forEach((m, i) => { if (m.role === "summary") last = i; });
  const after = list.slice(last + 1); const users = after.map((m, i) => m.role === "user" ? i : -1).filter(i => i >= 0);
  let k = Math.min(keepUserTurns, users.length); while (k > 1 && users[users.length - k] === 0) k--;
  const cut = k === 0 ? after.length : users[users.length - k]; const part = after.slice(0, cut);
  if (!part.some(m => m.role === "user" || m.role === "assistant")) return false;
  const res = await api("/summarize", { method: "POST", json: { previous: last >= 0 ? list[last].text : "", style: modeById(c.mode).style || "work",
    messages: part.map(m => ({ role: m.role, content: m.text.replace(PHOTO, "[photo]").replace(DIAGRAM, "[diagram]") })) } });
  if (!res.summary) return false;
  let created;
  if (cut < after.length) { const next = after[cut].created_at, prev = part[part.length - 1].created_at; created = next - prev >= 2 ? Math.floor((prev + next) / 2) : next - 1; }
  else created = nextTs();
  saveMsg({ id: uuid(), conv_id: convId, role: "summary", text: res.summary.trim(), reasoning: "", created_at: created, updated_at: nextTs(), deleted: false });
  return true;
}
async function updateMeter() {
  if (!S.current || S.busy) return;
  try { const p = await prepare(S.current, 0); if (p.info) { S.context = p.info; renderBar(); } } catch {}
}

// ---------------------------------------------------------------- chatting
function addMsg(convId, role, text, reasoning = "") {
  const ts = nextTs(); const m = { id: uuid(), conv_id: convId, role, text, reasoning, created_at: ts, updated_at: ts, deleted: false };
  saveMsg(m); return m;
}
function touch(convId) { const c = S.convs.get(convId); if (c) saveConv({ ...c, updated_at: nextTs() }); }

async function send() {
  if (S.busy) { stop(); return; }
  const text = $("#input").value.trim(); const photos = S.attachments.slice();
  if (!text && !photos.length) return;
  if (AVATAR_MODE && ALARM.ringing && ALARM_WORDS.test(text)) {     // "I'm up", "snooze": answers the alarm, not a chat
    $("#input").value = ""; autosize(); return alarmAnswer(/snooze|five more|5 more|later/i.test(text));
  }
  if (BRIEF.active && BRIEF_WORDS.test(text) && !photos.length) {       // "skip", "repeat", "more on that", "stop"
    $("#input").value = ""; autosize(); return briefingCommand(text);
  }
  if (BRIEF.active) briefingStop();      // anything else: the briefing gives way to the conversation
  if (AVATAR_MODE) morningCheck();
  if (S.editing) { truncateFrom(S.editing); S.editing = null; }
  $("#input").value = ""; autosize(); S.attachments = []; renderAtts();
  let convId = S.current;
  if (!convId) {
    convId = uuid(); const now = nextTs(); const t = (text || "Photo").replace(/\s+/g, " ");
    saveConv({ id: convId, title: t.length <= 48 ? t : t.slice(0, 47) + "…", created_at: now, updated_at: now, deleted: false,
      project_id: S.pendingProject, mode: S.pendingMode });
    S.current = convId; S.pendingProject = ""; S.pendingMode = ""; store.set("current", convId);
  }
  for (const p of photos) { try { await api(`/images/${p.id}.jpg`, { method: "PUT", body: p.blob, headers: { "Content-Type": "image/jpeg" } }); } catch (e) { notice("Couldn't upload a photo: " + e.message); } }
  addMsg(convId, "user", (text + photos.map(p => `\n![photo](image:${p.id})`).join("")).trim());
  renderSide(); renderMsgs();
  const voice = !!S.voiceNext; S.voiceNext = false;
  await run(convId, photos, voice, true);
}
function stop() { if (S.abort) S.abort.abort(); S.stopRequested = true; SPEAK.cancel(); }
async function retry() {
  if (S.busy || !S.current) return; const list = msgsOf(S.current);
  const lastUser = list.map(m => m.role).lastIndexOf("user"); if (lastUser < 0) return;
  if (lastUser + 1 < list.length) truncateFrom(list[lastUser + 1].id);
  await run(S.current, []);
}
function truncateFrom(id) {
  const list = msgsOf(S.current); const i = list.findIndex(m => m.id === id); if (i < 0) return;
  const now = nextTs(); list.slice(i).forEach(m => saveMsg({ ...m, deleted: true, text: "", reasoning: "", updated_at: now }));
}

// Simple requests (the time, sums, lists, reminders) are answered by the server at once, without the model.
// Only for a message just sent (not Retry: a reminder mustn't be set twice).

const AUTO_CHOICES = ["general", "programmer", "electronics", "cad", "pcb", "modeler", "writer", "tutor", "brainstorm"];
// ---------------------------------------------------------------- replies run on the server
// The server does the whole reply (quick answers, Auto mode, the model, tools, continuing) and streams events;
// this page shows them, and answers when the server needs the user (an OK for a GitHub commit).
function isoNow() {
  const now = new Date(), off = -now.getTimezoneOffset(), pad = n => String(Math.abs(n)).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}:${pad(now.getSeconds())}` +
    `${off >= 0 ? "+" : "-"}${pad(Math.floor(Math.abs(off) / 60))}:${pad(Math.abs(off) % 60)}`;
}
async function runOnServer(convId, photos, voice = false, fresh = false) {
  S.busy = true; S.error = null; S.stopRequested = false; S.status = "Contacting server…"; renderBar(); renderMsgs();
  SPEAK.cancel(); SPEAK.newReply(); postAvatar({ state: "thinking", voice });
  let usedNotes = false, runId = null, last = 0;
  const forced = S.forced.get(convId) || ""; S.forced.delete(convId);
  const thinking = store.get("thinkingMode", null) || (store.get("thinking", false) ? "on" : "auto");
  try {
    await sync();   // the server reads the chat from its own copy, so send it the newest messages first
    S.abort = new AbortController();
    const r = await fetch(`/chats/${encodeURIComponent(convId)}/reply`, { method: "POST", signal: S.abort.signal,
      headers: { Authorization: "Bearer " + KEY, "Content-Type": "application/json" },
      body: JSON.stringify({ client: "web", name: NAME(), voice, fresh, photos: photos.map(p => p.id), thinking, forced,
        conversation: S.convs.get(convId), messages: (S.msgs.get(convId) || []).slice(-400),
        auto_level: store.get("autoModes", "auto"), now: isoNow(), now_line: nowLine(), room: store.get("room", ""), profile: profileFor(voice), lang: uiLang() }) });
    if (!r.ok) { const e = new Error("HTTP " + r.status); e.status = r.status; throw e; }
    const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = "";
    SPEAK.begin();
    for (;;) {
      const { value, done } = await reader.read(); if (done) break;
      buf += dec.decode(value, { stream: true }); let idx;
      while ((idx = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, idx).trim(); buf = buf.slice(idx + 1); if (!line) continue;
        let ev; try { ev = JSON.parse(line); } catch { continue; }
        if (ev.type === "run") runId = ev.run_id;
        else if (ev.type === "status") { S.status = ev.text; renderBar(); }
        else if (ev.type === "tool") {
          S.status = toolLabel(ev.name) + "…"; S.streaming = null; renderBar(); renderMsgs();
          if (voice && AVATAR_MODE && SPEAK.enabled && !SPEAK.saidAny) SPEAK.say(ACKS[Math.floor(Math.random() * ACKS.length)]);
        } else if (ev.type === "delta") {
          S.streaming = { id: "live", role: "assistant", text: ev.text || "", reasoning: ev.reasoning || "" };
          S.status = !S.streaming.text && S.streaming.reasoning ? "Thinking…" : "Writing…";
          if (AVATAR_MODE) SPEAK.feed(S.streaming.text);
          if (Date.now() - last > 80) { last = Date.now(); renderMsgs(); renderBar(); if (AVATAR_MODE && S.streaming.text) avatarCaption(S.streaming.text); }
        } else if (ev.type === "message") {
          const m = ev.message; saveMsg(m, false);
          if (m.role === "assistant") {
            S.streaming = null;
            if (AVATAR_MODE) { SPEAK.feed(m.text, true); avatarCaption(m.text); if (m.text && AV.avatar) AV.avatar.react(m.text); }
            postAvatar({ state: "reply", text: m.text });
          }
          if (m.role === "tool" && m.text.includes("Pinned")) usedNotes = true;
          if (m.role === "tool" && convId === S.current) { const d = m.text.match(/\[doc:([0-9a-f]{10})\]/); if (d) refreshDocs(d[1], true); }
          renderMsgs();
        } else if (ev.type === "mode") S.auto.set(convId, ev.mode);
        else if (ev.type === "context") { S.context = { used: ev.used, limit: ev.limit }; renderBar(); }
        else if (ev.type === "changed") loadMeta();
        else if (ev.type === "approval" || ev.type === "client_tool") {
          const answer = ev.type === "approval" ? { approved: await approve(ev.name, ev.args || {}, ev) }
            : { summary: "✗ " + ev.name + " isn't available on the desktop", result: JSON.stringify({ ok: false, error: "That's a phone action; it isn't available in the desktop chat." }) };
          api(`/replies/${runId}/answer`, { method: "POST", json: { call_id: ev.call_id, answer } }).catch(() => {});
        } else if (ev.type === "done" && ev.error && !ev.stopped) S.error = ev.error;
      }
    }
  } catch (e) {
    if (runId && S.stopRequested) api(`/replies/${runId}/stop`, { method: "POST", json: {} }).catch(() => {});
    if (!S.stopRequested) S.error = e.status === 401 ? "The API key was rejected." : (e.message || String(e));
  } finally {
    if (S.stopRequested) S.error = "Stopped.";
    S.busy = false; S.status = ""; S.abort = null; S.streaming = null;
    postAvatar({ state: "idle" });
    if (voice && !S.stopRequested && !S.error) startFollowUp();
    touch(convId); renderSide(); renderMsgs(); renderBar();
    sync().then(updateMeter);
    if (usedNotes) loadMeta();
  }
}
async function run(convId, photos, voice = false, fresh = false) { return runOnServer(convId, photos, voice, fresh); }   // replies run on the server (the old in-browser loop is gone, 0.43)
const toolLabel = n => ({ cad_step: "Working in FreeCAD", cad_inspect: "Measuring the design", cad_project: "Opening the CAD workspace", pcb_step: "Editing the board", pin_note: "Pinning a note", document: "Writing in the document", run_python: "Running Python", recall_chat: "Looking back in this chat", move_stella: "Moving to another server", pcb_circuit: "Building the circuit and board", pcb_library: "Checking the PCB library", pcb_check: "Checking the board", pcb_project: "Opening the PCB workspace", blender_generate: "Making a 3D shape from the pictures", blender_step: "Working in Blender", blender_inspect: "Looking at the model", blender_project: "Opening the 3D workspace", render_diagram: "Drawing diagram", web_search: "Searching the web", fetch_page: "Reading the page", set_reminder: "Setting reminder",
  project_search: "Searching project files", library_search: "Searching the library", remember: "Remembering" }[n] || (n.startsWith("github") ? "Working with GitHub" : "Calculating"));


// ---------------------------------------------------------------- approvals (GitHub commits and pull requests)
function approve(name, args, ev) {
  return new Promise(resolve => {
    let body;
    if (ev && ev.approval_id) INBOX.shown.add(ev.approval_id);
    if (name !== "github_commit" && name !== "github_pull_request" && ev) {
      body = `<p><b>${esc(ev.title || name)}</b></p>${ev.detail ? `<pre style="white-space:pre-wrap;max-height:260px;overflow:auto">${esc(ev.detail)}</pre>` : ""}
        ${ev.risk === "high" ? `<p class="sub" style="color:var(--gold)">${icon("warn")}Look closely: this can't always be undone.</p>` : ""}`;
      const d = dialog(`<h2>${esc(NAME())} wants to do this</h2>${body}<div class="btns"><button id="no">Decline</button><button class="primary" id="yes">Approve</button></div>`);
      d.querySelector("#yes").onclick = () => { d.remove(); resolve(true); };
      d.querySelector("#no").onclick = () => { d.remove(); resolve(false); };
      return;
    }
    if (name === "github_commit") {
      const files = (args.files || []).map((f, i) => `<details><summary>${esc(f.path)} <span class="sub">(${(f.content || "").split("\n").length} lines)</span></summary><pre style="max-height:300px;overflow:auto"><code>${esc(f.content || "")}</code></pre></details>`).join("");
      body = `<p>${esc(NAME())} wants to <b>commit</b> to <code>${esc(args.repo || "your default repo")}</code>, branch <code>${esc(args.branch)}</code>:</p>
        <p><i>${esc(args.message || "")}</i></p>${files}${(args.delete || []).length ? `<p>Delete: ${(args.delete || []).map(esc).join(", ")}</p>` : ""}
        <p class="sub">Nothing goes to your main branch; you can review it on GitHub and merge with a pull request.</p>`;
    } else {
      body = `<p>${esc(NAME())} wants to <b>open a pull request</b> in <code>${esc(args.repo || "your default repo")}</code> from <code>${esc(args.branch)}</code>:</p>
        <p><b>${esc(args.title || "")}</b></p><div class="md">${md(args.body || "")}</div>`;
    }
    const d = dialog(`<h2>Approve this GitHub change?</h2>${body}<div class="btns"><button id="no">Decline</button><button class="primary" id="yes">Approve</button></div>`);
    d.querySelector("#yes").onclick = () => { d.remove(); resolve(true); };
    d.querySelector("#no").onclick = () => { d.remove(); resolve(false); };
  });
}

