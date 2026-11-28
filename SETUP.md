# Cavendish Predictor — setup and use

Everything runs on this laptop. Install once with internet, then the app works
with Wi-Fi off. Do the setup **well before defense day** and test it with a real
banana.

## 1 · What is in the folder

```
RUN.bat                  start the app (double-click this)
RUN_GRADIO.bat           backup page only (see section 6)
server.py, index.html    the app (web page served by this laptop to itself)
web/                     the source of index.html (Svelte); only needed to change
                         the page, never to run the app (section 7)
index_classic.html       the previous page from CAVENDISH_APP_FINAL, for reference
                         only; it is not served
app.py                   the model pipeline; also the backup page and the self-test
models.py, models_yolo.py  the seven network definitions (EfficientNet-B0 is active)
model_card.json          the 5-fold results from the thesis, read by the app
yolov8n-seg.pt           the ready-made banana finder (cuts the banana out)
weights_efficientnet_*.pt  active EfficientNet-B0 ripeness & shelf-life weights
fonts/                   the Inter font used by the previous page; the new page
                         carries its own fonts (IBM Plex, SIL Open Font Licence)
requirements.txt         the Python libraries
```

All models were **trained from scratch** for the study. The active application
runs **EfficientNet-B0** (the fold-0 ripeness and shelf-life weights selected
from the seven-model evaluation); the scores the app shows are the 5-fold
averages from Chapter 4.

The models were trained on the expert's labels, the ones Chapter 4 reports.
`model_card.json` records where each weight file came from and its checksum.

**Do not rebuild this folder with `package_local.py` or
`package_local_bright50.py`.** It was put together by hand (Svelte 5 UI,
EfficientNet-B0 lock, live YOLO bounding-box overlay, multi-banana rejection,
light mode, sorting, hints, safety checks, the expert-label models) and a
rebuild would undo that. `CAVENDISH_APP_FINAL` is kept unchanged as the
previous version and fallback. The version with models trained on the earlier
labels is kept unchanged in `CAVENDISH_APP_v2`.

## 2 · Install Python and the libraries (once, needs internet)

1. Install Python from python.org. On the first installer screen tick
   **"Add Python to PATH"**. Tested with Python 3.14 on this laptop.
2. Open a terminal **in this folder** (in File Explorer, type `cmd` in the
   address bar and press Enter) and run:

```
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
```

```
pip install -r requirements.txt
```

The first line installs the CPU-only PyTorch (much smaller; no graphics card is
needed). This takes 5–15 minutes. After this the app never needs internet.

## 3 · Test without a camera

```
python app.py --selftest banana.jpg
```

Put any banana photo in this folder and use its name instead of `banana.jpg`. You should see the stage, the four stage percentages and
the days, for example:

```
  -> stage: Overripe  (61% confident, 5-fold average for this model type 76%)
     shelf life: about 2 days until spoilage   (1-5 d half the time, point 2.4)
```

If the self-test works, the whole pipeline works.

## 4 · Start the app

Double-click **`RUN.bat`**. Always start it this way: the launcher switches off
the banana finder's internet checks (`YOLO_OFFLINE=true`, DEC-013). Starting
`python server.py` by hand skips that setting. As a second safeguard, turn
Wi-Fi off at the defense.

The browser opens on the laptop's own address (`http://127.0.0.1:…`). Allow
camera access when asked. Leave the black launcher window open; closing it stops
the app.

- **Model**: Locked to **EfficientNet-B0** for both ripeness classification and
  shelf-life prediction (no model selector in the UI; see **About** for
  details).
- **Light / dark** (the sun/moon button): light is the default and reads better
  on a projector. The choice is remembered on this computer.
- **Live view & bounding boxes**: draws a green bounding box over the detected
  banana and updates the result a few times a second. If more than one banana
  is in frame, warning boxes (`Banana 1..N`) are shown and prediction is
  paused until only one banana is shown. Hints appear if the banana is too
  small in the frame, or the light is far too dark or bright.
