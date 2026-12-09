# Installing StellAI on Linux

For a desktop, laptop or server running Linux Mint, Ubuntu or Debian (Fedora, Arch and openSUSE work too). For a
Proxmox server, use [install-proxmox.md](install-proxmox.md) instead.

You'll need about an hour, mostly waiting: llama.cpp is compiled for your exact hardware (10–30 minutes) and the
model downloads (2–75 GB depending on the model).

## Before you start

1. **Graphics card driver (NVIDIA only).** Mint: **Menu → Driver Manager**, pick the recommended NVIDIA driver,
   **Apply Changes**, reboot. Ubuntu: **Software & Updates → Additional Drivers**. Check it in a terminal:
   `nvidia-smi` should list your card. AMD cards need nothing extra.
2. **Disk space.** At least the model's size plus about 15 GB for the tools. The setup shows the exact amount
   before downloading anything.
3. **Internet.** The setup downloads the build tools, llama.cpp, the model and the voice model.

## 1. Get the files

Download the project from GitHub (green **Code** button → **Download ZIP**) and unzip it, or:

```bash
git clone https://github.com/courier-iot/StellAI.git
cd StellAI/server
```

## 2. Run the setup

Open a terminal in the `server` folder and run it as your normal user (not with `sudo`; it asks for your
password when it needs it):

```bash
chmod +x stellai-setup.sh
./stellai-setup.sh
```

## 3. Answer the setup screens

The first screen shows this computer and **what to expect** from it, then asks **Easy (recommended)** or
**Custom**. Easy picks everything below for you (the recommended choice on every screen) and goes straight to the
install; pick Custom to choose each one. The rest of this section is for Custom.

Use the arrow keys to move, the **space bar** to tick boxes, **Enter** to confirm and **Tab** to reach OK/Cancel.

| Screen | What to pick |
|---|---|
| What should this computer be? | **Server and client** for a desktop you also chat on, **Server only** for a machine that just serves Stella, **Client only** to use Stella running on another computer (it lists the StellAI servers on your Tailscale devices; then you only enter the API key). |
| This computer | Just a summary. Check it found your graphics card(s). |
| Graphics cards | Only with 2+ cards. Tick the ones Stella's model may use. Leaving one out keeps it free for the helper and 3D jobs. |
| Memory for StellAI | *Nearly all* on a dedicated server; *three quarters* on a PC you also use. |
| Stella's model | **★ Best overall** is the safe choice. **⌨ Best coder** for lots of code, CAD and PCB work. *Show every model* lists every size that fits. |
| Conversation length | Keep the recommended one. The test run checks it fits. |
| Helper model | Keep the recommended one (on the processor). |
| Extras | Photos, Tailscale, web search and the **firewall** are on by default. Add the 3D Modeler, CAD and PCB designers if you want them. Keep **Test run** on. **Start StellAI Server by itself** starts her when the computer starts. |
| Ready to install | Check the summary and download size, then **Yes**. |

Then it works by itself. Near the end it may ask about Tailscale sign-in (a link to open on any device) and the
extras you picked.

**Running it again** (the StellAI window's *Full setup*): it detects the hardware again, then offers last time's
choices. Say no to see every screen again with fresh recommendations; with new hardware it shows them by itself.
`--fresh` skips last time's choices, `--extras` shows only the extras.

**Stella's own account.** The setup makes a Linux user `stellai` and puts Stella in `/opt/stellai` (an install
in `~/llm` from before 0.39.0 moves there, with its chats, models and settings; `~/llm` then points there). Her
server runs as that account, so code she runs can't open your files, can't use sudo, and can't change anything you
or root run: the StellAI window and the setup's own copy live in your folder (`~/.local/share/stellai`), root's
helper in `/usr/local/lib/stellai`. You join her group to read her logs and key; log out and back in once so your
file manager can open her folders (the StellAI window works right away). `SEPARATE_ACCOUNT=0` keeps the old way.

## 4. The test run

The setup loads the model a few times to measure it: how fast it writes and reads, whether the conversation
length fits (it halves it until it does), and whether the MTP speed-up helps on your computer (kept only if it's
at least 10% faster). The results screen shows the numbers. Run it again any time: **Speed test** in the StellAI
window (it stops Stella for the test and starts her again).

## 5. Start StellAI

