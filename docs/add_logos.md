# Adding car logos to the screen

The left side of my cluster's screen shows the logo of the car you're driving. The logos belong to the car makers, so I haven't included mine. This is how I made them, with the same tools, so you can make your own set.

Everything else is already in place: the app knows which maker each FH6 car belongs to and sends the logo when you change cars. You only add image files. You don't need to reflash the Pico.

Please keep the logos on your own PC. If you fork this repo, don't commit them.

## How it works

- Each logo is one file, `config/logos/<name>.pbm`: black and white only, at most **44 x 44 pixels**. A `1` is a lit pixel.
- The app looks up the car's name in `config/car_names_fh6.json`, then its maker in `pc/car_makes.py`. That gives the file name, such as `ferrari` or `aston_martin`.
- `fh6.pbm` is special. It's shown for every car that has no logo of its own. I traced mine from an image of the game's logo.
- With no file at all, that part of the screen stays empty. In 10th gear the logo is hidden, because the number needs the room.

A file is plain text, so you can open one in Notepad. This is a complete 8 x 5 arrow:

```
P1
8 5
00001000
00001100
11111110
00001100
00001000
```

## Your first logo

Run these in PowerShell from the repo folder, after `setup.bat`.

**1. Install the tracing packages** (once):

```powershell
.venv\Scripts\python.exe -m pip install -r tools\requirements-logos.txt
```

**2. Find the file name.** Look up the maker in the `_MAKES` list in `pc/car_makes.py`. The part in lower case is the name to use: `"Alfa Romeo": "alfa_romeo"` means `alfa_romeo`.

