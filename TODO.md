# StellAI to-do

Only what's still open. Everything that's done is in [CHANGELOG.md](CHANGELOG.md).
Effort is a rough guide: **S** about an hour, **M** an afternoon, **L** a day or more.

## Up next

- [ ] **0.52: Robots that see** (L)
  - A camera over the bench or on the arm, so Stella finds and picks things up by sight, not only by saved poses.
  - Ready bridges for myCobot and uFactory xArm / Lite 6 (LeRobot SO-100/101 and ROS 2 are done).
- [ ] **0.53: Smarter household** (M)
  - Kiosk / guest mode: a locked-down screen (a shop or front desk) that keeps Stella's personality and may remember
    customers, kept apart from your own memory.
  - Adults' own learning: their chats are private for now, so their memory only grows through "remember".
  - Auto mode weighing energy against speed when it picks the small or big model (today only the "Save energy" switch).

## Check on real hardware

Built and tested against stand-ins, not yet tried for real:

- [ ] **Integrations** (0.46–0.50): an ESP32 flash with arduino-cli; Proxmox on the DL380p (status, snapshot); ntfy on the
  phone; Immich slideshow on a TV; OctoPrint or Moonraker; MQTT devices; Jellyfin/Navidrome on a screen; Matrix (and
  Pantalaimon) and Signal; Uptime Kuma, Paperless, Forgejo, Kiwix, ComfyUI on the T4.
- [ ] **Working together** (0.48–0.50): alerts and yes/no approvals in Signal; the printer watch; Kuma offering a
  Proxmox restart; Paperless dates; firmware commits; event jobs; Home Assistant's live connection; safety sensors
  stopping an arm; music ducking.
- [ ] **Accounts** (0.49): signing in on the phone, web chat and Windows app; "Sign-in required"; a shared TV screen.
- [ ] **Updates and backups** (0.51): the first signed Windows update; a restore that brings sign-ins and integrations
  back; the tray icon on Mint.
- [ ] **Screens and hardware** (0.45): a TV showing a chart, the dashboard and a camera; the ESP32 arm over USB and
  Wi-Fi; STOP from the phone, the web chat and the board's button; a USB arm inside the Proxmox container.
- [ ] **Setup and languages** (0.44): Easy setup on a fresh Linux PC and on Proxmox; the StellAI window in Japanese;
  a bug report from each app; Stella answering in Spanish.
- [ ] **Security and training** (0.43): a kid's tablet with its own key; HTTPS over Tailscale; personality training on
  the T4; a model switch with a real test set; an off-site copy; the real-model check in Actions.
- [ ] **People, home and tools** (0.40–0.42): voice ID from the CM5 screen and the phone; a real IMAP account and
  Nextcloud calendar; MCP OAuth sign-in; Home Assistant with a real token, a smart plug's power, Frigate; two screens
  hearing one wake word; widget and tile; find my phone on silent; REA + Ghidra; game detection; Approve with the phone
  locked; failover to a second server.
- [ ] **Avatar and phone** (0.32–0.37 and older): the converted Unity clips (arms, fingers, hands in front); clip
  blending; the alarm on the phone's avatar screen; the offline avatar on phones; the on-phone brain on a 6 GB and an
  8 GB phone; the background connection when switching apps; Kokoro on the Windows backup.

## Waiting on you

- [ ] **Find the Linux server crash**: the StellAI window's *Copy log* (or `/opt/stellai/logs/server.log`) from when it
  happens.
- [ ] **"Hey Stella" wake word**: train it in the Colab notebook ([guide](docs/guide.md#custom-wake-word-hey-stella)) and drop
  `hey_stella.onnx` into the server's wakewords folder.
- [ ] **Your own apps**: add the `.action.ASSIST` handler ([docs/app-intents.md](docs/app-intents.md)) to Twin Star S,
  AutoHub, Simulcast, Gallery, Terminal and File Space S, and confirm each app's package name.
- [ ] **Your animation ideas**: send the list over.
- [ ] **A licence for StellAI**: pick one before sharing the code beyond testers. Note that openWakeWord's models are
  non-commercial and Hunyuan3D has region limits.

## Later

- [ ] **Windows installer, full release** (M): code signing (no SmartScreen warning), a fixed APK signing key, testing on
  real Windows PCs.
- [ ] **Offline extras on the phone** (M): her own voice offline (a small Piper voice), photos with a small vision model,
  other speech languages, a download notification, chats learned into memory once the server is back, gestures offline.
- [ ] **Personality training on Windows** (M): the Windows launcher needs `--lora`, and the trainer needs CUDA there.
- [ ] **Pairing computers** (L): a helper machine for voice and search; two brains (fast and big) on two machines; one model
  split across machines with llama.cpp RPC. Two graphics cards in one PC beats all three.
- [ ] **Full-duplex voice** (L, needs GPU room): listening and talking at once, with natural "mm-hm"s (e.g. Moshi).
- [ ] **Small savings** (S each): a smaller vision file, SearXNG started on demand, a Windows Defender exclusion and power
  plan.
- [ ] **Remote viewer** (your own app): Tailscale traffic is already allowed through the firewall.
- [ ] **One settings folder** for the server's state files (needs a move for existing installs; not worth it alone).
