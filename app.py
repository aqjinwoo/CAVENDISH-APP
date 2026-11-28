"""
Cavendish Quality and Shelf-Life Predictor — offline desktop application.

    python app.py                      launch the app (opens in your browser)
    python app.py --selftest IMG.jpg   check the pipeline without a webcam
    python app.py --share              also create a temporary public link

Everything runs on this machine. No internet is needed once the model files are
next to this script.

WHAT IT DOES

    camera frame
      -> YOLOv8n-seg finds the banana        (95.7% detection rate, measured)
      -> keep the fruit, fill the rest with the training grey (128)
      -> pad to square, resize to 128 px, normalise mean 0.5 / std 0.5
      -> EfficientNet-B0 (trained from scratch), two heads:
             ripeness     Unripe / Ripe / Overripe / Spoilage
             shelf life   days until spoilage

EVERY MODEL HERE IS TRAINED FROM SCRATCH.

There are no pretrained weights in this application. The transfer-learning
models are part of the thesis evaluation, not the deployed system, so what the
panel sees running is the same thing the paper claims to have built.

WHAT IS DELIBERATELY NOT HERE

  Temperature and humidity controls. The shelf-life model sees a photograph and
  nothing else - no sensor reading ever entered it. A slider that changed no
  number on screen would be a lie, and a panelist who dragged it would find out.
  The ambient range the study was run at is stated as a fact instead.

  "Days to Ripe" and "days to Overripe". On the earlier labels, days to Ripe was
  worse than guessing the median and days to Overripe was only moderate, so the
  application reports the two results the study is built on (ripeness stage and
  days to Spoilage) and leaves intermediate forecasts out.

THE NUMBERS ON SCREEN COME FROM model_card.json

Built straight out of the cross-validation results on the expert labels (by
analysis_evidence/checks/app_expert/build_card_expert.py, with the same formulas
as package_local.py), so the accuracy shown beside a prediction is the measured
one and cannot drift away from the paper. If the file is missing the app still runs; it says the
accuracy is unknown rather than inventing one.

COLOUR

The four ripeness colours were checked with a colour-vision simulator, not
chosen by eye. Green-yellow-orange-red is the classic deuteranopia trap. In the
Gradio backup UI, the set below clears the adjacent-pair separation target
against the dark readout panel (worst pair dE 12.5 deutan, 16.2 normal, all
four over 3:1 contrast); the primary Svelte UI defaults to light mode and
uses darkened stage text tokens for contrast. Each stage also always carries its
name in text, so colour is never the only channel.
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

ORD = ["Unripe", "Ripe", "Overripe", "Spoilage"]
IMG = 128                       # every model was trained at 128 px
BG_FILL = 128                   # background grey of the training crops (0 = the old black)
TEMP_RANGE = "25\u201333 \u00b0C"
YOLO_W = HERE / "yolov8n-seg.pt"
CARD = HERE / "model_card.json"

# Final deployed model (unified EfficientNet-B0 for both ripeness and shelf life).
MODELS = {
    "EfficientNet-B0": "efficientnet",
}
USE = {
    "EfficientNet-B0": "Best shelf-life MAE (2.39 d), strongest Ripe/Overripe balance, fewest severe errors",
}
SHELF_FROM = {}
DEFAULT_MODEL = "EfficientNet-B0"

# Half-width of the shelf-life window if model_card.json is unavailable. The
# real value is the 25th-75th percentile of the fold residuals - the middle
# half of the errors - computed at packaging time from predictions.csv.
#
# The 10th-90th percentile window is also computed and stored, and it is what
# the written evaluation reports. It is not what the app draws, because on this
# data it is about ten days wide and a ten-day window is not something an
# operator can act on. The app says "half the time" next to the number so it
# claims no more than it measured.
FALLBACK_BAND = 2.0


def wpath(key, task):
    return HERE / f"weights_{key}_{task}.pt"


# ------------------------------------------------------------------ model card
def load_card():
    """Measured cross-validation numbers, or an empty card if not packaged."""
    if not CARD.exists():
        print("  note: model_card.json not found - accuracy will show as unknown")
        return {}
    try:
        return json.load(open(CARD)).get("models", {})
    except Exception as e:
        print(f"  note: could not read model_card.json ({e})")
        return {}


def card_for(card, key):
    c = card.get(key, {})
    cls, reg = c.get("classification", {}), c.get("shelflife", {})
    return dict(
        acc=cls.get("accuracy"), acc_sd=cls.get("accuracy_sd"),
        f1=cls.get("macro_f1"),
        mae=reg.get("MAE"), mae_sd=reg.get("MAE_sd"),
        lo=reg.get("band_lo"), hi=reg.get("band_hi"),
        lo80=reg.get("band80_lo"), hi80=reg.get("band80_hi"),
        params=c.get("params"),
        days_from=next((n for n, k in MODELS.items() if k == c.get("shelflife_from")), None),
    )


def band_for(m):
    """Half-widths of the shelf-life window, in days, as (minus, plus).

    Taken from the spread of the actual fold errors, so the window is as wide
    as the model was genuinely wrong - and lopsided if the model leans one way,
    which several of them do.
    """
    if m.get("lo") is not None and m.get("hi") is not None:
        return abs(float(m["lo"])), abs(float(m["hi"]))
    b = float(m["mae"]) if m.get("mae") else FALLBACK_BAND
    return b, b


# ------------------------------------------------------------------ loading
class Models:
    """Loads and caches the deployed EfficientNet-B0 classification and shelf-life heads."""

    def __init__(self, card):
        self.card = card
        self._cache = {}
        self.available = [n for n, k in MODELS.items()
                          if wpath(k, "classification").exists()]
        if not self.available:
            raise SystemExit(
                f"\nNo model weights found in {HERE}\n"
                f"Expected weights_efficientnet_classification.pt\n"
                f"See SETUP.md.\n")

    def has_shelflife(self, name):
        key = MODELS[name]
        return wpath(SHELF_FROM.get(key, key), "shelflife").exists()

    def get(self, name):
        """(classifier, shelf-life head or None) for this architecture."""
        if name in self._cache:
            return self._cache[name]
        if name not in MODELS:
            raise KeyError(f"Unknown model {name!r}; available: {', '.join(self.available)}")
        from models import build
        key = MODELS[name]

        cls = build(key, n_out=4, img=IMG)
        # weights_only: the files hold plain tensors, so refuse anything else
        cls.load_state_dict(torch.load(wpath(key, "classification"),
                                       map_location="cpu", weights_only=True))
        cls.eval()

        reg = None
        skey = SHELF_FROM.get(key, key)
        p = wpath(skey, "shelflife")
        if p.exists():
            reg = build(skey, n_out=1, img=IMG)
            reg.load_state_dict(torch.load(p, map_location="cpu", weights_only=True))
            reg.eval()

        self._cache[name] = (cls, reg)
        return self._cache[name]


def load_detector():
    from ultralytics import YOLO
    if not YOLO_W.exists():
        raise SystemExit(f"\nMISSING: {YOLO_W.name}  (the banana detector)\n"
                         f"Put it next to app.py in {HERE}\nSee SETUP.md.\n")
    det = YOLO(str(YOLO_W))
    bid = [i for i, n in det.names.items() if n.lower() == "banana"]
    if not bid:
        raise SystemExit("'banana' is not a class in these YOLO weights")
    return det, bid[0]


# ------------------------------------------------------------------ pipeline
def as_rgb(a):
    """Normalise whatever the browser handed us into HxWx3 uint8.

    A webcam frame captured through a canvas often arrives as RGBA, and
    cv2.cvtColor(..., COLOR_RGB2BGR) raises on a 4-channel array. Files read
    from disk are already 3-channel, which is why the self-test passed while
    the webcam did not.
    """
    a = np.asarray(a)
    if a.ndim == 2:
        a = np.stack([a] * 3, -1)
    elif a.ndim == 3 and a.shape[2] == 4:
        a = a[:, :, :3]
    elif a.ndim == 3 and a.shape[2] == 1:
        a = np.repeat(a, 3, axis=2)
    if a.dtype != np.uint8:
        a = (np.clip(a, 0, 1) * 255 if a.max() <= 1.0 else np.clip(a, 0, 255))
        a = a.astype(np.uint8)
    return np.ascontiguousarray(a)


# A very ripe, black banana is often missed by the small detector at its normal settings (found on
# 2026-11-23: about half of the photos from the last two days). When nothing is found, the frame is
# tried again: larger and more sensitive, then a brightened copy, then a higher-contrast copy. A frame
# that is found on the first try is handled exactly as before.
RETRY_IMGSZ = 640
RETRY_CONF = 0.05


def _detect(bgr, det, bid, imgsz, conf):
    r = det.predict(bgr, imgsz=imgsz, conf=conf, classes=[bid], verbose=False)[0]
    return r if (r.masks is not None and len(r.masks) > 0) else None


def _brighter(bgr, g=0.6):
    import cv2
    lut = ((np.arange(256) / 255.0) ** g * 255).astype(np.uint8)
    return cv2.LUT(bgr, lut)


def _more_contrast(bgr):
    import cv2
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(l)
    return cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)


def _box_contain(a, b):
    """Intersection over minimum box area (1.0 when one box lies inside the other)."""
    ix1 = max(a["x1"], b["x1"])
    iy1 = max(a["y1"], b["y1"])
    ix2 = min(a["x2"], b["x2"])
    iy2 = min(a["y2"], b["y2"])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_a = max(0.0, a["x2"] - a["x1"]) * max(0.0, a["y2"] - a["y1"])
    area_b = max(0.0, b["x2"] - b["x1"]) * max(0.0, b["y2"] - b["y1"])
    denom = min(area_a, area_b)
    return inter / denom if denom > 0 else 0.0


def _suppress_nested(detections, mask_thresh=0.5, box_thresh=0.85, min_box_mask_iom=0.15):
    """Drop nested sub-detections (e.g. one finger inside a detected hand)."""
    ordered = sorted(detections, key=lambda d: (int(d[0].sum()), d[1]["det_conf"]), reverse=True)
    kept = []
    for m, box in ordered:
        m_area = int(m.sum())
        if m_area == 0:
            continue
        nested = False
        for km, kbox in kept:
            k_area = int(km.sum())
            if k_area == 0:
                continue
            mask_iom = int((m & km).sum()) / min(m_area, k_area)
            if mask_iom >= mask_thresh or (mask_iom >= min_box_mask_iom and _box_contain(box, kbox) >= box_thresh):
                nested = True
                break
        if not nested:
            kept.append((m, box))
    return sorted(kept, key=lambda d: (d[1]["x1"], d[1]["y1"]))


def _valid_detections(r, w, h, min_area=500):
    """Return [(mask, normalized_box_dict), ...] for distinct bananas >= min_area."""
    import cv2
    raw_masks = r.masks.data.cpu().numpy()
    has_boxes = r.boxes is not None and getattr(r.boxes, "xyxy", None) is not None
    xyxy = r.boxes.xyxy.cpu().numpy() if has_boxes else None
    confs = (r.boxes.conf.cpu().numpy()
             if has_boxes and getattr(r.boxes, "conf", None) is not None else None)
    valid = []
    for i, raw in enumerate(raw_masks):
        m = cv2.resize(raw, (w, h), interpolation=cv2.INTER_NEAREST)
        m = (m > 0.5).astype(np.uint8)
        if int(m.sum()) < min_area:
            continue
        if xyxy is not None and i < len(xyxy):
            bx1, by1, bx2, by2 = xyxy[i][:4]
        else:
            ys, xs = np.where(m)
            bx1, by1, bx2, by2 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        det_conf = float(confs[i]) if (confs is not None and i < len(confs)) else 1.0
        box = {
            "x1": max(0.0, min(1.0, float(bx1) / w)),
            "y1": max(0.0, min(1.0, float(by1) / h)),
            "x2": max(0.0, min(1.0, float(bx2) / w)),
            "y2": max(0.0, min(1.0, float(by2) / h)),
            "det_conf": round(det_conf, 4),
        }
        valid.append((m, box))
    return _suppress_nested(valid)


def find_banana(rgb, det, bid, conf=0.25, pad=0.04, imgsz=416, maxside=960, stats=None, retry=True):
    """Return (square RGB crop on grey, fruit coverage) or (None, reason).

    Refuses to predict if more than one valid banana is detected (single-banana
    scope). If `stats` is a dict it is filled with `boxes` (normalized YOLO
    bounding boxes for all valid bananas, even when rejected) and `luma`.
    The crop and the prediction are the same whether or not `stats` is passed.
    """
    import cv2
    rgb = as_rgb(rgb)
    h0, w0 = rgb.shape[:2]
    if max(h0, w0) > maxside:                 # masking a 4K frame is the slow part
        s = maxside / max(h0, w0)
        rgb = cv2.resize(rgb, (int(w0 * s), int(h0 * s)),
                         interpolation=cv2.INTER_AREA)

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    r = _detect(bgr, det, bid, imgsz, conf)
    if r is None and retry:                   # e.g. a black, spoiled banana: try harder
        for img in (bgr, _brighter(bgr), _more_contrast(bgr)):
            r = _detect(img, det, bid, RETRY_IMGSZ, RETRY_CONF)
            if r is not None:
                break
    if r is None:
        if stats is not None:
            stats["boxes"] = []
        return None, "No banana detected"

    h_img, w_img = rgb.shape[:2]
    valid = _valid_detections(r, w_img, h_img)
    if not valid:
        if stats is not None:
            stats["boxes"] = []
        return None, "Banana too small in frame"
    if len(valid) > 1:
        if stats is not None:
            stats["boxes"] = [box for _, box in valid]
        return None, f"Multiple bananas detected ({len(valid)}) \u2014 please show 1 banana only"

    m, box = valid[0]
    if stats is not None:
        stats["boxes"] = [box]

    # Training crops have a mid-grey (128) background (PRE PROCESS/4_masking, FILL).
    # The first app build filled black, which the models never saw (TASK-019).
    if stats is not None:                     # Rec. 601 luma of the fruit pixels only
        fr = rgb[m > 0].astype(np.float32)
        stats["luma"] = float((fr @ np.array([0.299, 0.587, 0.114], np.float32)).mean())
    out = np.where(m[:, :, None] > 0, rgb, np.uint8(BG_FILL))
    ys, xs = np.where(m)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    py, px = int((y1 - y0) * pad), int((x1 - x0) * pad)
    y0, y1 = max(0, y0 - py), min(rgb.shape[0], y1 + py)
    x0, x1 = max(0, x0 - px), min(rgb.shape[1], x1 + px)
    out = out[y0:y1, x0:x1]

    h, w = out.shape[:2]                      # pad to square so nothing distorts
    s = max(h, w)
    sq = np.full((s, s, 3), BG_FILL, dtype=out.dtype)
    sq[(s - h) // 2:(s - h) // 2 + h, (s - w) // 2:(s - w) // 2 + w] = out
    return Image.fromarray(sq), float(m.sum()) / m.size


def to_tensor(pil):
    """Exactly train.py's evaluation transform. A mismatch here breaks accuracy."""
    from torchvision import transforms
    tf = transforms.Compose([
        transforms.Resize((IMG, IMG)),
        transforms.ToTensor(),
        transforms.Normalize([0.5] * 3, [0.5] * 3),
    ])
    return tf(pil).unsqueeze(0)