- **Desktop:** open **StellAI** from the menu (the only StellAI entry). It opens simple: Start/Stop, connect
  your phone, *Web chat*, *Avatar screen*, *Health check*, *Report a bug* and the language. **Show more** adds
  everything else (it remembers):
  - **Start / Stop / Restart** and a light for each part: Stella's model, sync & tools, voice, helper, file search.
    She runs as a service, so closing the window leaves her running. **Change model…** lists the models that fit
    (download, switch).
  - **Connect your phone:** the address, the API key and the QR code.
  - **Open and tools:** web chat and avatar screen (the browser gets a one-time code, never the key), avatar
    files, health check, speed test, backups, new API key, firewall.
  - **Updates:** *Check for updates*, *Update now* (a few seconds, nothing rebuilt), *Update engine* (llama.cpp
    and whisper.cpp, built while Stella keeps running), *Extras…*, *Full setup…*. Options: start Stella when the
    window opens, start her when the computer starts.
  - **Log:** everything the server prints, live, with errors highlighted. If the model crashes, the window stays
    open with the error in view: **Copy log** (or *Copy last 200 lines*) and paste it into a chat. The API key and
    QR code are never in the logs. The other logs (Stella's tools, this window, voice, helper, file search) are in
    the same list.
- **Logs on disk:** `/opt/stellai/logs/server.log` is the newest run; the last 10 runs of each part are kept.
- **Without a desktop:** `python3 ~/.local/share/stellai/stellai_panel.py --start` / `--stop` / `--status` /
  `--update`, or `systemctl status stellai`. She doesn't let the computer go to sleep while she runs.

## 6. Connect your phone

1. Install the StellAI app (the APK from the GitHub release).
2. Install **Tailscale** on the phone and sign in with the same account as the server.
3. In the app: **Settings → Scan to connect**, scan the QR code, tap **Connect**. Or type the server address
   (`http://100.x.x.x:8080`, the Tailscale one works at home and away) and the API key.
4. **Test connection**: both lines should show ✓.

Desktop chat in any browser: `http://SERVER:8092`.

## 7. Check everything

Press **Health check** in the StellAI window. Every line should be OK; each problem comes with what to do about it.
Its security lines: which account Stella runs as, the firewall, what listens on the network, the key file's
permissions, whether SSH accepts passwords, and wrong API keys in the last day.

## Later

- **Updates** come only from finished releases (GitHub makes one after each successful upload), and every file is
  checked against the release's checksum list before it's used. The server checks every 12 hours and updates
  itself when Stella is idle; the StellAI window checks when it opens (**Update now**, or
  `python3 ~/.local/share/stellai/stellai_panel.py --update`). Nothing is rebuilt.
- **The engine** (llama.cpp, whisper.cpp): **Update engine** in the window. It builds the newest release next to
  the current one with this computer's build settings (10–30 minutes; Stella keeps running), then her model reloads
  on it. If it doesn't build, nothing changes; if it stops within two minutes, the old engine comes back by itself.
  If a newer CUDA toolkit is needed, the full setup installs it.
- **Extras** (3D Modeler, CAD, PCB, web search, photo-to-3D, Tailscale, firewall, start at boot): **Extras…** in
  the window, or `bash ~/.local/share/stellai/stellai-setup.sh --extras`. Nothing else is touched.
- **Another model:** **Change model…** in the window, or the phone app's **Server** screen.
- **Full setup** (**Full setup…** in the window, or `bash ~/.local/share/stellai/stellai-setup.sh`): only for a
  new CUDA toolkit or to change the memory and graphics card choices. Your chats, memories and models are kept.
- **First time from an install older than 0.39.0:** run the setup from a fresh copy of the repo once
  (`git clone https://github.com/courier-iot/StellAI && StellAI/server/stellai-setup.sh`); after that the window
  and the auto-update keep everything current.
- **Backups:** nightly into `/opt/stellai/backups`; *Back up now* and *Restore backup* in the StellAI window.

## Security

- **Stella's own account** (above): her server runs as `stellai`, with every home folder hidden from it and no way
  to gain more rights (systemd's `ProtectHome` and `NoNewPrivileges`).
- **Firewall** (on by default): nothing comes in except from your Tailscale devices, plus Stella's ports
  (8080–8099, 8092) and SSH from your home network. *Firewall* in the window refreshes it.
- **API key:** 32 random characters. An address that sends 20 wrong keys in 10 minutes is refused for 15 minutes
  (this computer itself never is); the health check lists wrong keys. The key never goes into a log or the
  browser's history.
- **Updates** only from finished releases, each file checked against its checksum (above). Someone who got into
  the GitHub account could still publish a bad release.
- **SSH:** use keys, or Tailscale SSH; the health check warns while SSH accepts passwords.

## Moving Stella here or away

Say "Stella, move yourself to *name*" on the computer she's on now (see the README's *Moving Stella* section). Both computers need StellAI installed and Tailscale signed in to the same account. The one she leaves becomes a client.

## Troubleshooting

| Problem | Fix |
|---|---|
| "This computer has an NVIDIA graphics card, but its driver isn't installed" | Install the driver (Before you start, step 1), reboot, run the setup again. |
| The setup stops during the CUDA build | Run it again; it retries with an older compiler and falls back to Vulkan. |
| The test run says the model didn't load | Pick a smaller model or a shorter conversation length (run the setup again). |
| The phone can't connect | Same Tailscale account on both? Is Stella running (StellAI window)? Try the health check. |
| Very slow replies | Run **Speed test** in the StellAI window; check the health check's *Graphics cards* line. |
| Stella stops by herself | The StellAI window's log shows the error in amber/red; **Copy log** and send it. |
| The StellAI window doesn't open | Tk for Python is missing: `sudo apt install python3-tk`, or re-run the setup. |
| The window can't read Stella's key or logs | Open it from the menu (it starts with her group), or log out and back in once. |
| An engine update didn't work | The window's engine line and Stella's tools log say why; she keeps the engine she had. |
