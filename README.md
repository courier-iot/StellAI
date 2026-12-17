<div align="center">

# ✦ StellAI

### Meet Stella: a private AI assistant that lives on your own computer.

She talks, listens, remembers, runs your home, writes code, designs parts, plays your music, and has a face.<br>
Nothing goes to the cloud. No subscriptions. No Google. Just you, your hardware and a very capable roommate.

[![Build APK](https://github.com/courier-iot/StellAI/actions/workflows/build.yml/badge.svg)](https://github.com/courier-iot/StellAI/actions/workflows/build.yml)
[![Tests](https://github.com/courier-iot/StellAI/actions/workflows/tests.yml/badge.svg)](https://github.com/courier-iot/StellAI/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/courier-iot/StellAI?label=release&color=7c5cff)](https://github.com/courier-iot/StellAI/releases)

**[Get started](#-get-started)** · **[What she can do](#-what-stella-can-do)** · **[How it works](#-how-it-works)** · **[Full guide](docs/guide.md)**

</div>

---

## 👋 Hi, I'm Stella

> "Hey Stella, what's on tomorrow?"
> "Two things: the car service at nine, and Sam's recital at six. Want a reminder before you leave?"

StellAI turns a computer you own (a gaming PC, an old laptop, a home server) into a personal assistant you
can talk to from your phone, your browser, a TV or a little screen on the kitchen wall. She runs open AI models
on **your** hardware, keeps **your** data on **your** disk, and only does the things you allow.

She's built for people who like to tinker: makers, home-lab folks, coders, and anyone who'd rather own their
assistant than rent one.

## ✨ What Stella can do

<table>
<tr>
<td width="50%" valign="top">

**🗣️ Talk like a person**
Say "Hey Jarvis" (or your own wake word) and just talk. She answers out loud in a natural voice, knows when
you've finished speaking, and keeps listening for a follow-up. She can replace the default assistant on your
Android phone.

**🧠 Remember what matters**
Your projects, preferences and routines, shared across every device. She suggests what to remember, and you
decide.

**✨ Grow her own character**
Train her personality from your thumbs-ups and corrections, graft who she is into the model itself, and wear
packs (yours or from fine-tunes on Hugging Face), each at its own strength.

**💬 Chat everywhere**
Phone app, web chat, Windows app, avatar screens. Same chats, synced live. Search everything you've ever
talked about, by words or by meaning.

**👀 Eyes, when you want them**
She looks through your cameras, a screen's webcam or her own home-built ESP32 cameras: "what's this?", "is anyone
in the workshop?", "tell me if a car pulls in". One picture at a time, nothing recorded, every camera off until you
turn it on.

**📺 A face and a stage**
An animated 3D character (bring your own VRoid model) on any TV, tablet or Raspberry Pi. She can put pictures,
charts, cameras, documents, films and music on any screen in the house.

</td>
<td width="50%" valign="top">

**🏠 Run the house**
Home Assistant, MQTT (Zigbee2MQTT, ESPHome, Tasmota), rooms, routines, cameras and announcements.
Locks and garage doors always ask first.

**🛠️ Build real things**
Code with you, run Python, read GitHub build logs and open pull requests. Design 3D models in Blender,
precise parts in FreeCAD, circuit boards in KiCad, then 3D-print them.

**🤖 Move things**
Drive robot arms: a home-made ESP32 arm, a LeRobot SO-101, a myCobot, an xArm or Lite 6, or any ROS 2 arm, with an
emergency stop on every screen and safety sensors that freeze the arms when someone walks in. Give an arm a camera
above the desk and a tiny one on its gripper, and she picks things up by sight: "put the red screwdriver in the box".

**🖥️ Use your computer**
Open programs, type, click, find files and run commands on your own Windows or Linux PC, with a red STOP sign on the
screen and your OK for anything risky. [How it works](docs/computers.md).

**⏰ Work while you're away**
Reminders, morning briefings, background jobs, "in 20 minutes…", "every 15 minutes…", and "when the print
finishes, turn the workshop lights off". For bigger jobs she runs a **crew** of simpler models: scouts research, makers
build, checkers send work back until it's right, and nothing gets published without your OK.

</td>
</tr>
</table>

### 🔌 Plays well with your self-hosted stack

| | |
|---|---|
| **Home** | Home Assistant · MQTT · Zigbee2MQTT · ESPHome · Tasmota · Shelly |
| **Media** | Jellyfin · Navidrome · Immich · ComfyUI · Mealie · Homebox |
| **Servers** | Proxmox · Uptime Kuma · Forgejo / Gitea · Paperless-ngx · Kiwix · Docker / Portainer · Pi-hole · AdGuard Home · Grafana |
| **Making** | OctoPrint · Moonraker (Klipper) · arduino-cli · Blender · FreeCAD · KiCad |
| **Messages** | ntfy · Matrix · Signal · your own email (IMAP) and calendars (CalDAV) |
| **Robots and cameras** | ESP32 arms and cameras · LeRobot SO-100 / SO-101 · myCobot · xArm / Lite 6 · ROS 2 · Frigate |

**Don't have one yet?** Ask "set up Mealie" and Stella installs it on your own Docker computer, connects it and looks after
its backups and updates (Mealie and Homebox so far, more to come).

And they work together: the printer tells you when it's done, a crashed service gets its Proxmox VM offered a
restart, warranty dates in scanned receipts turn into reminders, and you can approve requests with a "yes" in
Signal. [See them all](docs/integrations.md).

## 🔒 Private by design

- **Runs at home.** The AI models, your chats, memories, photos and voice all stay on your computer.
- **Asks before it acts.** Anything that changes things after reading outside content, every lock, every print,
  every commit and every email waits for your OK, on your phone, with one tap.
- **Knows who's talking.** Everyone gets their own account, chats and reminders. Kids get a kid-sized Stella.
- **Encrypted secrets, signed updates, per-device keys** and an activity timeline with Undo.
- **No Google services.** Phone notifications go through ntfy, web search through your own SearXNG, weather through
  Open-Meteo.

## 🚀 Get started

**1. Set up the server** (the computer that does the thinking)

| Your computer | Do this |
|---|---|
| 🐧 Linux (Mint, Ubuntu, Debian, Fedora, Arch, openSUSE) | Run `server/stellai-setup.sh` · [guide](docs/install-linux.md) |
| 🖥️ Proxmox VE host | Run `server/stellai-proxmox.sh` on the host · [guide](docs/install-proxmox.md) |
| 🪟 Windows 10 / 11 (preview) | Install `StellAI-Setup.exe` from the *Build Windows installer* run · [guide](windows/README.md) |

Pick **Easy** and the setup looks at your hardware, tells you honestly what to expect ("Great", "Good",
"Works, but slowly"), picks the best model that fits, and installs everything, tuned for your graphics card.

**2. Get the phone app.** Download the APK from the [latest release](https://github.com/courier-iot/StellAI/releases)
and install it.

**3. Connect.** Scan the QR code the server shows, or sign in with your user name and password. Install
[Tailscale](https://tailscale.com) on both to reach Stella from anywhere.

**4. Say hi.** "Hey Jarvis, what can you do?"

### 💪 What hardware do I need?

| You have | Expect |
|---|---|
| A recent gaming PC (RTX 3060+ / 12 GB+) | Fast, smart, everything on |
| A home server with a data-center card (Tesla T4, 16 GB) | Big models, long chats, room for pictures |
| An older laptop, no graphics card | A smaller model that works, slowly. Or run it as a client of a stronger server |
| No spare computer at all | A small model runs right on your phone, offline |

The setup's hardware rating tells you exactly where your machine lands before anything downloads.

## 🧩 How it works

```text
   You ── voice or text ──►  📱 Phone app · 🌐 Web chat · 📺 Avatar screens · 💬 Matrix / Signal
                                              │
                                              ▼
   ┌─────────────────────────────── your computer ────────────────────────────────┐
   │   StellAI hub: chats · memory · tools · accounts · safety rules              │
   │      ├── llama.cpp: the AI model (on your graphics card or processor)        │
   │      └── Whisper (hearing) · Piper / Kokoro (voice)                          │
   └──────────────────────────────────────────────────────────────────────────────┘
                                              │
            🏠 Home Assistant · MQTT    🖨️ Printer · Proxmox · Git · Media    🤖 Robot arms
```

- **The hub** (`server/stellai_hub.py`) is the brain stem: it runs every reply, the tools, the memory and the safety
  rules, so all apps behave the same.
- **llama.cpp** runs the language model (Qwen 3.5 / 3.6 family, from 0.8B to 122B), on NVIDIA, AMD or just a CPU.
- **Whisper** hears, **Piper** or **Kokoro** speak, **openWakeWord** listens for her name on the device itself.
- **Everything updates itself** from this repo's releases. Each release is signed with your release key, and the
  servers and apps check the signature and every file's checksum before installing, only while Stella is idle.
  Linux rolls back by itself if a new version won't start.

## 📚 Documentation

| | |
|---|---|
| [Full guide](docs/guide.md) | Every feature, in detail |
| [Install on Linux](docs/install-linux.md) · [Proxmox](docs/install-proxmox.md) · [Windows](windows/README.md) | Step by step |
| [Integrations](docs/integrations.md) | Setting up each service, and who may use what |
| [Accounts](docs/accounts.md) | Users, passwords, shared screens, kiosk screens |
| [The crew](docs/design-crew.md) | Larger jobs: plans, roles, checks, publishing |
| [Devices and robot arms](docs/devices.md) · [Seeing](docs/vision.md) | Firmware, wiring, safety, cameras, the device protocol |
| [Avatar screen on a Pi / CM5](docs/cm5-display.md) | A dedicated wall screen |
| [Mocap Trainer S link](docs/mocap-link.md) · [App intents](docs/app-intents.md) | For other apps |
| [Server API](docs/api.md) | Every address the server answers |
| [Changelog](CHANGELOG.md) · [To do](TODO.md) | What changed, what's next |

## 🌍 Languages

English by default, plus Spanish, French, German, Portuguese, Japanese and Chinese, in the apps, the setup and
in what Stella says. Adding a language is one JSON file ([how](server/i18n/README.md)).

## 🧑‍💻 For developers

```text
app/        Android app (Kotlin, Jetpack Compose)
server/     the hub (hub/*.py parts → build_hub.py → stellai_hub.py), web chat, setup scripts, translations
windows/    Windows app and installer
firmware/   ESP32 arm firmware          tools/   simulator, bridges, helpers
tests/      python3 tests/run_tests.py  (stand-ins for Blender, KiCad, the model, every service…)
```

- Edit the server in `server/hub/`, then `python3 server/build_hub.py`. Parts plug in through hooks in `00_hooks.py`.
- GitHub Actions runs the tests, builds the APK and the Windows installer, and publishes a release for every
  upload to `main`.
- More in the [guide's developer section](docs/guide.md#how-the-code-is-organized-for-changing-it).

## 🐞 Found a bug?

Use **Report a bug** in any of the apps: it bundles a health check and the recent log (keys removed) and opens your
own email app, addressed to **stellai.blank036@passfwd.com**. Nothing is sent until you press Send.

## ⚖️ Legal

[Privacy](docs/PRIVACY.md) · [Terms](docs/TERMS.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)

StellAI stands on the shoulders of llama.cpp, whisper.cpp, Piper, Kokoro, openWakeWord, three-vrm, Blender,
FreeCAD, KiCad, SKiDL, Freerouting and many more open-source projects. Thank you. 💜

<div align="center">

**Made for people who'd rather own their assistant than rent one.** ✦

</div>
