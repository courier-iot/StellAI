// ---------------------------------------------------------------- voice input (microphone → Whisper on the server)
// A speech detector (Silero VAD, or loudness if it isn't downloaded) decides when you've finished: it waits longer
// when you trail off or say a short "um", and answers quickly after a clear sentence. While you're still talking,
// finished phrases are already being transcribed, so the text is ready almost as soon as you stop.
const MIC = { rec: null };
const END_PHRASE = /^(ok(ay)?[, ]+)?(thanks|thank you( very much| so much)?|thanks a lot|cheers|that'?s (all|it)|nothing|no( thanks| thank you)?|never ?mind|stop|good ?bye|bye( bye)?|i'?m good|all good)[.!, ]*(stella)?[.!]*$/i;
const ACKS = ["One sec, let me check.", "Let me look that up.", "On it, one moment.", "Just a moment.", "Let me check."];
function micHelp() {
  alertBox("The microphone only works on a secure page. Options: open the chat on the server computer itself " +
    "(http://localhost:8092), use Tailscale HTTPS (run 'sudo tailscale serve --bg 8092' on the server and open the https://… address it shows), " +
    "or in Chrome open chrome://flags/#unsafely-treat-insecure-origin-as-secure, add this address (" + location.origin + ") and restart Chrome.");
}
async function getVad() {
  if (MIC.vad !== undefined) return MIC.vad;
  try { const mod = await import("/avatar/avatar.js"); MIC.vad = await mod.createVad(); } catch { MIC.vad = null; }
  return MIC.vad;
}
const VOICEID = { last: null, at: 0 };
// Who a message is for (0.42): on a shared screen voice ID decides and typing is a guest; on your own screen it stays
// you unless voice ID recognises someone else it knows.
function profileFor(voice) {
  const shared = store.get("screenUser", "owner") === "shared";
  const v = voice && VOICEID.last && performance.now() - VOICEID.at < 60000 ? VOICEID.last : null;
  if (v && (shared || !v.unknown)) return v.id === "owner" ? "owner" : v.id;
  return shared ? "guest" : "";
}
async function transcribePcm(int16) {
  const r = await fetch("/transcribe", { method: "POST", headers: { Authorization: "Bearer " + KEY, "X-Sample-Rate": "16000",
    "Content-Type": "application/octet-stream" }, body: int16.buffer });
  const j = await r.json(); if (!r.ok) throw new Error(j.error || ("HTTP " + r.status));
  if (j.speaker && j.text) {      // voice ID: who said it (the clearest phrase of the last minute wins)
    const fresh = performance.now() - VOICEID.at < 20000;
    if (!fresh || (j.speaker.score || 0) >= (VOICEID.last?.score || 0)) { VOICEID.last = j.speaker; VOICEID.at = performance.now(); }
  }
  return (j.text || "").trim();
}
async function micToggle(opts = {}) {
  if (MIC.rec) { MIC.rec.stop(); return; }
  if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { if (!opts.followup) micHelp(); return; }
  const followup = !!opts.followup;
  if (S.busy) stop();
  SPEAK.cancel();
  let streamIn;
  try { streamIn = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } }); }
  catch (e) { if (!followup) alertBox("Couldn't use the microphone: " + e.message); return; }
  const mod = await import("/avatar/avatar.js");
  const vadModel = await getVad(), vad = vadModel ? vadModel.stream() : null;
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const src = ctx.createMediaStreamSource(streamIn), proc = ctx.createScriptProcessor(4096, 1, 1);
  const resample = mod.makeResampler(ctx.sampleRate);
  const SR = 16000, FRAME = 512;
  let audio = new Float32Array(SR * 32), n = 0;              // everything heard, at 16 kHz
  let frameAt = 0, noise = 0.004, heard = false, speech = 0, lastSpeech = 0, burstStart = -1, lastBurst = 0, speechRun = 0, done = false;
  let segStart = 0, segCutFor = -1; const segments = [];     // phrases sent for transcription while you keep talking
  const startedAt = performance.now();
  const toInt16 = (a, b) => { const out = new Int16Array(Math.max(0, b - a)); for (let i = a; i < b; i++) out[i - a] = Math.max(-1, Math.min(1, audio[i])) * 32767; return out; };
  let working = false;
  async function analyse() {
    if (working) return; working = true;
    try {
      while (!done && n - frameAt >= FRAME) {
        const f = audio.subarray(frameAt, frameAt + FRAME);
        let rms = 0; for (let i = 0; i < FRAME; i += 2) rms += f[i] * f[i]; rms = Math.sqrt(rms / (FRAME / 2));
        AV.micLevel = Math.min(1, rms * 8);
        let p;
        if (vad) { try { p = await vad.prob(Float32Array.from(f)); } catch { p = rms > Math.max(0.02, noise * 3) ? 0.9 : 0.1; } }
        else p = rms > Math.max(0.02, noise * 3) ? 0.9 : 0.1;
        if (p < 0.3) noise = noise * 0.97 + rms * 0.03;
        const t = (frameAt + FRAME) / SR;
        if (p > 0.5) { speechRun++; if (speechRun >= 2) { if (!heard) { heard = true; } speech += FRAME / SR; lastSpeech = t; if (burstStart < 0) burstStart = t; } }
        else { speechRun = 0; if (burstStart >= 0 && t - lastSpeech > 0.15) { lastBurst = lastSpeech - burstStart; burstStart = -1; } }
        frameAt += FRAME;
        if (heard) {
          const quiet = t - lastSpeech;
          // a phrase just ended mid-sentence: start transcribing it now
          if (quiet >= 0.4 && segCutFor !== lastSpeech && (lastSpeech * SR) - segStart > SR * 1.2) {
            segCutFor = lastSpeech;
            const cut = Math.floor((lastSpeech + 0.2) * SR); segments.push(transcribePcm(toInt16(segStart, cut)).catch(() => "")); segStart = cut;
          }
          const need = speech < 0.8 || (burstStart < 0 && lastBurst < 0.35) ? 1.25 : 0.75;    // "um…" or a short start: wait longer
          if (quiet >= need) { rec.stop(); break; }
        } else if (t > (followup ? 5 : 8)) { rec.stop(); break; }
        if (t > 30) { rec.stop(); break; }
      }
    } finally { working = false; }
  }
  proc.onaudioprocess = ev => {
    if (done) return;
    const out = resample(ev.inputBuffer.getChannelData(0));
    if (n + out.length > audio.length) { const bigger = new Float32Array(audio.length * 2); bigger.set(audio.subarray(0, n)); audio = bigger; }
    audio.set(out, n); n += out.length;
    analyse();
  };
  src.connect(proc); proc.connect(ctx.destination);
  const rec = MIC.rec = {
    async stop() {
      if (done) return; done = true; MIC.rec = null; AV.micLevel = 0;
      try { proc.disconnect(); src.disconnect(); } catch {}
      streamIn.getTracks().forEach(t => t.stop()); ctx.close();
      $("#mic").classList.remove("on"); updateAvatarState();
      if (!heard) { if (!followup) avatarCaption(""); postAvatar({ state: "idle" }); return; }
      const end = Math.min(n, Math.floor((lastSpeech + 0.3) * SR));
      if (end - segStart > SR * 0.2) segments.push(transcribePcm(toInt16(segStart, end)).catch(e => { notice("Couldn't transcribe: " + e.message); return ""; }));
      S.status = "Listening… transcribing"; renderBar(); avatarCaption("…", "you");
      const text = (await Promise.all(segments)).filter(Boolean).join(" ").replace(/\s+/g, " ").trim();
      S.status = ""; renderBar();
      if (!text) { avatarCaption("(didn't catch that)", "you"); postAvatar({ state: "idle" }); return; }
      avatarCaption(text, "you");
      if (followup && END_PHRASE.test(text)) {      // "thanks", "that's all": the conversation is over
        postAvatar({ state: "idle" });
        if (/thank|cheers/i.test(text) && AV.cfg.speak) { SPEAK.enabled = true; SPEAK.say(["Anytime!", "You're welcome!", "Happy to help."][Math.floor(Math.random() * 3)]); }
        return;
      }
      $("#input").value = ($("#input").value ? $("#input").value + " " : "") + text; autosize();
      S.voiceNext = AVATAR_MODE && !!AV.cfg.speak; send();    // spoken replies get the spoken style
    },
  };
  $("#mic").classList.add("on"); updateAvatarState();
  postAvatar({ state: "listening" });
  if (followup) avatarStatus("");
}
// Interrupting her by talking when the wake word isn't listening (with it, the wake word's listener does this):
// while she speaks, the microphone (with the browser's echo cancelling) waits for your voice; then she stops and
// listens. The first moment of her speech sets how much of her own voice leaks back, so only a clearly louder,
// steady voice counts.
const BARGE = { on: false };
async function bargeWatch() {
  if (BARGE.on || MIC.rec || WAKE.det || !AVATAR_MODE || !AV.cfg.barge_in || !window.isSecureContext || !navigator.mediaDevices) return;
  BARGE.on = true;
  let streamIn;
  try { streamIn = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false, channelCount: 1 } }); }
  catch { BARGE.on = false; return; }
  const ctx = new (window.AudioContext || window.webkitAudioContext)(); const src = ctx.createMediaStreamSource(streamIn);
  const an = ctx.createAnalyser(); an.fftSize = 1024; src.connect(an);
  const buf = new Float32Array(an.fftSize); const t0 = performance.now(); let leak = 0.01, run = 0;
  const end = () => { if (!BARGE.on) return; BARGE.on = false; clearInterval(iv); try { src.disconnect(); } catch {} streamIn.getTracks().forEach(t => t.stop()); ctx.close(); };
  const iv = setInterval(() => {
    if (!SPEAK.speaking || MIC.rec) { end(); return; }
    an.getFloatTimeDomainData(buf); let r = 0; for (let i = 0; i < buf.length; i++) r += buf[i] * buf[i]; r = Math.sqrt(r / buf.length);
    if (performance.now() - t0 < 800) { leak = Math.max(leak, r); return; }
    if (r > Math.max(0.035, leak * 2.5)) { if (++run >= 6) { end(); SPEAK.cancel(); if (S.busy) stop(); micToggle({ followup: true }); } }
    else run = Math.max(0, run - 1);
  }, 50);
}
// After a spoken answer, keep listening for a few seconds so you can reply without the wake word
function startFollowUp() {
  if (!AVATAR_MODE || !AV.cfg.followup || !window.isSecureContext) return;
  const go = () => { if (!MIC.rec && !S.busy) micToggle({ followup: true }); };
  const wait = () => SPEAK.speaking ? setTimeout(wait, 150) : setTimeout(go, 250);
  wait();
}