@torch.no_grad()
def analyse(pil, cls, reg):
    """Ripeness and shelf life for one crop.

    no_grad is declared here rather than set globally once: a global is easy to
    lose, and without it every frame builds an autograd graph it never uses.
    """
    x = to_tensor(pil)
    p = torch.softmax(cls(x), 1)[0].numpy()
    days = None if reg is None else max(float(reg(x).squeeze().item()), 0.0)
    return dict(probs=p, stage=ORD[int(np.argmax(p))],
                conf=float(p.max()), days=days)
# ------------------------------------------------------------------ interface
#
# UI layer only. Nothing below touches the models, the detector, the transforms
# or the numbers.
#
# Fonts are deliberately all system fonts. The app runs offline, so a webfont
# would simply fail to load and silently fall back - better to choose the
# fallback on purpose. Segoe UI Variable is the Windows 11 face and is what
# this will actually render in; the rest of the stack covers everything else.
SANS = ('"Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,'
        '"Inter","Helvetica Neue",Arial,sans-serif')
DISPLAY = ('"Segoe UI Variable Display","Segoe UI Semibold","Segoe UI",'
           'system-ui,-apple-system,"Inter",Arial,sans-serif')

PAGE = "#F4F6FA"
SURFACE = "#FFFFFF"      # not CARD: that name is model_card.json
PANEL = "#0F1A2E"
PANEL_2 = "#16233C"
INK = "#1A2233"
MUTED = "#6B7689"
LINE = "#E6EAF2"
PANEL_INK = "#F2F5FA"
PANEL_MUTED = "#8B97AC"
PANEL_LINE = "#243249"
MINT = "#34D399"          # idle / healthy status only, never a ripeness stage

