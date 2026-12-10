# The crew

Status: **built in 0.55.** The first half of this page is how to use it; the rest is the design it was built from,
with what changed while building marked *(0.55)*.

## Using it

- **Ask Stella:** "have your crew compare the fuel economy of used cars under $15k near Regina", "get the crew to look
  at what desk organisers sell best, design our own version in CAD, check it, and publish it to the shop folder".
  Or start one in Settings → Crew (web chat) or Settings → Crew (phone app).
- **Small plans start straight away.** Big ones (a publish step, more than 5 steps, or more than 30 minutes) wait for
  your OK in the approval inbox (so also on your phone), or Settings → Crew → *Start it*.
- **Watch it:** Settings → Crew lists the jobs and their steps; *Open* shows each step's work, the checker's notes and
  the files on the board, and the report at the end. The phone gets the report when a job finishes.
- **When a check keeps failing** (2 rounds by default), the job waits for you: *Accept as it is* or *One more round*.
- **Where it runs** (Settings → Crew, web chat): *Automatic* picks a crew host if you set one, else the helper model,
  else the main model taking turns with chat (chat always goes first). The health check rates what you have and says
  what would help (a second graphics card or computer).
- **Where it may publish** (Settings → Crew, web chat): only the places listed there: a folder on the server, a Forgejo
  repository (a branch and a pull request, never your main branch) or your phone. Each publish asks first unless you
  tick *Trusted* for that place.
- **Scheduled:** a background job of kind *crew* ("every Monday, have the crew check new listings…") hands its goal
  to the crew each time.
- Everything is owner only, and can be switched off in Settings → Features (Crew).

## The idea

Stella is the manager of a small crew of simpler models. For a larger job she writes a plan, hands each step to a
worker with a role, and nothing moves on until that step passes a check. The workers run in the background; Stella
watches, re-plans when something unexpected turns up, and reports once at the end with every step's evidence.

Two examples it must handle:

- **Research and compare:** "find a used car with good fuel economy in my range". A scout gathers listings, another
  gathers official fuel figures, code does the arithmetic, a checker confirms every figure has a source, Stella
  writes the answer.
- **Make and ship:** "see what's popular on this site, design my own version, check it, put it on my network". A scout
  researches, a maker designs, a checker reviews, a publisher puts it somewhere you've allowed, after asking.

## Roles

Each role is a preset: which model, which tools, what it may change.

| Role | Does | Tools | May change |
|---|---|---|---|
| **Scout** | finds and reads | web search, read a page, project files, Stella's cameras/home state (read) | only the crew board |
| **Maker** | builds the thing | the design modes' tools: code, CAD, Blender, PCB, documents, pictures, schematics | only the crew board (its work folder) |
| **Checker** | reviews against the brief and a checklist | real checks first: compile, run tests, validate a CAD/PCB file, render a preview, re-open sources; then its own reading | nothing: pass or fail with notes |
| **Calculator** | arithmetic, tables, rankings | Python in the sandbox (no model) | only the crew board |
| **Publisher** | puts the result somewhere | only the destinations you listed: a Forgejo repo (a branch, never the default branch), a folder on the server, the phone *(0.55: no model at all; it copies the checked results. Nextcloud or a web folder work as a folder on the server)* | that destination, **after asking** |

Rules that hold for every role:

- Workers can't use any tool their role doesn't list. The tool gates (`TOOL_GATES`) enforce it, as for kids and guests.
- Only the Publisher writes outside the board, and it goes through the approval inbox (`APPROVAL_CHECKS`). You can
  trust one destination at a time ("always allow the shop's test folder"), never "everything".
- The Checker is never the same conversation as the Maker. Best: a different model. At least: a fresh context that
  sees only the brief, the checklist and the result, so it isn't grading its own reasoning.
