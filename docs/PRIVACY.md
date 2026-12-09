# StellAI privacy note

Last updated: December 2026 (StellAI 0.44.0)

StellAI is a private assistant you run yourself. It isn't an online service: there is no StellAI account and no
StellAI cloud, and the people who make StellAI don't receive your chats.

## What stays on your own computers

- **Your chats, memories, reminders, projects, documents and photos** are kept on your StellAI server (the
  computer you installed it on). Phones and desktops you connect keep copies of what they show you.
- **Stella's AI model runs on your server.** What you type or say is processed there and not sent anywhere to be
  answered.
- **Your voice** is turned into text on your server (Whisper) or on the phone. Voice ID keeps a short voice
  "fingerprint" for each person you add, on the server only. Recordings aren't kept.
- **Passwords and keys** you give StellAI (email, GitHub, Home Assistant, MCP servers) are stored encrypted on the
  server, and they're left out of backups.

## When something does leave your computers

Only for things you turn on or ask for:

- **Web search and web pages** that Stella looks up for you go to the search engines and websites involved. With
  the private search extra (SearXNG) the searches come from your own server and aren't tied to an account.
- **Downloads**: models, voices and program updates come from Hugging Face and GitHub. Those sites see your
  server's internet address, as with any download.
- **Services you connect**: your email (IMAP/SMTP), calendar (CalDAV), GitHub, Home Assistant, MCP servers and
  Tailscale. They receive what's needed to do what you asked, under their own privacy policies.
- **Off-site backups** go where you point them, encrypted with your passphrase before they leave.
- **Bug reports** are sent only when you press Send in your own email app (see below).

StellAI has no advertising, no analytics and no tracking. It doesn't use Google services.

## Bug reports

Report a bug makes a file on your own device: your description, any screenshots you chose, and, if you leave it
ticked, a health check and the server's recent log, with keys, tokens and passwords removed. Your email app then
opens a message to stellai.blank036@passfwd.com. You can open the file to check it before attaching it, and
nothing is sent until you press Send. Reports are used only to find and fix the problem, and are deleted when
they're no longer needed for that. Ask at the same address to have a report deleted sooner.

## Children

StellAI isn't made for children under 13 to use on their own.

## Your control

Everything StellAI keeps is on hardware you own: you can look at it, export it (Settings → Backups), or delete
it (delete chats and memories in the app, or remove StellAI and its data folder). Private chats are never used
for learning.

## Questions

stellai.blank036@passfwd.com