# Re-validated against the navy panel: worst adjacent pair dE 12.5 under
# deuteranopia, 16.2 under normal vision, all four clear 3:1 contrast.
ACCENT = {"Unripe": "#3F9A5C", "Ripe": "#E8C547",
          "Overripe": "#C8822E", "Spoilage": "#BD4657"}

WHAT = {"Unripe":   "Not yet edible",
        "Ripe":     "Best eating quality",
        "Overripe": "Use immediately",
        "Spoilage": "Discard"}

CSS = f"""
/* Gradio sizes .gradio-container to its content, so a max-width alone leaves
   it about 818px wide and the camera row wraps. width:100% is what makes the
   max-width bite; the inner wrappers must be freed or they re-impose theirs. */
.gradio-container{{width:100%!important;max-width:1240px!important;
  margin:0 auto!important;padding:20px 16px 8px!important;font-family:{SANS}}}
.gradio-container .app, .gradio-container .main, .gradio-container .wrap,
.gradio-container main.contain{{max-width:100%!important;width:100%!important}}
footer{{display:none!important}}

body, gradio-app, .gradio-container{{background:{PAGE}!important}}
.gradio-container, .gradio-container.dark, .dark .gradio-container{{
  --body-background-fill:{PAGE};
  --background-fill-primary:{SURFACE};
  --background-fill-secondary:#FAFBFD;
  --border-color-primary:{LINE};
  --border-color-accent:{LINE};
  --body-text-color:{INK};
  --body-text-color-subdued:{MUTED};
  --block-background-fill:{SURFACE};
  --block-label-background-fill:{SURFACE};
  --input-background-fill:{SURFACE};
  --color-accent-soft:#EAF2FF;
}}

/* ---------- white cards ---------- */
.cv-head, .cv-cam{{background:{SURFACE}!important;border-radius:18px!important;
  border:1px solid {LINE}!important;
  box-shadow:0 1px 2px rgba(20,30,55,.04),0 8px 24px rgba(20,30,55,.05)!important}}
.cv-head{{padding:14px 22px!important;margin-bottom:18px!important;
  align-items:center!important}}
.cv-cam{{padding:14px!important;gap:12px!important}}

/* ---------- brand ---------- */
.cv-brand{{display:flex;align-items:center;gap:13px}}
.cv-seal{{width:44px;height:44px;border-radius:50%;flex:0 0 auto;
  background:radial-gradient(circle at 34% 30%,#FFE066,#F2BE22 70%);
  display:flex;align-items:center;justify-content:center;
  box-shadow:0 2px 8px rgba(226,178,20,.3)}}
.cv-seal i{{width:21px;height:12px;border-radius:0 0 21px 21px;
  border:3.5px solid #6B4E07;border-top:0;display:block;
  transform:rotate(-16deg);margin-bottom:2px}}
.cv-name{{font-family:{DISPLAY};font-size:20px;font-weight:700;
  letter-spacing:-.02em;color:{INK};line-height:1.15}}
.cv-sys{{font-size:9.5px;letter-spacing:.14em;text-transform:uppercase;
  color:{MUTED};font-weight:600;margin-top:2px}}

/* ---------- header figure ---------- */
.cv-stats{{display:flex;justify-content:flex-end;align-items:center;
  height:100%;padding-right:4px}}
.cv-stat{{text-align:right}}
.cv-stat .l{{font-size:9.5px;letter-spacing:.13em;text-transform:uppercase;
  color:{MUTED};font-weight:600;margin-bottom:4px}}
.cv-stat .v{{font-family:{DISPLAY};font-size:27px;font-weight:700;
  letter-spacing:-.03em;color:{INK};font-variant-numeric:tabular-nums;
  line-height:1}}
.cv-stat .v s{{font-size:13px;font-weight:500;color:{MUTED};
  text-decoration:none;margin-left:4px;letter-spacing:0}}

/* ---------- navy results panel ---------- */
.cv-read{{background:linear-gradient(158deg,{PANEL_2} 0%,{PANEL} 58%);
  border-radius:18px;padding:24px 26px 20px;min-height:528px;
  color:{PANEL_INK}!important;display:flex;flex-direction:column;
  box-shadow:0 1px 2px rgba(10,20,45,.1),0 10px 30px rgba(10,20,45,.14);
  font-family:{SANS}}}
.cv-read *{{color:inherit}}
.cv-k{{font-size:9.5px;letter-spacing:.14em;text-transform:uppercase;
  font-weight:600;color:{PANEL_MUTED}!important;
  display:flex;align-items:center;gap:7px}}
.cv-rule{{height:1px;background:{PANEL_LINE};margin:18px 0}}
.cv-bar{{display:flex;align-items:flex-start;justify-content:space-between;
  gap:14px}}

.cv-stage{{font-family:{DISPLAY};font-size:clamp(30px,3.3vw,40px);
  font-weight:700;letter-spacing:-.035em;line-height:1.02;margin-top:9px}}
.cv-what{{font-size:12.5px;color:{PANEL_MUTED}!important;margin-top:7px}}
.cv-conf{{font-family:{DISPLAY};font-size:25px;font-weight:700;
  font-variant-numeric:tabular-nums;letter-spacing:-.03em;text-align:right;
  line-height:1;color:{PANEL_INK}!important;white-space:nowrap}}
.cv-conf s{{display:block;font-size:9px;font-weight:600;letter-spacing:.13em;
  text-transform:uppercase;text-decoration:none;
  color:{PANEL_MUTED}!important;margin-bottom:6px}}

.cv-prog{{display:grid;grid-template-columns:repeat(4,1fr);gap:3px;
  margin:19px 0 8px}}
.cv-seg{{height:7px;border-radius:3px}}
.cv-legend{{display:grid;grid-template-columns:repeat(4,1fr);gap:3px;
  font-size:8.5px;letter-spacing:.09em;text-transform:uppercase;font-weight:600}}

.cv-days{{font-family:{DISPLAY};font-size:clamp(44px,5.4vw,60px);
  font-weight:300;letter-spacing:-.045em;line-height:1;
  font-variant-numeric:tabular-nums;margin:6px 0 0;color:{PANEL_INK}!important}}
.cv-unit{{font-size:16px;font-weight:500;color:{PANEL_MUTED}!important;
  margin-left:9px;letter-spacing:0}}
.cv-note{{font-size:12px;color:{PANEL_MUTED}!important;line-height:1.55;
  margin-top:8px}}
.cv-big{{font-family:{DISPLAY};font-size:clamp(26px,3vw,36px);font-weight:700;
  letter-spacing:-.03em;line-height:1.1}}

.cv-row{{display:grid;grid-template-columns:72px 1fr 40px;align-items:center;
  gap:13px;margin:8px 0;font-size:12px;font-variant-numeric:tabular-nums;
  color:{PANEL_INK}!important}}
.cv-track{{height:5px;background:{PANEL_LINE};border-radius:3px}}
.cv-fill{{height:5px;border-radius:3px}}

.cv-tip{{display:flex;gap:10px;align-items:flex-start;margin-top:auto;
  padding-top:18px;font-size:12.5px;line-height:1.5;
  color:{PANEL_MUTED}!important}}
.cv-tip b{{color:{PANEL_INK}!important;font-weight:600}}
.cv-foot{{font-size:10px;color:{PANEL_MUTED}!important;font-weight:600;
  font-variant-numeric:tabular-nums;margin-top:auto;padding-top:18px;
  letter-spacing:.09em;display:flex;align-items:center;gap:7px}}
.cv-warn{{font-size:12px;color:{ACCENT['Ripe']}!important;margin-top:13px;
  line-height:1.5}}
.cv-dot{{width:7px;height:7px;border-radius:50%;background:{MINT};
  display:inline-block;flex:0 0 auto;
  box-shadow:0 0 0 3px rgba(52,211,153,.18)}}

/* ---------- upload, styled as the card's own action ---------- */
.cv-upload{{border:1px solid {LINE}!important;border-radius:12px!important;
  background:#FBFCFE!important;box-shadow:none!important}}
.cv-upload > button, .cv-upload .label-wrap{{font-weight:600!important;
  font-size:14px!important;color:{INK}!important}}

.cv-fine{{font-size:11px;color:{MUTED};margin:18px 0 4px;text-align:center}}

/* ---------- responsive ----------
   Gradio wraps the columns on its own once their min-widths stop fitting;
   these rules keep the panel from staying 528px tall and the padding from
   eating the screen once that happens. */
@media (max-width:900px){{
  .gradio-container{{padding:12px 10px 6px!important}}
  .cv-head{{padding:12px 14px!important}}
  .cv-read{{min-height:0;padding:19px 18px 16px}}
  .cv-stats{{justify-content:flex-start;padding-left:2px}}
  .cv-stat{{text-align:left}}
}}
/* Below this width the three header items cannot sit on one line. Gradio
   squeezes them instead of wrapping, which clipped the wordmark away entirely
   and cut "days" off the right edge, so stack them explicitly. */
@media (max-width:620px){{
  .cv-head{{flex-direction:column!important;align-items:stretch!important;
    gap:13px!important}}
  .cv-head > *{{width:100%!important;min-width:0!important}}
  .cv-stats{{justify-content:flex-start!important;padding:0 0 2px 2px}}
  .cv-stat{{text-align:left}}
  .cv-brand{{gap:11px}}
}}
@media (max-width:560px){{
  .cv-name{{font-size:18px}}
  .cv-seal{{width:38px;height:38px}}
  .cv-row{{grid-template-columns:62px 1fr 36px;gap:9px;font-size:11px}}
  .cv-conf{{font-size:21px}}
  .cv-read{{padding:18px 16px 15px}}
}}
"""