// ---------------------------------------------------------------- Stella's voice (Piper or Kokoro on the server)
const SPEAK = {
  ctx: null, analyser: null, data: null, freq: null, queue: [], playing: null, fed: 0, gen: 0, busyFetch: 0, enabled: false, onIdle: null,
  firstDone: false, saidAny: false,
  audio() {
    if (!this.ctx) {
      this.ctx = new (window.AudioContext || window.webkitAudioContext)();
      this.analyser = this.ctx.createAnalyser(); this.analyser.fftSize = 512; this.analyser.connect(this.ctx.destination);
      this.data = new Uint8Array(this.analyser.fftSize); this.freq = new Uint8Array(this.analyser.frequencyBinCount);
    }
    return this.ctx;
  },
  level() {
    if (!this.playing || !this.analyser) return 0;
    this.analyser.getByteTimeDomainData(this.data); let s = 0;
    for (let i = 0; i < this.data.length; i++) { const v = (this.data[i] - 128) / 128; s += v * v; }
    return Math.min(1, Math.sqrt(s / this.data.length) * 4);
  },
  // Rough mouth shapes from the sound: where the energy sits (low/mid/high) says open "aa", round "oh/ou" or wide "ee/ih"
  visemes() {
    if (!this.playing || !this.analyser) return null;
    this.analyser.getByteFrequencyData(this.freq);
    const hz = this.ctx.sampleRate / this.analyser.fftSize, band = (a, b) => { let s = 0; for (let i = Math.floor(a / hz); i < Math.min(this.freq.length, b / hz); i++) s += this.freq[i]; return s; };
    const L = band(200, 800), M = band(800, 1700), H = band(1700, 4000), e = L + M + H;
    if (e < 400) return null;
    const l = L / e, m = M / e, h = H / e, c = (x) => Math.max(0, Math.min(1, x));
    const v = { aa: c((m - 0.22) * 3.5), oh: c((l - 0.42) * 3) * c(1 - h * 2.5), ou: c((l - 0.6) * 4), ee: c((h - 0.28) * 3.5), ih: c((h - 0.18) * 3) * 0.6 };
    const sum = Object.values(v).reduce((a, b) => a + b, 0) || 1;
    for (const k in v) v[k] /= sum;
    return v;
  },
  get speaking() { return !!this.playing || this.queue.length > 0 || this.busyFetch > 0; },
  begin() { this.fed = 0; },
  newReply() { this.firstDone = false; this.saidAny = false; },
  // Speak a reply while it's still streaming in. The first bit goes as soon as there's a natural phrase
  // (up to a comma), so she starts talking sooner; after that, whole sentences.
  feed(text, finish = false) {
    if (!this.enabled) return;
    let rest = text.slice(this.fed);
    const fences = (text.slice(0, this.fed).match(/```/g) || []).length;
    if (!finish && fences % 2 === 1) return;    // inside a code block: wait until it closes
    let cut = -1;
    if (finish) cut = rest.length;
    else {
      const rx = this.firstDone ? /[.!?…:;]["')\]]?\s+|\n{2,}/g : /[.!?…:;,—]["')\]]?\s+|\n{2,}/g;
      const min = this.firstDone ? 40 : 24; let m;
      while ((m = rx.exec(rest))) { if (m.index + m[0].length >= min || /\n/.test(m[0])) { cut = m.index + m[0].length; if (!this.firstDone) break; } }
      const fence = rest.indexOf("```"); if (fence >= 0 && (cut < 0 || fence < cut)) {
        const close = rest.indexOf("```", fence + 3);
        if (close < 0) cut = fence > 0 ? fence : -1; else cut = close + 3;
      }
    }
    if (cut <= 0) return;
    const piece = rest.slice(0, cut); this.fed += cut;
    if (piece.trim()) { this.firstDone = true; this.say(piece); }
  },
  say(text) {
    const gen = this.gen; this.busyFetch++; this.saidAny = true;
    const p = fetch("/tts", { method: "POST", headers: { Authorization: "Bearer " + KEY, "Content-Type": "application/json" },
      body: JSON.stringify({ text, voice: AV.cfg.voice, speed: AV.cfg.speed, engine: AV.cfg.engine, kokoro_voice: AV.cfg.kokoro_voice }) })
      .then(async r => { if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.error || ("HTTP " + r.status)); } return r.arrayBuffer(); })
      .then(buf => buf.byteLength > 44 ? this.audio().decodeAudioData(buf) : null)
      .catch(e => { if (gen === this.gen) avatarStatus("Voice: " + e.message); return null; })
      .finally(() => { this.busyFetch--; });
    this.queue.push({ p, gen }); this.pump();
  },
  async pump() {
    if (this.playing || !this.queue.length) return;
    const item = this.queue.shift(); this.playing = item;
    const buf = await item.p;
    if (buf && item.gen === this.gen) {
      const ctx = this.audio(); if (ctx.state === "suspended") { try { await ctx.resume(); } catch {} }
      if (AVATAR_MODE) bargeWatch();
      await new Promise(res => { const s = ctx.createBufferSource(); s.buffer = buf; s.connect(this.analyser); s.onended = res; item.src = s; s.start(); });
    }
    this.playing = null;
    if (this.queue.length) this.pump(); else { updateAvatarState(); if (this.onIdle) this.onIdle(); }
  },
  cancel() {
    this.gen++; this.queue = [];
    if (this.playing && this.playing.src) { try { this.playing.src.stop(); } catch {} }
    this.playing = null; this.fed = 0;
  },
};

// ---------------------------------------------------------------- what Stella is doing, shared with avatar screens
const CLIENT_ID = uuid();
const DEVICE = AVATAR_MODE ? "avatar screen" : "desktop chat";
function postAvatar(ev) {
  if (!KEY) return;
  fetch("/avatar/event", { method: "POST", headers: { Authorization: "Bearer " + KEY, "Content-Type": "application/json" },
    body: JSON.stringify(Object.assign({ source: CLIENT_ID, device: DEVICE }, ev)) }).catch(() => {});
}

