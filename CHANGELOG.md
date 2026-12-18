# StellAI changelog

Newest first. What's still open is in [TODO.md](TODO.md).

## 0.68.0

**Added**
- **Stellar Membrane handoff.** If the security monitor is running on this machine (or you point StellAI at it in Settings → Integrations), Stella can check the network's security and, with your OK, ask Membrane to run a scan ("is my network safe?", "check the ESP bulb for a default login"). Membrane's serious alerts arrive in your inbox and on your phone. Co-located setups pair themselves using Membrane's own token.

**Removed**
- Nothing

**Changed**
- Nothing

## 0.67.0

**Added**
- **What do I have?** (Settings → Integrations, docs/integrations.md): one look at your home network, Docker and the PCs with the helper. It shows what's ready to connect, what's connected, what Stella can't work with yet, and what's worth adding and would fit. Or ask her: "what's running here?", "what could I add?".
- The same list in the phone app (Settings → Integrations), and a switch for it in Settings → Features.
- **The setup looks first:** programs you already run are ticked for you. The Linux Custom setup asks before looking on the home network; Easy looks only on the computer itself. The Windows window has a *Look on my home network* button.
- She recognises about 15 more programs by name, such as Home Assistant, Plex, Sonarr, Radarr, qBittorrent, Node-RED and Nextcloud.
- Before setting up a program on her own computer, Stella checks the free memory and disk space.
- Tests: `test_what_runs`.

**Changed**
- **Fix (PC helper 1.0.1, Linux):** letters your keyboard doesn't have, such as é, ł or €, could come out as other letters in a program that was a moment behind. Update the helper from Settings → Computers. This was also the failed test on GitHub for 0.66.1.
- **Fix:** the *Look now* button of *Find programs on my network* never worked (since 0.65); it answered "no such integration".
- A program found both at the server's own address and on the network is listed once.

**Removed**
- The *Find programs on my network* card; *What do I have?* replaces it.

## 0.66.1

**Added**
- Nothing.

**Changed**
- **Fix:** *Set up Docker* said "Done", but Portainer didn't know its own computer yet, so "set up Mealie" had nothing to install onto. The setup adds it now and stops with the reason if that fails. If you already ran it with 0.66.0, don't run it again: Stella adds it herself the next time you ask.
- **Fix:** Stella waits until Portainer has finished a change before making the next one (it refuses two at once).
- **Fix:** putting a backup back failed on the real Portainer.
- The *Programs check* on GitHub says why when an installation is refused.

**Removed**
- Nothing.

## 0.66.0

**Added**
- **Programs Stella sets up when you ask** (docs/integrations.md): "set up Mealie" or "set up Homebox". She shows what goes where, and after your OK installs it through Portainer, makes a sign-in for it, connects herself and tells you when it's ready. Also as buttons in Settings → Integrations. Picking the programs you already run during setup stays as it was.
  - Update, back up, put a backup back and remove, by asking or with the buttons. Each change makes a backup first; an update that doesn't work is taken back, with your data.
  - Only programs from a tested list, at an exact version. It always asks, also when Docker is set to "without asking".
- **Set up Docker** with one command: Docker and Portainer on a Linux computer, connected to Stella.
- **Homebox:** "where's the soldering iron?", "I put the drill on shelf 2", "what's in the garage?". Also in the setup's list and in *Find programs on my network*.
- **Programs check** on GitHub (weekly and on request): does all of this with the real Portainer, Mealie and Homebox.
- Tests: `test_programs`.

**Changed**
- **Fix:** after some buttons in the web chat (*Add a computer*, for example), the next request could fail or the page show "Error 501". Data a button sent and the server didn't need was taken for the start of the next request.

**Removed**
- Nothing.

## 0.65.0

**Added**
- **Homelab programs, the first part of the rich accessibility update** (Settings → Integrations, docs/integrations.md). All optional, with a choice of what Stella may change (ask first, look only, without asking) on the ones that can change something:
  - **Frigate:** "what happened on the driveway last night?", with clips and any recorded time on a screen.
  - **Docker**, through Portainer or Docker's own API: what's running or unhealthy, logs, start, stop, restart. Portainer's self-made certificate is remembered, so only that one is accepted.
  - **Pi-hole 6 or AdGuard Home:** numbers, a pause that always ends by itself, "block that site for an hour".
  - **Grafana:** a panel's numbers, its chart on a screen, and an alert on your phone when one fires.
  - **Mealie:** recipes on the kitchen screen, the meal plan, ingredients onto the shopping list.
- **Programs you already run:** a screen in the Linux setup (Custom) and the Windows setup window. Your picks come first in Settings → Integrations. `HOMELAB="frigate docker"` answers ahead.
- **Find programs on my network** and a search box in Settings → Integrations.
- Tests: `test_homelab`, and a check that no function is defined twice across the hub's parts.

**Changed**
- **Fix:** pictures added to a project were described with the wrong instructions, so part numbers and labels were often missing. Add such a picture again to get the detailed description.
- **Fix (building llama.cpp):** the weekly real-model check stopped because llama.cpp downloaded a newer version of its own web page than it could use. StellAI doesn't use that page, so the check, the Linux setup and the engine update leave it out now, as the phone app already did.
- GitHub Actions: cache v5 (no more Node 20 warning from it).
- **Fix:** the programs that draw diagrams run in their restricted environment again, with their clearer error messages.

**Removed**
- Nothing.

## 0.64.0

**Added**
- **Computers** (Settings → Computers, docs/computers.md): Stella opens and uses programs on your own Windows and Linux (X11) PCs, through a small helper that runs under your login and connects out to the server.
  - Directly (programs, files, commands), by name (UI Automation, AT-SPI), and by sight (her vision model says where to click; off until you switch it on).
  - **Test her aim** measures clicking by sight on your own programs' real buttons, without clicking.
  - Levels per PC: only look, ask first (the default), free. Commands, terminals, deleting, and buttons that send, buy or install always ask, and each OK is for that exact step.
  - A red sign with STOP while she uses a PC; STOP in the web chat; the mouse in the top left corner.
  - Password managers, password boxes, permission prompts and StellAI's own pages are off limits, enforced on the PC. Owner only.
  - Short guides for common programs; add your own as a skill called `program-<name>`.