- **Measure**: press it and turn the banana slowly for five seconds. The app
  needs at least six views with a single banana in frame, averages them into one
  answer, and **saves it automatically**. If the banana hardly moved, it says so.
- **Freeze**: holds the camera picture and reads that exact picture.
  **Resume live** returns to the live view.
- **Upload a photo**: use this if the camera does not work. Up to 3 photos at
  once; they are averaged (rejected if any photo has multiple bananas). Uploads
  are not saved unless you press **Save this reading**.

## 5 · Saved readings

Every completed Measure is saved, with one of its frames:

- `readings.csv` — one row per reading; opens in Excel. Columns: id, time,
  model, stage, confidence (how sure the model is), days, range_low,
  range_high, views, agreed, agreement_pct, image, days_from (which model gave
  the days; `EfficientNet-B0` for active non-Spoilage readings).
- `readings/` — the saved frames, `1.jpg`, `2.jpg`, …

On the **Saved readings** page you can sort by any column (click the column
name, click again to reverse), open a frame, delete one reading, clear all, and
**Export CSV**. Close `readings.csv` in Excel before measuring, or saving fails
(the app says so).

## 6 · The backup page (`RUN_GRADIO.bat`)

A simpler page for emergencies. It shows the live result and accepts photos,
but it has **no Measure button, no saved readings, no photo hints and no stage-versus-days warning**. Use
`RUN.bat` whenever it works.

## What the numbers on screen mean

- **Stage** — Unripe, Ripe, Overripe or Spoilage, with the share for each.
- **Confidence** — how sure the model is about *this* banana. It is not the
  model's accuracy.
- **Shelf life** — estimated days until Spoilage, from a photo only (no
  temperature or humidity input; the study ran at ambient 25–33 °C). Displays
  **"Under 1 day"** when less than one day remains, or **"Already spoiled"** for
  Spoilage.
- **Typical range** — the window that held the middle half of the model's
  errors in the study (25th to 75th percentile), so the true answer fell
  inside it about half the time. For EfficientNet-B0 it is about 1.5 days
  below to 2.2 days above the estimate (`-1.49 / +2.23` days).
- **"Stage and shelf life disagree"** — the stage and the days come from two
  separate models. If the days are unusual for the stage named, measure again.

## If something goes wrong

- **`'python' is not recognized`** — Python is not on PATH. Reinstall it and tick
  "Add Python to PATH".
- **`No module named torch` / `fastapi`** — step 2 did not finish. Run it again
  and read the error.
- **Camera does not appear** — close Zoom, Teams or anything else using the
  webcam, then reload the page. Or use **Upload a photo**.
- **"No banana detected"** — move the banana closer and add light.
- **"request from another site refused"** — the app only accepts requests from
  its own page. Use the page that `RUN.bat` opened.
- **Port already in use** — the launcher picks the next free port by itself.

## 7 · Changing the page (`web/`)

Running the app never needs this section. `index.html` is a finished, single
file with everything inside it (code, styles, fonts, icons, logo), so nothing
is fetched from the internet.

To change the page, edit the files in `web/src/` and rebuild. This needs
Node.js 20 or newer (tested with 24) and internet for the first install:

```
cd web
```

```
npm install
```

```
npm run build
```

`npm run build` writes `web/dist/index.html`, checks that it loads nothing
remote, and copies it over `index.html` in this folder. Reload the browser page
to see it. `npm run check` finds type errors. For live editing, start
`RUN.bat`, then run `npm run dev` in `web/` and open the address it prints (it
sends the API calls to the launcher on port 7860).

Where things are in `web/src/`:

- `lib/app.svelte.ts` — everything the page does (camera, Measure, Freeze,
  upload, saving, pages), ported from the previous page with the same rules
- `lib/logic.ts` — thresholds and calculations (averaging, the stage-versus-days
  check, photo hints, which frame is saved, sorting)
- `lib/api.ts` — the calls to `server.py`
- `components/` — the screens; `styles/tokens.css` — colours, sizes, fonts

**Do not put `web/node_modules/` in a zip for the partner** (it is large and
rebuilt by `npm install`). `web/dist/` can be left out too.
