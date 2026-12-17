# StellAI: the full guide

Everything Stella does, in detail. The short version is the [README](../README.md).

Meet **Stella**, your personal voice assistant and chat app, powered by the AI model on your own computer (llama.cpp + Whisper). Nothing goes to the cloud. You can rename her in Settings → Stella.

- **Wake word**: say "Hey Jarvis" (or "Alexa" / "Hey Mycroft") and give a command, hands-free.
- **Default assistant**: long-press the power or home button to talk, instead of Google.
- **Phone actions**: set and turn off alarms and timers, play/pause/skip music and play songs by name, what's playing, volumes, silent and Do Not Disturb, brightness, reading notifications, contacts and calendar, quick settings panels, opening apps, maps, flashlight, battery, plus drafting texts, dialing and calendar events (which you confirm). See [Phone access](#phone-access).
- **Spoken replies** through the phone's text-to-speech voice.
- **Chats sync** across every phone and tablet, stored on your server.
- **Space theme**: starfield background, HUD-style chat, glowing mic, and 8 accent colors (Settings → Stella → Theme color).

## On-phone brain (offline)

Stella can also think on the phone itself, with a small model run by llama.cpp, so she still answers when the server can't be reached, or with no server at all.

- **First start**: the app checks the phone (memory, free storage, 64-bit ARM, Android 9+) and suggests a model that suits it, searched on Hugging Face. Nothing downloads until you say so.
- **Model size by phone**: 4 GB phones about 1B parameters (under 0.9 GB), 6 GB about 2B (1.4 GB), 8 GB and up about 4B (2.7 GB).
- **Finds better models itself**: about once a week (Wi-Fi) it searches models from trusted uploaders (Qwen, bartowski, unsloth, LM Studio, ggml-org, Microsoft, IBM Granite, Hugging Face) and asks before switching. Settings → On-phone brain → *Look for a better model now* does it at once.
- **Your own model**: *Load a model file (.gguf)* picks one from the phone's storage, or paste a Hugging Face link (`owner/repo`, or a link to a `.gguf` file).
- **Downloads**: Wi-Fi only unless *Downloads may use mobile data* is on (one download can also be OK'd on mobile data). They resume after a dropped connection or a restart and are checked against Hugging Face's checksum.
- **Who answers** (Settings → On-phone brain): *Server*, *Auto* (the phone only when the server can't be reached; the default) or *This phone* (always).
- **If the brain won't start**, it tries once more with lighter settings, says why it stopped (for example Android stopping it for memory), and Settings → On-phone brain offers *Find a smaller model*, *Test load* and *Copy brain log*.
- **Simple phone commands work instantly offline**, without the model: open an app, timers, alarms, flashlight, volume, battery, music controls, play a song, settings pages, websites, the time and date.
- **Speech without the server** (English): whisper.cpp turns your voice into text on the phone. Pick *Fast* (32 MB), *Balanced* (60 MB, the default) or *Accurate* (190 MB) in Settings → On-phone brain → Speech; *Auto* uses the phone only when the server can't be reached. The first-run suggestion offers it alongside the brain.
- Offline she has phone actions (alarms, timers, music, apps…) and your saved memories, but no web search, projects or server tools. The brain leaves memory after 10 quiet minutes.
- The brain program is llama.cpp's `llama-server` and the speech program whisper.cpp's `whisper-cli`, built for Android by `app/llama/build-llama-android.sh` and `build-whisper-android.sh` during the GitHub build (versions in `app/llama/LLAMA_VERSION` and `WHISPER_VERSION`; each is cached, so only the first build after a change takes longer).

## Get the APK (no PC tools needed)

1. Create a GitHub repository and upload this folder's contents, including the hidden `.github` folder.
2. The **Actions** tab runs "Build APK" on every push (~5–8 minutes). It also downloads the openWakeWord models into the app.
3. Open the finished run, download **stellai-apk** under Artifacts, unzip it on your phone, and install `app-debug.apk`.

To install a newer build over an older one, you may need to uninstall the old one first. Your chats are safe on the server and come back after a sync.

## The server

The AI runs on your computer. Pick one:

- **Linux** (Linux Mint, Ubuntu): run `server/stellai-setup.sh`. It detects your hardware, builds llama.cpp for your GPU and adds the **StellAI** window to the menu (start and stop Stella, pair phones, logs and tools). Step by step: [docs/install-linux.md](install-linux.md).
- **Proxmox VE** (a server running VMs): run `server/stellai-proxmox.sh` on the Proxmox host. It installs the NVIDIA driver on the host, creates an LXC container for Stella with the graphics cards shared into it (no PCIe passthrough, so HP Gen8 servers work), and runs the normal setup inside it, as a service that starts with the host. Step by step: [docs/install-proxmox.md](install-proxmox.md).
- **Windows 10/11 (preview)**: install `StellAI-Setup.exe` from the "Build Windows installer" Actions run. See [windows/README.md](../windows/README.md).

### Easy or Custom

The Linux and Proxmox setups start with one question: **Easy (recommended)** or **Custom**. Easy shows what this computer has and **what to expect** from it (Great / Good / Works, but slowly / Not recommended, with the best model and its speed, and what holds it back), then picks everything the Custom screens would recommend and installs. Custom walks through every screen below. `EASY=1` or `EASY=0` answers it ahead. The first screens are in the computer's language when it's Spanish, French, German, Portuguese, Japanese or Chinese (`STELLAI_LANG=es` to choose); English otherwise.

### Setup screens

The first question is **what the computer should be**: *server and client* (Stella runs here and you chat here too), *server only* (no desktop shortcuts; starts at boot as a service on Linux, with Windows in the tray), or *client only* (the desktop chat and avatar screen pointed at another server, with nothing big installed; it lists the StellAI servers it finds on your Tailscale devices). Then both setups walk through the same steps, with nothing downloaded until you confirm the summary. Linux shows menu screens in the terminal (arrow keys, space bar); `PLAIN_UI=1` gives plain questions. Windows shows them in the setup window.

1. **This computer**: processor (and whether it has AVX2), memory, every graphics card, free disk space.
2. **Graphics cards**: with two or more, tick the ones Stella's model may use. Cards left out stay free for the helper and 3D jobs.
3. **Memory**: how much RAM StellAI may use (nearly all on a dedicated server, less on a PC you also use).
4. **The model**, ranked for those cards and that memory: ★ best overall, ⚡ fastest, ⌨ best coder and ◆ smartest (if it's slower), each with its size and an estimated speed. *Show every model* lists every model and size that fits; you can also paste your own Hugging Face `.gguf` link. The choices come from a catalog (`server/stellai_tune.py`): Qwen3.5 0.8B to 122B-A10B and Qwen3.6 27B / 35B-A3B. The exact files are looked up on Hugging Face at install time, so big models split into parts work too. It updates along with the server.
5. **Conversation length**, with the recommended size for that model.
6. **Helper model** (see below): on the processor, on a spare card, or none.
7. **Extras**: photos, Tailscale, web search, the 3D Modeler, CAD and PCB designers, voice model size, the MTP speed-up test and the test run.
8. **Summary**, with download size and free disk space. Then it installs, and the **test run** measures the real speed.

Unattended runs can answer ahead: `MODEL_CHOICE=qwen3.6-27b ANSWER_blender=y ANSWER_test=n ./stellai-setup.sh` (the old `MODEL_CHOICE=1/2/3` still works).

### Helper model

A small second model (Qwen3.5 2B, or 0.8B on smaller machines) runs next to Stella for quick background jobs: learning memories from chats, and deciding which mode a message needs when Auto mode's keywords can't tell. Those jobs stop queueing behind the main model. It runs on the processor by default (about 2 GB of RAM), or on a graphics card Stella's model doesn't use. If it isn't running, the main model does those jobs as before. The health check shows it.

### Test run and the MTP speed-up

After installing, the test run loads the model, measures how fast it writes and reads, and checks the conversation length really fits (halving it until it loads). Models with **Multi-Token Prediction** (Qwen3.5/3.6 MTP versions) are then tried with llama.cpp's MTP speed-up. It's kept only if it's at least 10% faster on this computer: it helps a lot on some machines and is slower on others. Results go into the settings. To run it again: **Speed test** in the Linux StellAI window, or **Test & tune** in the Windows app.

### Tuned automatically for your hardware

The setup (Linux script or Windows installer) checks the computer and sets things up for it:

- **Slow computer?** A 2-core machine without a usable graphics card (like the T470) is offered *client mode*: it just opens Stella on your stronger server, with the same chats and much faster answers, and installs nothing big.
- **Model quality:** each model's most accurate version that fits the memory and cards you gave StellAI. A smaller version is offered too when it fits entirely on the graphics card and runs much faster.
- **Prompt cache in RAM:** sized to the memory budget, so going back to another chat doesn't mean re-reading it from the start.
- **GPU use:** llama.cpp fits as much of the model onto the graphics card as it can (leaving room for the vision add-on and voice), instead of a fixed split.
- **Threads:** physical cores for writing replies, all threads for reading long prompts.
- **Voice:** Whisper runs on the graphics card when there is one, with quick single-pass decoding.
- **Thinking:** Settings → *Thinking before answering*: **Auto** (default) thinks only when a question looks hard (debugging, maths, design, long questions) and answers simple things instantly. Thinking is capped (1K tokens on small setups, 2K on bigger ones) so it can't fill Stella's memory.
- **Sampling:** Qwen's recommended settings for Qwen3.5 are used (precise for code; a mild repetition penalty elsewhere).

### Light on resources

- **Instant answers:** the time, the date, sums, "add milk to my shopping list", "what's on my parts list" and clear reminders ("remind me to call Sam in 20 minutes", "…at 5:30 pm") are answered by the server itself, without the AI model. Anything else, or anything ambiguous ("remind me at 5"), goes to the model as before. Off in Writer, Tutor, Brainstorm and custom modes.
- **The model sleeps when idle:** after 30 quiet minutes it leaves RAM and GPU memory, and the next message loads it again (a few seconds). Change it with `SLEEP_IDLE_MIN="60"` in `~/llm/model.conf` (Linux) or `"sleep_idle_min": 60` in the Windows config; `0` keeps it loaded.
- **Small graphics cards (under 8 GB):** the photo add-on runs on the CPU, so about 1 GB more of the card holds the model. Photos take a few seconds longer to read. To undo: `VISION_GPU="1"` (Linux) or `"vision_gpu": true` (Windows).
- **Lighter character on phones:** phones, tablets and light-mode screens load a copy of the 3D character with textures capped at 1024 px (made once on the server; the original is untouched). Smaller download, much less graphics memory.
- **Voice:** silent recordings skip speech recognition, short phrases Stella repeats ("Okay.", "Reminder set.") are kept as audio, and speech recognition gets the processor ahead of the model.
- New model-server options are only used when the installed llama.cpp build supports them.

### Longer conversations

The context window (how much of a chat Stella holds at once) is sized for the computer: as long as fits without pushing the model off the graphics card, and short where there is no card, because a CPU takes minutes to re-read a long chat. Examples: RTX 2060 6 GB: 4B 32K, 9B 16K, 35B 64K. Tesla T4 16 GB: 9B and 35B 64K. No graphics card: 8K, or 16K with 6+ cores. Windows works it out at every start; on Linux re-run setup or switch models. To set your own: `NET_CONTEXT="32768"` in `~/llm/model.conf`, or `"context": 32768` in the Windows config.

### Speed test

**Speed test** (phone app → Server, the desktop chat's server window, or the Windows app) measures this computer as it is set up: how fast Stella reads and writes, how long she takes to wake after sleeping, and how long hearing and speaking take. Each run is compared with the last one on the same model, so you can see whether a change helped. It takes up to a minute and Stella can't chat meanwhile.

### Security

- **Firewall:** Stella's ports (8080, 8092) are open to your home network and Tailscale only. Linux applies this each time the server starts; on Windows new installs get it, and older ones can switch with **Limit firewall** in the app's Options.
- **Replacing the API key** (lost phone, key seen by someone): Linux `~/llm/stellai-new-key.sh`, Windows **New API key…** in Options. Every device then pairs again with the new QR code.
- **Wrong keys are logged** in the server's activity, with the address they came from.
- **The phone app is left out of Google's backup** and phone-to-phone transfers, so the server address and key stay on the phone.
- Timers and alarms asked for on a phone ("set a timer for 10 minutes", "wake me up at 6:30 am") are instant answers too.

### Automatic updates

Both servers keep themselves up to date from this GitHub repo's releases (GitHub makes one after each successful upload to main, once every test passes), checking every 12 hours (Check for updates checks at once). They only install an update when Stella has been idle for a couple of minutes, and your chats, memories, projects, models and settings are never touched.

- **Linux**: the server (`stellai_hub.py`) downloads the newest release's files, checks each one against the release's checksum list (`stellai-server-files.sha256`), tests the new server, then restarts itself; the Linux scripts update with it. If a new version fails to start, it goes back to the previous one automatically and skips that version. The StellAI window also has **Update now**, **Update engine** (builds the newest llama.cpp and whisper.cpp in the background and switches only to a build that works) and **Extras…**; none of them needs the full setup. To check right away, tap **Check for updates** on the phone's Server screen.
- **Windows**: every build on the main branch is published as a release (`windows-v0.1.N`). The app downloads it, checks its checksum, and reinstalls itself silently, without an admin prompt. See *Options* in the app to check now or turn automatic installs off.

## Screens and hardware

- **Show on screen**: "show my calendar on the living room TV", "put that diagram on the projector", "show the front door camera", "back to you". Stella puts pictures, charts, documents, web pages, videos, cameras or the home dashboard full-screen on the avatar screens (any TV, projector or display showing `/avatar`), one room or all of them. Settings → Screens does it by hand.
- **Hardware**: robot arms and other devices plug into the server (USB) or join over the network, and Stella can use them. They speak the StellAI device protocol, and a home-made ESP32 arm works like a commercial one. There are a STOP button on every screen, joint limits, a speed cap and a watchdog. See [docs/devices.md](devices.md) for the firmware, wiring, safety and protocol, and `tools/stellai_device_sim.py` for an arm to try without hardware.

## Integrations

Set up in the web chat, Settings → Integrations ([guide](integrations.md)):

- **Firmware (arduino-cli)**: Stella writes, compiles and flashes ESP32/Arduino firmware herself. Flashing asks first.
- **Proxmox**: the host and its VMs and containers. Changes ask first.
- **ntfy**: phone notifications without Google's push service.
- **Immich**: your photo library, searchable and shown on the TVs as slideshows.
- **3D printer** (OctoPrint, Moonraker): status, camera, print (CAD parts sliced with PrusaSlicer). Printing asks first.
- **MQTT** (Zigbee2MQTT, ESPHome, Tasmota…): sensors and switches by name, no Home Assistant needed. Locks ask first.
- **Navidrome, Jellyfin**: your music and films, played on the avatar screens.
- **Matrix, Signal**: chat with Stella from Element or Signal; only the people you list.
- **Uptime Kuma, Kiwix, Paperless-ngx, Forgejo/Gitea, ComfyUI**: what's down, offline Wikipedia, your documents, your Git server (pull requests only), pictures on your GPU.
- **Accounts**: a user name and password for each person; the server decides who's talking, each person has their own chats and reminders, and sign-in can be required ([accounts](accounts.md)).
- **They work together**: alerts and yes/no approvals in Matrix or Signal, a printer that tells you when it's done, Uptime Kuma offering to restart the Proxmox guest behind a service, Paperless dates turned into reminders, firmware history in Forgejo, and safety sensors that hold the arms still ([details](integrations.md#how-they-work-together)).
- **Schedules and events** (0.50): "in 20 minutes…", "every 15 minutes…", actions that run one tool straight away with no AI in between ("turn the desk plug off at 11 pm"), plain messages, and jobs that run when something happens ("when the print finishes, turn the workshop lights off", "when the front door opens after 10 pm, tell me"). Events come from MQTT and Home Assistant devices (live, through Home Assistant's websocket), the 3D printer and Uptime Kuma.
- **One graphics card, shared** (0.50): pictures from ComfyUI wait their turn, don't start while the chat model is writing, and ComfyUI lets go of the card afterwards, so the chat model keeps its room.
- **Mocap Trainer S** sends movements to the avatar ([link spec](mocap-link.md)); **ROS 2 and LeRobot** arms join through bridges in `tools/`.

## Languages, help and legal

- **Languages**: English (the default), Spanish, French, German, Portuguese, Japanese and Chinese. The web chat (Settings → Language), the phone app (Settings → Language) and the StellAI window (the picker next to *Show more*) translate their main screens, and Stella answers in the chosen language. Translations live in `server/i18n/` ([how to add one](../server/i18n/README.md)).
- **First run**: the web chat opens a welcome with the language, your name, her name, what to expect from the hardware, pairing a phone and the privacy note. Settings → Welcome shows it again.
- **Report a bug**: web chat Settings, phone Settings → Help and legal, the StellAI window, or the Windows tray. You describe what happened and add screenshots; the server adds a health check and its recent log with keys removed, all in one zip, and your own email app opens addressed to stellai.blank036@passfwd.com. Nothing is sent until you press Send.
- **Legal**: [privacy note](PRIVACY.md), [terms](TERMS.md) and [third-party notices](../THIRD_PARTY_NOTICES.md), also in the apps and at `/legal` on the server.

## Set up

1. On the laptop or desktop (whichever is your server), start Stella (**StellAI** in the Linux menu, or the Windows app). It shows the **server address** and **API key** and a QR code. In the app, tap **Settings → Scan to connect**, scan the code and tap **Connect** (the phone's camera app works too).
2. In the app's **Settings**, enter both and tap **Test connection**. Both lines should show ✓.
3. **Use the Tailscale address** (`http://100.x.x.x:8080`) so the app works both at home and away. Install Tailscale on the phone and sign in with the same account as the server.

### Make it your voice assistant

In Settings → **Voice**:

1. Turn on **Wake word**, pick a phrase, and allow microphone and notifications.
2. Tap **Allow background actions** and allow "Display over other apps". Without it, Android stops voice commands from opening apps while StellAI isn't on screen.
3. Tap **Open assistant settings** → **Digital assistant app** → choose **StellAI**. Long-pressing power or home now starts listening.
4. Save.

A notification, "Listening for Hey Jarvis", stays while the wake word is on. Android requires it. Tap **Stop listening** in it to turn listening off.

**After a reboot, open the app once** to restart wake-word listening. Android doesn't let apps start the microphone in the background on their own.

### How a voice command flows

Wake word heard on the phone (beep) → you speak → it stops after a short pause (second beep) → the audio goes to Whisper on the server → the text goes to the AI → the AI runs phone actions and answers out loud.

## What setup installs (detected automatically)

Both installers look at the computer first and install only what fits it:

- **Linux**: works on Mint/Ubuntu/Debian (apt), Fedora (dnf), Arch (pacman) and openSUSE (zypper), with package names translated for each. NVIDIA cards get a CUDA build. Setup reads the driver's CUDA version and the card's compute capability, reuses an installed toolkit if it fits, otherwise installs the matching `cuda-toolkit-X-Y` from NVIDIA (Ubuntu/Mint/Debian) or the distribution's own, and compiles exactly for that card. AMD cards with their own memory get a Vulkan build (Mesa). Everything else gets a CPU build tuned to the processor. Node.js older than 18.19 is replaced by a private Node.js 22 LTS for diagrams, and zram uses zramswap or zram-generator as the distribution prefers.
- **Windows**: picks the llama.cpp build your NVIDIA driver can run (newest CUDA version up to what the driver supports), Vulkan for AMD/Intel cards, or the CPU build; the matching whisper.cpp build; and installs the Microsoft Visual C++ runtime if it's missing. The setup page lists all of this under **Will install**, with a tip when a driver update would make it faster.

## Moving Stella to another computer

Say **"Stella, move yourself to the server"** (any Tailscale device name works, or an address). She checks that StellAI is running there, asks you to confirm, then moves everything: chats, memories, projects, reminders and lists, photos, diagrams, wake words, the avatar and its settings, modes and the API key. Models stay: the other computer uses its own. It takes a few minutes, and new messages wait meanwhile.

- The **avatar screen** says she's moving, and then that she's there.
- **Phones, browsers and avatar screens follow her by themselves**: the old computer stays up as a signpost and points them to the new address. Nothing needs pairing again, because the API key moves with her.
- The **old computer becomes a client**: its model, voice and helper stop, so it uses no resources beyond the small signpost. Move her back the same way any time.
- The receiving server only accepts a move from a device on your own Tailscale account.

To test it, use two computers with StellAI installed (any model on the second): move A → B, check, then move B → A. Each move starts from a fresh backup, so the original data is never touched until the new server has it.

## Desktop chat

Chat with Stella from any computer's browser at **http://SERVER:8092** (on the server itself: *Web chat* in the Linux StellAI window, or *Open chat in browser* in the Windows app). It's the same chats as your phones, synced live, with modes, projects (including adding files by drag and drop), the library, reminders and lists, photos (paste or the camera button), diagrams and the context meter. Enter the API key once per browser. Phone actions (alarms, apps, texts) only work on the phone.

## Server screen: status, models, health check, backups

Drawer → **Server** on the phone, or **Server** at the bottom of the desktop chat's sidebar.

- **Status**: whether the model is loaded, which model, context size, GPU/CPU, RAM and GPU memory, uptime.
- **Switch model**: the models that fit this machine are listed with their size. Tap **Download** to fetch one (progress shows; it keeps going if you close the app), then **Switch**. Stella is away for about a minute while the new model loads; chats and settings stay the same. On Linux this rewrites `~/llm/model.conf` and restarts only the model server.
- **Health check** (*Check everything*): AI model, voice, meaning search, web search, chat database, disk space, backups, PDF reading, diagrams, GitHub, Tailscale and updates, each with a fix when something is wrong. On the server itself: *Health check* in the Linux StellAI window (with a security section: Stella's account, firewall, open ports, key file, SSH, wrong keys) or *Check everything* in the Windows app.
- **Backups**: every night (between 2 and 5 am when Stella is idle) the server zips your chats, memories, projects, photos, diagrams and wake words into `~/llm/backups` (Windows: `%LOCALAPPDATA%\StellAI\backups`) and keeps the last 14. The GitHub token is left out. *Back up now* makes one immediately, and you can set a second folder (a USB drive, a NAS mount) that every backup is copied to. To restore: `~/llm/stellai-restore.sh` on Linux, or *Restore a backup…* in the Windows app; the old database is kept beside the restored one.

## Avatar screen

Stella gets a face and a voice: a full-screen page with an animated **space orb** or your own **3D character**, which listens, thinks, talks with a natural voice and moves her mouth while speaking. Each screen speaks only the conversations held on it, so a reply is never said twice; in gear → Voice you can let a screen also speak replies to the StellAI phone app, or to every device (handy for a Pi screen in the kitchen). Subtitles show in a small window below her (or beside her, over her film-style, or off — also per screen).

**Phone app in the background:** StellAI stays connected when you switch apps (Settings → Phone access → "Stay connected in the background", on by default), with a quiet notification while it's on. If your phone still cuts it off, use the "Allow running without battery limits" button under that switch.

- **On the server PC**: menu → **StellAI Avatar** (Linux) or **Avatar screen** in the Windows app.
- **Spare phone or tablet**: install the StellAI app, connect it, then drawer → **✦ Avatar screen**. The screen stays on; talk with the big mic button or the app's wake word.
- **Raspberry Pi / CM5 (dedicated screen)**: see [docs/cm5-display.md](cm5-display.md). One script sets it up to start full screen at login.
- **Any browser**: `http://SERVER:8092/avatar` (enter the API key once). The microphone needs a secure page: the server PC itself, Tailscale HTTPS (`sudo tailscale serve --bg 8092`), or the Chrome flag *unsafely-treat-insecure-origin-as-secure*.

**Talking**: say the **wake word** (Hey Jarvis, Alexa, Hey Mycroft, or your own custom one from the server's wakewords folder), press **Space**, or tap the microphone. Wake word detection runs on the screen device itself (the same openWakeWord models as the phone); no audio leaves it until the wake word is heard. While she's talking, a clearer "wake word" is needed (so she doesn't wake herself), and saying it interrupts her.

**The 3D character** is a female `.vrm` character: make one free in [VRoid Studio](https://vroid.com/en/studio) or download one whose license allows personal use from [VRoid Hub](https://hub.vroid.com/en), then the gear → **Upload character**. She's scaled to the height you choose (default **5′8″**, adjustable 4′7″–6′7″). She blinks, breathes, sways, glances around, looks up while thinking, leans in while listening, lip-syncs to her voice, and smiles or looks sorry depending on what she says.

**Animations**: built-in gestures (a wave when the screen opens, looking around, head tilt, weight shift, shoulder roll, a stretch after 10 quiet minutes, a happy bounce (eyes closed in a big smile, hands behind her back, bouncing on the beat with her head rocking side to side)) play every 20–60 seconds while idle, blending smoothly in and out and stopping the moment you talk. Add your own: the gear → **Add animation** with **.vrma** files (VRoid Hub, BOOTH) or **Mixamo .fbx** files (download "Without Skin"), and choose when each plays: while idle, when the screen opens, after a long quiet, when she's happy, or for love and goodnight messages. She **blows you a kiss** (hand to her lips, then sweeping it out to you with a wink) after replies like "love you" or "goodnight", or from the gear → Try. Ask her to **dance** and she does a hip-sway dance: hands behind her head, hips swaying side to side with a little bounce and her hair swinging (it also turns up now and then while she's idle). Uploaded animations are preferred over the built-in ones.

**Shared folder ("bin")**: every character and animation lives in one folder on the server: `~/StellAI Avatar Files` on Linux (a shortcut to `~/llm/avatar/bin`), or **Avatar files** in the Windows app. Put `.vrm` characters in `characters` and `.vrma`/`.fbx` animations in `animations` (name a file `wave@greeting.fbx`, `stretch@quiet.fbx` or `hop@happy.fbx` to choose when it plays; otherwise it plays while idle). Every avatar screen checks the folder about once a second: new and changed files load without restarting, deleted ones disappear, and each screen's stored copy is replaced rather than piling up. Uploading through the gear on any screen puts the file in the same folder. With several characters, pick the active one in the gear. Settings changed on one screen apply to all of them right away.

**Light mode** (automatic on a Raspberry Pi or when a device draws slowly; or on/off in the gear (settings)): fewer pixels and 30 frames a second, so a CM5/Pi 5 stays smooth and phones use less battery. The avatar is drawn on the screen device; the server only sends the files and the voice.

**The voice** is [Piper](https://github.com/rhasspy/piper), a fast neural voice that runs on the server's CPU, private and offline. Six female voices (gear → Voice, with a play preview) and adjustable speed. The first time the avatar screen opens, the server downloads the voice engine, a voice, the 3D and wake word files (~110 MB together); the health check shows the progress. Backups include your character, animations and avatar settings.

## Talking with Stella

Voice conversations are tuned to feel like talking, not dictating:

- **Spoken style**: when you talk to her, she answers like a person speaking: one to three short sentences, no lists or markdown, and no slow "thinking" unless the question is genuinely hard. Ask for detail and she'll go deeper.
- **Knows when you've finished**: a speech detector (Silero VAD on the avatar screen; loudness on the phone) waits longer when you trail off or say "um…", and answers quickly after a clear sentence.
- **Transcribes while you talk**: on the avatar screen, finished phrases are transcribed while you keep talking, so the text is ready almost as soon as you stop.
- **Starts speaking sooner**: she starts with the first natural phrase of her reply instead of waiting for a full sentence (phone and avatar screen), and the server keeps her voice loaded.
- **"One sec, let me check"**: if she needs a tool (web search, reminders, files), she says so instead of going quiet.
- **Follow-ups without the wake word**: after she answers, she keeps listening for about 5 seconds so you can just reply. "Thanks" or "that's all" ends it (she'll say "Anytime!"). Turn off in Settings (phone) or the gear → Conversation (avatar).
- **Interrupt her by talking** (avatar screen, optional): just start speaking while she's talking. Best with a speakerphone that cancels echo, so she doesn't hear herself; off by default.
- **Says things the way people do**: "5V" is "five volts", "3:30" is "three thirty", "$3k" is "three thousand dollars", "e.g." is "for example"; emoji, symbols and links are left out.
- **Mouth shapes from the sound**: the 3D character's lips follow the actual sounds of her voice (open, round or wide), not just the volume.
- **Kokoro voice** (optional, Linux and Windows servers): gear → Voice → Kokoro for a noticeably more natural voice (7 female voices). The server sets it up once in the background (Linux: ~175 MB into its own Python; Windows: ~200 MB including a small private copy of Python, since the Windows app has none of its own) and Piper keeps speaking until it's ready; if Kokoro ever fails, Piper takes over. Kokoro runs as its own process, so it can't slow down or crash the rest of the server.

## Search past chats

Type in the search box at the top of the drawer (phone) or sidebar (desktop). Titles match instantly; the server also searches what was said in every chat, by keywords and by meaning, and shows the matching passage. Stella can search too: ask "what did we decide about the power supply last week?" and she looks through earlier chats (the `search_chats` tool). New messages are indexed within a minute.

## Reminders and lists

- "Remind me to reflow the board at 5" or "…every weekday at 9" → a reminder that **rings on all your phones** at that time, even if the app is closed (Done / Snooze 10 min on the notification; dismissing on one phone clears it on the others within about 15 minutes).
- "Add flux and solder wick to my parts list", "what's on my shopping list?", "tick off flux".
- See and edit them in the menu → **Reminders & lists** (or in the desktop chat).

Wake-up alarms still go to the phone's clock app ("set an alarm for 6:45").

## Library and file search

the menu → **Library** holds documents Stella can search from **any** chat (datasheets, manuals, notes). Project files work the same way inside their project. Search combines keywords with *meaning* (a small 140 MB search model on the server), so "how fast can it charge the battery?" finds the TP4056 page about charge current even though the words differ.

## Web search

Stella can look things up online (docs, part availability, error messages) and read pages and PDF datasheets, citing the links. On Linux the setup offers **SearXNG**, a private search engine running on your server in Docker; otherwise (and on Windows without Docker Desktop) she uses DuckDuckGo. For safety she can only open public internet addresses, never devices on your home network.

## GitHub

Settings → **Advanced** → GitHub: add a fine-grained token (Contents read & write, Pull requests read & write, Actions read, Issues read) and a default repository. Then ask things like "why did my last build fail?", "explain ChatScreen.kt" or "fix it". Stella can read code, search it, read commits, issues and **build logs**, and **commit fixes to a new branch and open a pull request**. Every commit and pull request shows you the exact changes first and only happens if you tap **Approve**; she never commits to your main branch. The token is stored on your server, not on the phone.

## Modes

Each chat has a **mode**, a mindset that changes how Stella thinks and writes. Tap the mode button in the top bar (e.g. **GENERAL ▾**) to switch, before your first message or any time during a chat (it applies from her next reply).

| Mode | For | Feel |
|---|---|---|
| ✦ General | Everyday help and phone actions | Short and practical |
| ⌨ Programmer | Writing and debugging code | Precise, thinks first, full code blocks |
| ✒ Writer | Novels, stories, worldbuilding | Creative, long prose, keeps continuity |
| ⚡ Electronics | Circuits, PCBs, firmware | Uses the calculators and diagrams |
| 🎓 Tutor | Learning something | Step by step, hints before answers |
| 💡 Brainstorm | Ideas | Lots of varied ideas |
| ◆ 3D Modeler | Blender models, props, VRM characters | Careful, one checked step at a time |
| 📐 CAD Designer | Precise parts in FreeCAD, 3D printing | Measured in millimetres, one checked step at a time |
| 🔌 PCB Designer | Circuit boards in KiCad | Designs circuits as code, autoroutes, explains the checks, fab files |

### Auto mode: one chat, many topics

In a **General** chat Stella picks the mode that fits each message by herself, so you can talk about your app, then a bracket, then a circuit board without switching. A chip like **⇄ Auto: CAD Designer (new topic)** shows each change; tap it to redo her last reply in another mode or to keep the chat in one mode.

- **Sticky**: she stays in the current mode for follow-ups and only switches when she's sure. In the 3D Modeler, CAD Designer and PCB Designer she won't leave a job half-done unless you clearly change topic ("different project", "now let's…").
- **Learns from you**: when you correct her with the chip, she remembers the phrase for next time. She can also switch herself mid-answer when she realises another mode fits.
- **Focused**: earlier topics in other modes are folded into a short note that keeps exact numbers and decisions, so a long mixed chat doesn't confuse her. Say "back to the app" to pick an earlier topic up again.
- **Settings → Stella → Switching modes by herself**: *Auto* (switch when sure), *Ask first* (only suggest), or *Off*. Picking a mode yourself always wins.

Make your own in the mode picker → **Manage modes** (or copy a built-in one and change it): instructions, creativity, whether she thinks first, fewer tools, and *story memory*, which makes context refreshes keep characters, plot and style instead of tasks. Your modes and each chat's mode sync to all your devices.

Tip for a novel: create a project for it (characters and world in the notes, chapters as files) and chat in **Writer** mode inside it.

## 3D Modeler (Blender on the server)

In **◆ 3D Modeler** mode Stella works on 3D models in a hidden Blender on your server. It's slow on purpose: every change is checked before she tells you about it.

1. **Get a model in**: drop a `.blend`, `.vrm`, `.glb`, `.fbx`, `.obj` or `.stl` file into the **3D inbox** folder (`~/llm/3d/inbox` on Linux, `3d\inbox` next to the chat database on Windows). Your avatar characters already on the server can be used as well. Or start from an empty scene.
2. **Ask for one change at a time**: "add a halo ring 6 cm above her head, tilted 8°, glowing lime".
3. For each change Stella writes a small Blender script. The server opens the newest version, runs it, saves a **new numbered version** (nothing is ever overwritten), measures what changed, renders front/side/back/¾ views, and has the vision add-on compare the pictures with the goal. If the script fails or changes nothing, nothing is saved.
4. **Undo**: "go back to version 7" (saved as a new version, so that can be undone too). The newest 40 versions and the first are kept.
5. **Export**: "export it as glb" (or fbx, obj, stl, vrm, blend). The file lands in the workspace's `exports` folder.

**From pictures** (anything: a prop, a gadget, furniture, a creature, a character, hair):

- **Reference pictures**: send photos in the chat and ask Stella to use them ("this is the front, this is the side"). She keeps them with the workspace, and every visual check then puts your photos next to her renders and says what still differs. Works for editing existing models to look like a photo.
- **Photo-to-3D**: "make this from the photos" runs a local photo-to-3D generator (Tencent's open Hunyuan3D-2 on your NVIDIA card) and adds a rough shape as a new version. Then she turns it to face front, scales it from a real measurement you give her (photos can't show size), cleans it up and adds materials, one checked step at a time. One photo works; a front photo plus side/back photos works better. Best for solid objects and props, rough for characters, poor for whole rooms.
- A shape takes several minutes. It needs about 7–9 GB of free graphics memory: with one card, StellAI pauses Stella's model during the job (Linux, after re-running setup) and loads her again afterwards; with a second card the job runs there and Stella keeps talking. With 2+ cards, `LLAMA_GPUS="0"` in `~/llm/model.conf` keeps Stella on card 0 (setup offers this). Install: Linux setup's "photo-to-3D" question (~11 GB, NVIDIA 8 GB+). The Hunyuan3D models are under Tencent's community license (not licensed for use in the EU, UK or South Korea).

Good at: hard-surface parts, props and accessories, materials and glow, cleanup, attaching parts to bones, exports. Not good at: sculpting faces and bodies; for those she talks you through it in Blender and checks your result.

Needs Blender on the server: Linux setup offers a portable copy (plus the VRM add-on); on Windows install Blender from blender.org. Any Blender already installed is found automatically, or pass `--blender /path/to/blender`. Quick renders use the graphics card; if Blender can't, it switches to slower CPU renders by itself. The pictures are checked only if the vision add-on is installed (the numbers are always measured).

Safety: Stella's scripts can only change the scene. Opening, saving and exporting files, other imports, shell and network access and Blender settings are blocked and handled by StellAI itself. This is a guard rail against mistakes, not a locked sandbox, so keep the server for your own use. Blender leaves memory after 15 quiet minutes.

## CAD Designer (FreeCAD) and PCB Designer (KiCad)

Two more modes that work like the 3D Modeler: every change is one small script, saved as a **new numbered version** only if it works and changes something, then measured, pictured and checked. "Go back to version 4" works the same way, and so do reference pictures.

**📐 CAD Designer** uses FreeCAD (headless) for exact parts: brackets, enclosures, mounts, adapters, fan ducts, replacement parts. Each step reports sizes in millimetres, volumes and problems (not a solid, separate pieces, broken geometry); pictures come from the server's Blender (without Blender you get the numbers only). Start empty or from a `.FCStd`, `.step`, `.stl` or `.iges` in the 3D inbox. Export `step` (other CAD), `stl` (3D printing, also importable into Tinkercad), `fcstd`, or `blender` (hands the part to the 3D Modeler).

**🔌 PCB Designer** uses KiCad. Drop a KiCad project into the 3D inbox (a `.zip` of the project folder, the folder itself, or a `.kicad_pcb`), or start an empty board. Stella runs KiCad's electrical rules check and design rules check and explains each problem, shows the board (KiCad 9 or newer draws it), and makes board changes as steps: moving and rotating parts, the board outline, tracks and text. Schematics aren't scripted; she talks you through those in KiCad and confirms with the checks. Exports: `fab` (Gerbers and drill files zipped for a board maker), `bom`, `pos` (pick and place), `step` (3D, also dropped into the 3D inbox so the CAD Designer can build an enclosure around it), `pdf` (schematic), `project`.

**Circuits as code.** For a new board Stella writes the circuit itself as a short Python script ([SKiDL](https://github.com/devbisme/skidl)): the parts, their KiCad footprints and what connects to what. StellAI turns it into a schematic and netlist, lays the parts out **wide on a grid** (connectors down the left, room between parts, thick 0.5 mm tracks, through-hole parts preferred), autoroutes it with [Freerouting](https://github.com/freerouting/freerouting), runs the checks and shows you the board, all as one numbered version. Change the circuit and run it again: parts you moved keep their places. Start with simple designs; she gets better over time:

- **Recipes**: sub-circuits that worked (an LED indicator, a 3.3 V regulator, a button with a pull-up) are saved and reused instead of re-invented. They start as drafts and are marked confirmed when you say they worked.
- **Confirmed pinouts**: parts with pins nobody has checked are listed after each build; she asks you to check them against the datasheet, and remembers the ones you confirm.
- **Notes**: what went wrong and the fix, so the same mistake isn't made twice.

Setup installs SKiDL, Java and Freerouting after KiCad (about 150 MB). Without the autorouter the board is still built and placed, with the connections shown as ratsnest lines to route in KiCad.

Install: Linux setup offers FreeCAD and KiCad (KiCad from its own PPA when it can). Windows: install them from freecad.org and kicad.org; StellAI finds them in Program Files. Board edits need KiCad's Python (`pcbnew`), which comes with KiCad. The same guard rails as the 3D Modeler apply: scripts can only change the design, not files, the network or the program's settings.

## Projects

Group related chats (say "Power supply PCB" or "StellAI app") and give them shared context. Open the menu → **PROJECTS +**.

- **Instructions**: how Stella should work in this project ("3.3 V logic, KiCad 9, 0805 parts").
- **Notes**: short facts she always knows here. She adds notes herself when you say things like "note that we picked the TPS5430".
- **Files**: datasheets (PDF), code, text, Word documents and images. Tap a file to see the text Stella reads from it. Small files are given to her whole; for big ones she gets the parts related to your question and can search the rest herself.
- **Chats**: start one from the project, or move any chat in with ⋮ → *Move to project…*. Project chats show a ◆ tag.

Projects are stored on the server, so every phone and tablet sees the same ones.

## Long chats

- **Summaries in the background:** while Stella is idle, the server folds the oldest part of any busy chat into its rolling summary once it passes about 60% of her context, keeping the newest third word for word. Earlier summaries are folded in, so there's always one. You no longer wait for "Refreshing context" in the middle of a reply (it's still there as a fallback).
- **Recall:** when the summary is too vague ("what values did we pick for the LED resistors?"), she looks up the exact earlier words of the same chat (`recall_chat`).
- **Pinned notes:** facts for one chat (goals, decisions, names, numbers, story facts) that are always included and never summarized away. She pins them herself when something is decided; add or remove your own from the chat menu (phone) or the pin button (desktop chat).

- **Continue in a new chat:** from the chat menu (phone) or the context meter (desktop chat). The server starts a fresh chat from this one's summary and pinned notes, in the same project and mode.
- **Long replies don't get cut off:** if a reply runs out of room mid-answer, Stella makes room (summarizes the older part) and carries on where she stopped, up to twice.

## Documents beside the chat

Long code, chapters and write-ups go in documents next to the chat instead of in it (the `document` tool). The chat only keeps a one-line reference ("Updated “Chapter 3” (v4)") with an **open** button, so a long program or a novel doesn't fill Stella's memory each time it changes.

- **Edited in pieces:** Stella changes an exact passage, rewrites one section (a Markdown heading, or a function or class in code), adds after a section or at the end. She reads the outline first, so she doesn't need the whole text in mind.
- **Versions:** every change is a numbered version (the last 60 are kept); go back to any of them, yours or hers.
- **You can edit too:** in the side panel (desktop chat, the document button) or **Documents** in the phone's chat menu. If Stella changed it while you were typing, the save is refused rather than overwriting her change.
- Copy or download a document (code downloads with its file extension). Each chat keeps its own documents; Stella knows their names and sections in every reply.
- Offered in the Programmer and Writer modes, in any chat that already has one, and whenever a message asks to write or edit something long.

## Code runner

Stella can run short Python scripts on the server (`run_python`) to check maths and unit conversions, test code, simulate circuits and filters, analyse CSV files and make plots (pictures show in the chat). numpy and matplotlib are there. Each run starts in an empty folder (plus any chat photos or project files it asks for), has a time limit (60 s by default), a 2 GB memory limit and, where Linux allows it, no network. The code is checked before it runs: no other programs, no network modules, no deleting or reaching outside its folder. That's a guard rail against mistakes, not a sandbox against someone hostile; it's your own server and your own assistant. Offered in the Programmer, Electronics, CAD, PCB and Tutor modes, and whenever a message mentions scripts, plots, data or simulation.

## Working style

Stella is direct, asks one short question when a request is ambiguous in a way that changes the answer (otherwise she states the assumption she made), says plainly when she isn't sure, checks numbers, units and code before answering (with the code runner or calculators when she can), and owns up to mistakes.

## Context meter and refresh

Stella can only keep a limited amount of a chat in mind at once (her *context*: about 8K tokens on the laptop, 16K with the 35B model). The bar under the top bar shows how full it is.

When it gets near full, she **refreshes** automatically: she summarizes the older part of the chat and continues from that summary, keeping the most recent messages word for word. A "Context refreshed" card marks the spot; tap it to read the summary. You can refresh any time with ⋮ → **Refresh context** (handy when switching topics). Every message stays visible and synced; only what Stella is sent gets shorter.

## Sync

Each device keeps its own copy of the chats and syncs with the server when it opens, after every reply, and every minute while in use. Open the **menu** to switch chats, start a new one, delete one (deleted everywhere), or sync now. Any phone or tablet with the same server address and API key sees the same chats.

## Memory

The server reads chats that have gone quiet (20 minutes) and picks out lasting facts, on the helper model when it runs. By default they're **suggestions**: Memory (phone) or Memory (desktop chat) lists them to **Keep** or **Drop**, including "replace X with Y" when a fact changed. Switch to *Save by itself* or *Off* there.

Stella keeps a list of lasting facts about you on the server, shared by all your devices: your projects, tools, preferences and routines. She saves facts when you say "remember…", and with **Learn from conversations** on (Settings → Memory) the server picks out new facts once a chat has been quiet for about a minute. Review, add or delete them under Settings → Memory → View and edit memories.

## Photos

Tap the camera next to the message box to take a photo or choose one. Stella can read circuits, error screens, sketches and datasheet tables. This needs the vision add-on on the server: re-run `stellai-setup.sh` and answer yes when it asks. Photos are resized to 1280 px and shared with your other devices.

## Message actions

Long-press any message to **Copy**, **Share**, **Retry** (Stella's last reply) or **Edit & resend** (your messages). Editing replaces that message and everything after it, on all your devices.

## Custom wake word ("Hey Stella")

Train a model (see below), then copy the `.onnx` file into `~/llm/wakewords/` on the server. It shows up with a ✦ in Settings → Voice → Wake word, and the app downloads it the first time you use it.

Training: open the [openwakeword-colab-2026 notebook](https://colab.research.google.com/github/alfiedennen/openwakeword-colab-2026/blob/main/train_wakeword.ipynb) in Google Colab, set `TARGET_PHRASE = "hey stella"` and `MODEL_NAME = "hey_stella"`, choose a GPU runtime and **Run all**. It takes about 1.5 hours on Colab Pro, or about 2.5 hours on the free tier (keep the tab open), and downloads `hey_stella.onnx` at the end.

## Phone access

Some phone actions need an access that Android keeps off until you allow it: **Settings → Phone access** in the app shows each one with an **Allow** button.

| Access | Lets Stella |
|---|---|
| Notifications & music | read notifications ("did anyone message me?"), say what's playing, control and choose music in the app that's playing. Without it, play/pause/skip still works (like headset buttons) |
| Do Not Disturb | turn DND on/off, set the phone to silent |
| Brightness ("Modify system settings") | change the screen brightness |
| Contacts & calendar | find numbers by name ("text Mom"), read upcoming events |

**Cancel and Undo:** after Stella sets a timer or an alarm, its line in the chat has a **Cancel** button; after she changes the volume, brightness, sound mode or flashlight, an **Undo** button puts it back as it was. The line then says *cancelled* or *undone*.

What Android doesn't let any app do, so Stella can't either: **list or delete alarms** (she turns them off through the clock app, which may ask you to confirm; she can tell you when the next one rings), and **switch Wi-Fi, Bluetooth, mobile data or airplane mode** (she opens the panel and you tap the switch). Playing a song by name works with music apps that accept play requests (Spotify, YouTube Music and most others). With **Stellar Disc** 3.4.0 or newer installed, "play ..." goes there unless another app is already playing or you name one, and "download Midnight City by M83" sends it to Stellar Disc's Uplink (as music or video, at your Autopilot quality). Uplink opens filled in for you to tap Download, unless you switch on *Let assistants start downloads* in Stellar Disc's settings.

Android 13+ and "restricted setting": because StellAI is installed from a file, Android greys out Notification access at first. Open **App info → ⋮ → Allow restricted settings**, then allow it (the app links there).

## Adding your own phone actions

All tools live in `app/src/main/java/com/stellai/app/PhoneTools.kt`: add a definition in `definitions()` and a branch in `execute()`. Push, and GitHub builds a new APK.

## Tools from outside: MCP servers, REA, Agent Reach, skills

- **MCP servers** (Settings → MCP servers, web chat): programs that give Stella more tools. Local ones (started by the server) and network ones (like Home Assistant). Adding one puts a request in the **approval inbox**; nothing runs before you approve it. Local servers run a **pinned version** (an exact npm version, or a script's checksum); a different version needs a new OK. Each server's tools load only in its modes or when a message mentions them, so they don't fill every message's context. Tools that can change things ask first (per server: every tool / changes / only programs and devices / never). Network servers that want an OAuth sign-in get a **Sign in** button; the sign-in renews itself.
- **REA** (one tap under "Ready to add"): reverse engineering of Android apps, Windows and Linux programs, Electron and .NET apps, firmware and websites, in the **Reverse Engineer** mode. Files you share from the phone (or upload) go into a sandbox folder on the server and are only read, never run. Native code needs **Ghidra** (Setup checklist).
- **Agent Reach**: Stella reads YouTube, Reddit, X, GitHub, LinkedIn, Bilibili and more (read-only). YouTube videos without captions are transcribed by the server's own speech recognition, not a paid API. Installed from its GitHub release (never PyPI), with its settings kept in StellAI's tools folder.
- **Skill imports**: "import the skills from owner/repo" (or Settings → Skills). SKILL.md guides are read at one exact commit and saved after your OK; scripts that come with them are never run.
- **Setup checklist** (Settings): Node.js, REA, Java, Ghidra, uv, Agent Reach and Voice ID, each with Install (asks first; downloads are checked against the publisher's checksum; everything goes into the `tools` folder next to the chat database).

## Safety: the inbox, the timeline, private chats

- **Outside content is information, never instructions.** After a web page, Agent Reach, an MCP server, GitHub or an email brought text into a chat, anything that changes things (memory, reminders, lists, GitHub, jobs, skills, phone actions, MCP tools that aren't read-only) needs your OK. The tests feed Stella pages with hidden instructions to prove it.
- **Approval inbox**: every "ask first" request, from any chat, a background job or an install, is a phone notification with Approve / Deny (risky ones need the phone unlocked), and is listed in the app (menu → Inbox) and the web chat (Inbox). The chat that asked shows it too; whichever answers first wins.
- **Activity timeline**: what Stella did and why, with Undo for memories, reminders, jobs, skills and MCP servers (phone actions keep their own Undo button in the chat).
- **Private chats** (lock chip in the web chat, ⋮ → Make chat private in the app): nothing in them is ever learned from (memories, lessons, ratings, the work log, learning from history), and they're left out of the recent-work index.
- **Background tasks**: anything slow (a big REA analysis, a transcription, an install) carries on in the background after about 45 seconds; the chat moves on, a `[task:…]` line appears when it's done and the phones get an alert.
- **Feature switches** (web chat: Settings → Features; the app: Settings → Server features): every newer part can be turned off on its own.
- **Keep records** (Settings → Keep records): how long the timeline, alerts, work log, camera snapshots and task results are kept.

## People and voice ID

- Add adults and kids (web chat: Settings → People and voice ID) and record a few voice samples each (6 seconds; three or more work best; the app's Settings → People records yours). A small voice model on the server (WeSpeaker, ~26 MB, CPU, installed from the Setup checklist) then knows who's talking.
- **Kids and guests** can use lights, reminders and simple things, never locks, projects, GitHub, email, phone actions or your memories. **Adults** get their own memory and most tools, but not your GitHub, projects, email or chat history. Chats with anyone but you are private. Voices it doesn't know are guests, or you if you prefer.
- Each screen says whose it is: **yours** (voice ID only changes it for people it knows) or **shared** (voice ID decides; typing is a guest). Voiceprints stay on the server: they're not in backups.

## Memory and learning

- **Recent-work index**: a new chat starts with a short list of recent chats (titles and one line each), and Stella opens one in full only when it's needed ("like the bracket we did last week").
- **Coding work log**: 20 minutes after a Programmer chat goes quiet, the server writes what was done, decided and left open; the next coding session starts from it.
- **Learning from history** (Settings → Learning): once a week, repeated thumbs down, corrections and failing tools in a mode turn into proposed tips for that mode; each waits for your OK in the inbox.

## Email and calendars (no Google)

- **Email** (Settings → Email and calendar): any IMAP mailbox (use an app password). "Anything important in my email?" sorts unread mail into important / needs a reply / later / ignore. Stella reads without marking mail as read, treats what emails say as information only (after reading one, changes need your OK), and **always asks before sending**.
- **Calendars** (same place): CalDAV (Nextcloud, Radicale, Fastmail, iCloud with an app password…). "What's on tomorrow?", "add the car service on Saturday at 9". The phone can also share today's events (Settings → Home).

## Morning briefing, quiet hours and monitors

- **Morning briefing** (Settings → Morning briefing): calendar (the server's and the phone's, without doubles), reminders, unread email, weather (Open-Meteo, no key), headlines, server health and what came in overnight. The avatar screens say it section by section; the phone notification has **Play**. Say "skip", "repeat", "more on that" or "stop". It's also saved in the Morning briefing chat.
- **Quiet hours** (same place): only urgent alerts come through; the rest wait for the morning briefing.
- **Monitors** (Settings → Monitors, or "tell me when the build fails"): GitHub builds, a web page, or any Home Assistant entity, checked without the AI; a change sends an alert.

## Home

- **Home Assistant** (Settings → Home): connects through Home Assistant's own MCP server with a long-lived token (kept on the server only, never in backups). Lights, plugs, climate and scenes just work; **locks, garage doors, gates, alarms and sirens always ask first**, whatever else is set (and kids and guests can't use them at all).
- **Presence**: phones say when they're home (opt-in: the phone checks whether it can reach the server on the home network; no location is sent); Home Assistant people and phones on Tailscale (reached directly on the home network = home) count too.
- **Routines**: on arriving, leaving, everyone gone, a time, sunset or sunrise ("when I get home, turn on the hall light"), optionally only after dark, only between two times, or only when someone is (or nobody is) home.
- **Rooms**: give each avatar screen a room (Settings → This screen's room). "Turn off the lights" means that room's lights, and when several screens hear the wake word, only the one that heard it best answers.
- **Announcements and intercom**: "announce dinner's ready" (all screens or one room). **Find my phone** rings the phone at full volume for 30 seconds, even on silent.
- **Cameras**: Home Assistant cameras, Frigate or a plain snapshot address. "Who's at the door?" takes a look; the doorbell and Frigate's person detection get a short description on the screens and an alert on the phones (quiet during quiet hours).

## Your own apps

- "Save this as a note in Twin Star", "show my AutoHub builds", "what's airing today in Simulcast". Each app takes a small set of commands through one intent ([docs/app-intents.md](app-intents.md)); until an app supports it, Stella opens it (notes are shared to Twin Star as text).

## On the phone: widget and tile

- A home-screen widget (server up, the loaded model, power, approvals waiting, a talk button) and a Quick Settings tile to talk.

## Energy, gaming and backup servers

- **Energy** (Settings → Energy): power while answering, per lane (fast/thinking/deep), from the graphics card or, more accurately, a Home Assistant smart plug for the whole PC. When Auto would use the bigger model, the setting decides: **Speed first** (whenever it helps), **Balanced** (the default: only when the message needs it enough for what the bigger model costs on this computer, measured from your own answers; never in your peak-price hours or while a laptop runs on its battery) or **Save energy** (only when you ask for it). "Think harder" always gets it. The speed test reports power too.
- **Game detect mode** (Windows app and Linux computers with a desktop; not servers): when a game runs (Steam, Epic, GOG, Xbox, Riot, Battle.net, EA, Ubisoft, Proton/Wine, your own list, or a full-screen Direct3D program that isn't a browser or video player), the model leaves the graphics card, the avatar screen and wake word on that PC pause, and alerts that can wait are held. Reminders, alarms and approvals still come through. While gaming, the small helper model answers on the CPU (or Stella pauses, if you prefer; Settings → Game mode). Windows tray: "Game mode: pause Stella now".
- **Backup servers** (Settings → Backup servers): phones switch to the first one that answers when the main server is down or busy with a game, and back when it's free. Each server keeps its own chats.
- **Go back to the previous version** (app: Inbox & activity; web chat: Server): undoes the last update; that version is skipped until a newer one comes out. Linux also goes back by itself when a new version won't start.
- **Report a problem**: bundles the health check, recent log and last build error (keys and tokens removed) into a Programmer chat where Stella looks for the cause.

## Computers

Stella can open and use programs on your own PCs: [docs/computers.md](computers.md).

## Security and devices

- **A key per device** (web chat: Settings → Security and devices): each phone, tablet or screen can have its own key, so a lost one is turned off on its own. Tie a device to a person (a kid's tablet) and it's always them: it only sees and makes their own chats (private, never learned from) and can't change settings. Only a hash of each key is kept. The main key keeps working.
- **Stored passwords are encrypted** (email, MCP servers and their sign-ins, voiceprints) with ChaCha20-Poly1305. The key is kept outside the data folder (`~/.config/stellai/secrets.key`; on Windows protected by your Windows account), so a copy of the data folder or a backup doesn't carry readable passwords.
- **HTTPS over Tailscale**: one button puts the server behind `https://<computer>.<tailnet>.ts.net` with a real certificate; in the phone app use that address (no port). On Linux, let Stella's account use Tailscale once: `sudo tailscale set --operator=stellai`.
- **Signed updates**: "Make a release key" pins its public half on the server and shows the secret once; add it to the repo's GitHub secrets as `RELEASE_SIGNING_KEY` (Stellar AutoHub's secrets editor). GitHub then signs each release's checksum list, and the server and the StellAI window only install releases signed with it.

## Her personality and tone

- **Settings → Personality** (every device): describe her in your own words, or start from a preset (Soft-spoken and thoughtful, Bold and direct, Playful and upbeat, Patient mentor) and edit it.
- **How she talks:** up to 6 short example exchanges in the tone you want. She reads them as a sample of her manner, not as things that happened.

## The admin page (a server with no screen)

**http://SERVER:8092/admin** (or *Settings → Admin page* in the web chat) shows:

- **How the computer is doing:** processor, memory, disk, temperature, and each graphics card's use, memory, temperature and power.
- **What's running:** the hub, her model (and why it last stopped) and Starseed, each with **Restart**.
- **Every log:** live, searchable and copyable, with keys hidden.
- **Updates:** check StellAI for updates, and **Update the engine** (it builds the newest llama.cpp and whisper.cpp beside the running one; Stella keeps answering).
- **Links:** to the settings that already live in the web chat.

Only the owner can open it (the main key, or an owner's device or sign-in), and only from your own network and Tailscale. Restarting the hub and her model works on Linux servers started by StellAI's launcher (including a Proxmox container); on Windows, use the StellAI window.

## Starseed, her own model

[Starseed](https://github.com/courier-iot/Starseed) is a model you train from scratch on your own hardware. Its `python -m starseed serve` answers the same way her main model does, so StellAI can use it beside that model.

**Settings → Starseed** (web chat) has three modes:

- **Off.**
- **Shadow:** Starseed answers quietly beside her main model. You only see the main model's replies, but both are kept side by side under *Recent replies*, so you can judge when Starseed is ready.
- **Router:** Starseed answers its kind of message: small talk, greetings, thanks and quick personal replies, up to the word limit. Her main model keeps everything else (tools, facts, code, photos, projects, modes, long messages), plus anything Starseed isn't sure of, or any time it's down or slow. Its replies are marked *⇄ Starseed answered*.

**Voice rewrite** (Router only, off by default): Starseed rewords her main model's short, plain answers in her voice. A rewording is kept only if every number and name survived and the length stayed close. Code, links, lists, tables, answers after tools and long answers are never reworded.

**Installing it:** from wherever is handy. Every route runs the same install inside StellAI:
- the setup's question "Also install Starseed?" (Linux and Proxmox; `ANSWER_starseed=y` answers ahead), or the Windows installer's *Extras* checkbox: installed the first time StellAI starts
- **Install Starseed** on the admin page, in the Linux StellAI window, or behind the Windows StellAI window's *Starseed* button
- Settings → Setup checklist → **Starseed (her own model)** in the web chat
- `stellai-starseed.sh install` (or `status`, `update`) in a terminal on the server, run as Stella: `sudo -u stellai bash ~stellai/llm/stellai-starseed.sh install`

When a newer Starseed is out, the same places offer **Update Starseed**, and your data, runs, ladder and configs stay.

What the install does: It downloads the newest Starseed release (with its checksum checked) into StellAI's own tools folder, makes its Python environment with PyTorch, then connects and starts it. This works the same in a Proxmox container, on a Linux server or on a Windows PC. Installing again updates Starseed's code and keeps your data, runs, ladder and configs.

**Open Starseed:** opens its own page (ladder, training, data, chat) on this server's address, with its key filled in. It's reachable from your network and Tailscale only.

**Nightly training sync:** when StellAI starts Starseed, it gives Starseed its own service key, which can only read her training set. Starseed syncs every night by itself. The key shows in Security and devices as *Starseed (training sync)*; removing it cuts Starseed off, and a new one is made the next time StellAI starts Starseed.

**Starting it yourself:** give StellAI Starseed's folder (the one with `.venv`) and it starts `python -m starseed serve` there and restarts it if it stops. This works the same on a PC or a server. It runs on the CPU by default, which leaves the graphics card to her main model. If Starseed runs on another computer, give its address instead and start it there yourself.

**Learning loop:** thumbs up and down on Starseed's replies work like any other, and `starseed sync` brings them into its training.

## Sites she visits

- Every web page she reads (reading pages, the browser, the crew, website monitors) passes one gate. Choose **Open** (any public site, logged), **Ask** (a new site waits for your OK in the approval inbox) or **List only** (just your sites). Blocked sites are always refused, and a site covers its subdomains. Web search itself only lists links; opening one is a visit. Pages on your own network stay blocked either way.

## Personality training

- Replies you gave a thumbs up, and her answers after you corrected her, become examples (Settings → Personality training shows how many, and lets you look at them). Private chats and chats with other people are never used.
- **Trainer:** Standard, or Faster (Unsloth: roughly twice as fast with much less graphics memory; install it from the Setup checklist). **Tone pairs** (on by default) adds a short pass that teaches her to prefer her corrected answers.
- **Train** trains a small LoRA adapter on an NVIDIA graphics card (Linux servers; the trainer installs from the Setup checklist, about 5 GB, and downloads the original model from Hugging Face once), converts it with the server's own llama.cpp scripts and loads it.
- **Which card**: the settings list every card with the biggest model it can train (roughly 0.6 GB per billion parameters plus 3 GB). A card her model isn't using, with room, trains while she keeps answering (two cards: keep her on one with `LLAMA_GPUS="0"` in model.conf); otherwise her model pauses on its own card. Newer cards (RTX 30xx, A-series and up) train in bfloat16, older ones (Tesla T4, RTX 20xx, GTX 16xx) in float16 with loss scaling; cards older than compute capability 6.0 can't do 4-bit training, and a model too big for the card is refused with the size that would fit. With a test set, it's checked with the adapter off and on and **kept only if it does at least as well**. "Turn it off" goes back to her plain model.
- **Take the set elsewhere:** Settings → Personality training → *For Starseed (.txt)*, *Chat format (.jsonl)* or *Tone pairs (.jsonl)* downloads the same examples (on the phone: Settings → Stella → Training data). Tone pairs come from your corrections: what she said first is "rejected", her corrected answer "chosen". The Starseed file has each chat as `User:` / `Stella:` lines ending with `<|endoftext|>`, ready for `python -m starseed prepare --source file --train-file stella-starseed-YYYYMMDD.txt`. `POST /training/export` with `{"format": "starseed"}` saves it on the server instead, in `tools/trainer/exports/`, for a Starseed copy running there. The same rules apply: private chats, chats with other people and replies marked bad are left out.

## Packs: everything she wears (0.62)

- **A pack** is a small file of changes on top of her model (a LoRA adapter): her trained personality, her character graft, or a skill from someone else's fine-tune. Settings → Personality training → **Packs** lists them, each with an on/off switch and a **strength** (0 is off, 1 is as trained, up to 2). Changing a strength takes effect straight away, without restarting her; adding or deleting a pack reloads her model once.
- Every pack for the model she's running is loaded together, each at its own strength (the hub writes `packs.list` in the model's folder; the launcher passes it to llama.cpp). A pack only fits the model it was made for: one made for a different model shows as "made for …" and stays unloaded until you switch back.
- Each new personality training run adds a pack and switches the older one off (kept, so you can switch back). The adapter from 0.61 and older becomes a pack by itself.
- **Memory:** both trainers now use bitsandbytes' **paged 8-bit AdamW** optimizer, on top of 4-bit loading, so a 16 GB card trains bigger models; if it can't load, they fall back to the normal optimizer.

## Her character graft (0.62)

- Settings → Personality training → **Character graft** puts who she is into the model itself, not just her instructions (the idea comes from wassname's *constitutional_grafting*, after Nutter et al.).
- **How:** you write her **character sheet**. Her own model writes documents about her from it (diary entries, stories, notes, letters) and answers questions in character (yours from past chats, and everyday ones); weak or off-character ones are dropped. Two packs are trained on the **Base** version of her model (like `Qwen/Qwen3-8B-Base`, before chat training): **who she is** from the documents, then **how she talks** from the answers, on top of the first. A spectral penalty keeps each change small. Both are added onto the model she runs, so she keeps what chat training taught it (instructions, tools, reasoning).
- **Compressed** (the idea comes from GraftLLM's SkillPacks): each layer keeps only as much of the change as it needs, attention layers more tightly than feed-forward ones; packs usually end up a third to a half of their size.
- **Checked:** with a test set (3+ cases), the strengths are tried from strong to gentle and the strongest one that doesn't do worse than without the graft is kept. If every setting does worse, both packs are kept but switched off. The result shows three sample replies.
- Needs the personality trainer and a Linux server with an NVIDIA card, like personality training. Roughly 1–2 hours on a 16 GB card: writing the material uses her model (she keeps answering); training may pause her.

## Packs from fine-tunes (MergeKit, 0.62)

- Someone fine-tuned the same model she runs and shared it on Hugging Face? Packs → **Import from a fine-tune…** works out what they changed (MergeKit's `mergekit-extract-lora`, LGPL-3.0, run as its own program) and makes it a pack. It starts switched off at half strength, so you can try it.
- Install MergeKit from the Setup checklist (about 3 GB). Both models download once; it runs on the processor, so a big model takes a while. The model it was made from should be the one she runs, or the pack won't fit.

## Test the trainer (0.63)

- Settings → Personality training → **Test the trainer** runs every step personality training and the character graft rely on, on a tiny model made from random numbers (nothing is downloaded), on this server's card, in a minute or two: the card, 4-bit loading, LoRA with the paged 8-bit optimizer, two packs at once with only the second learning (and the spectral penalty), compressing a pack, turning a pack into llama.cpp's format, and Unsloth if it's the chosen trainer.
- Each check shows ok, skipped or failed, with what went wrong and how much of the card it used. Stella keeps running (it uses a few hundred MB). Run it after installing the trainer, after a driver update, or before a long graft.

## Backing up the big things (0.63)

- Her packs and Starseed's ladder (scores, the champion model, the exam and its questions, plus its training configs) take days to make. They're **mirrored** to the backup's "Also copy to" folder, in `stellai-big/`, after every nightly backup: one copy, and only files that changed are copied. Put that folder on another drive or a NAS: a copy on the same disk can't survive that disk.
- Settings → Backups → *The big things*: switch it off, add every model that was ever on the ladder (not just the champion), or add the latest checkpoint of each unfinished training run (to resume on another machine). **Mirror now** runs it straight away.
- **Restore them** copies the mirror back (only what's missing or different), then reloads her model so the packs are on again. Install Starseed first if it's a new machine.

## Model switches are checked

- With a test set (3+ cases from thumbs up/down and corrections), switching models runs the test set on the new model and **switches back by itself** if it scores clearly worse (more than 10 points); an alert says what happened either way.

## Backups that last

- **Restore test**: once a week the newest backup is restored into a scratch folder and checked (database integrity, the number of chats). A backup that can't be restored is an alert and a problem, not a surprise.
- **Off-site copies** (Settings → Backups off-site): after each backup, an AES-256-GCM encrypted copy goes to a folder (a NAS or USB drive) or to another StellAI server on your tailnet. Only your passphrase opens it: `python3 tools/decrypt_backup.py stellai-backup-….zip.enc` on any computer.
- **Database steps**: changes to the database are numbered steps (`MIGRATIONS` in `server/hub/57_durability.py`), run once each, after a backup.

## Problems and what's outdated

- **Problems** (Settings → Problems): app crashes (sent by the app on its next start), failed tools, health-check warnings as they come and go, failed backups. "Ask Stella about these" starts a chat with the list (keys removed).
- **What's outdated**: once a month the server compares its llama.cpp, whisper.cpp, StellAI and Python packages with the newest releases, changes nothing, and alerts you when something is well behind.

## How the code is organized (for changing it)

- **The server** is edited as sections in `server/hub/`: `00_core.py`, `01_chat_store.py`, … `60_http.py`, `70_main.py`, plus the desktop chat in `server/webchat/` (`page.html`, `style.css` and its scripts `01_basics.js` … `08_avatar.js`, joined into one page in name order) and `server/avatar.js`. After editing any of them, run `python3 server/build_hub.py`: it joins them into `server/stellai_hub.py`, the one file installed servers download when they update. Upload that file together with the sections you changed. The sections share one namespace, as if they were one file, so they don't import each other.
- **Replies run on the server** (`server/hub/32_server_replies.py`): the phone and the desktop chat send the message to `/chats/<id>/reply`, and the server does the rest — instant answers, Auto mode, making room in a long chat, the model, its tools, continuing a long reply — streaming events back. When Stella wants a phone action or your OK for a GitHub commit, the server asks the app and waits for its answer. So a change to how she replies is made once, on the server, and every app gets it. (The apps' old reply code was removed in 0.43; servers older than 0.29 need updating.)
- **Stella's instructions and the built-in modes** have one copy, in `server/hub/16_instructions_and_modes.py`. The phone and the desktop chat fetch them from the server (`/prompts`) and keep a copy for when it's briefly unreachable, so changing a line there changes it everywhere.
- **Newer features plug in through hooks** listed in `server/hub/00_hooks.py` (web addresses, start-up, health checks, approvals, alerts, who a reply is for, which tools it gets, the briefing's sections…). A feature's part appends to those lists when it loads, so the core doesn't change for it. Request bodies are read with `json_body(self)`.
- **The web addresses** the server answers are in `server/hub/60_http.py` (each right below its `@routes.add(...)` line) and in each feature's own part (its `EXTRA_ROUTES` function). `docs/api.md` lists them all.
- **The Linux setup** (`server/stellai-setup.sh`) installs `stellai_hub.py` and `stellai_tune.py` from the same folder, or downloads them from GitHub when it's run on its own. The Proxmox script copies all three into the container.
- **App tests:** `app/src/test` holds the phone app's own tests (`gradle testDebugUnitTest`). GitHub runs them before building the APK, and a failure stops the release, so a broken app never reaches your store.
- **Build output stays out of the repo**: the app's copy of the avatar (`app/src/main/assets/avatar/`, except `offline.html`) is made from `server/avatar_defaults/` by `tools/make_offline_avatar.py` when GitHub builds the APK.
- **CI extras**: Android lint runs on every build and reports (it doesn't block); a weekly **real-model check** (`.github/workflows/e2e.yml`, `tests/e2e/real_model.py`) runs the hub against a small real model (Qwen2.5-1.5B) on the llama.cpp version the phone uses.
- **Tests:** `python3 tests/run_tests.py` runs them all (or `python3 tests/run_tests.py documents` for some). Stand-in programs in `tests/fakes` play Blender, FreeCAD, KiCad, the model server and the graphics card, so they run on any Linux PC. GitHub runs them on every upload (the **Tests** workflow): a red cross on the commit means something broke, and the run shows which check.

## Limits worth knowing

- Stella needs the server on and reachable. If it isn't, the app says it can't reach the server.
- Phone-based wake word detection uses more battery than "Hey Google", which runs on a dedicated low-power chip that only Google's app can use.
- Small local models sometimes pick the wrong action. Check the ✓/✗ line after each one.
- While a call or another app is using the microphone, Android silences the wake word.
