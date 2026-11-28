"""
Cavendish Quality and Shelf-Life Predictor - web application.

    python server.py              launch (opens your browser)
    python server.py --port 8010  use a different port

Everything runs on this machine. The page is served from 127.0.0.1, the camera
is the browser's own, and no request ever leaves the laptop.

WHY THIS EXISTS ALONGSIDE app.py

app.py is the Gradio version. It works, and it stays as a backup. But Gradio
owns its own page skeleton, its stylesheet and its camera widget, and every
change to the interface meant overriding something it had already decided. This
file keeps the half that was never the problem - the models - and replaces only
the half that was.

    server.py     a small HTTP API: hand it a frame, it hands back a reading
    index.html    the single-file Svelte bundle built from web/src/

NOTHING ABOUT THE PREDICTIONS CHANGES

This module imports app.py and calls its functions. find_banana, analyse,
to_tensor, the Models loader, the model card, the band maths - all of it is the
same code the Gradio version runs, not a copy of it. There is no second
implementation that could drift out of step, and a fix in one is a fix in both.

    frame -> app.find_banana  -> app.analyse -> JSON -> the page draws it

Importing app.py does not start Gradio: that import lives inside build_ui(),
which this file never calls.

OFFLINE

FastAPI and uvicorn serve the single-file bundle locally. index.html references
no font, script or stylesheet from the internet - everything it uses is inside the file.
"""
import argparse
import base64
import csv
import io
import json
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import app as core                                            # noqa: E402

# app.py supplies the pipeline. If an out-of-date copy is sitting next to this
# file, say which function is missing instead of dying on the first frame.
_NEED = ["find_banana", "analyse", "Models", "load_card", "card_for",
         "band_for", "load_detector", "MODELS", "ORD", "WHAT", "ACCENT",
         "TEMP_RANGE", "SMOOTH_FRAMES", "LIVE_IMGSZ", "DEFAULT_MODEL"]
_missing = [n for n in _NEED if not hasattr(core, n)]
if _missing:
    raise SystemExit(
        f"\nThe app.py next to server.py is out of date - it has no "
        f"{', '.join(_missing)}.\n"
        f"Copy the app.py that belongs to this version into this folder.\n")

INDEX = HERE / "index.html"


