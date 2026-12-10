# Hardware: robot arms and other devices

Since 0.45, anything that speaks the **StellAI device protocol** can be plugged into the StellAI server and used by
Stella. That can be a robot arm and its gripper, a switch, a sensor, a pump or a display. When a device connects it
says what it is and what it can do, so a home-made ESP32 arm and a commercial arm are driven the same way. It works
over **USB** (found on its own) or the **network** (added by address).

- [Build an arm with an ESP32 or an Arduino](#build-an-arm)
- [Use it](#use-it)
- [Safety](#safety)
- [On Proxmox](#on-proxmox)
- [A commercial arm](#a-commercial-arm)
- [Try it without hardware](#try-it-without-hardware)
- [Cameras](#cameras)
- [The protocol](#the-protocol)

## Build an arm

**You need:**

- an ESP32 dev board (USB and Wi-Fi), or an Arduino Uno, Nano or Mega (USB only);
- hobby servos: one per joint, plus one for the gripper;
- a **separate 5–6 V supply for the servos**, with enough current (about 1–2 A per servo under load);
- optionally, a PCA9685 16-channel servo board, which is neater with many servos;
- optionally, a big STOP button.

Never power servos from the board's 5 V pin: they pull too much current and reset the board mid-move. Connect the
servo supply's ground to the board's ground.

**Wiring:**

- Each servo's signal wire goes to a board pin (or a PCA9685 channel), as listed in the firmware's `JOINTS` table.
- Servo + and − go to the servo supply.
- The STOP button goes between a pin and GND.

**Firmware:**

1. Open `firmware/stellai-arm/stellai-arm.ino` in the Arduino IDE.
2. In Library Manager, install **ArduinoJson** (version 7). Also install **ESP32Servo** for an ESP32, or **Adafruit
   PWM Servo Driver Library** with a PCA9685.
3. Edit the top of the file:
   - `ARM_NAME`;
   - the `JOINTS` table: pin, limits in degrees, home, top speed, which servo angle is the joint's 0°, and whether
     the servo turns the other way;
   - the gripper's open and closed angles;
   - `USE_PCA9685`;
   - the STOP button pin;
   - Wi-Fi, if you want it.
4. **Start with small limits.** Check each joint moves the right way and doesn't hit anything, then widen them.
5. Upload.

## Use it

- **USB:** plug it into the StellAI server. Within a few seconds it shows up in **Settings → Hardware** (web chat),
  and Stella gets a notification. If it doesn't, press **Scan USB**.
- **Wi-Fi:** the board prints its address on the USB serial monitor (for example `192.168.1.60:7777`). Enter it in
  **Settings → Hardware → Add by address**.
- In **Settings → Hardware** you can:
  - move each joint with its slider;
  - open and close the gripper;
  - send it home;
  - **narrow the limits** further than the firmware's;
  - save the current position as a **pose** ("pickup", "drop", "wave");
  - set the **speed cap**.
- **Ask Stella:**
  - "lift the arm a bit"
  - "turn the base 30 degrees left"
  - "close the gripper"
  - "go to the pickup pose"
  - "save this as hand-off"
  - "what can the arm do?"

  She sees the joints, the limits and the poses, and moves in small steps.
- Other devices declare their own **actions** and **sensors** in their hello, and Stella uses them through the
  `device` tool: "turn on the pump for 5 seconds", "what does the soil sensor say?".

## Safety

Stella moves devices on her own, but only **within limits**:

- **Joint limits.** The firmware's limits can be narrowed in Settings → Hardware, never widened. A move past a
  limit is kept to the limit, and she's told.
- **Speed cap.** By default she moves at most at 50 % of each joint's top speed. Change it in Settings → Hardware.
- **Emergency stop.** It is on every screen while hardware is connected:
  - the red **STOP** button in the web chat and on the avatar screens;
  - phone **Settings → Hardware**;
  - the Windows tray's **STOP all hardware**;
  - the board's own STOP button.

  It stops every device at once and keeps them stopped. **Only a person can release it**, never Stella. Phones and
  screens tied to a kid or a guest can press STOP too.
- **Watchdog.** The server pings each device every second. The firmware stops on its own if it hears nothing for
  3 seconds while moving, for example if the server crashed or Wi-Fi dropped.
- **Who can use it.** Kids and guests can't use devices. After outside content enters a chat (a web page, an email,
  an MCP tool), moving anything needs your OK, like any other action that changes things.
- Hobby servos don't report where they are. The firmware tracks where it sent them, so a joint that's blocked or
  overloaded isn't noticed. Keep the arm's strength and reach small enough that it can't hurt anyone.

## On Proxmox

StellAI runs in a container, so the host has to share the USB port with it:

1. Plug the arm into the server.
2. Run the Proxmox script again on the host. It shares every `/dev/ttyUSB*` and `/dev/ttyACM*` it finds with
   Stella's container and keeps everything else as it was.
3. Restart the container.

A board plugged in later needs the same steps.

A Wi-Fi arm needs none of this: just add it by address.

## A commercial arm

Commercial arms talk to their own SDK. A small **bridge** program, run on any computer next to the arm, turns that
into the StellAI protocol. Then add `that-computer:7777` in Settings → Hardware, and the arm gets the same limits, speed
cap, poses, emergency stop and teach mode as any other.

| Arm | Bridge | Needs |
|---|---|---|
| **LeRobot SO-100 / SO-101** | `tools/stellai_lerobot_bridge.py --port /dev/ttyACM0 --id my_arm` | `pip install "lerobot[feetech]"`, calibrated with LeRobot first |
| **Elephant Robotics myCobot 280 / 320** (also mechArm; myPalletizer with `--joints 4`) | `tools/stellai_mycobot_bridge.py --port /dev/ttyUSB0 [--model 320]` | `pip install pymycobot` |
| **UFACTORY xArm 5 / 6 / 7, Lite 6** | `tools/stellai_xarm_bridge.py --ip 192.168.1.185 --model lite6` | `pip install xarm-python-sdk`; the control box on the network |
| **Anything with ROS 2** (MoveIt or a joint trajectory controller) | `tools/stellai_ros2_bridge.py` | a sourced ROS 2 install |
| Anything else | copy `tools/stellai_device_sim.py` and replace the four methods marked `BRIDGE` | the arm's SDK |

The xArm and Lite 6 are strong, fast arms: keep the speed cap low while you try things, and add a safety sensor for
the space around them.

## Picking things up by sight

Since 0.53, an arm can use two cameras: one **above the desk** finds things, one **on the gripper** lines up the grab
and checks it's holding it. "Pick up the red screwdriver", "put it in the blue box", "is the multimeter on the desk?".

| Camera | What to use |
|---|---|
| Above the desk | any of Stella's cameras that sees the whole area: a StellAI camera on a shelf or a clamp, a webcam screen, a Home camera |
| On the gripper (optional, recommended) | a **Seeed XIAO ESP32-S3 Sense** with `firmware/stellai-cam` (21 × 17 mm, fits on most grippers); an ESP32-CAM if there's room |

Without a gripper camera she grabs where the taught spots say, which is usually close but not exact. With one, she
nudges the arm until the thing is in the middle of the gripper's picture first, and afterwards checks she's holding it
(and says so plainly if she isn't).

**Teach it once** (Settings → Hardware → the arm → **Teach the camera**):

1. Choose the camera above the desk and the one on the gripper. Turn them on first under Cameras.
2. Move the arm with the sliders until the gripper is just above the desk, and click where the gripper is in the
   picture. Do that for 4 to 9 spots spread over the area it should reach (a 3 × 3 grid is ideal).
3. From the last spot, lower the arm until the gripper touches the desk, and press **Save down**.
4. "Joint that reaches forward" is the joint that moves the gripper away from the base (usually the shoulder).

Click a dot to remove that spot; **Start over** clears them (the cameras stay chosen). Move the camera above the
desk, and you'll need to teach it again. The health check says when the teaching is thin or a camera is off.

How it works: the camera above finds the thing (the vision model answers with a place in the picture); the taught
spots around that place are blended into where the arm should hover; the gripper camera then measures how the picture
moves when the arm turns, and corrects in a few small steps. Between pictures a quick tracker (numpy and Pillow on the
server) follows the thing, so only the first look needs the vision model. Everything goes through the arm's limits,
the speed cap, the emergency stop and the safety sensors, as always. Things far outside the taught area are refused
rather than guessed.

## Try it without hardware

```
python3 tools/stellai_device_sim.py
```

This starts a pretend four-joint arm with a gripper on port 7777. Add `127.0.0.1:7777` in Settings → Hardware and
ask Stella to move it.

## Cameras

Since 0.52 a camera is a device too: Stella can look through it, turn it (with pan/tilt servos), and hear its motion
sensor. Build one with `firmware/stellai-cam/stellai-cam.ino`, or ask Stella ("start a camera sketch"; her firmware
tool's `new_camera`).

| Part | Notes |
|---|---|
| **AI-Thinker ESP32-CAM** (~$8) or **Seeed XIAO ESP32-S3 Sense** | the IR version of the ESP32-CAM sees in the dark with an IR light |
| Pan/tilt (optional) | two SG90 or MG90S servos on a pan/tilt bracket |
| Motion sensor (optional) | an HC-SR501 or AM312 PIR module |
| IR light (optional) | an IR LED board, through a transistor |

1. Open the sketch, pick the board at the top, fill in the Wi-Fi name and password, the camera's name, and the pins of
   whatever you fitted (`-1` for none).
2. Flash it: board `esp32-cam` or `xiao-s3` (Stella can flash it for you; it asks first). The ESP32-CAM has no USB of its
   own: use its USB adapter board (ESP32-CAM-MB) or a USB-serial adapter.
3. The serial monitor prints its address. Add it in Settings → Hardware → Add by address.
4. **Turn it on** under Cameras in Settings → Hardware, and give it a room. Until then Stella can't look through it.

What it does: a picture only when the StellAI server asks for one (the little LED is on while it's taken), never a web
page or a video stream. Pan and tilt move within the limits at the top of the sketch, at a capped speed, stop on the
emergency stop and stop by themselves when the server goes quiet. The motion sensor sends `motion` events (at most one
every 5 seconds), which event jobs can use. See [docs/vision.md](vision.md).

Try it without one: `python3 tools/stellai_camera_sim.py` is a pretend camera with pan/tilt and a motion sensor (port
7778; `--motion-every 30` makes it see motion every 30 seconds; `--picture photo.jpg` sends your own picture).

## The protocol

Version 1. Each message is one JSON object per line, in both directions. Over USB the speed is 115200 baud; over
the network it's a TCP connection (port 7777 by default; the server connects to the device).

### The device introduces itself

The device sends its hello when it boots and whenever it's asked:

```json
{"hello": {"protocol": 1, "id": "arm-a1b2c3", "name": "Desk arm", "kind": "arm", "firmware": "stellai-arm 1.0",
  "joints": [{"name": "base", "min": -90, "max": 90, "home": 0, "max_speed": 90, "unit": "deg"}],
  "gripper": {"min": 0, "max": 100, "unit": "%", "open": 100, "closed": 0},
  "poses": {"rest": {"base": 0}},
  "actions": [{"name": "pump", "description": "run the pump", "params": {"seconds": "number"}}],
  "sensors": [{"name": "soil", "unit": "%"}]}}
```

- `kind` is one of `arm`, `gripper`, `switch`, `sensor`, `display`, `motor`, `camera` or `other`.
- A camera adds `"camera": {"width": 800, "height": 600, "night": false, "motion": true}`; its pan/tilt are joints named
  `pan` and `tilt`.
- `joints`, `gripper`, `poses`, `actions` and `sensors` are all optional.
- `id` should stay the same across restarts (the ESP32 firmware uses its MAC address).

### The server sends commands

Each command has an `id`, which the device copies into its answer:

| Command | Meaning | Answer |
|---|---|---|
| `{"id":1,"cmd":"hello"}` | who are you? | `{"id":1,"ok":true,"hello":{…}}` |
| `{"id":2,"cmd":"state"}` | where are you? | `{"id":2,"ok":true,"state":{"joints":{…},"gripper":40,"moving":false,"stopped":false,"sensors":{…}}}` |
| `{"id":3,"cmd":"move","joints":{"base":30},"speed":50}` | go there (speed: % of top speed) | `{"id":3,"ok":true}`, then `{"event":"done","id":3}` on arrival |
| `{"id":4,"cmd":"grip","value":0}` | set the gripper | `{"id":4,"ok":true}`, then `done` |
| `{"id":5,"cmd":"home"}` | go home | `ok`, then `done` |
| `{"id":6,"cmd":"action","name":"pump","params":{"seconds":5}}` | run one of its actions | `{"id":6,"ok":true,…}` |
| `{"cmd":"stop"}` | stop now and stay stopped | (answer optional) |
| `{"cmd":"release"}` | the stop is released | (answer optional) |
| `{"cmd":"ping"}` | heartbeat, every second | none |
| `{"id":7,"cmd":"snapshot"}` | a camera: one picture | `{"id":7,"ok":true,"width":800,"height":600,"jpeg":"<base64>"}` |

A refusal looks like `{"id":3,"ok":false,"error":"stopped"}`.

### The device can also send, at any time

- `{"event":"stopped","why":"button"}`
- `{"event":"log","text":"…"}`
- `{"event":"state","state":{…}}`
- `{"event":"motion"}` (also `person`, `button`, `sound`): something it noticed. The server turns it into an event that
  event jobs can wait for.

### Rules for a device

- Clamp every move to its own limits.
- Stop when it hears nothing for about 3 seconds while moving.
- Refuse moves while stopped, until it receives `release`.
