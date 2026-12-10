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