- Every claim a Scout returns carries its source; the Checker throws out what has none.
- Arithmetic is code, never a model.
- Owner only to start a crew job (adults can if the owner allows; kids and guests can't).

## The plan

Stella writes the plan as data, so it can be shown, edited, approved and resumed:

```json
{"goal": "my own version of the most popular desk organiser, as a printable model",
 "budget": {"minutes": 90, "pages": 60, "rounds": 3},
 "steps": [
  {"id": "s1", "role": "scout", "brief": "the 5 most popular desk organisers on <site>, with what buyers like",
   "done_when": "5 items, each with a link and 3 reasons", "needs": []},
  {"id": "s2", "role": "maker", "mode": "cad", "brief": "an original organiser that keeps what buyers like",
   "done_when": "a STEP and STL file, printable without supports", "needs": ["s1"]},
  {"id": "s3", "role": "checker", "brief": "check s2 against the brief", "checks": ["cad_valid", "printable", "not_a_copy"],
   "needs": ["s2"]},
  {"id": "s4", "role": "publisher", "to": "forgejo:me/designs", "needs": ["s3"]}]}
```

- Steps run when everything in `needs` is done, so independent steps run side by side.
- A failed check sends the step back to its maker with the checker's notes, up to `rounds` times; after that Stella
  stops and asks you.
- The **budget** (time, pages read, searches, rounds) stops jobs that would never finish on their own. Stella reports
  what she has when it runs out.
- Big jobs (a publisher step, more than ~5 steps, or over 30 minutes) show you the plan first; small ones just start.

## The board

One folder per crew job (next to the projects' files), with a `job.json` (the plan, each step's state, timings) and
each step's output saved as a numbered version. The web chat and phone show it as a **Crew** panel: the steps, who's on
what, how far along, each step's result and check notes, a cancel button, and "send back" / "approve" buttons when
Stella asks. Long jobs notify the phone when they finish (the existing notify senders).

Crew jobs are background jobs (the scheduler's `ask` kind grows a `crew` kind), so they survive a restart, can be
scheduled ("every Monday, check what's new on…"), and can start from an event.

## Models and hardware

The crew uses whatever this install has. The setup and the health check detect it, rate it and recommend:

| Install | How the crew runs | Rating |
|---|---|---|
| One GPU (e.g. the T4 alone) | workers are parallel slots of the helper model (`llama-server --parallel`), or take turns with Stella through the GPU queue | works, slower |
| Two GPUs in one computer | Stella on one card, the crew model on the other | good |
| A second computer (e.g. the Mint PC's 2060 over Tailscale) | the crew runs there as a "crew host"; Stella stays on the T4 | good; also covers part of "Pairing computers" |
| No spare GPU, lots of RAM | the deep lane's model on the processor, overnight jobs | slow but fine for "by morning" |
| Phone only | no crew | says so |

The Checker prefers a different model from the Maker when there is one (for example the deep lane), otherwise a fresh
context of the same one. The GPU queue (`gpu_turn`) keeps the crew from starving Stella: chat always goes first.

## Checks that exist already (to reuse)

- Code: run the project's tests or a compile in the sandbox.
- CAD and PCB: the CAD tools' validity checks, KiCad's ERC/DRC.
- Firmware: the arduino-cli compile.
- Documents and pictures: render a preview, then look at it with the vision model.
- Facts: re-open each cited page and confirm the figure is there.
- "Not a copy": the checker compares the design with what the scout found and flags names, logos and near-identical
  shapes, so what's published really is yours.

## What it's not

- Not more intelligence: small models do the legwork, and Stella and the checks keep it honest.
- Not unattended publishing to the outside world: publishers only reach your own destinations, and ask first unless
  you've trusted that one destination.
- Not endless: every job has a budget.

## Pieces built (0.55)

1. A new hub part, `server/hub/6x_crew.py` (in the 60s, since 70_main stays last). It holds the plan schema,
   planner prompt, step runner, roles, board, budget and routes (`/crew`, `/crew/<id>`, cancel, approve, send back).
2. The crew model settings: helper slots, a second GPU, or a crew host URL, with detect/rate/recommend in the health
   check and Server settings.
3. Role tool gates and the publisher's approval check and trusted destinations.
4. The `crew` job kind in the scheduler.
5. The Crew panel: web chat and Android.
6. Tests with fake models: planning, parallel steps, a failing check going back, budget stops, publisher approval,
   a role trying a tool it doesn't have.