# ------------------------------------------------------------ saved readings
class Readings:
    """Completed measurements, kept in the application folder.

        readings.csv        one row per measurement - opens in Excel
        readings/<id>.jpg   the most representative frame of each

    WHAT IS SAVED: every completed Measure, and nothing else. The live preview
    is never saved: with no tracking, the system cannot tell whether the
    banana in frame is the one from a second ago, so saving on detection
    would write dozens of rows for one fruit. The page decides which frame
    is representative; see pickFrame() in web/src/lib/logic.ts.

    SAFE WRITES: the CSV is never edited in place. Every change writes a
    complete new file next to it and renames it over the old one
    (os.replace is atomic on Windows and POSIX), so a crash mid-write leaves
    the previous file whole. One lock serialises writers - FastAPI runs these
    handlers on a thread pool.

    EXCEL: Windows locks a CSV while Excel has it open, and the rename then
    fails. That is reported as FileLocked so the page can say so, instead of
    the measurement vanishing silently.
    """

    # days_from: which model gave the shelf-life days (EfficientNet-B0 for active
    # readings; kept for CSV schema compatibility with earlier multi-model builds).
    COLUMNS = ["id", "time", "model", "stage", "confidence", "days",
               "range_low", "range_high", "views", "agreed", "agreement_pct",
               "image", "days_from"]
    THUMB = 1280                      # longest side of the saved frame, px (big enough to zoom in)

    class FileLocked(Exception):
        pass

    def __init__(self, folder):
        self.folder = Path(folder)
        self.csv = self.folder / "readings.csv"
        self.img_dir = self.folder / "readings"
        self.lock = threading.Lock()
        self.img_dir.mkdir(exist_ok=True)

    # ------------------------------------------------------------- reading
    @staticmethod
    def _num(v, cast=float):
        if v is None or v == "":
            return None
        try:
            return cast(float(v)) if cast is int else cast(v)
        except ValueError:
            return None

    def _load(self):
        if not self.csv.exists():
            return []
        with open(self.csv, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        out = []
        for r in rows:
            rid = self._num(r.get("id"), int)
            if rid is None:
                continue                      # a hand-edited, broken line
            out.append({
                "id": rid, "time": r.get("time", ""),
                "model": r.get("model", ""), "stage": r.get("stage", ""),
                "confidence": self._num(r.get("confidence")),
                "days": self._num(r.get("days")),
                "range_low": self._num(r.get("range_low")),
                "range_high": self._num(r.get("range_high")),
                "views": self._num(r.get("views"), int),
                "agreed": self._num(r.get("agreed"), int),
                "agreement_pct": self._num(r.get("agreement_pct"), int),
                "image": r.get("image", ""),
                "days_from": r.get("days_from") or _days_from(r.get("model"), r.get("days")),

            })
        return out

    def all(self):
        """Newest first."""
        with self.lock:
            return sorted(self._load(), key=lambda r: r["id"], reverse=True)

    # ------------------------------------------------------------- writing
    def _replace(self, path, data, binary=False):
        tmp = path.with_name(path.name + ".tmp")
        try:
            with open(tmp, "wb" if binary else "w",
                      **({} if binary else {"newline": "", "encoding": "utf-8"})
                      ) as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except PermissionError:
            try:
                tmp.unlink()
            except OSError:
                pass
            raise self.FileLocked(
                f"{path.name} is open in another program (Excel?). Close it "
                f"and measure again.")

    def _write(self, rows):
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=self.COLUMNS, lineterminator="\r\n")
        w.writeheader()
        for r in sorted(rows, key=lambda r: r["id"]):
            w.writerow({k: "" if r.get(k) is None else r[k]
                        for k in self.COLUMNS})
        self._replace(self.csv, buf.getvalue())

    def add(self, rec, jpeg):
        with self.lock:
            rows = self._load()
            # ids are never handed out twice, even after a delete or a Clear:
            # an exported CSV that says #3 must always mean the same banana.
            # readings/last_id remembers the highest id ever issued.
            counter = self.img_dir / "last_id"
            try:
                last = int(counter.read_text().strip())
            except (OSError, ValueError):
                last = 0
            seen = [r["id"] for r in rows] + [
                int(p.stem) for p in self.img_dir.glob("*.jpg") if p.stem.isdigit()]
            rid = max(seen + [last], default=0) + 1
            self._replace(counter, str(rid))
            row = {"id": rid,
                   "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                   **rec, "image": f"readings/{rid}.jpg"}
            img = self.img_dir / f"{rid}.jpg"
            self._replace(img, jpeg, binary=True)
            try:
                self._write(rows + [row])
            except Exception:
                img.unlink(missing_ok=True)   # no orphan picture without a row
                raise
            return row

    def delete(self, rid):
        with self.lock:
            rows = self._load()
            keep = [r for r in rows if r["id"] != rid]
            if len(keep) == len(rows):
                return False
            self._write(keep)
            (self.img_dir / f"{rid}.jpg").unlink(missing_ok=True)
            return True

    def clear(self):
        with self.lock:
            n = len(self._load())
            self._write([])
            for p in self.img_dir.glob("*.jpg"):
                p.unlink(missing_ok=True)
            return n

    def image(self, rid):
        p = self.img_dir / f"{rid}.jpg"
        return p if p.exists() else None

    def csv_bytes(self):
        """The export, always in the current column layout (an older file
        without days_from is filled in on the way out, not on disk)."""
        with self.lock:
            rows = self._load()
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=self.COLUMNS, lineterminator="\r\n")
        w.writeheader()
        # the id column is numbered 1..N in saving order, the same numbers the
        # Saved readings page shows, so a deleted reading leaves no gap. The
        # image column still names the real file in the readings folder.
        for n, r in enumerate(sorted(rows, key=lambda r: r["id"]), 1):
            row = {k: "" if r.get(k) is None else r[k] for k in self.COLUMNS}
            row["id"] = n
            w.writerow(row)
        return buf.getvalue().encode("utf-8")