# small inline glyphs - no icon font, nothing to download
ICO_PULSE = ('<svg width="13" height="13" viewBox="0 0 24 24" fill="none" '
             'stroke="currentColor" stroke-width="2.4" stroke-linecap="round" '
             'stroke-linejoin="round"><path d="M22 12h-4l-3 9L9 3l-3 9H2"/></svg>')
ICO_INFO = ('<svg width="15" height="15" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
            'style="flex:0 0 auto;margin-top:1px"><circle cx="12" cy="12" '
            'r="9"/><path d="M12 11v5M12 7.6v.2"/></svg>')


def stats_line(m):
    """One figure in the header: how far off the shelf-life estimate usually is.

    Classification accuracy used to sit beside it and was removed on request.
    Note that the only percentage left on screen is now the per-frame
    confidence, which is the model's own certainty about one image and not its
    hit rate - the validated accuracy still lives in model_card.json and in the
    paper.
    """
    mae = f'{m["mae"]:.2f}<s>days</s>' if m.get("mae") else "&mdash;"
    return (f'<div class="cv-stats"><div class="cv-stat">'
            f'<div class="l">Shelf-life error</div>'
            f'<div class="v">{mae}</div></div></div>')


def _progress(stage):
    """Where the fruit sits on the ripening path.

    Segments carry the stage colours; the labels underneath carry the names, so
    the reading never depends on telling two colours apart.
    """
    i = ORD.index(stage)
    segs, labs = [], []
    for k, c in enumerate(ORD):
        op = "1" if k == i else (".5" if k < i else ".16")
        segs.append(f'<div class="cv-seg" style="background:{ACCENT[c]};'
                    f'opacity:{op}"></div>')
        col = ACCENT[c] if k == i else PANEL_MUTED
        w = "700" if k == i else "600"
        labs.append(f'<div style="color:{col};font-weight:{w}">{c}</div>')
    return (f'<div class="cv-prog">{"".join(segs)}</div>'
            f'<div class="cv-legend">{"".join(labs)}</div>')


