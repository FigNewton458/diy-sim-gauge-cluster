# Demo player: game footage with the cluster in step

For showing the cluster without the game: a laptop plays a recorded FH6 drive full screen,
and the needles, LED ring and OLED follow it exactly as they did live. It's also the
quickest whole-cluster check after assembly work, because every clip runs the same way
every time.

How it works: each clip is a telemetry recording plus the screen video of the same drive.
The browser plays the video and tells the app where it is many times a second. The app
sends the Pico the telemetry for that moment. Pausing, skipping and looping all stay in
step, because the video is the only clock.

There are two halves: **recording clips** (gaming PC, once) and **playing them** (any PC, e.g.
the laptop).

---

## Part 1: record clips on the gaming PC

### One-time OBS setup

1. Install **OBS Studio** from [obsproject.com](https://obsproject.com/) (free).
2. On first launch, the auto-configuration wizard can pick "Optimize for recording". Then check these settings:
   - **Settings > Output > Recording**
     - *Recording Format*: **Hybrid MP4** (OBS 30.2 or newer). If that isn't offered, pick **MKV** and also tick **Settings > Advanced > Recording > Automatically remux to MP4**.
     - *Video Encoder*: an **H.264** one (on the NVIDIA card: "NVIDIA NVENC H.264"). **Not HEVC or AV1**: browsers on many laptops can't play those.
   - **Settings > Video**: Base (Canvas) Resolution = your monitor's resolution. **Output (Scaled) Resolution must have the same shape** as the canvas, or the video comes out stretched: 1920x1080 for a 16:9 monitor, **2560x1080 for a 3440x1440 ultrawide**. FPS 60. An ultrawide clip plays letterboxed (black bars above and below) on a 16:9 laptop, with the whole picture visible. Don't crop the sides to 16:9: on an ultrawide, the game's speedo and tach sit near the edges.
   - **Settings > Audio**: Desktop Audio on, so the engine sound is recorded.
3. In the **Sources** box, click **+ > Game Capture**, then choose "Capture specific window" and pick Forza Horizon 6. Display Capture also works.
4. **Tools > WebSocket Server Settings**: tick **Enable WebSocket server**, leave the port at **4455**, click **Show Connect Info** and copy the **Server Password**.
5. In the repo, create `config\obs_local.json` with that password (this file is git-ignored):
   ```json
   {"password": "paste-it-here"}
   ```

### Recording a clip

1. Start FH6 (Data Out on, as for `run.bat`) and **open OBS**. You don't press record in OBS: the app does it.
2. Double-click **`record_clip.bat`** and type a name, e.g. `f355 legend island`.
3. Wait for `OBS: recording.` in the window, then drive. The cluster and the phone pages run as usual, so you can watch them.
4. Press **Ctrl+C** in the window. It stops OBS, then copies the video. With MKV it first waits for the remux, which can take a minute for a long clip. Wait for `The clip is ready for demo.bat.`

The clip is now three files in the `demo\` folder: `<name>.fh6rec` (telemetry), `<name>.mp4`
(video) and `<name>.json` (the sync). OBS keeps its own copy in its usual folder; delete
that whenever you like.

**Tips**
- 3 to 5 clips of 1 to 3 minutes each, in **different cars**: the logo, the red zone and the shift points all change per car, which is the interesting part to show.
- Leave the **game's own speedo and tach on screen**. They are how you (and anyone watching) check the needles.
- Menus and loading screens send no telemetry, so the cluster shows NO SIGNAL there, just as it does live.
- Disk space: about 150 MB a minute at 1080p60.

### If you recorded without OBS sync

Any H.264 MP4 works. Put it in `demo\` with the same name as its `.fh6rec`, and line it up
by eye with `[` and `]` on the player (below). Without a `.json` the app assumes the video
and the telemetry start together.

---

## Part 2: play clips (the laptop)

### One-time laptop setup

1. **Get the code.** Either install Git and `git clone <repo url>`, or, on the GitHub page, use **Code > Download ZIP** and unzip it somewhere like `Documents\sim-gauge-cluster`. With Git, `git pull` updates it later; with the ZIP, download it again.
2. Double-click **`setup.bat`**. It installs Python if it's missing, plus the app's packages.
3. Copy the **`demo` folder** from the gaming PC (USB stick, OneDrive...) into the repo folder on the laptop, replacing the empty one. Copy all three files of each clip.
4. Use **Chrome or Edge**. The player opens in the default browser.

### Running the demo

1. Plug the cluster into the laptop by USB. The Pico homes its needles and runs the boot animation.
2. Double-click **`demo.bat`**. The player opens in the browser. The top-right corner should say `Pico: COM…` in green.
3. Click, or press **Space**, to start. Press **F** for full screen.

| Key | |
|---|---|
| Space | play / pause (the needles hold while paused) |
| ← → | back / forward 5 s |
| N / P | next / previous clip (also the menu bottom left) |
| L | at the end of a clip: play the next one (default, loops the playlist) / loop this clip / stop |
| [ ] | needles later / earlier by 0.02 s (with Shift: 0.1 s); saved per clip |
| G | small on-screen gauges (the phone view) over the video |
| M | mute |
| H | key help |

Clips without a video (everything in `pc\recordings\`, marked "no video") play with the
on-screen gauges filling the screen instead of footage.

### Setting the sync (once per clip)

OBS's timing gets each clip within a frame or two. To fine-tune, find a **sharp gear change**
and watch the game's tach against the real one:

- needle moves **after** the game's → press `]` (needles earlier)
- needle moves **before** → press `[`

It starts with the needles 0.05 s ahead, because the needles' smoothing makes them trail
slightly; the LEDs and OLED don't lag. Each press saves to the clip's `.json`. Copy that
file back to the gaming PC only if you care to keep the two in step.

### Checklist after assembly work

Play one clip start to finish and watch for:

- [ ] Both needles follow the game's speedo and tach, and come back to zero at NO SIGNAL
- [ ] After several minutes, the needles still read zero at a stop (no lost steps)
- [ ] The ring's dim zones change with each car, and its bright arc follows the rpm
- [ ] The shift LEDs: red on upshifts, blue when braking into a corner
- [ ] The OLED: gear, mph, shift arrow and numbers, the car's logo after a car change
- [ ] Pause holds everything; skipping is clean

### Troubleshooting

| What you see | Fix |
|---|---|
| "this video won't play here" | It's HEVC or AV1, or not an MP4. Re-record with H.264 (Part 1, step 2). |
| `Pico: not found` | Check the USB cable (it must be a data cable), or close anything else using the port (a serial monitor, another `run.bat`). |
| `Pico: not in use` | The page was opened without `demo.bat`. Start `demo.bat`. |
| `app not running` | The `demo.bat` window was closed. Start it again and reload the page. |
| A clip says "(can't read)" | The `.fh6rec` is damaged. A clip cut off at the end still plays up to the cut. |
| Needles drift off zero over time | Lost steps. Unplug and replug the cluster to re-home, and tell the agent (step rate, `config/gauge.json`). |
| Windows Firewall asks about Python | Either answer works: the player only uses this PC (localhost). Allowing private networks lets a phone open the gauge pages too. |
| `record_clip.bat`: "can't reach OBS" | OBS isn't open, or its WebSocket server is off (Part 1, step 4). |
| `record_clip.bat`: "wrong password?" | Copy the password from OBS again into `config\obs_local.json`. |
| `record_clip.bat`: "already recording" | Stop the recording in OBS first, so the video starts with the telemetry. |

### For agents

- `pc/demo.py` (clips, the video clock, `DemoSource`), `pc/web/demo.html` (player),
  `pc/obs_sync.py` (OBS WebSocket v5 client and the sidecar), `pc/web_output.py` (`/demo/*` routes
  and the page's `clock`/`nudge` messages). Tests: `pc/tests/test_demo.py`, `test_obs_sync.py`.
- The sidecar's sign convention: `recording t = video t - video_offset_s + nudge_s`.
- In demo mode the shift learner learns each clip once when it loads, then playback runs with
  `learn=False`, so pausing and rewinding don't distort the gear maps.
- Measured on the dev PC (2026-12-21): telemetry reaches the outputs within ~10 ms of the
  video frame (synthetic clip with the recording's values drawn into the video). Not yet
  measured: OBS's real capture offset and the needles on hardware.
