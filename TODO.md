# StellAI to-do

Ordered from most to least useful for everyday use and technical/creative work (programming, electronics, diagrams).
Effort is a rough guide: **S** about an hour, **M** an afternoon, **L** a day or more.

1. [x] **Quick launch** (app, S): Quick Settings tile and home-screen widget (0.41.0).

### Tools, safety and PC features (0.40.0 = planned Releases 1 and 2)

- [x] **MCP client** (stdio, streamable HTTP, SSE), install approval, pinned versions, ask-first tools, per-mode loading.
- [x] **REA + Reverse Engineer mode**, sandbox for shared files; **Agent Reach** tools; **skill imports** from GitHub.
- [x] **Outside-content guard**, **approval inbox** (phone notifications), **activity timeline** with Undo, **background tasks**.
- [x] **Feature switches**, **rollback**, **backup servers (failover)**, **Report a problem**, **setup checklist**, backups of the new settings.
- [x] **Game detect mode** (Windows app, Linux desktops), **share to Stella**, **ZXing** instead of Google's scanner.
- [ ] **Check on real hardware** (S): REA + Ghidra on the Windows PC; game detection with a Steam game; phone notifications' Approve with the phone locked; failover to a second server.
- [x] **Releases 3 and 4** (0.41.0): private chats, recent-work index, coding work log, record keeping, energy (smart plug), monitors, quiet hours, morning briefing with voice controls, learning from history, widget and tile; Home Assistant (security devices always ask), presence and routines, rooms and wake-word arbitration, announcements, find my phone, cameras and the doorbell.
- [ ] **Check on real hardware** (S): Home Assistant's MCP server with a real token; a smart plug's power reading; Frigate events; two avatar screens hearing one wake word; the widget and tile on the Pixel; find my phone on silent.
- [x] **Release 5 "People"** (0.42.0): voice ID and profiles (owner, adults, kids, guests), email (IMAP/SMTP) and CalDAV calendars, the user's own apps through one documented intent; plus the leftovers: small model while gaming, MCP OAuth, Android feature switches, model on the widget, Tailscale presence, routine time windows, briefing on the phone with voice controls.
- [ ] **Check on real hardware** (S): enrol three voices and try voice ID from the CM5 screen and the phone; a real IMAP account (Fastmail/Proton Bridge) and Nextcloud calendar; OAuth sign-in with a real MCP server; the helper model answering during a Steam game.
- [ ] **Own apps** (M each): add the `.action.ASSIST` handler (docs/app-intents.md) to Twin Star S, AutoHub, Simulcast, Gallery, Terminal and File Space S; confirm each app's real package name.
- [ ] **Back burner**: commercial kiosk/guest mode (plan §12).

### Cleanup (agreed)

- [x] **Tests in the project** (0.27.0): `tests/run_tests.py`, run by GitHub on every upload.
- [x] **No copies inside other files** (0.27.0): the setup installs the real hub and catalog; the hub is built from its sections by `server/build_hub.py`.
- [x] **The server in sections** (0.27.0): `server/hub/*.py`, and one route table for its web addresses (`docs/api.md`).
- [x] **One copy of Stella's instructions and modes** (0.27.0): on the server (`/prompts`), cached by the apps.
- [x] **The reply loop on the server** (0.29.0): `POST /chats/<id>/reply` runs the whole reply and streams events; the phone runs only phone actions and asks for approvals.
- [ ] **Remove the apps' old reply loops** (S): once 0.29.0 has run well on the real model for a while, delete the fallback code in ChatEngine.kt and webchat.html.
- [x] **App cleanup** (0.28.0): app tests before every release, Cancel/Undo buttons on phone actions, up-to-date messages and Check for updates, Settings in folding groups, the chat screen split into five files.
- [ ] **Small tidy-up** (S): one settings folder for the server's state files.

### Long chats that don't run out, and working more like Claude (done in 0.24.0 to 0.26.0)