def _bars(p, winner):
    out = []
    for c, v in zip(ORD, p):
        col = ACCENT[c] if c == winner else PANEL_MUTED
        op = "1" if c == winner else ".38"
        out.append(f'<div class="cv-row"><div>{c}</div>'
                   f'<div class="cv-track"><div class="cv-fill" '
                   f'style="width:{max(v*100, 1.2):.1f}%;background:{col};'
                   f'opacity:{op}"></div></div>'
                   f'<div style="text-align:right">{v*100:.0f}%</div></div>')
    return "".join(out)


def _shelflife(a, m):
    if a["stage"] == "Spoilage":
        return (f'<div class="cv-k">Shelf life</div>'
                f'<div class="cv-big" style="color:{ACCENT["Spoilage"]};'
                f'margin-top:9px;font-size:26px">Already spoiled</div>')
    if a["days"] is None:
        return ('<div class="cv-k">Shelf life</div>'
                '<div class="cv-note">Not available for this model.</div>')
    d = a["days"]
    lo, hi = band_for(m)
    head, unit = ("Under 1", "day") if d < 1 else (f"{d:.0f}", "days")
    if head == "1":
        unit = "day"
    # The range stays. It is three words, and a bare figure would imply a
    # precision the model does not have.
    return (f'<div class="cv-k">Shelf life</div>'
            f'<div class="cv-days">{head}<span class="cv-unit">{unit}</span></div>'
            f'<div class="cv-note">typical range '
            f'{max(0.0, d - lo):.0f}&ndash;{d + hi:.0f} days</div>'
            + (f'<div class="cv-note">days estimated by {m["days_from"]}</div>'
               if m.get("days_from") else ""))