**3. Get a source image.** Make a folder called `logo-work` in the repo (git ignores it) and save the image there. Flat, single-colour art with a transparent background works best, at 600 pixels or more across. [Where I found mine](#where-i-found-each-one) is below.

**4. Trace it at several settings:**

```powershell
.venv\Scripts\python.exe tools\logo_trace.py logo-work\ferrari.png ferrari --out logo-work
```

Open `logo-work\ferrari_variants.png`. It shows the logo at four thresholds, from thin (`t0.6`) to heavy (`t0.3`).

If it doesn't look right, add one or more of these and run it again:

| Option | Use it when |
|---|---|
| `--dark-on-white` | The image has a white background instead of a transparent one. If you get a solid block, this is why. |
| `--top` | There's a name under the emblem and you only want the emblem. |
| `--fill` | You want a solid silhouette, or thin gaps inside the logo turn to noise. |

**5. Save the one you like,** with the same options as before:

```powershell
.venv\Scripts\python.exe tools\logo_trace.py logo-work\ferrari.png ferrari --out logo-work --write 0.4
```

**6. See it on the screen, without the hardware:**

```powershell
.venv\Scripts\python.exe tools\logo_review.py
```

A page opens with every logo on the real screen layout, enlarged and at about real size. You can approve each one or write yourself a note; these are saved in `config/logos/review_feedback.json`. Click **Done** to stop it.

**7. See it on the cluster.** Restart the app. It prints `OLED logos: 1 loaded`, then `# logo 44x44 ok` (with your logo's size) when the Pico gets it. You don't need the game: this recording includes a Ferrari, an Autozam and a Hennessey.

```powershell
.\run.bat --replay pc\recordings\sample_2026-11-01.fh6rec --serial
```

## What I learned

1. **Trace real artwork.** My first five were drawn from memory, and I threw out four of them.
2. **Never stretch it.** A wide logo just ends up short. Aston Martin is 44 x 10, and it looks far better than a stretched one. The tool keeps the proportions for you.
3. **Get the overall shape right and let the fine detail go.** At this size the outline is what you recognise.
4. **Look at it at real size.** The whole logo is about 11 mm across.
5. **Fix single pixels by hand.** A small edit in Notepad often beats another trace. Keep every row the same length.
6. **Lettering under about 8 pixels tall won't trace.** Leave the name off, or stamp it with the tool's built-in 5-pixel letters (`text()`).

## Harder logos

Some badges need more than one threshold. For those, write a short script that uses the functions in `tools/logo_trace.py`. This one keeps the light parts of a dark badge and draws a thin outline around it. Save it as `logo-work\badge.py`:

```python
import sys
sys.path.insert(0, "tools")
from logo_trace import *

a = load("logo-work/subaru.png")
badge = a[..., 3] > 128                # everything that isn't transparent
light = badge & (lum(a) > 150)         # only the light parts: try 100 to 200
badge, light = trim(badge, light)
w, h = size(badge)
_, edge = outline(badge, w, h)
art = clean((coverage(light, w, h) >= 0.45) | edge)
sheet({"badge": art}, Path("logo-work/subaru_badge.png"))
write_pbm("subaru", art)
```

```powershell
.venv\Scripts\python.exe logo-work\badge.py
```

What worked for each kind of logo:

| Kind of logo | What to do | I used it for |
|---|---|---|
| Flat, one colour | The basic steps above, threshold 0.4 to 0.5, `--top` if there's a name | Nissan, Toyota, Honda, Mazda, Mitsubishi, VW, Mercedes, Renault, Jeep, Mini, Cadillac, Acura, Maserati, Lexus, Hyundai, Rivian, Hennessey |
| Solid silhouette | Threshold 0.4 to 0.6. Add `--fill` if it has highlights inside or is only an outline | With `--fill`: Ferrari, Chevrolet, Dodge. Without: Jaguar, Mustang |
| Light parts on a dark badge | The script above | BMW, Subaru, Ford; Viper without the outline |
| Shaded, 3D-looking | Crop to the figure, drop the shield, keep pixels brighter than about 120, add a thin edge | Lamborghini |
| Crest with quarters | A separate threshold for each area: high (0.72) for the bars so the gaps survive, low (0.2) for thin lines | Porsche |
| Colours that touch | Shrink each colour slightly at full size (`ni.binary_erosion`) before combining them, or they merge | BMW M |
| One colour that matters | Make the mask from that colour alone | Lotus (yellow), GR (white letters), GMC (red) |
| Light figure on a dark disc | Try the figure lit, then the disc lit, and compare | Holden |
| Thin line art | Keep the traced outline and cut the inner gaps by hand | Aston Martin |
| Simple geometry | Measure the source and draw it exactly | Audi's four rings |
| Emblem with a tiny name | Trace the emblem, stamp the name with `text()` or leave it off | Lancia, Pagani, Noble |

A few of mine also needed hand edits: the B in BMW is placed pixel by pixel, the BMW M stripes are three slanted bars 5 pixels wide with 1-pixel gaps, and Alfa Romeo is drawn rather than traced.

## Where I found each one

On Wikipedia, search for `File:` and the name below. The file's page has a PNG download under the picture; pick the largest size. Current logos change, so some of these may have moved.

| Logo | File name to save | Wikipedia file |
|---|---|---|
| AMG | `amg` | AMG logo.svg (letters only, no stripes) |
| Aston Martin | `aston_martin` | Aston Martin Lagonda brand logo.svg |
| Audi | `audi` | Audi Logo.svg |
| BMW | `bmw` | BMW.svg |
| BMW M | `bmw_m` | BMW M logo.svg |
| Chevrolet | `chevrolet` | Chevrolet simple logo.svg |
| Corvette | `corvette` | Logo Corvette -Transparency.png |
| Dodge | `dodge` | Dodge 2022 logo.svg (the emblem at its right end) |
| Ferrari | `ferrari` | Prancing horse.svg |
| Ford | `ford` | Ford logo flat.svg |
| Honda | `honda` | Honda.svg (Honda Logo.svg is the motorcycle wing) |
| Lamborghini | `lamborghini` | Lamborghini Logo.svg |
| Mazda | `mazda` | Mazda logo 2024 (vertical).svg |
| McLaren | `mclaren` | McLaren logo (2026).svg |
| Mercedes-Benz | `mercedes` | Mercedes-Logo.svg |
| Mitsubishi | `mitsubishi` | Mitsubishi logo.svg |
| Nissan | `nissan` | Nissan 2020 logo.svg |
| Porsche | `porsche` | Porsche Logo 2024.png |
| Rivian | `rivian` | Rivian Logo Mark Gold.png |
| Shelby | `shelby` | Shelby american 10 .png (small; I cut the cobra by hand) |
| Subaru | `subaru` | Subaru logo (transparent).svg |
| Toyota | `toyota` | Toyota EU.svg |
| Toyota GR | `gr` | Toyota Gazoo Racing emblem.svg |
| Volkswagen | `volkswagen` | Volkswagen logo 2019.svg |

Viper (2003), Mustang (1964), Hennessey, Noble and most of the smaller makers came from [carlogos.org](https://www.carlogos.org/). It often has several versions of each logo; take a flat black one if there is one.

**To save time, do the big makers first.** These 20 cover about two thirds of the cars in FH6, and about three quarters once you add Corvette, Viper, BMW M, AMG, Mustang and GR: Ford, Nissan, Toyota, Ferrari, Porsche, Honda, BMW, Chevrolet, Lamborghini, Audi, Subaru, Mercedes-Benz, Mazda, Mitsubishi, Dodge, Volkswagen, McLaren, Aston Martin, Alfa Romeo and Jaguar.

## Adding or changing a car

- **The wrong name or no name:** open the gear map page (`http://localhost:8765/map.html` while the app runs with `--web`) and tap the car's name to fix it. The logo follows the name, so include the maker, as in `2015 Ferrari 458 Speciale`.
- **A maker that isn't listed:** add a line to `_MAKES` in `pc/car_makes.py`.
- **A model with its own logo,** the way Corvette and Mustang have: add a line to `_SUB_BRANDS` in the same file. These win over the maker.

## If it doesn't show up

| What you see | Likely cause |
|---|---|
| `OLED logos: 0 loaded` | The files aren't in `config/logos/`, or don't end in `.pbm`. |
| `logos: ignoring ...` | That file is damaged. Usually a row has a pixel too many or too few, or it's over 44 pixels. |
| Loaded, but the wrong logo or `fh6` shows | The file name doesn't match the one in `pc/car_makes.py`, or the car's name is wrong. |
| Nothing at all, and no `# logo` line | The app only sends logos over USB: check that you started it with `--serial`. |
| It's there, but not in 10th gear | That's on purpose. |