2. [x] **Bigger context windows** (0.14.1): 32K for 4B, 16–64K for 9B, 64K for 35B on a graphics card, sized so the model stays on the card; 8–16K without one.
3. [x] **Background rolling summaries** (server + clients, M): summarize the oldest turns while idle from ~60% full, fold old summaries together; no waiting.
4. [x] **Recall inside the current chat** (server, M): search the summarized-away part of the same chat and bring exact passages back.
5. [x] **Pinned working notes per chat** (all, M): goals, decisions, names, story facts; always included, never summarized.
6. [x] **Documents beside the chat** (0.26.0): long code and chapters live in a side panel Stella edits by section or passage, with versions; the chat keeps a reference.
7. [x] **Automatic memory** (server, M): pull lasting facts from quiet chats into Memory, with a review list.
8. [x] **Code runner** (server, M): run Python on the server to check maths, test code and analyze files.
9. [x] **Personality and working style** (prompt, S): direct, asks one clarifying question, admits uncertainty, checks its work.
10. [x] **Conveniences** (all, S): auto-continue at the length limit; "Continue in a new chat" carrying notes and summary.

### Working more like Claude on small hardware (0.30.0)

- [x] **Tools on demand**: only the tools a message needs, plus `load_tools`; tools used stay, offered-but-unused ones don't pile up, and a mode switch drops the old mode's tools.
- [x] **Checked tool calls**: arguments repaired and checked against each tool's schema; a call that can't be fixed goes back to her with the exact problem.
- [x] **Ask, then wait**: a reply that asks the user something ends the turn, even if she also called tools.
- [x] **Plan, act, check**: a checklist in the chat for multi-step work, retry once on a failed step, then stop and explain.
- [x] **Skills**: built-in how-to guides (FreeCAD part, Blender model, KiCad board, research, debugging, GitHub fixes) plus your own, in Settings → Skills.
- [x] **Sooner, stricter memory learning**: a few minutes after a chat goes quiet, only what you said, updates instead of near-copies.
- [x] **Personality box** (Settings → Stella): your own description replaces her default character on every device.
- [x] **A bigger brain on demand** (0.31.0): a mixture-of-experts model in system RAM for design work, plans and repeated failures; found by measuring free memory and test-loading it; loads on demand, leaves memory when idle; or on another computer.
- [x] **Her own test set** (0.31.0): thumbs up/down and corrections become cases; replayed with a reviewer's score, by hand or at night.
- [x] **Learning from corrections** (0.31.0): one-line lessons, tied to a skill or for every chat.
- [x] **Checking long answers** (0.31.0): once, fixed in place.
- [x] **Draft-model speed-up** (0.31.0, Windows Test & tune) and **saved chat memory** (llama-server slots).
- [x] **Background jobs** (0.31.0) and a **real browser tool** (headless Edge/Chrome, read-only).
- [x] **Interrupting her by talking** (0.31.0): phone and avatar screen.
- [ ] **Linux setup refresh** (S): re-running the setup adds saved chat memory to the launcher; the draft-model trial isn't in stellai-tune.sh yet.

### On-phone brain (0.32.0)

- [x] **Offline brain on the phone**: llama.cpp's llama-server built for Android in GitHub Actions; picks a model for the phone's memory on first start; Server / Auto / This phone.
- [x] **Finds better models on its own**: weekly Hugging Face search of trusted uploaders, asks before downloading.
- [x] **Manual models**: load a .gguf from storage or paste a Hugging Face link.
- [x] **Careful downloads**: Wi-Fi only by default (mobile data allowed in Settings or per download), resume, checksum.
- [ ] **Check on real phones** (S): load times and speed on a 6 GB and an 8 GB phone; whether downloads survive the app in the background on the owner's phone.
- [x] **Speech without the server** (0.33.0): whisper.cpp on the phone, English, three sizes.
- [x] **Instant phone commands offline** (0.32.4): open apps, timers, alarms… without the model.
- [ ] **Offline extras** (M): a download notification, photos with a small vision model, chats learned into memory once the server is back, other languages for speech.

