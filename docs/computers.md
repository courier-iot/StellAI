# Computers: Stella uses programs on your own PCs

Since 0.64. "Open LibreOffice on my PC and start a shopping list", "what's on my screen?", "find the invoice from March
and copy it to my Desktop", "save this and close it".

A small **helper** runs on each PC you add, under your own login. It connects out to your StellAI server and waits for
steps, so nothing on the PC listens for connections, and it works over your home network and Tailscale.

## Add a computer

In the web chat: **Settings → Computers → Add a computer**. It shows a code that works once, for 15 minutes. Open the
page at the server's Tailscale or home address, because the PC has to reach that same address.

- **Linux** (Mint, Ubuntu, Fedora, Arch, openSUSE): paste the command it shows into a terminal on that PC's own desktop.
  It installs what's missing (Tk, AT-SPI, Pillow), pairs, and starts at every login. It needs an **X11** session, which is
  Linux Mint's default. Wayland doesn't let one program control another.
- **Windows 10 / 11:** start **StellAI PC helper** from the Start menu (it comes with the StellAI installer), and enter
  the address and the code. Or press **Let Stella use this PC** in the StellAI window, which does both. For a PC without
  StellAI, take `StellAI-PC-Helper.zip` from the newest Windows release.

Adding the same PC again updates its helper and keeps its settings.

## What she may do

Each computer has a level:

| Level | What it means |
|---|---|
| **Only look** | She sees which windows are open and what's in them, and never acts |
| **Ask first** (default) | One OK per task (it lasts 30 minutes in that chat), and one the first time for each program |
| **Free** | Ordinary steps without asking. If a web page, an email or the like is in the chat, she asks anyway |

At **every** level these ask each time, and show exactly what will happen: commands, typing into a terminal, deleting,
opening something that runs, and buttons that send, buy, install, delete, sign and so on. Your OK counts for that one
step only.

**Only the owner** can use this. Kids, guests, other adults and kiosk screens don't get these tools.

## What she can't do

The helper on the PC enforces these itself, whatever the server says:

- Password managers, permission and sign-in prompts, and StellAI's own pages (where you approve things) are off limits:
  not listed, read, pictured or pressed. Add your own words, such as your bank's name, under *Also off limits*.
- Password boxes are never read or filled in.
- Files: only your home folder, without hidden folders or key files. Nothing is overwritten. Deleting means the trash.
- No sign on the screen, no control.

## STOP

Any of these stops her at once, also in the middle of a step, until a person lets her continue:

- **STOP** on the red sign at the top of that PC's screen;
- the mouse pushed into the **top left corner**;
- the **STOP** button in the web chat (Settings → Computers, and a red button while she's using a PC);
- `stellai_pc_helper.py --stop` in a terminal.

## How she works a program

1. **Directly:** opening and closing programs, files, commands.
2. **By name:** Windows' UI Automation and Linux's AT-SPI (what screen readers use) tell her every button, box and menu.
   Programs that were open before the helper was installed may need a restart first. Chrome-based programs on Linux
   describe themselves only when started with `--force-renderer-accessibility`.
3. **By sight** (off until you switch it on): for things without a name, she takes a picture of the window, and her vision
   model says where to click. Press **Test her aim** first: with a few ordinary programs open, she's asked where 50 real
   buttons are, nothing is clicked, and you see how many she got right. From about 90% it's worth switching on.

She also gets a short guide for common programs (browsers, office, file managers, GIMP, VS Code and more). To add your
own, save a skill called `program-<name>`, for example `program-krita` (Settings → Skills and lessons).

## Good to know

- Programs running as administrator can't be controlled, and neither can most games.
- Web addresses she opens pass *Sites she visits* first. What she then clicks inside a browser doesn't.
- Risky buttons are recognised by their words, in the languages StellAI speaks. A risky button with only a picture on it
  can't be recognised, so keep *Ask first* on for programs where that matters.
- Over plain `http://` on your home network, the pairing command trusts that network. Use the Tailscale address to have
  it encrypted.
- Remove it: **Remove** in Settings → Computers, and on the PC `bash stellai-pc-setup.sh --remove` (Windows: uninstall
  StellAI, or run `StellAI-PC-Helper.exe --remove`).
