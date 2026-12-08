# The hub's web addresses

Every address the StellAI hub answers (port 8092), in the order they're checked. They're defined in
`server/hub/60_http.py`, each right below its `@routes.add(...)` line. **Access:** *always* works even after Stella
has moved to another server; *no key* needs no API key (the web pages and the avatar's files); *API key* needs the
`Authorization: Bearer <key>` header.

This list is made by `python3 server/stellai_hub.py --list-routes`; the tests fail if it's out of date.

| Method | Path | Access |
|---|---|---|
| GET | `/mcp` | API key |
| POST | `/mcp` | API key |
| POST | `/mcp/([a-z][a-z0-9-]{1,23})` | API key |
| POST | `/mcp/([a-z][a-z0-9-]{1,23})/(restart|upgrade)` | API key |
| DELETE | `/mcp/([a-z][a-z0-9-]{1,23})` | API key |
| GET | `/setup` | API key |
| POST | `/setup/([a-z_]{2,20})/install` | API key |
| PUT | `/reverse/files` | API key |
| GET | `/reverse/files` | API key |
| GET | `/skills/imports` | API key |
| POST | `/skills/imports` | API key |
| GET | `/features` | API key |
| POST | `/features` | API key |
| GET | `/inbox` | API key |
| GET | `/approvals` | API key |
| POST | `/approvals/([0-9a-f]{10})` | API key |
| GET | `/timeline` | API key |
| POST | `/timeline/([0-9a-f]{10})/undo` | API key |
| GET | `/tasks` | API key |
| POST | `/tasks/([0-9a-f]{8})/cancel` | API key |
| GET | `/tasks/([0-9a-f]{8})` | API key |
| GET | `/rollback` | API key |
| POST | `/rollback` | API key |
| GET | `/failover` | API key |
| POST | `/failover` | API key |
| POST | `/report` | API key |
| GET | `/game` | API key |
| POST | `/game` | API key |
| POST | `/move/receive` | always |
| POST | `/transcribe` | API key |
| POST | `/tts` | API key |
| POST | `/avatar/event` | API key |
| POST | `/avatar/anims/([0-9a-f]{12})` | API key |
| POST | `/avatar/config` | API key |
| POST | `/sync` | API key |
| POST | `/chats/([^/]{1,64})/notes` | API key |
| POST | `/memories` | API key |
| POST | `/memories/suggestions/([0-9a-f]{1,12})` | API key |
| POST | `/memories/settings` | API key |
| POST | `/chats/([^/]{1,64})/docs` | API key |
| POST | `/docs/([0-9a-f]{10})` | API key |
| POST | `/chats/([^/]{1,64})/continue` | API key |
| POST | `/memories/learn` | API key |
| POST | `/llm/v1/chat/completions` | API key |
| POST | `/quick` | API key |
| POST | `/speedtest` | API key |
| POST | `/route` | API key |
| POST | `/context` | API key |
| POST | `/summarize` | API key |
| POST | `/backups` | API key |
| POST | `/backups/config` | API key |
| POST | `/server/model` | API key |
| POST | `/server/download` | API key |
| POST | `/reminders` | API key |
| POST | `/reminders/…` | API key |
| POST | `/lists/…` | API key |
| POST | `/github` | API key |
| POST | `/modes` | API key |
| POST | `/projects` | API key |
| POST | `/projects/([0-9a-f]{12})/notes` | API key |
| POST | `/tools/…` | API key |
| PUT | `/projects/(library|[0-9a-f]{12})/files` | API key |
| PUT | `/avatar/anims` | API key |
| PUT | `/avatar/model` | API key |
| PUT | `/images/([0-9a-f]{16})\.jpg` | API key |
| DELETE | `/modes/(c-[0-9a-f]{10})` | API key |
| DELETE | `/docs/([0-9a-f]{10})` | API key |
| DELETE | `/chats/([^/]{1,64})/notes/([0-9a-f]{1,12})` | API key |
| DELETE | `/lists/items/([0-9a-f]{10})` | API key |
| DELETE | `/projects/(library)/(files)/([0-9a-f]{1,32})` | API key |
| DELETE | `/projects/([0-9a-f]{12})(?:/(notes|files)/([0-9a-f]{1,32}))?` | API key |
| DELETE | `/memories/([0-9a-f]{1,32})` | API key |
| GET | `/health` | always |
| POST | `/pair/code` | API key |
| POST | `/pair/redeem` | no key |
| GET | `/move/hello` | always |
| GET | `/move/status` | no key |
| GET | `/avatar/avatar.js` | no key |
| GET | `/avatar/lib/…` | no key |
| GET | `/` | no key |
| GET | `/index.html` | no key |
| GET | `/chat` | no key |
| GET | `/avatar` | no key |
| GET | `/favicon.ico` | no key |
| GET | `/avatar/config` | API key |
| GET | `/avatar/events` | API key |
| GET | `/avatar/bin/…` | API key |
| GET | `/avatar/model.vrm` | API key |
| GET | `/tools` | API key |
| GET | `/reminders` | API key |
| GET | `/lists` | API key |
| GET | `/github` | API key |
| GET | `/search` | API key |
| GET | `/speedtest` | API key |
| GET | `/doctor` | API key |
| GET | `/backups` | API key |
| GET | `/server` | API key |
| GET | `/memories` | API key |
| GET | `/chats/([^/]{1,64})/notes` | API key |
| GET | `/memories/suggestions` | API key |
| GET | `/chats/([^/]{1,64})/docs` | API key |
| GET | `/docs/([0-9a-f]{10})` | API key |
| GET | `/docs/([0-9a-f]{10})/versions/(\d+)` | API key |
| GET | `/projects` | API key |
| POST | `/chats/([^/]{1,64})/reply` | API key |
| POST | `/replies/([0-9a-f]{12})/answer` | API key |
| POST | `/replies/([0-9a-f]{12})/stop` | API key |
| POST | `/server/update` | API key |
| GET | `/prompts` | API key |
| GET | `/personality` | API key |
| POST | `/personality` | API key |
| GET | `/skills` | API key |
| POST | `/skills` | API key |
| DELETE | `/skills/([a-z0-9][a-z0-9-]{1,39})` | API key |
| GET | `/deep` | API key |
| POST | `/deep` | API key |
| POST | `/deep/find` | API key |
| POST | `/messages/([^/]{1,64})/rate` | API key |
| GET | `/chats/([^/]{1,64})/ratings` | API key |
| GET | `/evals` | API key |
| POST | `/evals/run` | API key |
| DELETE | `/evals/([0-9a-f]{10})` | API key |
| GET | `/lessons` | API key |
| DELETE | `/lessons/([0-9a-f]{8})` | API key |
| GET | `/self-check` | API key |
| POST | `/self-check` | API key |
| GET | `/jobs` | API key |
| POST | `/jobs` | API key |
| DELETE | `/jobs/([0-9a-f]{10})` | API key |
| POST | `/jobs/([0-9a-f]{10})/run` | API key |
| GET | `/modes` | API key |
| GET | `/library` | API key |
| GET | `/projects/(library|[0-9a-f]{12})/files/([0-9a-f]{16})\.txt` | API key |
| GET | `/wakewords` | API key |
| GET | `/wakewords/(.+)\.onnx` | API key |
| GET | `/images/([0-9a-f]{16})\.jpg` | API key |
| GET | `/diagrams/([0-9a-f]{16})\.png` | API key |
