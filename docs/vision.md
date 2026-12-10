# Seeing

Stella sees in snapshots: one picture, read by the vision model, when you ask or when something happens. She doesn't
watch video (a Tesla T4 can't do that and talk too) and nothing is recorded; the pictures she takes are kept like the
doorbell snapshots, for as long as Settings → Keep records says.

## Her cameras

| Camera | Set up in | Notes |
|---|---|---|
| Home Assistant cameras, Frigate cameras, any snapshot address | Settings → Home → Cameras | as before |
| **StellAI cameras** (ESP32-CAM, XIAO ESP32-S3 Sense, or the simulator) | Settings → Hardware → Cameras | can turn (pan/tilt), can have a motion sensor; [build one](devices.md#cameras) |
| **A screen's own camera** (a laptop's webcam, a tablet, the CM5's camera) | on that screen: Settings → "Let Stella look through this screen's camera" | avatar screens only |

Every StellAI camera and every screen is **off until you turn it on for it**. Only the owner can ask her to look.

## Asking her to look

- "What's this?", "What am I holding?", "Look at me": the camera of the screen you're talking to (or another camera in
  that room). A sign, "Stella is looking", shows on the screen while the picture is taken; the camera is switched off
  again straight away.
- "Is anyone in the workshop?", "Look at the driveway", "Can you see the printer?": any camera by name or room.
- "Turn the workshop camera left", "look at the door": cameras that turn go left, right, up, down, back to center, or to
  a pose they know, within their limits, and never while the emergency stop is on.

## Watching

A camera that notices something is an **event**: a StellAI camera's motion sensor, and everything Frigate detects
(person, car, dog, cat…). Event jobs (Settings → Background jobs, or just ask) can wait for one, and can **look first**:
she takes a picture, checks for what you described, and only goes on if it's there.

- "When the workshop camera sees motion while I'm away, look for a person and tell me." (a message with the picture,
  also on Signal or Matrix if you set that up)
- "If anyone's on the driveway after 11 pm, turn the porch light on." (an action, no AI in between)
- "Every 10 minutes, look at the printer camera, and pause the print if it came loose."

Each event job runs at most once a minute, and only within its time window, if it has one.

## The seeing arm

A robot arm can have two cameras of its own: one above the desk that finds things, one on the gripper that lines up
the grab. "Pick up the red screwdriver and put it in the blue box." Setting it up is in
[docs/devices.md](devices.md#picking-things-up-by-sight).

## Frigate

[Frigate](https://frigate.video) is a free security-camera system for your own server: it records your cameras and runs
a small detector on the video all the time. Add its cameras in Settings → Home → Cameras (source Frigate, its address,
and the camera's name in Frigate). Then Stella can look through them, describes people at the door (as before), and
everything Frigate detects becomes an event for your jobs. Your ESP32 cameras can feed Frigate too, but StellAI cameras
work without it.
