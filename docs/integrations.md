# Integrations

Outside services Stella can use. Each one is off until you set it up in the web chat or the phone app
(**Settings → Integrations**), and each has a switch in Settings → Features. Every integration has the same kind
of card (Test and save, Forget) and the same health check. Keys and secrets are stored encrypted on the server,
are left out of backups, and are never shown again after you save them.

- [Programs Stella can set up](#programs-stella-can-set-up)
- [What do I have?](#what-do-i-have)
- [Firmware: arduino-cli](#firmware-arduino-cli)
- [Proxmox](#proxmox)
- [Phone notifications: ntfy](#phone-notifications-ntfy)
- [Photos: Immich](#photos-immich)
- [Uptime Kuma](#uptime-kuma)
- [Kiwix](#kiwix)
- [Paperless-ngx](#paperless-ngx)
- [Forgejo / Gitea](#forgejo--gitea)
- [3D printer](#3d-printer)
- [ComfyUI](#comfyui)
- [MQTT](#mqtt)
- [Navidrome and Jellyfin](#navidrome-and-jellyfin)
- [Matrix and Signal](#matrix-and-signal)
- [Robot arms: ROS 2 and LeRobot](#robot-arms-ros-2-and-lerobot)
- [Mocap Trainer S](#mocap-trainer-s)
- [Frigate](#frigate)
- [Docker and Portainer](#docker-and-portainer)
- [Pi-hole and AdGuard Home](#pi-hole-and-adguard-home)
- [Grafana](#grafana)
- [Mealie](#mealie)
- [Homebox](#homebox)
- [How they work together](#how-they-work-together)
- [Who may use what](#who-may-use-what)

## Programs Stella can set up

Ask "set up Mealie" or "set up Homebox", and she does it: she installs the program on your own Docker computer, makes a
sign-in for it, connects herself and looks after it. Or use the buttons in Settings → Integrations → *Programs Stella can
set up*. What you already run yourself is still connected with the cards further down that page.

| Program | For | Needs about |
|---|---|---|
| Mealie | Recipes, the meal plan, the shopping list | 1 GB of memory |
| Homebox | Where things are: tools, boxes, shelves, papers | 300 MB of memory |

**Once, before the first one:** Settings → Integrations → **Set up Docker** shows one command for the Linux computer the
programs should run on (it can be the server itself). It installs Docker from that system's own packages and Portainer if
they're missing, makes Portainer's administrator with a new password (shown once, so keep it), and connects Stella. If you
already have Portainer, connect it with the Docker card and an access token. On Windows, install Docker Desktop and
Portainer yourself and connect it the same way.

**What to expect:**

- Only the programs in this table, each at one exact version tested with StellAI. She can't install anything else.
- Installing, updating, restoring and removing always ask you first and say exactly what happens.
- Every update, restore and removal makes a backup first. If a new version doesn't work, the old one comes back with your
  data. A backup stops the program for a few seconds; the newest three are kept on Stella's server, in `program-backups`
  in her data folder.
- Removing keeps the program's data for next time, unless you say to delete it too.
- The sign-in is made at random, stored encrypted, and shown only to you under **Show sign-in**. Stella never says it in a
  chat.

**Good to know:**

- The program's page can be opened by anyone on your home network (it asks for the sign-in). Docker opens its ports itself,
  past the `ufw` firewall, so don't forward them on your router. The pages use plain http.
- Whoever has Portainer's password or token controls that computer's Docker, which is as good as being its administrator.
- The backups in `program-backups` aren't part of StellAI's own backup, because they can be large. Copy that folder too.

## What do I have?

Settings → Integrations → **What do I have? → Look now**, or ask "what's running here?" or "what could I add?". Stella looks
in three places and sorts what she finds into *ready to connect*, *connected*, *found, but she can't work with them yet* and
*worth adding*, with whether it would fit on your computer.

| Where | What it finds |
|---|---|
| Your home network | About 30 common programs, each at its usual port |
| Docker, once Portainer is connected | The same programs at any port, stopped ones too, and the names of your other containers |
| PCs with the StellAI helper that are on | How many programs each has, and the well-known ones by name |

- It looks when you press the button or ask, never by itself. Asking again within an hour uses the last look.
- It opens one ordinary page of each program. No passwords are tried and nothing is changed.
- The list stays on your server.
- *Worth adding* goes by rough needs. Free memory and disk space are only known for the computer StellAI runs on; for another
  one it goes by its total memory.
- It can't find programs that only answer on their own computer, or ones at unusual ports outside Docker.

**During the setup** it looks first and ticks what it finds. The Linux *Custom* setup asks whether to look on your home network
too, and *Easy* looks only on the computer itself. The Windows window looks on that PC and has a button for the network.
`HOMELAB_SCAN=no`, `here` or `network` answers ahead.

## Firmware: arduino-cli

Stella writes, compiles and flashes firmware for the ESP32 and Arduino boards plugged into the server.

**Set up:** in Settings → Integrations, choose **Install arduino-cli**.

- arduino-cli comes from Arduino's GitHub releases, with its checksum checked.
- It goes into StellAI's tools folder, along with the board families and libraries it needs.
- The first compile for a board family downloads its core (ESP32: about 300 MB or more).

**Ask Stella:**

- "Start a firmware for my arm from the StellAI arm firmware, with the base on pin 18"
- "Add a second gripper servo on pin 25"
- "Compile it for the ESP32"
- "Flash it"
- "What is the board printing?"

**How it works:**

- Sketches are kept in the data folder (`firmware/<name>/<name>.ino`), with the previous version kept next to it
  as `.bak`.
- When a compile fails, Stella reads the compiler's errors and fixes them.
- **Flashing always asks you first**, because it replaces what the board runs.
- During the upload, the board's StellAI device connection is closed. Afterwards it reconnects, so Stella can test
  the new firmware straight away.

Boards: `esp32`, `esp32-s3`, `esp32-c3`, `uno`, `nano`, `mega`, `pico`, or any full FQBN.

## Proxmox

Stella checks the Proxmox host and its VMs and containers, and can start, shut down, stop, reboot, snapshot or back
up a guest. **Anything that changes something asks you first.** She won't stop, shut down or reboot the container
or VM she is running in.

**Set up:**

1. In Proxmox, create the token: Datacenter → Permissions → API Tokens → Add.
   - Pick a user (for example `stellai@pve`, or `root@pam`) and give the token an ID (for example `stella`).
   - Untick "Privilege Separation" so the token has the user's rights, or give the token its own permissions.
   - Role: **PVEVMAdmin** to manage guests, or **PVEAuditor** to look only. For backups, also give
     **PVEDatastoreUser** on the backup storage.
2. In Settings → Integrations → Proxmox, enter:
   - the address, `https://<host>:8006`;
   - the token ID, `user@realm!id`;
   - the secret.
3. Choose **Test and save**.

Proxmox uses its own certificate. The first test trusts it and remembers its fingerprint. Later connections must
show the same certificate. If you renew it, test again.

**Ask Stella:**

- "How's the server doing?"
- "Which VMs are running?"
- "Is any storage nearly full?"
- "Snapshot Jellyfin before I update it"
- "Back up container 105"
- "Start the game server VM"

The health check also warns when a storage is 90 % full.

## Phone notifications: ntfy

Stella's alerts, requests that need your OK, and reminders that come due ring on your phone through the
[ntfy](https://ntfy.sh) app, even when the StellAI app is closed. They don't go through Google's push service.

**Set up:**

1. Install the ntfy app on the phone. It's on F-Droid and the app stores, and works without Google services.
2. In Settings → Integrations → Phone notifications, tick **Send notifications** and press **Save and send a test**.
3. Subscribe to the topic shown. On the phone, StellAI's Settings → **Notifications (ntfy)** → **Subscribe in ntfy**
   does it in one tap.

**Privacy:** on the public ntfy.sh server, anyone who knows the topic name can read its messages. StellAI makes a
long random name, and you can switch on **Short notifications**, which send only a title such as "Stella needs your
OK", never the details. For full privacy, run your own ntfy server, for example as a container on Proxmox, and enter
its address, plus an access token if the topic is protected.

Stella can also send you a notification herself: "ping me when the print is done".

## Photos: Immich

Stella searches your [Immich](https://immich.app) photo library and shows what she finds on the TVs and projectors
as a slideshow.

**Set up:**

1. In Immich, create a key: Account Settings → API Keys → New API Key. Reading assets, albums and people is
   enough.
2. In Settings → Integrations → Immich, enter the address (for example `http://192.168.1.20:2283`) and the key.
3. Choose **Test and save**.

**Ask Stella:**

- "Find photos of the lake"
- "Photos of Mom from last summer"
- "What albums do I have?"
- "Show the Lake trip album on the living room TV"
- "Put the birthday photos on the projector, ten seconds each"

The pictures go from Immich through your StellAI server to the screens, and nowhere else. Only the owner can use
the photo library.

## Uptime Kuma

Stella knows which of your services are up or down. When one goes down, or comes back, you get an alert (on the
phone too, with ntfy).

**Set up:** in Uptime Kuma, Settings → API Keys → Generate. In Settings → Integrations → Uptime Kuma, enter the
address (for example `http://192.168.1.10:3001`) and the key, then **Test and save**.

**Ask Stella:** "Is everything up?", "Is the NAS down?", "How fast is the website answering?"

## Kiwix

Wikipedia, Wiktionary, Stack Exchange, manuals: anything you have as Kiwix ZIM files, read without the internet.
Run `kiwix-serve` with your ZIM files (for example the `ghcr.io/kiwix/kiwix-serve` container), then enter its
address in Settings → Integrations → Kiwix.

**Ask Stella:** "Look it up in the offline Wikipedia: how do heat pumps work?", "What books do you have offline?"
She also reaches for it on her own when the web can't be reached.

## Paperless-ngx

Stella searches and reads your scanned letters, bills, manuals and receipts, shows a document on the screens, and
files a photo from the chat into Paperless.

**Set up:** in Paperless, your profile → API Auth Token. Enter the address and the token in Settings →
Integrations → Paperless-ngx.

**Ask Stella:** "When does the furnace warranty run out?", "Show the car insurance letter on the TV", (with a photo)
"File this receipt in Paperless". Only the owner can use the documents.

## Forgejo / Gitea

Stella works with repositories on your own Git server: she lists them, reads code, lists and opens issues, and
proposes changes. **Changes always go on a branch of her own (`stella/…`) with a pull request for you to review**,
never straight to your main branch.

**Set up:** Settings → Applications → Generate New Token, with repository and issue read and write. Enter the
address and the token in Settings → Integrations → Forgejo / Gitea.

**Ask Stella:** "What's open on the robot repo?", "Read the README of me/robot", "Fix the typo in the README and
open a pull request".

## 3D printer

OctoPrint or Moonraker (Klipper: Mainsail, Fluidd). Stella checks the state, temperatures, progress and time left,
shows the printer's camera on the screens, pauses, resumes or cancels, and prints.

**Set up:** in Settings → Integrations → 3D printer, choose the software, enter the address and (for OctoPrint)
an Application Key. Add a camera snapshot address if it isn't OctoPrint's default.

**Printing parts from CAD mode:** install PrusaSlicer (or SuperSlicer) on the server (`sudo apt install
prusa-slicer`), export your printer's settings from PrusaSlicer (File → Export → Export Config) and upload the
`.ini` with **Upload slicer profile** on the printer card. Then: "Print the bracket we designed". She slices its
latest STL export and sends the G-code.

**Starting a print always asks you first** (the printer heats up and moves). Pausing and cancelling never do.

## ComfyUI

Stella makes pictures on your own graphics card with the checkpoints in your [ComfyUI](https://github.com/comfyanonymous/ComfyUI):
concept art, textures for the 3D Modeler, ideas. They land in the chat like photos and can go on the screens.

**Set up:** start ComfyUI with `--listen` so the server can reach it, then enter its address (for example
`http://192.168.1.10:8188`) in Settings → Integrations → ComfyUI. Optionally name a preferred checkpoint.

**Sharing the graphics card:** the chat model and ComfyUI share the card's memory (a Tesla T4 has 16 GB). Pictures
wait their turn, one at a time, and don't start while the chat model is writing. With *Free the graphics card after
each picture* (on by default), ComfyUI lets go of its models afterwards so the chat model keeps its room. If ComfyUI
runs on the StellAI computer, fill in *Graphics memory a picture needs* (about 6 GB for SDXL, 3 GB for SD 1.5), and
Stella waits for that much to be free, then tells you if it isn't instead of crashing something.

**Ask Stella:** "Draw a cozy cyberpunk workshop at night", "Make a seamless rusty metal texture and put it on the
projector", "Make a worn leather texture for the robot model" (it goes into that 3D Modeler workspace's
`textures` folder, ready to use). Kids and guests can't make pictures.

## MQTT

Sensors, switches, plugs and gadgets on your MQTT broker (Mosquitto), without Home Assistant in between. Devices
that announce themselves the Home Assistant way show up by name with their state: **Zigbee2MQTT** (turn on
"Home Assistant integration" in its settings), **ESPHome** (add `mqtt:` with discovery to the device), Tasmota
(`SetOption19 0`), Shelly and most others.

**Set up:** enter the broker's address, port (usually 1883), user name and password in Settings → Integrations →
MQTT.

**Ask Stella:** "What's the office temperature?", "Turn on the desk plug", "Set the fan to 3". **Locks, garage
doors, alarms and sirens always ask you first.** If you use Home Assistant too, either way works; Home Assistant
is still the better choice for automations.

## Navidrome and Jellyfin

Your own music and films, on the avatar screens. [Navidrome](https://www.navidrome.org) (or any Subsonic server)
for music; [Jellyfin](https://jellyfin.org) for films, shows and music.

**Set up:** Navidrome: the address, your user name and password (only a salted token goes over the network).
Jellyfin: the address and an API key (Dashboard → API Keys), and optionally whose library to use.

**Ask Stella:** "Play Orbit by Nova", "Shuffle my chill playlist", "Put Interstellar on the projector", "Play the
next episode of The Expanse in the living room", "Pause", "Next song", "Turn it down to 30", "What's playing?",
"Stop the music". A series starts at the next episode you haven't watched, and a film you stopped carries on where
you left it (Jellyfin remembers, so it works in Jellyfin's own apps too). Sound and pictures come through your StellAI
server (seeking works), so the passwords stay on the server.

## Matrix and Signal

Chat with Stella from Element or Signal, away from home too (as far as your homeserver or Signal reaches). Each
person gets a chat of their own in StellAI. **Only the people you list can talk to her.** Mark your own account
`=owner`; add `=Name` (or their user name) to tie someone to a person (`@kid:example.org=Sam`), so a kid stays a kid
there too. Anyone listed without a name is a guest.

**Encrypted rooms:** run [Pantalaimon](https://github.com/matrix-org/pantalaimon) (a small proxy that handles the
encryption) next to your homeserver, and enter *its* address as the homeserver, with Stella's user name and password
instead of a token: StellAI signs her in through Pantalaimon and keeps only the token. Without it, Stella can't read
encrypted rooms, and she tells you so once.

**Matrix:** make an account for Stella on your homeserver, sign in once with Element to copy its access token
(Settings → Help & About → Access token; don't sign out of that session, because that ends the token), and enter the
homeserver, token and allowed accounts. Then invite her to a room from one of those accounts; she joins by
herself. Encrypted rooms aren't supported yet: make the room unencrypted.

**Alerts and requests for your OK** can go to your own chat with Stella: fill in *Send alerts and requests to* with
your Matrix ID or Signal number (on Matrix, write to Stella once first, so she knows the room). When something
needs your OK, reply **yes** or **no**. With more than one waiting, add the four-letter code from the message
(`yes 3f2a`). Only the account marked `=owner` can approve.

**Signal:** run [signal-cli-rest-api](https://github.com/bbernhard/signal-cli-rest-api) with a phone number of
its own (a second SIM or a landline that can get a code), register or link it, and enter its address, the number
and the allowed numbers.

## Robot arms: ROS 2 and LeRobot

Two bridges in `tools/` make bigger arms StellAI devices, so Stella drives them like the ESP32 arm (limits, speed
cap, poses, the emergency stop):

- **LeRobot SO-100 / SO-101**: on the computer the arm is plugged into, with LeRobot installed and the arm
  calibrated: `python3 tools/stellai_lerobot_bridge.py --port /dev/ttyACM0 --id my_arm`. It has a **teach**
  action: the motors go limp, you move the arm by hand, then "save this pose".
- **Any ROS 2 arm (ros2_control / MoveIt)**: with ROS 2 sourced: `python3 tools/stellai_ros2_bridge.py --joints
  base,shoulder,elbow,wrist --controller /arm_controller/joint_trajectory --gripper-topic
  /gripper_controller/commands --limits base=-170:170`.

Then add it in Settings → Hardware → Add by address (that computer, port 7777). More in [devices.md](devices.md).

## Mocap Trainer S

Your Mocap Trainer S app sends the movements it records straight to Stella's avatar, with when to play them and
which moods they fit. Stella then plays them on every avatar screen and picks ones that match how she feels. The
connection is described for the app's side in [mocap-link.md](mocap-link.md).

## Frigate

Enter Frigate's address with its own port 5000 (the one without a sign-in, inside your network). "What did the cameras see
last night?", "show me the clips on the TV", "show the front door at 14:30", "are all cameras working?"

## Docker and Portainer

Choose **Portainer** and make an access token under *My account → Access tokens*. On port 9443 Portainer uses a
certificate it made itself: the first test remembers it, and only that one is accepted afterwards. If you renew it, press
**Test and save** again. *Docker API* (port 2375) works too, but has no password, so only use it behind a socket proxy.

## Pi-hole and AdGuard Home

Pi-hole needs version 6. "Pause ad blocking for 10 minutes" always ends by itself. "Block tiktok.com for an hour" blocks the
site and everything under it, and is taken back after the hour. Devices may reach a site for a few minutes longer when they
looked it up just before.

## Grafana

Make a service account with the **Viewer** role and a token for it. "How warm was the server today?", "show the CPU panel in
the office". Panels that only reuse another panel's data can't be read. A new alert that fires reaches your phone.

## Mealie

Make a token in your profile → *API Tokens*. "Show the chili recipe in the kitchen", "what's for dinner?", "put the
ingredients on the shopping list", "save this recipe: https://…"

## Homebox

Needs Homebox 0.26 or newer and an API key (*Profile → API Keys*); if Stella set it up, it's connected already.

- "Where's the soldering iron?"
- "I put the drill on shelf 2"
- "What's in the garage?"
- "Add a box of M3 screws to the red toolbox"

## How they work together

- **The printer tells you when it's done**: a finished or failed print sends an alert, with a picture from the
  printer's camera on Signal and Matrix.
- **Something goes down → its VM or container**: when Uptime Kuma says a service is down, Stella looks for the
  Proxmox VM or container with the same name (or the same host name in its address) and offers to start it, or
  restart it if it's running. Nothing happens until you say yes.
- **Dates in your documents → reminders**: new Paperless documents with a warranty, renewal, expiry or due date
  get an offer of a reminder two weeks before. Switch it off in Settings → Features (*Reminders for dates in new
  Paperless documents*).
- **Firmware history**: fill in *Keep flashed firmware in this repo* on the Forgejo card, and every firmware Stella
  flashes is committed to the `stella/firmware` branch of that repo, with one pull request you can merge when you
  like. Never onto your main branch.
- **Schedules and events**: "in 20 minutes, remind me to flip the steaks", "every 15 minutes, check the website",
  "turn the desk plug off at 11 pm" (one tool, straight away, no AI in between; anything that always asks still asks),
  and jobs that run when something happens: "when the print finishes, turn the workshop lights off", "when the front
  door opens after 10 pm, tell me", "when the NAS goes down, try restarting it". Events come from MQTT and Home
  Assistant devices, the 3D printer and Uptime Kuma. Each event job runs at most once a minute. See them in Settings →
  Background jobs.
- **Home Assistant, live**: StellAI keeps a websocket open to Home Assistant, so changes arrive the moment they happen
  (for safety sensors and event jobs) instead of being checked every few seconds.
- **Safety sensors**: in Settings → Hardware, list sensors (MQTT device names or Home Assistant entity ids such as
  `binary_sensor.workshop_door`). While one is on, open or detects motion, the arms stop and won't move. They're free
  again when it's off.
- **One device list**: Settings → Integrations → All devices shows Home Assistant, MQTT and the arms together, each
  device once. A device that's in Home Assistant and on MQTT is controlled through Home Assistant. Ask Stella
  "is anything left on?"
- **Screens with a limited key** (Settings → Security) can show everything Stella sends them: music, films, the
  printer camera, photos and documents.

## Who may use what

| | Owner | Adult | Kid | Guest | Kiosk |
|---|---|---|---|---|---|
| Proxmox, Forgejo, firmware, Paperless, Immich, ntfy | ✓ | | | | |
| Frigate, Docker, Pi-hole / AdGuard, Grafana, your computers | ✓ | | | | |
| Mealie, Homebox | ✓ | ✓ | ✓ | | |
| What do I have?; setting up, updating and removing programs | ✓ | | | | |
| Printer, ComfyUI, Uptime Kuma | ✓ | ✓ | | | |
| Music and video, lights and switches (MQTT, Home Assistant), All devices | ✓ | ✓ | ✓ | ✓ | |
| Offline library (Kiwix) | ✓ | ✓ | ✓ | | |

A kiosk gets none of the integrations: only the calculator, diagrams, its avatar, its customer notes and (if you
allow it) web search. See [Kiosk screens](accounts.md#kiosk-screens).

Locks, garage doors, alarms and sirens always ask the owner first, and kids and guests can't use them at all. The
web chat shows the full table at `/people/permissions`.
