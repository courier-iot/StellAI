// ---------------------------------------------------------------- 0.52: this screen's camera, only when allowed here
// An avatar screen with a camera (a laptop's webcam, a tablet, the CM5's camera) tells the server it can look, if its
// settings allow it. When Stella asks, it takes one picture and sends it; a sign shows while it does. No video is
// sent, nothing is recorded, and the camera is switched off again straight away.
const LOOK = { busy: false };
function screenHello() {
  if (!AVATAR_MODE || !KEY) return;
  api("/screens/hello", { method: "POST", json: { id: CLIENT_ID, room: store.get("room", ""), name: store.get("screenName", ""),
    camera: !!store.get("lookCam", false) } }).catch(() => {});
}
setInterval(screenHello, 30000);
setTimeout(screenHello, 2500);
function showLooking(on) {
  let el = document.querySelector("#lookingBadge");
  if (!el) {
    el = document.createElement("div"); el.id = "lookingBadge";
    el.style.cssText = "position:fixed;top:14px;right:14px;z-index:9999;padding:6px 12px;border-radius:999px;background:rgba(0,0,0,.65);color:#fff;font-size:14px;display:none;align-items:center;gap:6px";
    el.innerHTML = icon("eye") + `<span>${esc(NAME())} ${T("is looking")}</span>`;
    document.body.appendChild(el);
  }
  el.style.display = on ? "flex" : "none";
}
async function screenLook(ev) {
  const [lid, sid] = String(ev.text || "").split(" ");
  if (sid !== CLIENT_ID || !store.get("lookCam", false) || LOOK.busy || !/^[0-9a-f]{12}$/.test(lid || "")) return;
  LOOK.busy = true; showLooking(true);
  let stream = null;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false });
    const v = document.createElement("video"); v.muted = true; v.playsInline = true; v.srcObject = stream;
    await v.play();
    await new Promise(r => setTimeout(r, 500));            // let the camera settle its exposure
    const c = document.createElement("canvas"); c.width = v.videoWidth || 1280; c.height = v.videoHeight || 720;
    c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
    const blob = await new Promise(r => c.toBlob(r, "image/jpeg", 0.85));
    await fetch("/screens/look/" + lid, { method: "POST", headers: { Authorization: "Bearer " + KEY, "Content-Type": "image/jpeg" }, body: blob });
  } catch (e) {
    if (typeof avatarStatus === "function") avatarStatus(T("Camera:") + " " + e.message);
  } finally {
    if (stream) stream.getTracks().forEach(t => t.stop());
    setTimeout(() => showLooking(false), 1500);
    LOOK.busy = false;
  }
}

// ---- Settings → Hardware → an arm → Teach the camera (0.53): link the cameras, click where the gripper is ------------
async function openArmEyes(x) {
  const base = `/arms/${x.id}/vision`;
  let v;
  try { v = await api(base); } catch (e) { return alertBox(e.message); }
  const opts = sel => [`<option value="">${T("None")}</option>`].concat((v.cameras || []).map(c =>
    `<option value="${esc(c)}" ${c === sel ? "selected" : ""} data-notr>${esc(c)}</option>`)).join("");
  const joints = (x.info && x.info.joints) || [];
  const d = dialog(`<h2>${icon("eye")}Teach the camera</h2>
    <p class="sub">So ${esc(NAME())} can pick things up by sight. Choose the camera above the desk and, if there is one, the camera on the gripper. Then, 4 to 9 times over the area she should reach: move the arm just above the desk with the sliders, and click where the gripper is in the picture. Last, lower the arm to the desk from there and press Save down.</p>
    <label class="sub">Camera above the desk</label><select id="aeOver">${opts(v.overhead)}</select>
    <label class="sub" style="display:block;margin-top:6px">Camera on the gripper</label><select id="aeWrist">${opts(v.wrist)}</select>
    <label class="sub" style="display:block;margin-top:6px">Joint that reaches forward</label>
    <select id="aeReach">${joints.map(j => `<option ${j.name === v.reach_joint ? "selected" : ""} data-notr>${esc(j.name)}</option>`).join("")}</select>
    <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="aeCheck" style="width:auto" ${v.check_grip ? "checked" : ""}>Check the grip with the gripper camera</label>
    <div style="position:relative;margin-top:10px;cursor:crosshair"><img id="aeImg" alt="" style="width:100%;border-radius:10px;display:block;background:#0006;min-height:120px"><div id="aeDots"></div></div>
    <div class="sub" id="aeInfo"></div>
    <div class="btns" style="justify-content:flex-start;flex-wrap:wrap"><button class="ghost" id="aeRefresh">${icon("refresh")}New picture</button><button class="ghost" id="aeDown">Save down</button><button class="ghost" id="aeClear">Start over</button></div>
    <div class="btns"><button class="primary" id="close">Done</button></div>`);
  const q = s => d.querySelector(s);
  q("#close").onclick = () => d.remove();
  const show = nv => {
    v = { ...v, ...nv };
    q("#aeInfo").textContent = `${v.spots.length} ${T("spots taught")} · ${Object.keys(v.down || {}).length ? T("down is taught") : T("down not taught yet")}`;
    q("#aeDots").innerHTML = v.spots.map((s, i) => `<span data-i="${i}" title="${T("Remove")}" style="position:absolute;left:${s.x * 100}%;top:${s.y * 100}%;width:14px;height:14px;margin:-7px;border-radius:50%;border:2px solid #fff;background:var(--accent);cursor:pointer"></span>`).join("");
    q("#aeDots").querySelectorAll("[data-i]").forEach(dot => dot.onclick = async e => {
      e.stopPropagation();
      try { show(await api(base, { method: "POST", json: { remove: +dot.dataset.i } })); } catch (er) { alertBox(er.message); }
    });
  };
  const picture = async () => {
    if (!v.overhead) { q("#aeImg").removeAttribute("src"); return; }
    try {
      const r = await fetch(`/arms/${x.id}/overhead.jpg`, { headers: { Authorization: "Bearer " + KEY } });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
      q("#aeImg").src = URL.createObjectURL(await r.blob());
    } catch (e) { notice(e.message); }
  };
  const save = async () => {
    try {
      show(await api(base, { method: "POST", json: { overhead: q("#aeOver").value, wrist: q("#aeWrist").value, reach_joint: q("#aeReach").value, check_grip: q("#aeCheck").checked } }));
      picture();
    } catch (e) { alertBox(e.message); }
  };
  ["#aeOver", "#aeWrist", "#aeReach", "#aeCheck"].forEach(s => q(s).onchange = save);
  q("#aeImg").onclick = async e => {
    const b = e.target.getBoundingClientRect();
    try { show(await api(`/arms/${x.id}/spot`, { method: "POST", json: { x: (e.clientX - b.left) / b.width, y: (e.clientY - b.top) / b.height } })); notice(T("Spot saved.")); } catch (er) { alertBox(er.message); }
  };
  q("#aeDown").onclick = async () => { try { show(await api(`/arms/${x.id}/spot`, { method: "POST", json: { down: true } })); notice(T("Saved.")); } catch (e) { alertBox(e.message); } };
  q("#aeClear").onclick = async () => { try { show(await api(base, { method: "POST", json: { clear: true } })); } catch (e) { alertBox(e.message); } };
  q("#aeRefresh").onclick = picture;
  show({});
  picture();
}
