# Mocap Trainer S link

How Mocap Trainer S (or any app) sends recorded movements to Stella's avatar. It's plain HTTP on the StellAI
server, with the same key as the web chat.

## Connecting

- Address: the server's address and port, as in the web chat (for example `http://192.168.1.10:8080`).
- Key: the StellAI key, sent as `Authorization: Bearer <key>` on every request.
- The app can read the address and key from a StellAI link (`…/#key=<key>`), the same one the web chat uses.

## `GET /mocap`

What the server takes, and the clips it has.

```json
{
  "link": 1,
  "accepts": ["vrma"],
  "max_mb": 60,
  "when": ["idle", "greeting", "quiet", "happy", "dance", "farewell", "…"],
  "moods": ["calm", "happy", "excited", "sad", "angry", "shy", "playful", "thinking", "tired", "surprised", "proud",
            "confused", "loving"],
  "clips": [{"file": "Wave_hello@greeting.vrma", "when": "greeting", "moods": ["happy"], "source": "Mocap Trainer S"}]
}
```

`link` goes up only if this changes in a way older apps can't follow. Check `when` and `moods` rather than keeping
your own copy: later versions may add to them.

## `POST /mocap/clips`

Sends one clip. The body is the raw `.vrma` file (VRM Animation, glTF binary), `Content-Type:
application/octet-stream`, up to 60 MB.

Query parameters:

| Name | Meaning |
|---|---|
| `name` | The clip's name, for example `Wave hello` |
| `when` | When the avatar plays it on her own: one of `when` above (default `idle`) |
| `moods` | Moods it fits, joined with `+` or `,`: `happy+playful`. Unknown ones are dropped |
| `source` | The sending app's name (default `Mocap Trainer S`) |

Answer (200):

```json
{"file": "Wave hello.vrma", "when": "greeting", "moods": ["happy", "playful"], "source": "Mocap Trainer S", "added": 1796847216240}
```

A file that isn't a `.vrma` gets 400 with `{"error": "…"}`. The same name twice keeps both (the second gets a
number).

## `POST /mocap/play`

Plays a clip on every avatar screen right away, so you can check it after recording: `{"name": "Wave hello"}`.
Answer: `{"playing": "Wave hello"}`.

## What Stella does with them

- The avatar screens pick the new clip up within a few seconds, and play it at its `when`.
- Stella knows each clip's moods and now and then plays one that fits how she feels about what she's saying.
- Clips show up with the avatar's other animations in the web chat, where they can be renamed or deleted.