### Stella's own look (0.34.0)

- [x] **Stella ships with StellAI**: `server/avatar_defaults/` (Stella.vrm + 4 clips); every server adds them to its bin once and she becomes the character.
- [x] **New moments**: wake (jumpscare: screen opens or wakes after 5+ min, first chat of the morning, alarms, on request), hello/goodbye (peace), dance (twirl), bored (finger guns).
- [x] **Wake-up alarms she rings herself** (`set_wake_alarm`): tone, voice and jumpscare on avatar screens; "I'm up" / "Snooze"; phones ring them as reminders.
- [x] **avatar_gesture tool**: "do a twirl", "scare me".
- [x] **Shy idle stance**: hands clasped, toes in, weight moving hip to hip.
- [x] **Unity animations** (0.35.0): `tools/unity2vrma.py` converts Unity Humanoid clips / .unitypackage to .vrma; Cute surprise and Sleeping/waiting (start, loop, get up) ship with her.
- [x] **Bored and asleep actually come** (0.35.0): idle gestures no longer reset the quiet clock.
- [ ] **Check on real screens** (S): the stance (and the converted Unity clips: arms/fingers are the least certain part) (hands meeting in front without clipping), clip blending, alarm sound on the phone's avatar screen with the app in the background.

### Port clash (0.36.0)

- [x] **The AI moves off a busy port** (Windows): if another program has 8080, the model starts on the next free port (saved), the hub reports it at `/health` (`llama_port`), phones follow after checking the model really answers there; the firewall rule gets the new port (one admin prompt).
- [x] The model's status no longer counts a 404 as "running"; the speed test names who answered instead of "not reachable", and its speaking figure no longer rounds 0.6x up to "1x faster" (and Kokoro is warmed up first, like Piper).
- [ ] **Linux/Proxmox** (S): still fixed at 8080 (stellai-setup.sh); same idea there if it's ever needed.

### Avatar everywhere (0.37.0)

