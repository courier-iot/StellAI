# StellAI to-do

Only what's still open. Everything that's done is in [CHANGELOG.md](CHANGELOG.md).
Effort is a rough guide: **S** about an hour, **M** an afternoon, **L** a day or more.

## Up next

- [ ] **Rich accessibility update, the rest** (L; Frigate, Docker/Portainer, Pi-hole/AdGuard, Grafana and Mealie came in 0.65): wire Stella into more of the usual homelab programs, as integrations with
  the same cards, health checks and permissions. Candidates (pick from these when we get there):
  - **Cameras and security:** Scrypted, go2rtc streams on the avatar screens.
  - **Servers and storage:** TrueNAS, Unraid, Proxmox Backup Server, Syncthing, Nextcloud files.
  - **Network:** UniFi or OPNsense ("who's on the Wi-Fi?"),
    WireGuard.
  - **Monitoring:** Prometheus, Netdata, Healthchecks.io, Gotify.
  - **Media:** Sonarr, Radarr, Lidarr, Prowlarr, qBittorrent or Transmission, Audiobookshelf, Plex (beside Jellyfin).
  - **Home life:** Tandoor, Grocy (pantry and chores), Homebox (inventory:
    "where's the soldering iron?"), Actual Budget or Firefly III, Vikunja, Joplin or Trilium notes, FreshRSS.
  - **Automation:** Node-RED and n8n (start a flow, or let a flow ask Stella), ESPHome dashboard, Zigbee2MQTT
    pairing ("pair a new sensor").
  - Ties in with: watching jobs (0.52) for camera events, the scheduler and event jobs (0.50) for everything that
    reports changes, show on screen (0.45) for dashboards and recipes, and Paperless/Immich-style cards (0.46–0.48).

## Check on real hardware

**Rule for new features (owner, 2026-12-17):** check first during the install, show it in Settings (web chat and phone app), and let people
just ask for it, typed or by voice. Still missing: the buttons of *Programs Stella can set up* in the phone app (asking her works).

Built and tested against stand-ins, not yet tried for real:

- [ ] **Computers** (0.64): the helper on the Mint PC (reading buttons by name, the sign) and on a Windows PC; *Test her aim*
  with her real model, then decide on clicking by sight or a screen model such as Holo3.
- [ ] **Programs Stella sets up** (0.66): the Programs check on GitHub green, then on the Mint PC: Set up Docker, "set up Mealie", "set up Homebox"
- [ ] **Homelab programs** (0.65): Frigate, Portainer, Pi-hole 6 / AdGuard Home, Grafana and Mealie with the real programs;
  *What do I have?* (0.67) on the home network, with Portainer connected and a PC helper running.
- [ ] **Integrations** (0.46–0.50): an ESP32 flash with arduino-cli; Proxmox on the DL380p (status, snapshot); ntfy on the
  phone; Immich slideshow on a TV; OctoPrint or Moonraker; MQTT devices; Jellyfin/Navidrome on a screen; Matrix (and
  Pantalaimon) and Signal; Uptime Kuma, Paperless, Forgejo, Kiwix, ComfyUI on the T4.
- [ ] **Working together** (0.48–0.50): alerts and yes/no approvals in Signal; the printer watch; Kuma offering a
  Proxmox restart; Paperless dates; firmware commits; event jobs; Home Assistant's live connection; safety sensors
  stopping an arm; music ducking.
- [ ] **Accounts** (0.49): signing in on the phone, web chat and Windows app; "Sign-in required"; a shared TV screen.
- [ ] **Seeing** (0.52): a StellAI camera (ESP32-CAM or XIAO S3 Sense) flashed and connected; pan/tilt and the
  motion sensor; a screen's camera for "what's this?"; a watching job with Frigate.
- [ ] **Seeing arm** (0.53): teaching the camera on a real desk; a XIAO S3 Sense on the gripper; pick and place with the
  vision model on the T4; the myCobot and xArm / Lite 6 bridges with real arms.
- [ ] **Smarter household** (0.54): a kiosk screen at a counter (fresh conversations, customer notes, nothing of the
  home showing); an adult's learned memory after a week; Balanced choosing on the T4 with a smart plug.
- [ ] **Crew** (0.55): a real research job on the T4; a crew host on the Mint PC's 2060; a CAD make-and-check job; a
  publish to a Forgejo branch and to a share folder; the phone's Crew section.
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
- [ ] **Pairing computers** (L; the crew host in 0.55 does part of it): a helper machine for voice and search; two brains (fast and big) on two machines; one model
  split across machines with llama.cpp RPC. Two graphics cards in one PC beats all three.
- [ ] **Full-duplex voice** (L, needs GPU room): listening and talking at once, with natural "mm-hm"s (e.g. Moshi).
- [ ] **Small savings** (S each): a smaller vision file, SearXNG started on demand, a Windows Defender exclusion and power
  plan.
- [ ] **Remote viewer** (your own app): Tailscale traffic is already allowed through the firewall.
- [ ] **One settings folder** for the server's state files (needs a move for existing installs; not worth it alone).
