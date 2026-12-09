# Integrations

Outside services Stella can use. Each one is off until you set it up in the web chat (**Settings →
Integrations**), and each has a switch in Settings → Features. Keys and secrets are stored encrypted on the server,
are left out of backups, and are never shown again after you save them.

- [Firmware: arduino-cli](#firmware-arduino-cli)
- [Proxmox](#proxmox)
- [Phone notifications: ntfy](#phone-notifications-ntfy)
- [Photos: Immich](#photos-immich)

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
