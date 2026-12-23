# Sim Gauge Cluster

I built a physical analog gauge cluster for my desk. It has two real needles (speed and rpm), an LED ring that shows each car's redline and flashes when it's time to shift, and a small screen with the gear, speed and shift points. It plugs into a Windows PC over USB and follows live **Forza Horizon 6** telemetry. There's also a browser version of the gauges for a phone, which needs no hardware.

This is a personal project. I've built one, it was my first time soldering, and it works. I designed and built the hardware; the code was written with Claude Code. I'm not selling it; I'm sharing everything so you can build your own. I have no affiliation with Forza, Xbox, or any car maker. Here is a hastily shot and edited video of it working https://www.youtube.com/watch?v=s1suh3p8wpw

## Build your own

1. **Try it with no hardware.** Do the Setup below, then run `run.bat --mock --web`. To see the finished front animated without installing anything, download the repo and open `samples\cluster_demo.html`.
2. **Buy the parts.** My list is in [docs/shopping_list.md](docs/shopping_list.md). The core is a Raspberry Pi Pico 2, two X27.168 gauge motors, two TB6612FNG driver boards, a 24-LED WS2812B ring and a 1.3" SH1106 OLED.
3. **Flash the Pico:** [firmware/README.md](firmware/README.md).
4. **Wire it and test one part at a time.** I followed [docs/wiring.md](docs/wiring.md), which has a multimeter check before each power-up; the diagrams are in `docs/wiring_diagrams.html`. Never connect a motor straight to a Pico pin.
5. **Print the enclosure.** The STEP files are in `cad/out/`. I printed everything in ABS with a 0.2 mm nozzle and scaled it to 99.46% in X and Y in the slicer, because my ABS shrank 0.54%. Yours may differ, so measure it first. The two-colour faceplate is a separate download, `faceplate_bold.step`, on the [releases page](../../releases/latest). Open it as one object with two parts and give each part its own filament; it's already front down. My dimensions and the reasons behind them are in [docs/enclosure.md](docs/enclosure.md). If you want to change the faceplate, `cad/face.py` rebuilds it (packages in `cad/requirements.txt`).
6. **Turn on telemetry in FH6:** Settings > HUD and Gameplay > Data Out = On, IP `127.0.0.1`, port `5610`. Then double-click `run.bat`.

**One thing I'd change:** the LED ring's wires have to pass through the ring retainer. It made assembly awkward, and it knocked one of my connectors loose. Check that the ring still lights up before you close the box.

**When you see "the owner"** in the comments and documents, that's me.

**Car logos:** my screen shows the current car's maker, but I left the logo art out because it isn't mine to share. Until you add some, that part of the screen stays empty. [docs/add_logos.md](docs/add_logos.md) shows how I made mine, with the tools and where I found each image.

## Setup (Windows 11, each PC once)

1. Get the code: `git clone <repo url>`. Later, run `git pull` to update.
2. Double-click `setup.bat`. It installs Python if it's missing, creates `.venv`, and installs dependencies. Re-run it after a `git pull` that changes `pc/requirements.txt`.

## Running

```
run.bat --mock --print                                        # synthetic 0-200 mph drive, no game needed
run.bat --replay pc\recordings\synthetic_0-200.fh6rec --print   # replay a recording (add --loop, --replay-speed 2)
run.bat --print                                               # live FH6 (Data Out -> 127.0.0.1:5610)
run.bat --print --raw                                         # also show raw gear byte (first live session)
run.bat --print --record pc\recordings\my_drive.fh6rec         # save a drive for replay later
run.bat --help                                                # all options
```

Press Ctrl+C to stop.

### Browser / phone gauges

```
run.bat --mock --web        # then open the printed URL on your phone (same Wi-Fi) or http://localhost:8765/
run.bat --web               # live FH6 (add --print for the console readout too)
```

- If the phone can't connect, allow Python on **Private** networks when Windows Firewall asks (or run the `netsh` command the app prints).
- **Review samples on the phone:** while `run.bat --mock --web` is running, open the `samples:` URL it prints (e.g. `http://192.168.1.50:8765/samples/`) and tap a file.
- Tune the feel by editing `config/gauge.json` and reloading the page; there's no restart needed.
- `samples\gauge_demo.html` runs the same view with a built-in simulated drive, with no app at all. Rebuild it after changing `pc/web/` or the config: `.venv\Scripts\python.exe tools\build_demo.py`.
- **Gear map:** `http://<PC address>:8765/map.html` (the app prints the URL) shows the learned gear lines for the current car, a live dot, and where the learner wants you. No game handy: `run.bat --replay pc\recordings\sample_downshift_2026-11-01.fh6rec --loop --web`. Tap the car name at the bottom to set or correct it. Details: `docs/gauge_model.md` §3h.
- `samples\gear_map_demo.html` runs the gear map page with no app at all, playing the committed recordings through the real learner. Rebuild it after changing `pc/web/map.*` or `pc/shift_point.py`: `.venv\Scripts\python.exe tools\build_gear_map_sample.py`.
- `http://localhost:8765/selftest.html` checks the browser gauge math against the shared test vectors.

### Pico (USB serial)

**Everyday use: double-click `run.bat`** in the repo folder. With no arguments it runs `--serial --web` (FH6 → Pico and the phone pages) and keeps its window open if it stops, so an error stays readable.

```
run.bat --serial --print                  # live FH6 -> Pico (found by USB vendor ID 0x2E8A)
run.bat --replay pc\recordings\sample_2026-11-01.fh6rec --serial --web   # replay -> Pico and phone together
run.bat --mock --serial --serial-port COM5 --verbose   # pick the port; echo every # line from the Pico
.venv\Scripts\python.exe tools\serial_monitor.py      # talk to the Pico by hand (see the file header)
```

- The app waits for the Pico if it isn't plugged in yet, and reconnects if it's unplugged.
- Only one program can open the port: close `serial_monitor.py` before `run.bat --serial`.
- No frames are sent while FH6 says the race is off (menus, pause), so the Pico shows NO SIGNAL after 1 s.

### Demo player (laptop, no game)

**Double-click `demo.bat`**: recorded FH6 footage plays in the browser and the cluster follows it. Clips are recorded on the gaming PC with `record_clip.bat` (FH6 telemetry plus an OBS screen recording, in step). Setup, keys and troubleshooting: [docs/demo.md](docs/demo.md).

## Layout

| Path | What |
|---|---|
| `config/gauge.json` | Single source for gauge constants (sweep angles, lag, red zone, ports). Shared by PC app, browser view, and firmware. |
| `pc/` | Python companion app |
| `firmware/` | Pico firmware (PlatformIO) |
| `docs/` | Protocol, wiring, FH6 packet layout, enclosure |
| `samples/` | Demos and previews (open the HTML files in a browser) |
| `tools/` | Generators and dev helpers |

## Serial protocol

See [docs/protocol.md](docs/protocol.md).

## License

- **Code and documentation:** [MIT](LICENSE).
- **Enclosure design** (everything in `cad/`, and the dial artwork in `samples/faceplate/`): [CC BY-NC 4.0](cad/LICENSE.md). You're welcome to print it, change it and share it with credit, but not commercially.
- **Car names** (`config/car_names_fh6.json`) are from [HDR's list](https://gist.github.com/HDR/0659d1717bc61504bf83750628963f4f), under its own [MIT license](config/car_names_LICENSE.txt).
- **Fonts** in `tools/faceplate_fonts/` keep their own SIL Open Font License, included beside them.