def _jpeg(data_url, longest):
    """Whatever the browser sent, re-encoded as a JPEG no larger than needed."""
    im = Image.fromarray(decode(data_url))
    im.thumbnail((longest, longest))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def _days_from(model, days):
    """Which model gave the days for a reading of `model`; empty when there were no days."""
    if days in (None, "") or model not in core.MODELS:
        return ""
    src = core.SHELF_FROM.get(core.MODELS[model], core.MODELS[model])
    return next((n for n, k in core.MODELS.items() if k == src), model)


def clean_reading(body, available):
    """Check what the page wants saved. Raises ValueError if anything is off."""
    def num(key, lo=None, hi=None, optional=False, integer=False):
        v = body.get(key)
        if v is None and optional:
            return None
        v = float(v)
        if v != v or (lo is not None and v < lo - 1e-6) or \
                (hi is not None and v > hi + 1e-6):
            raise ValueError(f"{key} out of range: {v}")
        if integer and not v.is_integer():
            raise ValueError(f"{key} must be an integer: {v}")
        return min(max(v, lo if lo is not None else v),
                   hi if hi is not None else v)

    if body.get("model") not in available:
        raise ValueError(f"unknown model {body.get('model')!r}")
    if body.get("stage") not in core.ORD:
        raise ValueError(f"unknown stage {body.get('stage')!r}")
    if not body.get("image"):
        raise ValueError("no frame sent with the reading")
    views = int(num("views", 1, 10000, integer=True))
    agreed = int(num("agreed", 0, views, integer=True))
    days = num("days", 0, None, optional=True)
    lo = num("range_low", 0, None, optional=True)
    hi = num("range_high", 0, None, optional=True)
    if (lo is None) != (hi is None) or (lo is not None and lo > hi + 1e-6):
        raise ValueError(f"bad shelf-life range: {lo} to {hi}")
    if days is not None and lo is not None and not (lo - 0.05 <= days <= hi + 0.05):
        raise ValueError(f"days {days} outside its range {lo} to {hi}")
    # decided here from the model name, never taken from the page
    days_from = _days_from(body["model"], days)
    r = lambda v, n: None if v is None else round(v, n)
    return {"model": body["model"], "stage": body["stage"],
            "confidence": round(num("confidence", 0, 1), 4),
            "days": r(days, 1), "range_low": r(lo, 1), "range_high": r(hi, 1),
            "views": views, "agreed": agreed,
            "agreement_pct": round(agreed / views * 100),
            "days_from": days_from}