def panel(a, m, name, foot, live=False):
    stage, conf = a["stage"], a["conf"]
    warn = ("" if conf >= 0.55 else
            '<div class="cv-warn">Low certainty &mdash; move closer or into '
            'better light.</div>')
    return f"""
<div class="cv-read">
  <div class="cv-bar">
    <div>
      <div class="cv-k">{ICO_PULSE} Result</div>
      <div class="cv-stage" style="color:{ACCENT[stage]}">{stage}</div>
      <div class="cv-what">{WHAT[stage]}</div>
    </div>
    <div class="cv-conf"><s>Certainty</s>{conf*100:.0f}%</div>
  </div>
  {_progress(stage)}
  <div class="cv-rule"></div>
  {_shelflife(a, m)}
  <div class="cv-rule"></div>
  {_bars(a["probs"], stage)}
  {warn}
  <div class="cv-foot"><span class="cv-dot"></span>{foot}</div>
</div>"""


def _plain(title, body, colour=None):
    return f"""
<div class="cv-read">
  <div class="cv-k">{ICO_PULSE} Status</div>
  <div class="cv-big" style="margin-top:11px;color:{colour or MINT}">{title}</div>
  <div class="cv-tip">{ICO_INFO}<div>{body}</div></div>
</div>"""


def failed(exc):
    """Show the real exception. A bare 'Error' badge tells the operator nothing."""
    import html
    return _plain(
        "Something went wrong",
        f'<b>{html.escape(type(exc).__name__)}</b><br>'
        f'<span style="font-family:ui-monospace,Consolas,monospace;'
        f'font-size:11.5px">{html.escape(str(exc))[:300]}</span><br>'
        f'Details are in the launcher window.', ACCENT["Spoilage"])


def nothing(reason="No banana detected"):
    idle = reason.lower() in ("ready", "no image", "waiting for camera")
    return _plain(reason,
                  "Show one banana, filling a good part of the frame. "
                  "Ensure good lighting for best results.",
                  None if idle else ACCENT["Ripe"])

# ------------------------------------------------------------------ app
SMOOTH_FRAMES = 6          # rolling window; stops the label flickering
STREAM_EVERY = 0.25        # seconds between frames sent to the model
LIVE_IMGSZ = 320           # YOLO input size for live frames - 3x faster than 640


