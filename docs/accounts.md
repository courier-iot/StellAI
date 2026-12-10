# Accounts and signing in

Each person in **Settings → People and voice ID** can have a user name and their own password, you (the owner)
included. Signing in on a phone, a browser or the Windows app gives that device a key of its own, tied to that
person. From then on the server decides who is talking, not the device: a kid signed in on a tablet is the kid
there, whatever anyone picks in the app.

## Setting it up

1. Web chat → Settings → **People and voice ID**. Under **Sign-in**, press **Set up** next to your own name and
   choose a user name (3 to 32 letters, digits, dots, dashes or underscores) and a password (8 characters or more).
2. Do the same for everyone else.
3. Sign in on each device:
   - **Web chat**: Settings → *Sign out here* / *Forget the API key here*, then sign in on the screen that appears.
   - **Phone app**: Settings → Connection → *Sign in with a user name and password instead*.
   - **Windows app (using another server)**: leave the API key empty and fill in the user name and password.
4. Optional: tick **Sign-in required**. The main API key then works only on the server's own computer (the StellAI
   window, the panel). Phones, browsers and screens elsewhere have to sign in or use a device key.

You can't require sign-in before you have one yourself, and you can't remove your own while it's required, so you
can't lock yourself out.

## What each person sees

- **Their own chats**, and nobody else's. You can't read them either.
- **Their own memory** (adults, since 0.54): what they ask Stella to remember, and what she learns from their chats,
  kept apart from yours. Only they see it ("what do you know about me?"), and they can have things forgotten. Learning
  is on for each adult unless you turn it off in People and voice ID, or they say "stop learning about me". Kids' and
  guests' chats are never learned from.
- **Their own reminders.** Reminders Stella sets while talking with someone are theirs. You see everyone's in the
  web chat, marked with whose they are.
- **What their role allows** (owner, adult, kid, guest). See [Who may use what](integrations.md#who-may-use-what).
  Background jobs stay yours only.

## Passwords

- Stored as scrypt hashes in an encrypted file. Nobody can read them back, you included; you can only set a new one.
- **Change your own** in Settings → *My account*. Tick *Sign out everywhere else* if a device was lost.
- **Reset someone's** in People and voice ID → *Change* next to their name.
- Five wrong passwords for one user name in ten minutes lock it for ten minutes. Wrong passwords also count towards
  the usual block for an address that keeps getting keys wrong.

## Shared screens

A screen everyone uses (the living-room TV) gets a **device key** in Settings → Security and devices. Choose whose
screen it is (usually a guest) and tick the people voice ID may pick there. When voice ID recognises one of them, the
reply is for that person. Anyone else talking there is the screen's own person.

Screens set up with the main key (for example with `stellai-display-setup.sh`) stop working when sign-in is required.
Give each one a device key instead.

## Kiosk screens

A **kiosk** (since 0.54) is a screen for a shop counter, a reception desk or a workshop front: anyone who walks up can
talk to Stella, and she has none of your home.

1. Settings → People and voice ID → add someone with the role **Kiosk** (for example "Front desk"), then **Set up**:
   - what it should know and say: hours, prices, directions, what to do when unsure. She won't promise prices, stock
     or hours that aren't written there;
   - a greeting for each new visitor;
   - whether to **remember customers** who want that: when someone gives their name she looks them up, and asks
     before noting something for next time ("prefers oat milk"). Never payment details or passwords, since anyone can
     say a name. A customer can ask to be forgotten;
   - whether it may search the web;
   - after how many quiet minutes it starts a fresh conversation (so the next customer never sees the last one's), and
     after how many days customers and chats are forgotten.
2. Settings → Security and devices → add a device **for that kiosk**, and open its link on the screen.

What a kiosk can't do: see or change anything in the home (lights, locks, lists, reminders, cameras, other screens),
see your memories, chats or calendar, hear the house's announcements, change the avatar or the wake words, or appear
on your screens. Its own replies show only on it. The emergency stop still reaches it. Its chats are private.

Using one in a business: openWakeWord's ready-made wake words are for non-commercial use, so use push-to-talk there or
a wake word you trained yourself (the health check reminds you). Hunyuan3D also has region limits.

## Matrix and Signal

In the *Who may talk to her* list, mark your own account `=owner` and others `=Name` or `=username`. Anyone listed
without a name is a guest. Only the `=owner` account can answer requests for your OK.

## Backups and moving

Sign-ins are in every backup, still encrypted with this server's key, so restoring on the same server brings them
back. On another computer (or after moving Stella) they can't be read: set them up again there. Until you do,
sign-in isn't required, so the main key still works.