- Windows: *StellAI PC helper* in the Start menu, **Let Stella use this PC** in the StellAI window, and `StellAI-PC-Helper.zip` in each Windows release.
- Tests: `test_computers` (the real helper on a virtual screen) and `windows/test_pc_helper.py` (Notepad, on GitHub's Windows machine).

**Changed**
- The Windows updater only takes a release file named `StellAI-Setup…exe`.

**Removed**
- Nothing.

## 0.63.0

**Added**
- **Test the trainer** (Settings → Personality training): every step training and the character graft use, on a tiny random model, on this server's card, in a minute or two. Covers the card, 4-bit loading, LoRA with the paged 8-bit optimizer, two packs with only the second learning plus the spectral penalty, compression, GGUF conversion, and Unsloth when chosen. Each check shows ok, skipped or failed and how much memory it used. API: `POST /training/selftest`.
- **Backing up the big things:** her packs and Starseed's ladder (champion model, scores, exam) are mirrored to the backup's copy folder in `stellai-big/` after every nightly backup, copying only what changed. Options: every past ladder model, unfinished training runs. Mirror now / Restore them in Settings → Backups. API: `GET`/`POST /backups/big`, `POST /backups/big/restore`.
- Tests: `test_big_backups_and_selftest`.

**Changed**
- **Fix (character graft):** the spectral penalty used a QR decomposition, whose gradient isn't defined while a new pack's B matrix is still all zeros, so the first steps of a graft could have produced NaN. It now uses power iteration, which has a gradient everywhere.
- Saving the nightly backup's settings keeps the other settings in the same file.

## 0.62.1

**Removed**
- Two functions nothing used (`_arm_link`, `shutil_which`).

**Changed**
- **One trainer runner** (`_pump_trainer`) for personality training, the character graft and MergeKit imports, instead of three copies of the same loop; one job starter for all three.
- **Jobs:** saving a job's result is one helper instead of four copies.
- **Devices:** the arm tool and the device tool share find/pick/place/stop instead of each having a copy.
- No change in behaviour; all 43 test files pass.

## 0.62.0

**Added**
- **Packs:** every adapter she wears is now a pack with its own on/off switch and strength (0 to 2), changed live without restarting her (llama-server's `/lora-adapters`). Several packs load at once; a pack only loads with the model it was made for. Settings → Personality training → Packs. API: `GET /packs`, `POST`/`DELETE /packs/<id>`.
- **Character graft** (idea: wassname's constitutional_grafting): from her character sheet, her own model writes documents and in-character answers; two packs ("who she is", "how she talks") are trained on the *Base* version of her model with a spectral penalty and added onto the one she runs. Her test set picks the strongest strength that doesn't make her worse. Settings → Personality training → Character graft. API: `GET`/`POST /character`, `POST /character/graft`.
- **Pack compression** (idea: GraftLLM's SkillPacks): each layer keeps only the rank it needs, attention layers more tightly than feed-forward ones (with a fallback to the uncompressed pack).
- **MergeKit** (Setup checklist): Packs → Import from a fine-tune turns a fine-tuned model on Hugging Face into a pack (`mergekit-extract-lora`, its own environment). API: `POST /packs/import`.
- **bitsandbytes' paged 8-bit AdamW** in both trainers (on top of 4-bit loading), with a fallback.
- Tests: `test_packs_and_graft` (packs, strengths, migration, compression math, the graft's scripts and gates, MergeKit checks, the launcher in both llama.cpp syntaxes).

**Removed**
- The single adapter in `model.conf` (`LORA_FILE`): it becomes a pack by itself on the first start.

**Changed**
- Each personality training run adds a pack and switches the previous one off (it's kept); "Turn it off" switches personality packs off.
- The Linux launcher loads every pack for the running model from `packs.list`, in the newest llama.cpp's `--lora-scaled FILE:SCALE,…` form or the older one.
- GitHub Actions: checkout v5 and setup-python v6 (no more Node 20 warnings).

## 0.61.1

**Changed**
- **Tests:** the Starseed install test brings its own pretend copy of uv (the tool that makes Starseed's Python), so it passes on computers without uv, like GitHub's. It now also checks that uv is installed first when it's missing.

## 0.61.0

**Added**
- **Install Starseed from anywhere.** Every route runs the same install (the newest release from GitHub, its checksum checked, into StellAI's tools folder, with its own PyTorch):
  - **During setup:** the Linux setup (and so the Proxmox setup inside its container) asks "Also install Starseed?" (no by default; `ANSWER_starseed=y` answers ahead). The Windows installer has an unticked *Extras* checkbox. Either way, StellAI installs it the first time it starts.
  - **Admin page:** **Install Starseed**, with its progress.
  - **Linux StellAI window:** a Starseed row with Install/Update and **Open Starseed**.
  - **Windows StellAI window:** a **Starseed** button that installs, updates, or opens its page.
  - **Terminal:** `stellai-starseed.sh status | install | update`. It asks the running StellAI to do it, or notes it for StellAI's next start.
- **Updates:** StellAI checks for a newer Starseed (every 6 hours, in the background), and the admin page, both StellAI windows, Settings → Starseed and the Setup checklist offer **Update Starseed**. Your data, runs, ladder and configs stay.

**Changed**
- An install asked for from the admin page, a StellAI window, the setup or the terminal starts straight away. The Setup checklist still asks first in the approval inbox.
- `stellai-starseed.sh` is installed and kept up to date with the other server scripts.

**Removed**
- Nothing.

## 0.60.0

**Added**
- **The admin page** (http://SERVER:8092/admin, or *Settings → Admin page*), for a server with no screen:
  - Processor, memory, disk and temperature, plus each graphics card's use, memory, temperature and power.
  - The hub, her model (and why it last stopped) and Starseed, each with Restart.
  - Every log, live and searchable, with keys hidden.
  - Update checks, and the engine update (built beside the running one).
  - Only the owner can open it, and only from your own network and Tailscale.
- **Starseed in one click:** Settings → Setup checklist → *Starseed (her own model)*.
  - It downloads the newest release (with its checksum checked) into StellAI's own tools folder, makes its Python environment with PyTorch (CUDA when there's an NVIDIA card), then connects and starts it.
  - It works in a Proxmox container, on a Linux server or on a Windows PC.
  - Installing again updates Starseed's code and keeps your data, runs, ladder and configs.
- **Open Starseed:** a button that opens Starseed's own page on this server's address with its key filled in, in Settings → Starseed and on the admin page.
- **Nightly training sync without setup:** StellAI starts Starseed with its address and a service key that can only read her training set (`/training/export`), and Starseed syncs every night. The key is listed in Security and devices as *Starseed (training sync)*.
- **Service keys:** device keys limited to one job (starting with Starseed's).

**Changed**
- StellAI starts Starseed with its page on your network (`--network`) and its own key, made automatically. A switch in Settings → Starseed keeps the page on this computer only.

**Removed**
- Nothing.

## 0.59.0

**Added**
- **Starseed, her own model** (Settings → Starseed in the web chat). Starseed is the from-scratch model you train yourself (github.com/courier-iot/Starseed v0.5.0+).
  - **Shadow:** Starseed answers quietly beside her main model, and both replies are kept side by side under *Recent replies*, so you can see when it's ready.
  - **Router:** Starseed answers small talk, greetings, thanks and quick personal replies. Anything needing tools, facts, code, photos, a project, a mode or a long answer stays with her main model, and so does anything Starseed is unsure of, or any time it's down or slow. Its replies are marked "⇄ Starseed answered" on the phone and the web; "⇄" lines aren't shown to the models.
  - **Voice rewrite** (off by default): her main model's short, plain answers are reworded by Starseed in her voice. A rewording is kept only if every number and name survived and the length stayed close. Code, links, lists, tables, answers after tools and long answers are never reworded.
  - **Starts beside StellAI:** give StellAI Starseed's folder and it runs `python -m starseed serve` itself, restarting it if it stops (on a PC or a server alike). It runs on the CPU by default, so the graphics card stays with her main model.
  - **A weekly count** of how Starseed's replies went, and a 60-day log.

**Changed**
- Starseed's settings (`starseed.json`) are included in backups. Its API key goes in `starseed-secrets.json`, which is encrypted and stays out of backups, like other keys.

**Removed**
- Nothing.

## 0.58.0

**Added**
- **Sites she visits** (Settings → Sites she visits in the web chat): every web page she reads passes one gate first. That covers reading pages, the browser, the crew's scouts and website monitors.
  - **Open** (the default): any public site, and each visit is logged.
  - **Ask:** a site she hasn't visited before waits for your OK in the approval inbox, on your phone too. Yes adds it to your list. In a chat she waits up to 5 minutes; monitors ask without waiting.
  - **List only:** just the sites you've listed.
  - **Blocked sites** are always refused. A listed site covers its subdomains, and a redirect to another site is checked too.
  - The last 100 visits are shown with what happened to each: allowed, blocked, asked or declined.
- **Faster personality trainer (Unsloth):** in Settings → Personality training, choose *Trainer: Faster (Unsloth)* and install it from the Setup checklist (about 6 GB, in its own environment). Training is roughly twice as fast and uses much less graphics memory, so a 16 GB card trains a bigger model. If it can't start on your card, the standard trainer takes over by itself.
- **Learning her tone from your corrections:** after the usual training, a short pass on the tone pairs (DPO) teaches her to prefer her corrected answer over the one you said was wrong. It's on by default, and her test set still decides whether the result is kept.

**Changed**
- Website monitors check the site gate too. In Ask mode, a monitor puts the request in your inbox and tries again on its next check.
- `sites.json` is included in backups.
- GitHub workflows use `actions/setup-java@v5`, since v4 is deprecated.
- The web chat test waits up to 5 seconds for a settings dialog to fill in, because GitHub's runners are slower. This was why the v0.57.0 build failed.

**Removed**
- Nothing.

## 0.57.0

**Added**
- **Personality presets:** in Settings → Personality (web chat and phone), pick a starting point and edit it: Warm explorer (the default), Soft-spoken and thoughtful, Bold and direct, Playful and upbeat, Patient mentor.
- **How she talks:** up to 6 example exchanges in the tone you want. They're added to her instructions on every device as a sample of her manner, never as facts.
- **Tone pairs:** a third training-set export, `format=pairs`, for preference training (DPO). Each correction becomes one pair: the reply you said was wrong is "rejected", and her answer after your correction is "chosen".
- **Phone: Settings → Stella → Training data.** Saves the Starseed, chat or tone-pairs file to your phone.

**Changed**
- `GET /personality` also returns the presets and the examples. `POST /personality` takes `text`, `examples` or both, and keeps whichever one you leave out.

**Removed**
- Nothing.

## 0.56.0

**Added**
- **Exporting her training set** (docs/guide.md, "Personality training"): Settings → Personality training → *For Starseed (.txt)* or *Chat format (.jsonl)* downloads the examples she learns from: liked replies, and her answers after your corrections.
  - The Starseed file has each chat as `User:` / `Stella:` lines ending with `<|endoftext|>`, so Starseed can train on it with `prepare --source file`.
  - `GET /training/export?format=starseed|chat` downloads it. `POST /training/export` saves it in `tools/trainer/exports/` on the server.
  - Same rules as training: private chats, chats with other people and replies marked bad are never in it.

**Changed**
- docs/api.md lists the two export routes.

**Removed**
- Nothing.

## 0.55.0

**Added**
- **The crew** (docs/design-crew.md): for jobs bigger than one answer, Stella writes a plan and hands the steps to simpler workers. "Have your crew compare the fuel economy of used cars under $15k", "research what sells, design our own version, check it, publish it to the shop folder".
  - **Roles:**
    - **Scouts** find and read, with sources.
    - **Makers** build with a design mode's tools (CAD, PCB, Blender, code, electronics).
    - **Calculators** do the sums in code.
    - **Checkers** give a verdict; failed work goes back with their notes (2 rounds by default), then to you (*Accept as it is* or *One more round*).
    - **Publishers** use no model at all: they copy the checked results to a folder on the server, a Forgejo branch with a pull request, or your phone. They ask first unless you trust that place.
  - Each worker is offered only its role's tools and is refused anything else. Workers never get the home, your memories or the crew itself; their chats are private.
  - Independent steps run side by side. Every job has a budget of minutes, pages and rounds.
  - Big plans (publishing, more than 5 steps or 30 minutes) wait for your OK in the approval inbox, so also on your phone.
  - Every step's work is kept on a board, with versions. Stella writes the report at the end, and it goes to your phone.
  - **Where it runs, detected and rated:** a crew host (another llama-server, like the Mint PC's 2060), the helper model, or the main model taking turns with chat (chat always goes first). The health check says what would help, including the exact command for a second graphics card.
  - Settings → Crew in the web chat (jobs, steps and board, where it runs, where it may publish) and in the phone app (jobs, start one, answer it).
  - Background jobs have a new kind, **crew**: a scheduled goal for the crew. Running jobs carry on after a restart.
  - The `crew` tool for Stella (owner only), and a Crew switch in Settings → Features.

**Changed**
- Crew workers get no "load more tools" or skills, only their role's tools.
- The README mentions the crew and links its page; docs/design-crew.md starts with how to use it.

**Removed**
- Nothing.

## 0.54.0

**Added**
- **Kiosk screens** (docs/accounts.md, "Kiosk screens"): a screen for a shop counter or front desk. Add someone with the role Kiosk in People and voice ID, set it up, and give a screen a device key for it.
  - Stella keeps her personality and knows only what you write for it: hours, prices, directions. She won't promise anything that isn't written there.
  - Nothing of the home: no lights, locks, lists, reminders, cameras, memories or calendar. It doesn't hear the house's announcements, and its replies never show on your screens. The emergency stop still reaches it.
  - **Remembers customers who want that** (off until you turn it on): she looks people up by the name they give and asks before noting something for next time. Never card numbers or passwords. Customers can ask to be forgotten. You see how many it remembers and can clear them.
  - Starts a fresh conversation, with its greeting, after a few quiet minutes. Customers and chats are forgotten after its days (30 by default).
  - The screen hides the avatar settings and alarms.
  - The health check reminds you that openWakeWord's ready-made wake words are non-commercial.
- **Adults' own learning**: Stella now learns from an adult's chats into that adult's own memory, which only they see. On for each adult unless you switch it off, or they say "stop learning about me". Adults can also have their own things forgotten. Kids' and guests' chats are never learned from.
- **Energy-aware Auto mode**: when Auto would use the bigger model, Settings → Energy decides.
  - **Speed first**: whenever it helps.
  - **Balanced** (new default): only when the message needs it enough for what the bigger model costs here, measured from your own answers. Never in your peak-price hours (for example 17-21) or while a laptop runs on its battery.
  - **Save energy**: only when you ask.
  - "Think harder" always gets it. The Energy dialog shows the measured cost and the last choice; the health check rates it.
- The crew (0.55) is designed: docs/design-crew.md.

**Changed**
- The single "Save energy" switch is now one of the three choices; older apps' switch still works.
- The permissions table has a Kiosk column.
- Every new data file is in the backups (kiosk-customers.json, encrypted).

**Removed**
- Nothing.

## 0.53.0

**Added**
- **The seeing arm** (docs/devices.md, "Picking things up by sight"): "pick up the red screwdriver", "put it in the blue box", "is the multimeter on the desk?".
  - A camera above the desk finds the thing; a camera on the gripper lines up the grab, then checks she's really holding it (and says so plainly when she isn't).
  - The arm tool has three new actions: `find`, `pick` and `place`.
  - **Teach the camera** (Settings → Hardware → the arm): choose the two cameras, click where the gripper is in the picture at 4–9 spots, save how far down the desk is. Between spots the arm's angles are blended; far outside them she says so instead of guessing.
  - The gripper camera measures how the picture moves per degree, then corrects in a few small steps.
  - A quick tracker (numpy and Pillow, already on the server) follows the thing between pictures, so only the first look needs the vision model.
  - The health check rates each arm's teaching and says when a camera is off.
- **Gripper camera**: a XIAO ESP32-S3 Sense running the stellai-cam firmware, linked to the arm in its settings (no new firmware needed).
- **Bridges for myCobot and xArm**:
  - `tools/stellai_mycobot_bridge.py`: myCobot 280 / 320, mechArm, myPalletizer.
  - `tools/stellai_xarm_bridge.py`: xArm 5 / 6 / 7 and Lite 6.
  - Both have teach mode and use the arm's own emergency stop.
  - Shared base: `tools/stellai_sdk_arm.py`.
- Routes `/arms/<id>/vision`, `/arms/<id>/overhead.jpg` and `/arms/<id>/spot`.

**Changed**
- Releasing the emergency stop also wakes a bridge's arm, when the arm needs that (the xArm does).
- "Put it in…" and "place it…" bring up the arm tool.
- README and docs/devices.md list every ready bridge in one table.

**Removed**
- Nothing.

## 0.52.0

**Added**
- **Stella can see** (docs/vision.md): every camera in one place (Home, Frigate, StellAI cameras, screens); one picture at a time, read by the vision model, never video, nothing recorded.
- **StellAI cameras**: cameras are devices now, like the arms.
  - `firmware/stellai-cam` for the ESP32-CAM and the XIAO ESP32-S3 Sense: pictures only when the server asks (the LED lights while it's taken), optional pan/tilt servos, PIR motion sensor and IR light.
  - Stella can start and flash it herself (firmware tool: `new_camera`, boards `esp32-cam` and `xiao-s3`; flashing asks first).
  - Off until you turn each one on (Settings → Hardware → Cameras), with a room.
- **Screens with eyes**: an avatar screen with a camera can let Stella look through it (its own settings; a sign shows while she looks; one picture, then the camera is off again).
- **"What's this?"**: the camera of the screen you're talking to, or that room's camera.
- **Aiming**: "turn the workshop camera left", "look at the door": left/right/up/down/center or a pose, within limits, held by the emergency stop.
- **Watching**: a camera's motion sensor and everything Frigate detects (person, car, dog…) are events. Jobs can **look first** (`look: {camera, for}`) and only go on if it's there; message jobs send the picture.
- **Camera simulator**: `tools/stellai_camera_sim.py` (pan/tilt, motion sensor, your own picture).
- TODO.md: the plan for 0.53 (seeing arm), 0.54 (household) and a future "rich accessibility update" with the usual homelab programs.

**Changed**
- The camera tool (`look_at_camera`) covers every camera, takes "here" and can aim. Owner only.
- A pan/tilt camera is never taken for a robot arm.
- Device messages can be a few megabytes long (a picture).

**Removed**
- Nothing.

## 0.51.1

**Added**
- Nothing.

**Changed**
- TODO.md: only what's still open, sorted into Up next (0.52, 0.53), Check on real hardware (grouped by area, now including 0.46–0.51), Waiting on you, and Later.

**Removed**
- Finished items from TODO.md (they're all in this changelog), and the vague "Linux setup refresh" item.

## 0.51.0

**Added**
- **Backups cover everything**: integrations, devices and sign-ins, chat rooms, the release key, off-site settings, training and speed tests are now in every backup and come back from a restore. Sign-ins are copied still encrypted (they come back on this server). Passwords, tokens and the backup servers' keys stay out, as before.
- **A test that catches forgotten files**: every settings file the server writes must be in the backups or on the "left out on purpose" list, so a new feature can't be missed again.
- **Signed Windows updates**: with a release key pinned on the Windows server, its app only installs updates signed with it, the same check as Linux. GitHub signs the Windows installer's checksum with the `RELEASE_SIGNING_KEY` secret you already have.
- **Tray icon for the Linux window**: Stella's star in the system tray (Open, Web chat, Avatar screen, Start, Stop, Quit). Closing the window hides it; the star brings it back.

**Changed**
- README: the "How it works" diagram is plain text, so it shows in the GitHub app too; updates are described as signed.

**Removed**
- Nothing.

## 0.50.0

**Added**
- **Scheduler**:
  - "in 20 minutes…", "every 15 minutes…" (5 minutes to 12 hours).
  - **Direct actions**: a job runs one tool straight away, no AI in between ("turn the desk plug off at 11 pm"). Tools that always ask still ask.
  - **Messages**: a job that just sends an alert.
  - **Event jobs**: "when the print finishes…", "when the front door opens after 10 pm…", "when the NAS goes down…". Events come from MQTT, Home Assistant, the 3D printer and Uptime Kuma, at most once a minute per job, with an optional time window.
- **Home Assistant, live**: a websocket connection, so device changes arrive at once. Safety sensors stop the arms the moment they trip.
- **Graphics card queue**: ComfyUI pictures wait their turn, don't start while the chat model is writing, free the card afterwards (optional), and check free graphics memory first. `GET /gpu` shows the queue.
- **Music ducking**: music and films on an avatar screen dip while Stella listens, thinks or talks.
- **Request size**: the speed test shows how many tokens each reply sends (instructions, tools, chat), and `/stats/prompt` lists the biggest tools.
- **Encrypted Matrix rooms** through Pantalaimon: Stella can sign in with a user name and password (kept: only the token). She tells you once if she sees an encrypted room she can't read.
- **Translated integration cards** in all six languages (web and phone).
- **New README** for the GitHub page; the old detailed one is now `docs/guide.md`.

**Changed**
- One event worker for everything that happens (no thread per sensor change).
- Shorter description for the show-on-screen tool.
- Integration choices (like the printer software) fall back to the first option when left out.
- Background jobs in the web chat show event jobs, actions and messages.

**Removed**
- Nothing.

## 0.49.0

**Added**
- **Accounts**: a user name and password for each person, you included. Signing in gives that device its own key, tied to that person, so the server decides who's talking.
  - Sign in from the web chat, the phone app (Settings → Connection) and the Windows app (using another server).
  - Settings → My account: change your password, optionally signing out everywhere else; sign out.
  - People and voice ID: set up, change or remove anyone's sign-in, and sign them out everywhere.
  - **Sign-in required** (optional): the main API key then works only on the server's own computer.
  - Passwords are scrypt hashes in an encrypted file. Five wrong ones lock that user name for ten minutes.
- **Reminders per person**: everyone sees and changes only their own. Reminders Stella sets in a conversation belong to whoever she's talking with. The owner sees all of them, marked.
- **Shared screens**: a device key can list who voice ID may pick on it; anyone else is the screen's own person.
- `docs/accounts.md`.

**Changed**
- Matrix and Signal: mark your own account `=owner`; anyone listed without a name is now a guest (before, they had owner rights). Only `=owner` can approve requests.
- Signed-in devices show in Security and devices, marked "signed in".
- The phone's connection test doesn't try to reach the AI directly with a sign-in key (it goes through the server).

**Removed**
- Nothing.

## 0.48.0

**Added**
- **Alerts and approvals in your chat**: alerts and requests for your OK go to your own Matrix or Signal chat with Stella. Reply yes or no (with a short code when more than one is waiting). Only the owner's account can approve.
- **Printer watch**: a finished or failed print sends an alert, with a camera picture on Signal and Matrix.
- **Uptime Kuma + Proxmox**: when a service goes down, Stella finds its VM or container and offers to start or restart it (asks first).
- **Paperless dates**: new documents with a warranty, renewal or due date get an offer of a reminder two weeks before.
- **Firmware history**: flashed firmware is committed to a `stella/firmware` branch in your Forgejo repo, with one pull request.
- **Safety sensors**: the arms stop and stay still while a listed door or motion sensor is on.
- **Media controls**: pause, resume, next, previous, volume and "what's playing?". Series start at the next unwatched episode and films resume where you stopped them, through Jellyfin.
- **ComfyUI → 3D Modeler**: a picture can go straight into a workspace's `textures` folder.
- **All devices**: Home Assistant, MQTT and the arms in one list, each device once (web chat, and the `house_devices` tool).
- **Phone app: Settings → Integrations**, with cards made from the server's list.
- **Who may use what**: one table for every tool and role (`/people/permissions`, and in `docs/integrations.md`).
- A test that checks which tools go with everyday sentences.

**Changed**
- Proxmox, Immich and ntfy use the same integration framework as the 0.47 services: same cards, same health check, same way of storing secrets. ntfy keeps its own card for the subscribe link and event switches.
- Tighter tool triggers: Uptime Kuma no longer comes along with every "up" or "down", Kiwix not with every "what is", the printer not with "print this page", and Paperless not with every "document". Small talk sends only the core tools.
- Matrix and Signal replies run on their own, so a reply waiting for your OK doesn't hold up your next message.
- Screens with a limited key can now show music, films, the printer camera, photos and documents.
- Kids can use music, the offline library and lights; guests music and lights. Adults no longer get Proxmox, Forgejo, firmware, Paperless or Immich.

**Removed**
- The separate Proxmox and Immich cards in the web chat (the shared cards replace them).
- The separate kid and owner checks in the Immich, Paperless and ComfyUI tools (the shared table covers them).

## 0.47.0

**Added**
- **3D printer** (OctoPrint or Moonraker/Klipper): status, temperatures, progress and time left; the camera on the screens; pause, resume, cancel; print.
  - Parts designed in CAD mode are sliced on the server with PrusaSlicer, using the printer profile you upload.
  - Starting a print always asks first.
- **MQTT** (Zigbee2MQTT, ESPHome, Tasmota, Shelly…): devices that announce themselves show up by name with their state; Stella switches, sets and presses them. A small MQTT client is built in.
  - Locks, garage doors, alarms and sirens ask first.
- **Navidrome and Jellyfin**: Stella finds and plays your music, films and episodes on the avatar screens (new screen kind: `media`). Streams go through the server, seeking works, and the passwords stay there.
- **Matrix and Signal**: chat with Stella from Element or Signal. Only listed people; each gets their own chat; `=Name` ties one to a person's profile.
- **Uptime Kuma**: Stella knows what's up or down, with an alert when something goes down or comes back.
- **Kiwix**: offline Wikipedia, manuals and other ZIM files.
- **Paperless-ngx**: search, read and show your scanned documents; file a chat photo into Paperless. Owner only.
- **Forgejo / Gitea**: repos, files, issues; changes go on a `stella/…` branch with a pull request, never straight to main.
- **ComfyUI**: Stella makes pictures on your own graphics card; they land in the chat and can go on the screens. Not for kids or guests.
- **Mocap Trainer S link**: the app sends recorded `.vrma` clips with when to play them and which moods they fit; Stella picks mood-matching movements (`docs/mocap-link.md`).
- **Robot arm bridges**: `tools/stellai_lerobot_bridge.py` (SO-100/SO-101, with a teach mode) and `tools/stellai_ros2_bridge.py` (any ros2_control arm).
- Settings → Integrations shows every new service as a card made from the server's list, with Test and save and Forget.

**Changed**
- Screen images can refresh themselves (the printer camera).
- The device simulator's protocol side is shared, so bridges reuse it.
- `docs/integrations.md` covers every service.

**Removed**
- Nothing.

## 0.46.0

**Added**
- **Firmware (arduino-cli)**: Stella writes, compiles and flashes firmware for ESP32 and Arduino boards plugged into the server.
  - She starts from the StellAI arm firmware (now carried inside the server) and reads compiler errors to fix them.
  - Flashing always asks first. The board reconnects as a device afterwards.
  - arduino-cli, the board cores and libraries go into StellAI's tools folder (Setup checklist → arduino-cli).
- **Proxmox**: Stella checks the host and every VM and container (status, CPU, memory, storage, tasks, snapshots). She can start, shut down, stop, reboot, snapshot or back up a guest.
  - Every change asks first, and she won't stop the guest she runs in.
  - The API token is stored encrypted, and Proxmox's own certificate is pinned at the first test.
  - The health check warns about full storage.
- **Phone notifications by ntfy**: alerts, requests for your OK and due reminders ring through the ntfy app, even when StellAI is closed and without Google's push service.
  - The topic is long and random; short notifications keep details off the lock screen; access tokens and your own ntfy server work.
  - Stella can send one herself ("ping me when it's done"), and the phone app subscribes in one tap.
- **Immich photos**: Stella searches your photo library by what's in the pictures, by place and date, by person or by album, and shows them as a slideshow on the TVs and projectors. Only the owner can use it.
- **Slideshows** on the avatar screens (show on screen: `slideshow`).
- Web chat: Settings → Integrations. Phone: Settings → Notifications (ntfy). Guide: `docs/integrations.md`.

**Changed**
- Each new integration has its own feature switch.
- The phone notification path is shared, so other push services can be added later.

**Removed**
- Nothing.

## 0.45.0

**Added**
- **Show on screen**: Stella puts things full-screen on the avatar screens (TVs, projectors, the CM5 display, any browser showing /avatar), on one room's screen or all of them, then goes back to her avatar. She can show:
  - a picture or diagram from the chat;
  - a chart she makes from numbers;
  - text, or one of the chat's documents;
  - a web page or a video (YouTube works);
  - a camera's live view;
  - the home dashboard: clock, weather, today's calendar and reminders, devices and problems.

  Ask her ("show my calendar on the living room TV", "back to you"), or use Settings → Screens in the web chat and the phone app.
- **Hardware (universal devices)**: anything that speaks the new StellAI device protocol works with Stella, by USB (found when it's plugged in) or over the network. When a device connects it says what it is: joints and their limits, gripper, poses, its own actions and sensors. Commercial arms connect through a small bridge program, so a home-made arm and a commercial one are driven the same way. Specification: `docs/devices.md`.
- **Robot arm control**: Stella moves joints, nudges them, uses named and saved poses, sends the arm home, and opens or closes the gripper.
  - She is free within limits: each joint's limits (narrowed further in Settings → Hardware) and a speed cap.
  - Stella's `device` tool runs other devices' actions and reads their sensors.
- **Emergency stop** on every screen:
  - web chat and avatar screens;
  - phone Settings → Hardware;
  - the Windows tray;
  - the board's own STOP button.

  Only a person can release it, never Stella. A kid's or guest's phone can press STOP.
- **Watchdog**: the server pings each device every second, and a device stops on its own if the pings stop.
- **ESP32/Arduino arm firmware** (`firmware/stellai-arm/`): hobby servos on the board's pins or a PCA9685, optional Wi-Fi and STOP button, smooth moves, its own limits and watchdog.
- **Simulated arm and bridge template** (`tools/stellai_device_sim.py`).
- **Web chat Settings → Hardware**: sliders per joint, gripper, home, poses, limits, speed cap, Scan USB, Add by address.
- **More languages coverage**: the rest of the phone app, the Windows app, and the Custom setup screens (any text or line that has a translation).
- New addresses: `/screens`, `/screens/show`, `/screens/back`, `/screens/dashboard`, `/screens/camera/<name>.jpg`, `/peripherals` and its sub-paths.

**Changed**
- The Linux setup adds Stella's account to the `dialout` group (USB boards). The Proxmox script shares USB serial boards that are plugged in with Stella's container.
- The Windows app needs `pyserial` (included in its build).
- Backups now include the language, welcome and hardware settings.

**Removed**
- Nothing.

## 0.44.0

**Added**
- **Easy setup**: one question at the start of the Linux and Proxmox setups; StellAI then picks the cards, memory, model, conversation length, helper, voice and extras the Custom screens would recommend. Custom keeps every screen. `EASY=1` / `EASY=0` answer it ahead.
- **Simpler StellAI window**: status, Start/Stop, connect a phone, Web chat, Avatar screen, Health check, Report a bug and a language picker; "Show more" brings back every tool and the log (remembered).
- **Languages**: Spanish, French, German, Portuguese, Japanese and Chinese for the web chat, the phone app's main screens and the StellAI window (`server/i18n/`). Stella answers in the chosen language. Speech recognition follows when a multilingual speech model is installed; setup picks one for languages other than English. English stays the default.
- **What to expect**: a plain rating of the hardware (Great / Good / Works, but slowly / Not recommended), with the best model, its speed and what holds the computer back (no graphics card, little RAM, 2 cores, no AVX2, a hard drive). Shown in the Linux and Windows setups, the first-run welcome and the health check, for every kind of computer.
- **First-run welcome** in the web chat: language, your name, her name, what to expect, pairing a phone, privacy.
- **Report a bug**: description, screenshots and diagnostics (keys removed) in one zip, sent by the device's own email app to stellai.blank036@passfwd.com. Available in the web chat (Settings), the phone app (Settings → Help and legal), the StellAI window and the Windows tray. Nothing is sent by StellAI itself.
- **Legal basics**: privacy note (`docs/PRIVACY.md`), terms (`docs/TERMS.md`) and third-party notices (`THIRD_PARTY_NOTICES.md`), in the web chat, the phone app and at `/legal`.
- New addresses: `/i18n`, `/language`, `/legal`, `/hardware`, `/welcome`, `/support/report`.

**Changed**
- Neutral first-run defaults: no sample server address in the phone app; generic placeholders (place, repositories); Stella is offered "use my app" and Uplink only for apps that are installed on the phone.
- The phone app sends its language with each message; the Japanese and Chinese fonts are installed with the StellAI window when the computer is set to those languages.

**Removed**
- Nothing.

## 0.43.1

**Added**
- Personality training picks its card on any server: a free card trains while she keeps answering; otherwise her model pauses on its own card. The settings list every card with the largest model it can train, and refuse a model that won't fit (saying what would).

**Changed**
- Training uses float16 (with loss scaling) on cards without bfloat16: Tesla T4, RTX 20xx, GTX 16xx. Newer cards keep bfloat16.
- The adapter's own weights train in float32.

**Removed**
- Nothing.

## 0.43.0

**Added**
- **Device keys**: a revocable key per phone, tablet or screen; a device tied to a person (a kid's tablet) only chats, only sees that person's chats, and can't change settings.
- **Encrypted stored secrets** (ChaCha20-Poly1305, key outside the data folder; Windows: protected by the Windows account), with existing plain files encrypted at start-up.
- **HTTPS over Tailscale** (one button; the app accepts `https://` addresses without a port).
- **Signed releases**: Ed25519 release key made by the server; GitHub signs each release's checksum list (`RELEASE_SIGNING_KEY`, `tools/sign_release.py`); the hub and the StellAI window refuse unsigned or changed releases once a key is pinned.
- **Personality training**: examples from thumbs up and corrected answers, a LoRA adapter trained on the server's NVIDIA card, converted with llama.cpp and kept only if her test set says it helps.
- **Checked model switches**: the test set runs on the new model; a clearly worse one is switched back.
- **Restore test** (weekly), **encrypted off-site copies** (folder or another StellAI server; `tools/decrypt_backup.py`), **numbered database steps**.
- **Problems page** (app crashes, failed tools, health warnings, backup failures) and a monthly **what's outdated** check.
- CI: Android lint report on every build; weekly real-model check with Qwen2.5-1.5B (`.github/workflows/e2e.yml`).

**Removed**
- The apps' old in-app reply loops (phone and web chat); replies have run on the server since 0.29.

**Changed**
- The web chat's source is split into `server/webchat/` (page, style, eight scripts), joined into one page by `build_hub.py`.
- Setup checklist: new entries for the personality trainer and the encryption library.
- The phone app saves a crash and sends it to the Problems page on its next start.

## 0.42.1

**Changed**
- Cleanup: the extension hooks are in one file (`server/hub/00_hooks.py`), all web addresses read JSON bodies with one helper, unused code is removed, `TODO.md` lists only what's open (this file has the rest), and the README is grouped by topic.
- Release zips leave out build output: the app's copy of the avatar is made by GitHub Actions (`tools/make_offline_avatar.py`) and was being uploaded by mistake.

**Removed**
- Unused code: `slot_done` and `_tts_speakable_ok` (server), `jsonArrayOf` and `HubApi.deleteDoc` (app).

## 0.42.0 (Release 5, "People")

- **Voice ID and profiles**: the owner, adults and kids, each with a few voice samples; unknown voices are guests. Kids and guests never get locks, projects, GitHub, email, phone actions or the owner's memories; adults get their own memory; chats with anyone but the owner are never learned from. Each screen is the owner's or shared.
- **Email (IMAP/SMTP) and calendars (CalDAV)** without Google: unread, search, read, sorting by importance; sending always asks first; unread mail and server calendars in the morning briefing.
- **The user's own apps** through one documented intent (`docs/app-intents.md`).
- The briefing on the phone (Play, with "skip / repeat / more on that / stop"), People and server feature switches in the app's Settings.
- Leftovers: the small helper model answers while gaming; OAuth sign-in for MCP servers; Tailscale presence; routine time windows and "only when nobody's home"; the loaded model on the widget.

## 0.41.0 (Releases 3 and 4, "Home")

- Private chats, the recent-work index, the coding work log, record keeping, energy (graphics card or a smart plug) with "Save energy", monitors, quiet hours, the morning briefing with voice controls, learning from history, the home-screen widget and Quick Settings tile.
- Home Assistant (security devices always ask), presence and routines, rooms and wake-word arbitration, announcements, find my phone, cameras and the doorbell.

## 0.40.0–0.40.1 (Releases 1 and 2)

- **MCP client** (stdio, streamable HTTP, SSE), install approval, pinned versions, ask-first tools, per-mode loading.
- **REA + Reverse Engineer mode**, a sandbox for shared files; **Agent Reach** tools; **skill imports** from GitHub.
- **Outside-content guard**, **approval inbox** (phone notifications), **activity timeline** with Undo, **background tasks**.
- **Feature switches**, **rollback**, **backup servers (failover)**, **Report a problem**, **setup checklist**, backups of the new settings.
- **Game detect mode** (Windows app, Linux desktops), **share to Stella**, **ZXing** instead of Google's scanner.

## 0.38.0–0.39.0: Linux server window, updates and security

- **One StellAI window** instead of six menu entries; logs saved and shown, the window stays open on a crash.
- **Updates without the full setup**: from releases only, every file checked against the release's checksums.
- **Update engine**: llama.cpp and whisper.cpp built in the background, switched in only if they work, rolled back by themselves.
- **Extras without the full setup** (`--extras`), and the setup remembers last time's choices.
- **Stella's own account** (`stellai`, `/opt/stellai`), firewall on, wrong-key blocking, one-time browser codes, security health check.
- **Keep awake** while Stella runs; **port fallback** when 8080 is taken.

## 0.37.0: Avatar everywhere

- **Avatar on the phone without the server**: the app carries Stella (phone-sized), her animations and the 3D library (`tools/make_offline_avatar.py`, run by Actions); the avatar screen uses them when the server can't be reached, with the phone's own voice and a made-up mouth rhythm.
- **3D Stella is the default look** (once, also when her file was already uploaded); identical files in the bin are listed once.
- **Framing**: measured in her rest pose once she's in place; framed from the top of her hair; tall phone screens show more of her instead of cutting her head off.
- **Avatar settings on phones**: names above their dropdowns, nothing wider than the screen.
- **Auto mode**: telling her about something ("I finished the 3D model") only suggests; one mention without a request only suggests; Relaxed / Normal / Eager.

## 0.36.0: Port clash

- **The AI moves off a busy port** (Windows): if another program has 8080, the model starts on the next free port (saved), the hub reports it at `/health` (`llama_port`), phones follow after checking the model really answers there; the firewall rule gets the new port (one admin prompt).
- The model's status no longer counts a 404 as "running"; the speed test names who answered instead of "not reachable", and its speaking figure no longer rounds 0.6x up to "1x faster" (and Kokoro is warmed up first, like Piper).

## 0.34.0–0.35.0: Stella's own look

- **Stella ships with StellAI**: `server/avatar_defaults/` (Stella.vrm and her clips); every server adds them to its bin once and she becomes the character.
- **New moments**: wake (jumpscare: screen opens or wakes after 5+ min, first chat of the morning, alarms, on request), hello/goodbye (peace), dance (twirl), bored (finger guns).
- **Wake-up alarms she rings herself** (`set_wake_alarm`): tone, voice and jumpscare on avatar screens; "I'm up" / "Snooze"; phones ring them as reminders.
- **avatar_gesture tool**: "do a twirl", "scare me". **Shy idle stance**: hands clasped, toes in, weight moving hip to hip.
- **Unity animations** (0.35.0): `tools/unity2vrma.py` converts Unity Humanoid clips / .unitypackage to .vrma; Cute surprise and Sleeping/waiting (start, loop, get up) ship with her.
- **Bored and asleep actually come** (0.35.0): idle gestures no longer reset the quiet clock.

## 0.32.0–0.33.0: On-phone brain

- **Offline brain on the phone**: llama.cpp's llama-server built for Android in GitHub Actions; picks a model for the phone's memory on first start; Server / Auto / This phone.
- **Finds better models on its own**: weekly Hugging Face search of trusted uploaders, asks before downloading. **Manual models**: a .gguf from storage or a Hugging Face link.
- **Careful downloads**: Wi-Fi only by default (mobile data allowed in Settings or per download), resume, checksum.
- **Instant phone commands offline** (0.32.4): open apps, timers, alarms… without the model.
- **Speech without the server** (0.33.0): whisper.cpp on the phone, English, three sizes.

## 0.30.0–0.31.0: Working more like Claude on small hardware

- **Tools on demand**: only the tools a message needs, plus `load_tools`; tools used stay, offered-but-unused ones don't pile up, and a mode switch drops the old mode's tools.
- **Checked tool calls**: arguments repaired and checked against each tool's schema; a call that can't be fixed goes back to her with the exact problem.
- **Ask, then wait**: a reply that asks the user something ends the turn, even if she also called tools.
- **Plan, act, check**: a checklist in the chat for multi-step work, retry once on a failed step, then stop and explain.
- **Skills**: built-in how-to guides (FreeCAD part, Blender model, KiCad board, research, debugging, GitHub fixes) plus your own, in Settings → Skills.
- **Sooner, stricter memory learning**: a few minutes after a chat goes quiet, only what you said, updates instead of near-copies.
- **Personality box** (Settings → Stella): your own description replaces her default character on every device.
- **A bigger brain on demand** (0.31.0): a mixture-of-experts model in system RAM for design work, plans and repeated failures; loads on demand, leaves memory when idle; or on another computer.
- **Her own test set**, **learning from corrections**, **checking long answers** (0.31.0).
- **Draft-model speed-up** (Windows Test & tune), **saved chat memory** (llama-server slots), **background jobs**, a **real browser tool** (headless Edge/Chrome, read-only), **interrupting her by talking** (0.31.0).

## 0.27.0–0.29.0: Cleanup

- **Tests in the project** (0.27.0): `tests/run_tests.py`, run by GitHub on every upload.
- **No copies inside other files** (0.27.0): the setup installs the real hub and catalog; the hub is built from its sections by `server/build_hub.py`.
- **The server in sections** (0.27.0): `server/hub/*.py`, and one route table for its web addresses (`docs/api.md`).
- **One copy of Stella's instructions and modes** (0.27.0): on the server (`/prompts`), cached by the apps.
- **App cleanup** (0.28.0): app tests before every release, Cancel/Undo buttons on phone actions, up-to-date messages and Check for updates, Settings in folding groups, the chat screen split into five files.
- **The reply loop on the server** (0.29.0): `POST /chats/<id>/reply` runs the whole reply and streams events; the phone runs only phone actions and asks for approvals.

## 0.24.0–0.26.0: Long chats and working more like Claude

- **Bigger context windows** (0.14.1): 32K for 4B, 16–64K for 9B, 64K for 35B on a graphics card, sized so the model stays on the card; 8–16K without one.
- **Long chats** (0.24.0): background rolling summaries on the server (from ~60% full, newest ~35% kept, old summaries folded in), `recall_chat` for the exact earlier words of the same chat, pinned notes per chat (Stella pins decisions herself; never summarized).
- **Memory review, code runner, working style, conveniences** (0.25.0): the server learns from quiet chats into a keep/drop list (or saves, or off); `run_python` with plots, time/memory limits and no network; a direct, one-question, honest working style; long replies continue by themselves; Continue in a new chat.
- **Documents beside the chat** (0.26.0): long code and chapters live in a side panel Stella edits by section or passage, with versions; the chat keeps a reference.

## 0.12–0.23

- **Move Stella + server/client/both** (0.23.0): "move yourself to the server" by voice (Tailscale names or addresses, confirmation, same-account check), the package restored on the new server with the API key, the old server as a signpost that redirects phones, browsers and avatar screens, then a client; avatar announcements. Setup's first question: server only, client only (finds servers on Tailscale) or both, on Linux and Windows.
- **Proxmox + install guides** (0.22.0): `stellai-proxmox.sh` (host NVIDIA driver with DKMS, Ubuntu LXC with the cards, /dev/net/tun, nesting for Docker, then the normal setup); container-aware setup; start-at-boot service; health check catches driver version mismatches; step-by-step guides for Linux and Proxmox.
- **Setup screens + model catalog + helper** (0.21.0): Linux menu screens and Windows setup window (cards, memory budget, ranked models, conversation length, helper, extras, summary); shared catalog with exact Hugging Face files; helper model for background jobs; test run that sizes the context and keeps MTP only if faster; RAM prompt cache.
- **Auto mode + circuits as code** (0.20.0): General chats switch modes by themselves (sticky, learns from corrections, chips to redo or pin, topic lanes, "back to …"); PCB Designer writes circuits in SKiDL, places them wide, autoroutes with Freerouting, and keeps recipes, confirmed pinouts and notes.
- **CAD Designer + PCB Designer** (0.19.0): FreeCAD and KiCad modes with versioned, measured, pictured steps; rules checks explained; fab exports; STEP hand-offs between PCB, CAD and Blender.
- **More phone powers** (0.17.0–0.18.0): turn off alarms and timers, next alarm, music control / now playing / play by name, volumes per stream, silent and Do Not Disturb, brightness, notifications, contacts, calendar reading, settings panels; "play ..." goes to Stellar Disc by default; "download ..." sends songs to Stellar Disc's Uplink.
- **Picture to model** (0.16.0): reference pictures per 3D workspace; photo-to-3D shapes with Hunyuan3D-2 mini / multi-view on the NVIDIA card; `LLAMA_GPUS` keeps Stella on one card.
- **3D Modeler mode** (0.15.0): Blender kept running in the background on the server; each step is a checked bpy script saved as a new version, with measured changes, four-angle renders and a vision check; revert, history, export (glb/fbx/obj/stl/vrm/blend).
- **Speed test, instant timers and alarms, security** (0.14.0): measured reading/writing/waking/hearing/speaking with a comparison to the last run; phone timers and alarms without the model; firewall limited to the home network and Tailscale; replace-the-API-key command; wrong keys logged; Android backup off.
- **Lighter on resources** (0.13.1): instant answers without the model (time, date, sums, lists, clear reminders); the model sleeps after 30 idle minutes; vision on the CPU for graphics cards under 8 GB; a lighter 3D character for phones and light-mode screens; silence skips Whisper; repeated short phrases are cached as audio.
- **Avatar screens on phones** (0.12.4–0.12.5): each screen speaks only its own conversations; subtitles below or beside her (or film-style, or off); no flicker on touch; the phone app stays connected in the background.
- **Line icons instead of emoji** in the Android app; **Kokoro voice on Windows** (falls back to Piper).
- **Natural voice conversations**: spoken reply style, smarter end-of-speech, transcribing while you talk, speaking sooner, "let me check" acknowledgements, follow-ups without the wake word, interrupt by talking, speech-friendly text, sound-based mouth shapes.

## Before 0.12

- **Avatar animations, wake word, light mode, height**: built-in gestures plus uploaded .vrma/Mixamo .fbx with when-to-play; wake word in the browser (openWakeWord via ONNX Runtime Web); automatic light mode on a Pi; height (default 5′8″); CM5/Raspberry Pi display setup script.
- **Avatar screen**: full-screen orb or 3D VRM character with Piper voice and lip sync; on the server PC, a spare phone/tablet (app), any browser or a Raspberry Pi kiosk; speaks replies from every device.
- **Package autodetect**: installers pick packages for the distribution, GPU, driver and runtimes.
- **Server screen** (status, model switching and downloads), **health check** (`stellai-doctor`), **nightly backups** (keeps 14) with one-step restore, **search past chats** (keyword + meaning).
- **Hardware tuning**: client mode for slow machines; best 35B quality for RAM + GPU; automatic GPU fitting; thread split; GPU Whisper; Auto thinking; Qwen's recommended sampling.
- **Desktop web chat** at port 8092 with the same synced chats, modes, projects, library, reminders, photos, diagrams and context refresh.
- **Smarter file search + library** (meaning + keywords), **reminders and lists** on all phones, **web search** (SearXNG or DuckDuckGo, pages and PDFs), **GitHub access** (read, search, logs; commits to a new branch and pull requests after approval).
- **Smaller, faster prompts**: only the tools and memories a message needs; stable instructions so the model server reuses its cache. A "hello" costs ~1K tokens of overhead instead of ~3K.
- **Modes (mindsets)**: General, Programmer, Writer, Electronics, Tutor, Brainstorm plus your own.
- **Automatic updates** (Linux and Windows, when Stella is idle, keeping all data), **projects** (instructions, notes and files per project), **context refresh** with a context meter.
- **Windows installer (preview)** with a tray app and a QR code to pair phones; **QR pairing**.
- **Long-term memory**, **photo input**, **message actions**, **custom wake words**, **formatted replies with code blocks**, **engineering calculator tools**, **diagrams in chat** (schemdraw, Mermaid, WaveDrom).
- The beginning: a local model server (GPU and CPU builds), the phone app (chat, phone actions, voice commands, spoken replies), wake word and default-assistant support, chat sync over Tailscale, the StellAI/Stella names, the space theme with 8 accent colours.