def build_ui(det, bid, bank):
    import gradio as gr

    def mean_of(buf):
        probs = np.mean([b["probs"] for b in buf], 0)
        ds = [b["days"] for b in buf if b["days"] is not None]
        return dict(probs=probs, stage=ORD[int(np.argmax(probs))],
                    conf=float(probs.max()),
                    days=float(np.mean(ds)) if ds else None)

    # ---------------- live camera
    def on_stream(frame, name, buf):
        buf = buf or []
        if frame is None:
            return nothing("Waiting for camera"), buf
        t0 = time.perf_counter()
        try:
            cls, reg = bank.get(name)
            crop, info = find_banana(frame, det, bid, imgsz=LIVE_IMGSZ)
        except Exception as e:
            import traceback; traceback.print_exc()
            return failed(e), []
        if crop is None:
            return nothing(info), []          # drop history so nothing goes stale
        buf = (buf + [analyse(crop, cls, reg)])[-SMOOTH_FRAMES:]
        ms = (time.perf_counter() - t0) * 1000
        foot = f"LIVE &middot; {1000.0/max(ms,1e-6):.0f} FPS &middot; {name.upper()}"
        return panel(mean_of(buf), card_for(bank.card, MODELS[name]), name,
                     foot, live=True), buf

    # switching model mid-stream must clear the rolling average, or readings
    # from the old network keep contributing to the new one's display
    def on_switch(name):
        return stats_line(card_for(bank.card, MODELS[name])), []

    # ---------------- still photo
    def on_photo(name, *frames):
        frames = [f for f in frames if f is not None]
        if not frames:
            return None, nothing("No image")
        try:
            t0 = time.perf_counter()
            cls, reg = bank.get(name)
            res, crops = [], []
            last_info = None
            for f in frames:
                crop, info = find_banana(f, det, bid)
                if crop is None:
                    last_info = info
                    if isinstance(info, str) and info.startswith("Multiple bananas"):
                        return None, nothing(info)
                    continue
                res.append(analyse(crop, cls, reg)); crops.append(crop)
            if not res:
                return None, nothing(last_info or "No banana detected")
            ms = (time.perf_counter() - t0) * 1000
            views = "" if len(res) == 1 else f" &middot; {len(res)} PHOTOS"
            return crops[0], panel(
                mean_of(res), card_for(bank.card, MODELS[name]), name,
                f"PHOTO &middot; {ms:.0f} MS{views} &middot; {name.upper()}")
        except Exception as e:
            import traceback; traceback.print_exc()
            return None, failed(e)

    # Both font stacks are local. Gradio's default theme fetches IBM Plex Mono
    # from Google Fonts, which is one remote request this application has no
    # reason to make - it fails silently on an offline laptop, but "silently"
    # is not something to rely on during a defense.
    theme = gr.themes.Base(
        primary_hue=gr.themes.colors.green,
        neutral_hue=gr.themes.colors.stone,
        font=["ui-sans-serif", "system-ui", "Segoe UI", "Roboto", "sans-serif"],
        font_mono=["ui-monospace", "Consolas", "Menlo", "monospace"],
        radius_size=gr.themes.sizes.radius_sm)

    gr6 = int(gr.__version__.split(".")[0]) >= 6
    style = dict(theme=theme, css=CSS)
    blocks_kw = {} if gr6 else style
    launch_kw = style if gr6 else {}

    start = DEFAULT_MODEL if DEFAULT_MODEL in bank.available else bank.available[0]

    with gr.Blocks(title="Cavendish Predictor", analytics_enabled=False,
                   **blocks_kw) as demo:
        with gr.Row(equal_height=True, elem_classes="cv-head"):
            gr.HTML(
                '<div class="cv-brand"><div class="cv-seal"><i></i></div>'
                '<div><div class="cv-name">Cavendish</div>'
                '<div class="cv-sys">Ripeness &amp; shelf-life</div></div>'
                '</div>', min_width=190)
            picker = gr.Dropdown(bank.available, value=start, label="AI model",
                                 interactive=True, scale=0, min_width=206,
                                 filterable=False)
            stats = gr.HTML(stats_line(card_for(bank.card, MODELS[start])),
                            min_width=150)

        with gr.Row(equal_height=False):
            with gr.Column(scale=3, min_width=350, elem_classes="cv-cam"):
                live = gr.Image(sources=["webcam"], type="numpy",
                                streaming=True, label="Camera", height=454)
                upload = gr.Accordion("Upload a photo", open=False,
                                      elem_classes="cv-upload")
            with gr.Column(scale=2, min_width=300):
                out = gr.HTML(nothing("Ready"))

        buf = gr.State([])

        # stream_every and concurrency_limit arrived in different Gradio
        # versions; pass whichever this installation actually accepts
        import inspect
        skw = {}
        sig = inspect.signature(live.stream).parameters
        if "stream_every" in sig:
            skw["stream_every"] = STREAM_EVERY
        if "concurrency_limit" in sig:
            skw["concurrency_limit"] = 1
        live.stream(on_stream, [live, picker, buf], [out, buf], **skw)
        picker.change(on_switch, picker, [stats, buf])

        with upload:
            with gr.Row():
                p1 = gr.Image(sources=["upload"], type="numpy",
                              label="Photo", height=150)
                p2 = gr.Image(sources=["upload"], type="numpy",
                              label="Optional", height=150)
                p3 = gr.Image(sources=["upload"], type="numpy",
                              label="Optional", height=150)
            go = gr.Button("Analyse", variant="primary", size="lg")
            # pcrop is kept and hidden: on_photo returns it, and it is the
            # fastest way to see what the model was actually fed when a
            # reading looks wrong. Visible, it is debug output on a clean UI.
            pcrop = gr.Image(visible=False)
            go.click(on_photo, [picker, p1, p2, p3], [pcrop, out])

        gr.HTML(f'<p class="cv-fine">Estimates from image analysis at ambient {TEMP_RANGE}.<br>'
                'Backup page: it has no Measure button, no saved readings and no photo hints. '
                'For the full app, close this and start RUN.bat.</p>')

    return demo, launch_kw