- [x] **Avatar on the phone without the server**: the app carries Stella (phone-sized), her animations and the 3D library (`tools/make_offline_avatar.py`, run by Actions); the avatar screen uses them when the server can't be reached, with the phone's own voice and a made-up mouth rhythm.
- [x] **3D Stella is the default look** (once, also when her file was already uploaded); identical files in the bin are listed once.
- [x] **Framing**: measured in her rest pose once she's in place; framed from the top of her hair; tall phone screens show more of her instead of cutting her head off.
- [x] **Avatar settings on phones**: names above their dropdowns, nothing wider than the screen.
- [x] **Auto mode**: telling her about something ("I finished the 3D model") only suggests; one mention without a request only suggests; Relaxed / Normal / Eager.
- [ ] **Check on real phones** (S): the offline avatar (first load time, mouth rhythm with the phone's voice), framing on a few screen shapes.
- [ ] **Offline extras** (M): her own voice offline (a small Piper voice on the phone), the avatar_gesture tool offline.

## Also discussed, not yet built

- [ ] **Pairing computers** (explained, not started): (1) helper machine for voice, search and embeddings; (2) two brains: a fast small model on one machine, the big one on another; (3) one model split across machines with llama.cpp RPC (wired network only). Two graphics cards in one PC beats all three.
- [ ] **Resource savings left out**: smaller (Q8) vision file (couldn't check that the download exists), SearXNG on demand, Windows Defender exclusion and power plan (manual for now).

- [ ] **"Hey Stella" wake word**: the app support is done; train the model in the Colab notebook (see the app README) and drop `hey_stella.onnx` into `~/llm/wakewords/` on the server.
- [ ] **Windows installer, full release**: code signing (no SmartScreen warning), a fixed APK signing key, and testing on real Windows PCs.
- [ ] **Check on real hardware**: the 0.12.5 background service (does the connection survive switching apps on the owner's phone?), the subtitle window and the in-app avatar on the phone, Kokoro on the Windows backup.

## Done

- [x] **Memory review, code runner, working style, conveniences** (app 0.25.0): server learns from quiet chats into a keep/drop list (or saves, or off); `run_python` with plots, time/memory limits and no network; direct, one-question, honest working style; long replies continue by themselves; Continue in a new chat.
- [x] **Long chats** (app 0.24.0): background rolling summaries on the server (from ~60% full, newest ~35% kept, old summaries folded in), `recall_chat` for the exact earlier words of the same chat, 📌 pinned notes per chat (Stella pins decisions herself; never summarized).
- [x] **Move Stella + server/client/both** (app 0.23.0): "move yourself to the server" by voice (Tailscale names or addresses, confirmation, same-account check), the package restored on the new server with the API key, the old server as a signpost that redirects phones, browsers and avatar screens, then a client; avatar announcements. Setup's first question: server only, client only (finds servers on Tailscale) or both, on Linux and Windows.
- [x] **Proxmox + install guides** (app 0.22.0): `stellai-proxmox.sh` (host NVIDIA driver with DKMS, Ubuntu LXC with the cards, /dev/net/tun, nesting for Docker, then the normal setup); container-aware setup (matching driver programs, pinned; no zram or sysctl); start-at-boot service; health check catches driver version mismatches; step-by-step guides for Linux and Proxmox. 
- [x] **Setup screens + model catalog + helper** (app 0.21.0): Linux menu screens and Windows setup window (cards, memory budget, ranked models, conversation length, helper, extras, summary); shared catalog with exact Hugging Face files (split models, MTP versions); helper model for background jobs; test run that sizes the context and keeps MTP only if faster; RAM prompt cache. Next: per-mode models (a coder model for Programmer/CAD/PCB), a speed test the phone app can start.
- [x] **Auto mode + circuits as code** (app 0.20.0): General chats switch modes by themselves (sticky, learns from corrections, chips to redo or pin, topic lanes folded with facts kept, "back to …"); PCB Designer writes circuits in SKiDL, places them wide, autoroutes with Freerouting, and keeps recipes, confirmed pinouts and notes. Next: offer to move a big topic into its own chat; smarter placement (group parts by connection); live KiCad add-on.
- [x] **CAD Designer + PCB Designer** (app 0.19.0): FreeCAD and KiCad modes with versioned, measured, pictured steps; rules checks explained; fab exports; STEP hand-offs between PCB, CAD and Blender. Next: live FreeCAD/KiCad window add-ons.
- [x] **More phone powers** (app 0.17.0): turn off alarms and timers, next alarm, music control / now playing / play by name, volumes per stream, silent and Do Not Disturb, brightness, notifications, contacts, calendar reading, settings panels; Settings → Phone access. 0.17.1: "play ..." goes to Stellar Disc by default when nothing else is playing. 0.18.0: "download ..." sends songs to Stellar Disc's Uplink. Next: Home Assistant controls.
- [x] **Picture to model** (app 0.16.0): reference pictures per 3D workspace (every visual check compares with them; chat photos now carry their id so tools can use them); photo-to-3D shapes with Hunyuan3D-2 mini / multi-view on the NVIDIA card, pausing Stella's model on one card or using a second card; `LLAMA_GPUS` keeps Stella on one card. Next: Windows install for the generator, optional texturing (Hunyuan3D-Paint).
- [x] **3D Modeler mode** (app 0.15.0): Blender kept running in the background on the server; each step is a checked bpy script saved as a new version, with measured changes, four-angle renders and a vision check; revert, history, export (glb/fbx/obj/stl/vrm/blend); Linux setup offers Blender and the VRM add-on. Next: the live add-on for an open Blender window, reusing the same commands.

- [x] **Speed test, instant timers and alarms, security** (app 0.14.0): measured reading/writing/waking/hearing/speaking with a comparison to the last run; phone timers and alarms without the model; firewall limited to the home network and Tailscale; replace-the-API-key command; wrong keys logged; Android backup off.

- [x] **Lighter on resources** (app 0.13.1, merged with the neon look and 0.12.6): instant answers without the model (time, date, sums, lists, clear reminders); the model sleeps after 30 idle minutes; vision on the CPU for graphics cards under 8 GB; lighter 3D character for phones and light-mode screens; silence skips Whisper; repeated short phrases are cached as audio.

- [x] **Avatar screens on phones** (0.12.4–0.12.5): each screen speaks only its own conversations, with a per-screen choice (this screen / + phone app / every device); subtitles in a small window below or beside her (or film-style, or off); no flicker on touch; the in-app avatar starts at once instead of waiting for the chat history; the phone app stays connected in the background (quiet notification, battery-limits button).
- [x] **Line icons instead of emoji** in the Android app.
- [x] **Kokoro voice on Windows**: installs its own embedded Python; falls back to Piper if anything fails.
- [x] **Natural voice conversations**: spoken reply style, smarter end-of-speech, transcribing while you talk, speaking sooner, "let me check" acknowledgements, follow-ups without the wake word, interrupt by talking, speech-friendly text, sound-based mouth shapes, optional Kokoro voice.

- [ ] **Voice, later (needs more GPU)**: full-duplex speech models (listening and talking at once, natural "mm-hm"s), e.g. Moshi, once the Tesla T4 is in.
- [ ] **Your animation ideas**: hand-made versions of the list you're putting together (send it over).
- [x] **Avatar animations, wake word, light mode, height**: built-in gestures plus uploaded .vrma/Mixamo .fbx with when-to-play; wake word in the browser (openWakeWord via ONNX Runtime Web); automatic light mode on a Pi; height (default 5′8″); CM5/Raspberry Pi display setup script.
- [x] **Avatar screen**: full-screen orb or 3D VRM character with Piper voice and lip sync; on the server PC, a spare phone/tablet (app), any browser or a Raspberry Pi kiosk; speaks replies from every device.

- [x] **Package autodetect**: installers pick packages for the distribution, GPU, driver and runtimes (Linux: apt/dnf/pacman/zypper, matched CUDA toolkit, Vulkan for AMD, private Node.js; Windows: driver-matched CUDA build, Visual C++ runtime, Vulkan check).

- [x] **Server screen**: status, model switching and downloads from the phone or desktop chat.
- [x] **Health check**: `stellai-doctor` checks every part of the server and says how to fix what's wrong (app, desktop chat, Linux menu, Windows app).
- [x] **Backups**: nightly zips of everything (keeps 14), optional copy to a second folder, one-step restore.
- [x] **Search past chats**: keyword + meaning search across all chats from the drawer/sidebar, and Stella can search them herself.

- [x] **Hardware tuning**: client mode for slow machines; best 35B quality for RAM + GPU; automatic GPU fitting (--fit) with room for vision and voice; thread split; GPU Whisper with single-pass decoding; Auto thinking (hard questions only, capped); Qwen's recommended sampling.

- [x] **Desktop web chat**: the server serves a browser chat at port 8092 with the same synced chats, modes, projects (drag-and-drop files), library, reminders, photos, diagrams and context refresh.
- [x] **Smarter file search + library**: meaning-based search (nomic-embed, ~140 MB) combined with keywords for project files, plus a shared document library searchable from any chat.
- [x] **Reminders and lists**: reminders ring on all phones (exact alarms, Done/Snooze, repeat daily/weekdays/weekly/monthly); named lists; screens on phone and desktop.
- [x] **Web search**: SearXNG (Docker) or DuckDuckGo, plus reading pages and PDFs; private network addresses blocked.
- [x] **GitHub access**: read code, search, commits, issues and build logs; commit to a new branch and open pull requests after on-screen approval.
- [x] **Smaller, faster prompts**: compact tool descriptions; only the tools (phone and server) a message needs, kept stable per chat; only relevant memories; project excerpts and the time ride on the newest message so the instructions never change (the model server reuses its cache); tool results capped to the space left; 32K context for the 35B model on a 5 GB+ GPU. A "hello" now costs ~1K tokens of overhead instead of ~3K.

- [x] **Modes (mindsets)**: per-chat modes (General, Programmer, Writer, Electronics, Tutor, Brainstorm) plus your own; each sets instructions, creativity, thinking, tools and how refreshes summarize (story memory for fiction). Synced. Replaces the planned "Coding mode" (now the Programmer mode).

- [x] **Automatic updates**: Linux and Windows servers check the repo every 30 minutes and update themselves when Stella is idle, keeping all data. Linux rolls back a version that fails to start; Windows verifies a checksum and reinstalls silently.

- [x] **Projects**: group chats under a project with its own instructions, pinned notes and files (PDF, Word, code, text, images). Small files go to Stella whole; big ones are searched for the parts that matter. Stella can save project notes and search project files herself. Synced through the server.
- [x] **Context refresh**: a context meter under the top bar; when a chat nears Stella's limit she summarizes the older part and continues (automatic, or ⋮ → Refresh context). Exact token counts from the server.

- [x] **Windows installer (preview)**: `StellAI-Setup.exe` built by GitHub Actions; detects CPU/RAM/GPU, picks CUDA, Vulkan or CPU and a model, downloads everything on first run; tray app with start/stop, start with Windows, firewall rule and a QR code to pair phones.
- [x] **QR pairing**: scan the server's QR code with the phone camera and confirm to connect.

- [x] **Long-term memory**: remember/forget tools, automatic learning from quiet chats, a Memory screen to view, add and delete facts; shared by all devices.
- [x] **Photo input**: take or choose photos; Stella sees them through Qwen3.5's vision add-on; photos sync to other devices.
- [x] **Message actions**: long-press to copy, share, retry, or edit and resend (synced).
- [x] **Custom wake word support**: trained `.onnx` models on the server appear in the app's wake word list.
- [x] **Formatted replies with code blocks**: Markdown replies (headings, lists, bold, links), syntax-highlighted code with a Copy button.
- [x] **Engineering calculator tools**: exact maths on the server (SI values like 4.7k, 10uF), Ohm's law, voltage dividers with standard-value suggestions, LED resistors, RC filters, series/parallel, E12/E24/E96 lookup.
- [x] **Diagrams in chat**: schematics (schemdraw), block diagrams and flowcharts (Mermaid), timing diagrams (WaveDrom) rendered on the server, shown in chat, tap to zoom.
- [x] Local model server with GPU support (desktop) and CPU build (laptop)
- [x] Phone app: chat, phone actions, voice commands, spoken replies
- [x] Wake word and default-assistant support
- [x] Chat sync across devices over Tailscale
- [x] Renamed to StellAI; assistant named Stella (renameable)
- [x] Space theme with 8 accent colors

### Linux server: the StellAI window, updates and security (0.38.0-0.39.0)

- [x] **One StellAI window** instead of six menu entries; logs saved and shown, the window stays open on a crash.
- [x] **Updates without the full setup**: from releases only, every file checked against the release's checksums.
- [x] **Update engine**: llama.cpp and whisper.cpp built in the background, switched in only if they work, rolled back by themselves.
- [x] **Extras without the full setup** (`--extras`), and the setup remembers last time's choices.
- [x] **Stella's own account** (`stellai`, `/opt/stellai`), firewall on, wrong-key blocking, one-time browser codes, security health check.
- [x] **Keep awake** while Stella runs; **port fallback** when 8080 is taken.
- [ ] **Find the Linux server crash** from the owner's log (the reason the window was built).
- [ ] **HTTPS over Tailscale** (`tailscale serve`): the phone app needs to accept https addresses (M).
- [ ] **Signed releases**: a signing key kept on the owner's PC, checked by the servers before an update (M).
- [ ] **Remote viewer** (the owner's own app): Tailscale traffic is already allowed through the firewall.
- [ ] **Tray icon** for the Linux window (S).
