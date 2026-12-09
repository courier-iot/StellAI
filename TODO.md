# StellAI to-do

What's still open. Everything that's done is in [CHANGELOG.md](CHANGELOG.md).
Effort is a rough guide: **S** about an hour, **M** an afternoon, **L** a day or more.

## Check on real hardware

- [ ] **0.46** (S): arduino-cli install and a real ESP32 flash; Proxmox token on the DL380p (status, snapshot); ntfy on the phone (alert, approval, reminder); Immich search and a slideshow on a TV.
- [ ] **0.45** (S): an avatar screen on a TV showing a chart, the dashboard and a camera; the ESP32 arm firmware flashed and found over USB and Wi-Fi; STOP from the phone, the web chat and the board's button; the Proxmox container seeing a USB arm.
- [ ] **0.44** (S): the Easy setup on a fresh Linux PC and on Proxmox; the StellAI window in Japanese (fonts) and with "Show more"; a bug report from the phone (Gmail-free mail app, e.g. K-9/Thunderbird), the web chat and the window (xdg-email with Thunderbird); the welcome on a new browser; Stella answering in Spanish, and speech with the multilingual Whisper model.
- [ ] **0.43** (S): a kid's tablet with its own key; HTTPS over Tailscale with the phone app; a release key with the GitHub secret (the first signed release); personality training on the NVIDIA card (Linux); a model switch with a real test set; an off-site copy to the NAS and to a second server; the first real-model check run in Actions.

- [ ] **People, email, MCP sign-in** (0.42, S): enrol three voices and try voice ID from the CM5 screen and the phone; a real IMAP account (Fastmail/Proton Bridge) and Nextcloud calendar; OAuth sign-in with a real MCP server; the helper model answering during a Steam game.
- [ ] **Home** (0.41, S): Home Assistant's MCP server with a real token; a smart plug's power reading; Frigate events; two avatar screens hearing one wake word; the widget and tile on the Pixel; find my phone on silent.
- [ ] **Tools and PC features** (0.40, S): REA + Ghidra on the Windows PC; game detection with a Steam game; phone notifications' Approve with the phone locked; failover to a second server.
- [ ] **Avatar** (0.34–0.37, S): the stance and the converted Unity clips (arms and fingers are the least certain part; hands meeting in front without clipping), clip blending, the alarm sound on the phone's avatar screen with the app in the background; the offline avatar on phones (first load time, mouth rhythm with the phone's voice, framing on a few screen shapes).
- [ ] **On-phone brain** (0.32, S): load times and speed on a 6 GB and an 8 GB phone; whether downloads survive the app in the background on the owner's phone.
- [ ] **Older** (S): the 0.12.5 background service (does the connection survive switching apps on the owner's phone?), the subtitle window and the in-app avatar on the phone, Kokoro on the Windows backup.

## Next

- [ ] **Own apps** (M each): add the `.action.ASSIST` handler ([docs/app-intents.md](docs/app-intents.md)) to Twin Star S, AutoHub, Simulcast, Gallery, Terminal and File Space S; confirm each app's real package name.
- [ ] **Find the Linux server crash** from the owner's log (the reason the StellAI window was built).
- [ ] **Linux setup refresh** (S): re-running the setup adds saved chat memory to the launcher; the draft-model trial isn't in stellai-tune.sh yet.
- [ ] **"Hey Stella" wake word**: the app support is done; train the model in the Colab notebook (see the app README) and drop `hey_stella.onnx` into `~/llm/wakewords/` on the server.
- [ ] **Windows installer, full release**: code signing (no SmartScreen warning), a fixed APK signing key, and testing on real Windows PCs.
- [ ] **Tray icon** for the Linux window (S).
- [ ] **Linux/Proxmox port fallback** (S): stellai-setup.sh still uses 8080; same idea as Windows if it's ever needed.

## Later

- [x] **Integrations, next bursts** (0.47): OctoPrint/Moonraker, ROS 2/LeRobot bridge, Uptime Kuma, Forgejo/Gitea, MQTT + ESPHome/Zigbee2MQTT, Matrix/Signal, Paperless-ngx, Navidrome/Jellyfin, Kiwix, ComfyUI, Mocap Trainer S link.
- [ ] **Matrix**: encrypted rooms (needs an end-to-end library).
- [ ] **Phone app**: cards for the 0.47 integrations (the web chat has them).

- [ ] **Arm + camera** (L): let Stella see the arm's work area (a camera on the arm or above the bench) to pick things up by sight, not just by saved poses.
- [ ] **Commercial arm bridges** (M): ready bridges for myCobot, uFactory xArm/Lite 6 and LeRobot SO-101, from tools/stellai_device_sim.py.
- [ ] **A licence for StellAI itself**: the repository has no LICENSE file yet; pick one before sharing the code beyond testers. Check commercial use of the openWakeWord models (non-commercial) and of Hunyuan3D (region limits).

- [ ] **Offline extras on the phone** (M): a download notification, photos with a small vision model, chats learned into memory once the server is back, other languages for speech, her own voice offline (a small Piper voice), the avatar_gesture tool offline.
- [ ] **Personality training on Windows** (M): the Windows app can't load an adapter yet (its launcher needs `--lora`), and the trainer needs CUDA there.
- [ ] **Signed Windows updates** (M): the Windows app's own updater doesn't check the release signature yet (the Linux hub and window do).
- [ ] **Energy in Auto mode**: weigh energy and speed when choosing the small or big model (today only the "Save energy" switch).
- [ ] **Adults' own learning**: adults' chats are kept private for now; their memory only grows through "remember".
- [ ] **Pairing computers** (explained, not started): (1) a helper machine for voice, search and embeddings; (2) two brains: a fast small model on one machine, the big one on another; (3) one model split across machines with llama.cpp RPC (wired network only). Two graphics cards in one PC beats all three.
- [ ] **Resource savings left out**: a smaller (Q8) vision file (couldn't check that the download exists), SearXNG on demand, Windows Defender exclusion and power plan (manual for now).
- [ ] **Voice, later (needs more GPU)**: full-duplex speech models (listening and talking at once, natural "mm-hm"s), e.g. Moshi, once the Tesla T4 is in.
- [ ] **Your animation ideas**: hand-made versions of the list you're putting together (send it over).
- [ ] **Remote viewer** (the owner's own app): Tailscale traffic is already allowed through the firewall.
- [ ] **One settings folder** for the server's state files (needs a move for existing installs; not worth it alone).

## Back burner

- [ ] **Commercial kiosk / guest mode** (plan §12): a locked-down screen that keeps Stella's personality and may remember clientele, separate from the owner's memory.