# ------------------------------------------------------------------ self-test
def selftest(path, det, bid, bank, name=None):
    name = name or (DEFAULT_MODEL if DEFAULT_MODEL in bank.available
                    else bank.available[0])
    if name not in bank.available:
        print(f"\nUnknown or unavailable model: {name!r}")
        print(f"Available models: {', '.join(bank.available)}")
        return

    # A missing photo is the commonest way this command fails, and a raw
    # FileNotFoundError traceback buries that behind twenty lines of PIL and
    # ultralytics internals. Say it plainly and show what IS here.
    p = Path(path)
    if not p.is_file():
        here = sorted(f.name for f in HERE.iterdir()
                      if f.suffix.lower() in (".jpg", ".jpeg", ".png"))
        print(f"\nNo such image: {path}")
        print(f"Looked in: {Path.cwd()}")
        if here:
            print("\nImages that ARE in the app folder:")
            for f in here[:12]:
                print(f'    python app.py --selftest "{f}"')
        else:
            print(f"\nThere are no images in {HERE}.")
            print("Copy a banana photo in there, or give the full path:")
            print('    python app.py --selftest "C:\\path\\to\\photo.jpg"')
        return

    from PIL import ImageOps
    rgb = np.array(ImageOps.exif_transpose(Image.open(p)).convert("RGB"))
    print(f"image  {path}   {rgb.shape[1]}x{rgb.shape[0]}")
    t0 = time.perf_counter()
    crop, info = find_banana(rgb, det, bid)
    if crop is None:
        print(f"  RESULT: {info}")
        return
    cls, reg = bank.get(name)
    a = analyse(crop, cls, reg)
    ms = (time.perf_counter() - t0) * 1000
    m = card_for(bank.card, MODELS[name])

    print(f"  crop {crop.size[0]}x{crop.size[1]}, fruit covers {info:.1%} of frame")
    print(f"  model  {name}")
    for c, v in zip(ORD, a["probs"]):
        print(f"    {c:9s} {v:6.1%}")
    acc = (f", 5-fold average for this model type {m['acc']*100:.0f}%"      # DEC-012
           if m.get("acc") else "")
    print(f"  -> stage: {a['stage']}  ({a['conf']:.0%} confident{acc})   {ms:.0f} ms")

    if a["stage"] == "Spoilage":
        print("     shelf life: ALREADY SPOILED")
    elif a["days"] is None:
        print("     shelf life: no head packaged for this model")
    else:
        lo, hi = band_for(m)
        print(f"     shelf life: about {a['days']:.0f} days until spoilage   "
              f"({max(0.0, a['days']-lo):.0f}-{a['days']+hi:.0f} d half the "
              f"time, point {a['days']:.1f})")
        if m.get("days_from"):
            print(f"     (days estimated by {m['days_from']})")


def free_port(start, tries=25):
    """First free port at or after `start`.

    Gradio takes one exact port and dies if it is busy. The usual cause is an
    earlier run of this same app still holding 7860 in a window the operator
    forgot about - a pointless way to lose a demo, so move to the next free
    port and say so rather than refusing to start.
    """
    import socket
    for q in range(start, start + tries):
        with socket.socket() as sk:
            sk.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sk.bind(("127.0.0.1", q))
                return q
            except OSError:
                continue
    return start            # nothing free - let Gradio report it properly


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", metavar="IMG")
    ap.add_argument("--model", default=None, help="which model for --selftest")
    ap.add_argument("--share", action="store_true")
    ap.add_argument("--port", type=int, default=7860)
    a = ap.parse_args()

    print("loading ...")
    bank = Models(load_card())
    det, bid = load_detector()
    torch.set_num_threads(max(1, torch.get_num_threads()))
    missing = [n for n in bank.available if not bank.has_shelflife(n)]
    print(f"ready - models: {', '.join(bank.available)}")
    if missing:
        print(f"        no shelf-life head for: {', '.join(missing)}")
    print()

    if a.selftest:
        selftest(a.selftest, det, bid, bank, a.model)
    else:
        demo, launch_kw = build_ui(det, bid, bank)
        # Gradio keeps moving and removing launch() arguments between majors
        # (show_api went in 6.0, theme and css moved here). Keep only what this
        # installed version actually accepts rather than guessing.
        import inspect
        port = free_port(a.port)
        if port != a.port:
            print(f"  port {a.port} is busy (another copy of the app is "
                  f"probably still running) - using {port} instead")
        want = dict(server_name="127.0.0.1", server_port=port, share=a.share,
                    inbrowser=True, show_api=False, **launch_kw)
        ok = inspect.signature(demo.launch).parameters
        dropped = [k for k in want if k not in ok]
        if dropped:
            print(f"  note: this gradio ignores {', '.join(dropped)}")
        demo.launch(**{k: v for k, v in want.items() if k in ok})