# --------------------------------------------------------------- the pipeline
def free_port(start, tries=25):
    """First free port at or after `start`.

    Defined here rather than imported from app.py. Reaching into app.py for a
    helper couples this file to that one's version: a stale app.py next to a
    current server.py crashed on startup with AttributeError. What is worth
    sharing is the pipeline - find_banana and analyse, where two copies could
    silently disagree about a prediction. A port scan is not.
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
    return start            # nothing free - let uvicorn report it properly


def decode(data_url):
    """A data: URL from the browser canvas -> an RGB array.

    exif_transpose: a phone photo stored sideways with an EXIF "rotate" note
    is turned upright, as the browser shows it. Frames from the camera canvas
    carry no EXIF and pass through unchanged."""
    from PIL import ImageOps
    if "," in data_url:
        data_url = data_url.split(",", 1)[1]
    raw = base64.b64decode(data_url)
    if len(raw) > 20 * 1024 * 1024:
        raise ValueError("image payload exceeds 20 MB limit")
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
    return np.array(im.convert("RGB"))


def read_frame(rgb, model_name, bank, det, bid, live=True):
    """One frame in, one reading out. The same calls the Gradio app makes."""
    t0 = time.perf_counter()
    cls, reg = bank.get(model_name)
    stats = {}
    crop, info = core.find_banana(
        rgb, det, bid, imgsz=core.LIVE_IMGSZ if live else 416, stats=stats)
    boxes = stats.get("boxes", [])
    if crop is None:
        return {"ok": True, "detected": False, "reason": info, "boxes": boxes,
                "ms": (time.perf_counter() - t0) * 1000}
    a = core.analyse(crop, cls, reg)
    # an 8x8 grey thumbnail of the crop: lets the page notice when a Measure
    # saw the same side over and over (a hint only, never part of the result)
    sig = np.asarray(crop.convert("L").resize((8, 8)), dtype=np.uint8).ravel().tolist()
    m = core.card_for(bank.card, core.MODELS[model_name])
    lo, hi = core.band_for(m)
    return {
        "ok": True, "detected": True,
        "stage": a["stage"],
        "conf": a["conf"],
        "probs": {c: float(v) for c, v in zip(core.ORD, a["probs"])},
        "days": a["days"],
        "band_lo": lo, "band_hi": hi,
        "days_from": m.get("days_from"),
        "coverage": info, "luma": stats.get("luma"), "sig": sig,
        "boxes": boxes,
        "ms": (time.perf_counter() - t0) * 1000,
    }


def _work(body, name, bank, det, bid):
    """Decode and infer. Runs in a worker thread, never on the event loop."""
    try:
        rgb = decode(body["image"])
    except Exception as e:
        raise ValueError(f"bad image: {e}")
    return read_frame(rgb, name, bank, det, bid,
                      live=bool(body.get("live", True)))


def build_app(bank, det, bid, store=None):
    from fastapi import FastAPI, Request
    from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse,
                                   Response)
    from starlette.concurrency import run_in_threadpool
    store = store or Readings(HERE)

    api = FastAPI(title="Cavendish", docs_url=None, redoc_url=None)

    # Only this app's own page may call the API (TASK-017). A browser always
    # sends Origin on cross-site POST/DELETE; another website open in the same
    # browser therefore cannot save, delete or run predictions here. Requests
    # with no Origin (curl, the self-test) are allowed: they come from this
    # computer anyway, since the server listens on 127.0.0.1 only.
    @api.middleware("http")
    async def same_origin_only(request: Request, call_next):
        # Host must be this laptop's own address. Without this, a website could
        # point its own name at 127.0.0.1 (DNS rebinding) and send a matching
        # Origin and Host. The port is the one this server is listening on.
        port = (request.scope.get("server") or ("", None))[1]
        host = request.headers.get("host", "")
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return JSONResponse({"ok": False, "error": "unknown host refused"},
                                status_code=403)
        if request.method in ("POST", "DELETE", "PUT", "PATCH"):
            origin = request.headers.get("origin")
            if origin and origin not in (f"http://{host}",):
                return JSONResponse({"ok": False, "error": "request from another site refused"},
                                    status_code=403)
            if request.method == "POST":
                ctype = request.headers.get("content-type", "")
                if not ctype.split(";")[0].strip().lower() == "application/json":
                    return JSONResponse({"ok": False, "error": "JSON expected"},
                                        status_code=415)
        return await call_next(request)

    @api.get("/", response_class=HTMLResponse)
    def index():
        if not INDEX.exists():
            return HTMLResponse(
                f"<h1>index.html is missing</h1><p>It must sit next to "
                f"server.py in {HERE}.</p>", status_code=500)
        return HTMLResponse(INDEX.read_text(encoding="utf-8"))

    # The one bundled font. A fixed name, not a path from the request, so
    # nothing else in the folder can be read through this route.
    FONT = HERE / "fonts" / "InterVariable.woff2"

    @api.get("/fonts/InterVariable.woff2")
    def font():
        if not FONT.exists():
            return Response(status_code=404)      # the page falls back to Segoe UI
        return FileResponse(FONT, media_type="font/woff2",
                            headers={"Cache-Control": "max-age=86400"})

    @api.get("/api/models")
    def models():
        """Model configuration, model-card metrics, and stage-day ranges."""
        out = []
        for name in bank.available:
            m = core.card_for(bank.card, core.MODELS[name])
            w = core.wpath(core.MODELS[name], "classification")
            out.append({"name": name, "mae": m.get("mae"),
                        "acc": m.get("acc"), "f1": m.get("f1"),
                        "params": m.get("params"),
                        "mb": round(w.stat().st_size / 1e6, 1) if w.exists() else None,
                        "use": getattr(core, "USE", {}).get(name),
                        "shelflife": bank.has_shelflife(name),
                        "days_from": m.get("days_from")})
        start = (core.DEFAULT_MODEL if core.DEFAULT_MODEL in bank.available
                 else bank.available[0])
        # The per-stage shelf-life ranges sit alongside the model entries in
        # model_card.json; app.card_for() only reads the model half.
        stage_days = {}
        try:
            if core.CARD.exists():
                stage_days = json.load(open(core.CARD)).get("stage_days", {})
        except Exception:
            pass
        return {"models": out, "default": start,
                "stages": core.ORD, "what": core.WHAT,
                "colours": core.ACCENT, "temp": core.TEMP_RANGE,
                "smooth": core.SMOOTH_FRAMES, "stage_days": stage_days}

    @api.post("/api/predict")
    async def predict(request: Request):
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError("JSON object expected")
        except Exception as e:
            return JSONResponse({"ok": False, "error": f"bad request: {e}"},
                                status_code=400)
        name = body.get("model") or bank.available[0]
        if name not in bank.available:
            return JSONResponse({"ok": False, "error": f"unknown model {name}"},
                                status_code=400)
        # JPEG decoding and torch inference are blocking CPU work. In an
        # `async def` handler they run ON the event loop, so the server stops
        # serving anything at all for the length of every inference - the page
        # goes unresponsive and frames queue up behind each other. Handing
        # them to the threadpool keeps the loop free.
        try:
            return await run_in_threadpool(
                _work, body, name, bank, det, bid)
        except ValueError as e:
            return JSONResponse({"ok": False, "error": str(e)},
                                status_code=400)
        except Exception as e:
            import traceback
            traceback.print_exc()
            return JSONResponse(
                {"ok": False, "error": f"{type(e).__name__}: {e}"},
                status_code=500)

    # ---------------------------------------------------------- readings
    def fail(msg, code):
        return JSONResponse({"ok": False, "error": msg}, status_code=code)

    @api.post("/api/readings")
    async def save_reading(request: Request):
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError("JSON object expected")
            rec = clean_reading(body, bank.available)
            jpeg = await run_in_threadpool(_jpeg, body["image"], Readings.THUMB)
        except (ValueError, TypeError, KeyError) as e:
            return fail(str(e), 400)
        except Exception as e:
            return fail(f"bad image: {e}", 400)
        try:
            row = await run_in_threadpool(store.add, rec, jpeg)
        except Readings.FileLocked as e:
            return fail(str(e), 409)
        return {"ok": True, "reading": row}

    @api.get("/api/readings")
    def list_readings():
        return {"ok": True, "readings": store.all()}

    @api.get("/api/readings.csv")
    def export_readings():
        return Response(store.csv_bytes(), media_type="text/csv",
                        headers={"Content-Disposition":
                                 'attachment; filename="readings.csv"'})

    @api.delete("/api/readings/{rid}")
    def delete_reading(rid: int):
        try:
            if not store.delete(rid):
                return fail(f"no reading {rid}", 404)
        except Readings.FileLocked as e:
            return fail(str(e), 409)
        return {"ok": True}

    @api.delete("/api/readings")
    def clear_readings():
        try:
            return {"ok": True, "deleted": store.clear()}
        except Readings.FileLocked as e:
            return fail(str(e), 409)

    @api.get("/readings/{rid:int}.jpg")
    def reading_image(rid: int):
        p = store.image(rid)
        if not p:
            return Response(status_code=404)
        # ids are never reused, but revalidate anyway: cheap, and never stale
        return FileResponse(p, media_type="image/jpeg",
                            headers={"Cache-Control": "no-cache"})

    return api


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7860)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()

    print("loading ...")
    bank = core.Models(core.load_card())
    det, bid = core.load_detector()
    import torch
    torch.set_num_threads(max(1, torch.get_num_threads()))
    print(f"ready - models: {', '.join(bank.available)}")
    store = Readings(HERE)
    print(f"readings: {store.csv}")

    if not INDEX.exists():
        raise SystemExit(f"\nMISSING: index.html\nIt must sit next to "
                         f"server.py in {HERE}\n")

    port = free_port(a.port)
    if port != a.port:
        print(f"  port {a.port} is busy (another copy is probably still "
              f"running) - using {port} instead")
    url = f"http://127.0.0.1:{port}"
    print(f"\n  {url}\n  Leave this window open. Ctrl+C to stop.\n")

    if not a.no_browser:
        import threading
        import webbrowser
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    import uvicorn
    uvicorn.run(build_app(bank, det, bid, store), host="127.0.0.1", port=port,
                log_level="warning")
