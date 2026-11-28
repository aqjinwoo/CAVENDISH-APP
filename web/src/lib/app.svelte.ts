/* All app state and behaviour, ported from CAVENDISH_APP_FINAL/index.html.
   Components only read this state and call these methods. The rules carried
   over unchanged:
   - epoch changes whenever the screen is taken over (upload, freeze, resume,
     Measure start or end, model or camera change); a camera answer still in
     flight from before is then dropped, so it can never replace a photo, a
     frozen picture or a finished measurement.
   - every completed Measure is saved; nothing from the live preview is; an
     uploaded photo is saved only when the user asks.
   - leaving the Measure page, or changing model or camera, cancels a Measure.
   - after a Measure the camera stays live: its result is kept on the panel
     while the box keeps following whatever banana is in view (2026-11-28). */
import * as api from "./api";
import type { BoundingBox, Config, Prediction, Reading } from "./api";
import type { Overlay } from "./overlay";
import {
  DEFAULT_SMOOTH, GOOD_AGREEMENT, MAX_PHOTOS, MEASURE_MIN, MEASURE_MS, SEND_MS, SEND_W,
  SORT_KEYS, average, barelyTurned, firstDir, pickFrame, range, sortReadings,
  type Result, type Sort, type SortKey,
} from "./logic";

export type Page = "measure" | "saved" | "about";
const PAGES: Record<Page, string> = {
  measure: "Cavendish — Measure",
  saved: "Saved readings — Cavendish",
  about: "About — Cavendish",
};

export type Tone = "info" | "busy" | "warn" | "error";
export type SaveState =
  | { state: "none" } | { state: "offer" } | { state: "saving" }
  | { state: "saved"; id: number } | { state: "failed"; message: string };
export type Source = "live" | "measured" | "frozen" | "photo";

export type Panel =
  | { kind: "status"; tone: Tone; title: string; body: string }
  | { kind: "measuring"; pct: number; n: number }
  | {
      kind: "result"; id: number; r: Result; source: Source; model: string;
      fps?: number; count?: number;
      agree?: { same: number; n: number; unit: "views" | "photos" };
      turned?: boolean; save: SaveState;
    };

export type CamState = "Starting" | "Live" | "Frozen" | "Photo" | "No camera";

const READY_BODY = "Show one banana, filling a good part of the frame, in even light.";
const LOST = "The launcher window may have been closed. Start it again and reload this page.";
const SORT_STORE = "cavendish.sort";
const THEME_STORE = "cavendish.theme";

function loadSort(): Sort {
  try {
    const s = JSON.parse(localStorage.getItem(SORT_STORE) || "null");
    if (s && SORT_KEYS.includes(s.key) && (s.dir === "asc" || s.dir === "desc")) return s;
  } catch { /* storage blocked: use the default */ }
  return { key: "time", dir: "desc" };
}

class App {
  /* ---------------------------------------------------------- page state */
  page = $state<Page>("measure");
  theme = $state<"light" | "dark">(
    document.documentElement.dataset.theme === "dark" ? "dark" : "light");

  cfg = $state<Config | null>(null);
  model = $state("");
  panel = $state<Panel>({ kind: "status", tone: "busy", title: "Starting", body: "Loading the models…" });

  /* camera view */
  cams = $state<{ id: string; label: string }[]>([]);
  camId = $state("");
  camListState = $state<"detecting" | "none" | "ok">("detecting");
  camState = $state<CamState>("Starting");
  camNote = $state<string | null>("Starting the camera…");
  /** what the still canvas shows: nothing, a frozen camera frame (mirrored) or a photo (as is) */
  still = $state<"none" | "frozen" | "photo">("none");
  overlay = $state<Overlay | null>(null);
  mediaTick = $state(0);

  bumpMedia() { this.mediaTick++; }

  /* buttons */
  measureText = $state<"Measure" | "Measuring…" | "Measure again">("Measure");
  measuring = $state(false);
  frozen = $state(false);
  /** an uploaded photo is on screen in place of the camera, until "Resume live" */
  held = $state(false);
  /** a finished Measure stays on the result panel while the camera and its box
      keep running live, so the next banana is boxed at once; the next Measure,
      Freeze or photo replaces it */
  kept = $state(false);
  uploading = $state(false);
  freezeText = $derived(this.frozen || this.held ? "Resume live" : "Freeze");

  /* saved readings */
  readings = $state<Reading[]>([]);
  sort = $state<Sort>(loadSort());
  sorted = $derived(sortReadings(this.readings, this.sort));
  readingsMsg = $state("");

  /* ---------------------------------------------------- non-reactive state */
  private video: HTMLVideoElement | null = null;
  private canvas: HTMLCanvasElement | null = null;
  private grab = document.createElement("canvas");
  private stream: MediaStream | null = null;
  private timer: number | null = null;
  private busy = false;
  private buffer: Prediction[] = [];
  private mbuf: Prediction[] = [];
  private mStart = 0;
  private epoch = 0;
  private panelSeq = 0;

  /* ================================================================ boot */
  async boot(video: HTMLVideoElement, canvas: HTMLCanvasElement) {
    this.video = video;
    this.canvas = canvas;
    window.addEventListener("hashchange", () => this.showPage(hashPage()));
    this.showPage(hashPage());
    this.loadReadings();
    try {
      this.cfg = await api.getConfig();
    } catch {
      this.status("error", "Cannot reach the app", "The launcher window is not running. Start it and reload this page.");
      return;
    }
    this.model = this.cfg.default;
    if (navigator.mediaDevices && navigator.mediaDevices.addEventListener)
      navigator.mediaDevices.addEventListener("devicechange", () => this.listCameras());
    this.status("info", "Ready", READY_BODY);
    this.listCameras();
    this.startCamera("");
  }

  toggleTheme() {
    this.theme = this.theme === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", this.theme);
    try { localStorage.setItem(THEME_STORE, this.theme); } catch { /* not remembered */ }
  }

  /* =============================================================== panel */
  private status(tone: Tone, title: string, body: string) {
    this.panel = { kind: "status", tone, title, body };
  }

  private result(r: Result, source: Source, extra: Partial<Extract<Panel, { kind: "result" }>> = {}) {
    const p: Panel = { kind: "result", id: ++this.panelSeq, r, source, model: this.model, save: { state: "none" }, ...extra };
    this.panel = p;
    this.photo = null;
    return p.id;
  }

  /* =========================================================== smoothing */
  /* Averaging a few frames stops the label flickering between two stages when
     the fruit sits on a boundary. Same window the Gradio app used. */
  private smooth(r: Prediction): Result {
    this.buffer.push(r);
    const n = (this.cfg && this.cfg.smooth) || DEFAULT_SMOOTH;
    while (this.buffer.length > n) this.buffer.shift();
    return average(this.cfg!, this.buffer, r);
  }

  /* ============================================================= capture */
  private frameURL(): string | null {
    const v = this.video;
    if (!v || !v.videoWidth) return null;
    const s = Math.min(1, SEND_W / v.videoWidth);
    this.grab.width = Math.round(v.videoWidth * s);
    this.grab.height = Math.round(v.videoHeight * s);
    this.grab.getContext("2d")!.drawImage(v, 0, 0, this.grab.width, this.grab.height);
    return this.grab.toDataURL("image/jpeg", 0.82);
  }

  private async tick() {
    // the camera keeps running on the other pages; predictions pause
    if (this.page !== "measure") return;
    if (this.frozen || this.held || this.busy || this.uploading || document.hidden || !this.cfg) return;
    const url = this.frameURL();
    if (!url) return;
    const ep = this.epoch;
    this.busy = true;
    try {
      const r = await api.predict(url, this.model, true);
      if (ep !== this.epoch) return;          // the screen was taken over while this frame was analysed
      if (!r.ok) {
        this.buffer = [];
        this.overlay = null;
        this.kept = false;
        this.status("error", "Something went wrong", `${r.error || "unknown"}. Details are in the launcher window.`);
        return;
      }
      // while a finished Measure is kept on the panel, live frames move only the box
      const pinned = this.kept && !this.measuring;
      if (!r.detected) {
        this.buffer = [];                       // never let a stale reading linger
        if (r.boxes && r.boxes.length > 1) {
          this.overlay = {
            mode: "warn",
            boxes: r.boxes,
            label: r.reason || `Multiple bananas detected (${r.boxes.length}) — please show 1 banana only`,
          };
          if (this.measuring) { this.stepMeasure(); return; }
          if (!pinned) this.status("warn", `Multiple bananas detected (${r.boxes.length})`, "Please show 1 banana only.");
          return;
        }
        this.overlay = null;
        if (this.measuring) { this.stepMeasure(); return; }
        // the server says "No banana detected" or "Banana too small in frame"
        if (!pinned) this.status("info", r.reason || "No banana detected", READY_BODY);
        return;
      }
      // each view keeps the frame it was predicted from, so the saved reading
      // can carry its most representative picture (see pickFrame)
      if (this.measuring) {
        r.frame = url;
        this.mbuf.push(r);
        this.overlay = {
          mode: "ok",
          boxes: r.boxes || [],
          label: `${r.stage} · ${Math.round(r.conf * 100)}%`,
          colour: this.cfg.colours[r.stage],
        };
        this.stepMeasure();
        return;
      }
      const res = this.smooth(r);
      this.overlay = {
        mode: "ok",
        boxes: r.boxes || [],
        label: `${res.stage} · ${Math.round(res.conf * 100)}%`,
        colour: this.cfg.colours[res.stage],
      };
      if (!pinned) this.result(res, "live", { fps: r.ms && r.ms > 0 ? 1000 / r.ms : 0 });
    } catch {
      if (ep !== this.epoch) return;
      this.buffer = [];
      this.overlay = null;
      this.kept = false;
      this.cancelMeasure();                    // otherwise Measure would wait forever for views
      this.status("error", "Lost contact with the app", LOST);
    } finally { this.busy = false; }
  }

  /* ============================================================= measure */
  startMeasure() {
    if (this.measuring || this.uploading || !this.cfg) return;
    if (!this.stream) {
      this.status("warn", "No camera", "Measuring needs the camera. Use Upload a photo instead.");
      return;
    }
    this.held = false; this.kept = false;
    this.measuring = true; this.mbuf = []; this.mStart = Date.now(); this.epoch++;
    this.measureText = "Measuring…";
    this.setFrozen(false);
    this.panel = { kind: "measuring", pct: 0, n: 0 };
  }

  private stepMeasure() {
    const pct = Math.min(100, (Date.now() - this.mStart) / MEASURE_MS * 100);
    if (pct < 100) { this.panel = { kind: "measuring", pct, n: this.mbuf.length }; return; }
    this.finishMeasure();
  }

  private cancelMeasure() {
    if (!this.measuring) return;
    this.measuring = false; this.mbuf = [];
    this.measureText = "Measure";
    this.overlay = null;
    this.epoch++;                              // drop a view still in flight
    if (this.panel.kind === "measuring")
      this.status("info", "Measure cancelled", "Nothing was saved. Press Measure to start again.");
  }

  private finishMeasure() {
    this.measuring = false; this.epoch++;
    this.measureText = "Measure again";
    this.overlay = null;
    const views = this.mbuf;
    this.buffer = [];                          // the live label starts fresh for the next banana
    if (views.length < MEASURE_MIN) {
      // kept, or the very next live frame overwrites this and nobody learns why
      this.kept = true;
      this.status("warn", "Not enough views",
        `Only ${views.length} view${views.length === 1 ? "" : "s"} had a banana in frame, and ${MEASURE_MIN} are needed. ` +
        "Hold it closer, improve the light, and measure again.");
      return;
    }
    // average the views, exactly as the study combined six views per specimen-day
    const res = average(this.cfg!, views, views[views.length - 1]);
    delete res.coverage; delete res.luma;   // hints describe one frame; a Measure has many
    // how many single views picked the same stage: did they agree, or did the average hide a split?
    const same = views.filter(v => v.stage === res.stage).length;
    this.kept = true;
    const id = this.result(res, "measured", {
      count: views.length,
      agree: { same, n: views.length, unit: "views" },
      turned: barelyTurned(views),
      save: { state: "saving" },
    });
    this.save(id, res, views, same);
  }

  /* ============================================================== camera */
  /* A laptop with a USB webcam has at least two cameras and the browser usually
     picks the built-in one. Camera NAMES are only revealed after permission has
     been granted once, so the list is rebuilt after getUserMedia succeeds. */
  async listCameras() {
    try {
      const devs = await navigator.mediaDevices.enumerateDevices();
      const cams = devs.filter(d => d.kind === "videoinput");
      if (!cams.length) { this.cams = []; this.camListState = "none"; return; }
      this.cams = cams.map((d, i) => ({ id: d.deviceId, label: d.label || `Camera ${i + 1}` }));
      this.camListState = "ok";
      if (!this.camId || !cams.some(d => d.deviceId === this.camId)) this.camId = cams[0].deviceId;
    } catch { /* enumeration is best effort */ }
  }

  private camSeq = 0;

  private async startCamera(wanted: string) {
    const seq = ++this.camSeq;
    if (this.stream) { this.stream.getTracks().forEach(t => t.stop()); this.stream = null; }
    if (this.timer) { clearInterval(this.timer); this.timer = null; }
    this.buffer = [];
    const video: MediaTrackConstraints = wanted
      ? { deviceId: { exact: wanted }, width: { ideal: 1280 }, height: { ideal: 720 } }
      : { width: { ideal: 1280 }, height: { ideal: 720 } };
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video, audio: false });
      if (seq !== this.camSeq) { stream.getTracks().forEach(t => t.stop()); return; }   // a newer camera was chosen meanwhile
      this.stream = stream;
      const track = this.stream.getVideoTracks()[0];
      if (track) {
        track.onended = () => {
          if (seq !== this.camSeq || this.stream !== stream) return;
          if (this.timer) { clearInterval(this.timer); this.timer = null; }
          this.stream = null;
          this.overlay = null;
          this.cancelMeasure();
          if (this.frozen) { this.frozen = false; this.still = "none"; }
          this.camState = "No camera";
          this.camNote = "Camera disconnected. Reconnect it and reload, or use Upload a photo.";
          this.status("warn", "Camera disconnected", "Reconnect the webcam and reload, or use Upload a photo instead.");
          this.listCameras();
        };
      }
      this.camId = (track && track.getSettings && track.getSettings().deviceId) || wanted || "";
      const v = this.video!;
      v.srcObject = this.stream;
      await v.play();
      if (seq !== this.camSeq) return;
      this.camNote = null;
      this.camState = "Live";
      await this.listCameras();
      if (seq !== this.camSeq) return;
      if (this.timer) clearInterval(this.timer);
      this.timer = window.setInterval(() => this.tick(), SEND_MS);
    } catch {
      if (seq !== this.camSeq) return;
      // usually the permission prompt was dismissed, or another program holds the webcam
      this.camState = "No camera";
      this.camNote = "Camera unavailable. Allow camera access and reload, or close any other program using the webcam (Zoom, Teams). You can still upload a photo.";
      this.status("warn", "Camera unavailable",
        "Allow camera access and reload the page, or use Upload a photo instead. Any other app holding the webcam will block it.");
      this.listCameras();
    }
  }

  changeCamera(id: string) {
    this.cancelMeasure();
    this.overlay = null;
    if (this.frozen || this.held) this.setFrozen(false);
    this.camId = id;
    this.startCamera(id);
  }

  /* ============================================================== freeze */
  pressFreeze() {
    if (!this.cfg || this.uploading) return;
    if (this.held) { this.setFrozen(false); return; }
    // Freeze during a Measure cancels it: finishing later would mix views from before and after
    this.cancelMeasure();   // "Resume live" after a measurement or a photo
    if (!this.frozen && !this.stream) {
      this.epoch++;
      this.status("warn", "No camera to freeze", "Freeze holds the camera picture. Use Upload a photo to look at a photo instead.");
      return;
    }
    this.setFrozen(!this.frozen);
  }

  private setFrozen(on: boolean) {
    this.epoch++;
    this.overlay = null;
    this.buffer = [];              // never average the old banana into the next live label
    if (this.kept) {               // Freeze or a photo replaces a kept measurement
      this.kept = false;
      if (!this.measuring) this.measureText = "Measure";
    }
    if (!on && this.held) {        // leaving a held photo returns to live
      this.held = false;
      this.measureText = "Measure";
    }
    this.frozen = on;
    this.camState = on ? "Frozen" : (this.stream ? "Live" : "No camera");
    const v = this.video, c = this.canvas;
    if (on && v && c && v.videoWidth) {
      // hold the exact frame the reading came from
      c.width = v.videoWidth; c.height = v.videoHeight;
      c.getContext("2d")!.drawImage(v, 0, 0);
      this.still = "frozen";
      this.bumpMedia();
    } else {
      this.still = "none";
    }
    if (on) this.analyseFrozen();
  }

  /* Freeze holds one picture, so the reading shown must be for that picture. */
  private async analyseFrozen() {
    const c = this.canvas;
    if (this.still !== "frozen" || !c || !c.width) {
      this.status("warn", "Nothing to freeze yet", "Wait for the camera picture, then press Freeze again.");
      return;
    }
    const ep = this.epoch;
    this.status("busy", "Analysing", "Reading the frozen picture.");
    try {
      const r = await api.predict(c.toDataURL("image/jpeg", 0.9), this.model, false);
      if (ep !== this.epoch || !this.frozen) return;
      if (!r.ok) { this.overlay = null; this.status("error", "Something went wrong", r.error || "unknown"); return; }
      if (!r.detected) {
        if (r.boxes && r.boxes.length > 1) {
          this.overlay = {
            mode: "warn",
            boxes: r.boxes,
            label: r.reason || `Multiple bananas detected (${r.boxes.length}) — please show 1 banana only`,
          };
          this.status("warn", `Multiple bananas detected (${r.boxes.length})`, "Please show 1 banana only. Press Resume live and try again.");
          return;
        }
        this.overlay = null;
        this.status("info", r.reason || "No banana in the frozen picture", "Press Resume live and freeze again with the fruit in view.");
        return;
      }
      this.overlay = {
        mode: "ok",
        boxes: r.boxes || [],
        label: `${r.stage} · ${Math.round(r.conf * 100)}%`,
        colour: this.cfg!.colours[r.stage],
      };
      this.result(r, "frozen");
    } catch {
      if (ep === this.epoch) {
        this.overlay = null;
        this.status("error", "Lost contact with the app", LOST);
      }
    }
  }

  /* ============================================================== upload */
  /* An uploaded photo is shown in the camera view and its result is held,
     like a finished Measure, until "Resume live". */
  private showPhoto(url: string, onReady?: () => void) {
    const ep = this.epoch;
    const im = new Image();
    im.onload = () => {
      if (ep !== this.epoch) return;
      const c = this.canvas!;
      c.width = im.naturalWidth; c.height = im.naturalHeight;
      c.getContext("2d")!.drawImage(im, 0, 0);
      this.still = "photo";
      this.camState = "Photo";
      this.bumpMedia();
      onReady?.();
    };
    im.onerror = () => {
      if (ep !== this.epoch) return;
      this.still = "none";
      this.overlay = null;
    };
    im.src = url;
  }

  async upload(files: FileList | File[]) {
    if (this.uploading || !files.length || !this.cfg) return;
    this.uploading = true; this.epoch++;
    const all = [...files];
    const truncated = all.length > MAX_PHOTOS;
    try { await this.analysePhotos(all.slice(0, MAX_PHOTOS), truncated ? all.length : 0); }
    finally { this.uploading = false; }
  }

  private async analysePhotos(list: File[], totalSelected = 0) {
    this.measuring = false; this.mbuf = [];
    this.measureText = "Measure";
    this.setFrozen(false);
    this.overlay = null;
    this.status("busy", "Analysing", list.length > 1 ? `Reading ${list.length} photos.` : "Reading the photo.");
    const urls = (await Promise.all(list.map(f => new Promise<string | null>(res => {
      const fr = new FileReader();
      fr.onload = () => res(typeof fr.result === "string" ? fr.result : null);
      fr.onerror = () => res(null);
      fr.readAsDataURL(f);
    })))).filter((u): u is string => !!u);
    if (!urls.length) {
      this.status("warn", "Could not open the photo", "Choose a JPEG or PNG image file.");
      return;
    }
    const out: Prediction[] = [];
    let rejectedMulti: { frame: string; boxes: BoundingBox[]; reason: string } | null = null;
    let firstReason: string | null = null;
    let apiError: string | null = null;
    let networkError = false;
    for (const u of urls) {
      try {
        const r = await api.predict(u, this.model, false);
        if (r.ok && r.detected) {
          r.frame = u;
          out.push(r);
        } else if (r.ok && !r.detected) {
          if (r.boxes && r.boxes.length > 1 && !rejectedMulti) {
            rejectedMulti = {
              frame: u,
              boxes: r.boxes,
              reason: r.reason || `Multiple bananas detected (${r.boxes.length}) — please show 1 banana only`,
            };
          } else if (!firstReason && r.reason) {
            firstReason = r.reason;
          }
        } else if (!r.ok && !apiError) {
          apiError = r.error || "unknown";
        }
      } catch {
        networkError = true;
      }
    }
    if (rejectedMulti) {
      this.held = true;
      this.showPhoto(rejectedMulti.frame, () => {
        this.overlay = { mode: "warn", boxes: rejectedMulti!.boxes, label: rejectedMulti!.reason };
      });
      this.status("warn", `Multiple bananas detected (${rejectedMulti.boxes.length})`, "Please upload a photo with 1 banana only.");
      return;
    }
    if (!out.length) {
      this.held = true;
      this.overlay = null;
      this.showPhoto(urls[0]);             // still show what was uploaded, and hold it until Resume live
      if (networkError) {
        this.status("error", "Lost contact with the app", LOST);
      } else if (apiError) {
        this.status("error", "Something went wrong", `${apiError}. Details are in the launcher window.`);
      } else {
        this.status("info", firstReason || "No banana detected", "Try a photo where the fruit fills more of the frame, in even light.");
      }
      return;
    }
    // averaging several angles is how each specimen-day was scored in the study
    this.buffer = [];
    let res: Result = this.smooth(out[0]);
    out.slice(1).forEach(r => { res = this.smooth(r); });
    if (out.length > 1) { delete res.coverage; delete res.luma; }
    const same = out.filter(v => v.stage === res.stage).length;
    this.held = true;
    this.showPhoto(out[0].frame!, () => {
      this.overlay = {
        mode: "ok",
        boxes: out[0].boxes || [],
        label: `${res.stage} · ${Math.round(res.conf * 100)}%`,
        colour: this.cfg!.colours[res.stage],
      };
    });
    const extraNote = totalSelected > MAX_PHOTOS
      ? ` (first ${MAX_PHOTOS} of ${totalSelected} selected photos used)`
      : "";
    const id = this.result(res, "photo", {
      count: out.length,
      agree: out.length > 1 ? { same, n: out.length, unit: "photos" } : undefined,
      save: { state: "offer" },
    });
    if (extraNote && this.panel.kind === "result") {
      this.camNote = `Used the first ${MAX_PHOTOS} of ${totalSelected} selected photos.`;
    }
    this.photo = { id, res, out, same };
  }

  /** the views behind the uploaded-photo result on screen, kept until it is saved or replaced */
  private photo: { id: number; res: Result; out: Prediction[]; same: number } | null = null;

  /** "Save this reading" under an uploaded photo's result. */
  savePhoto() {
    const p = this.panel;
    if (p.kind !== "result" || p.save.state !== "offer") return;
    const v = this.photo;
    if (!v || v.id !== p.id) return;
    p.save = { state: "saving" };
    this.save(p.id, v.res, v.out, v.same);
  }

  private async save(panelId: number, r: Result, views: Prediction[], agreed: number) {
    const frame = pickFrame(this.cfg!, views, r);
    const rg = range(r);
    const p0 = this.panel;
    // the model that produced this result (the menu may have changed since a photo was read)
    const model = p0.kind === "result" && p0.id === panelId ? p0.model : this.model;
    const spoiled = r.stage === "Spoilage";
    const out = await api.saveReading({
      model, stage: r.stage, confidence: r.conf,
      days: spoiled || r.days == null ? null : r.days,
      // the same range the panel shows - never a bare figure
      range_low: spoiled || !rg ? null : rg.lo,
      range_high: spoiled || !rg ? null : rg.hi,
      views: views.length, agreed, image: frame ? frame.frame! : null,
    });
    // only if this result is still the one on screen
    const p = this.panel;
    if (p.kind === "result" && p.id === panelId)
      p.save = out.ok ? { state: "saved", id: out.id } : { state: "failed", message: out.message };
    if (out.ok) { if (this.photo && this.photo.id === panelId) this.photo = null; this.loadReadings(); }
  }

  /* =============================================================== pages */
  showPage(p: string) {
    const page: Page = (p in PAGES ? p : "measure") as Page;
    // a Measure collects views over five seconds of turning; leaving half way cancels it, nothing saved
    if (page !== "measure") this.cancelMeasure();
    const changed = page !== this.page;
    this.page = page;
    document.title = PAGES[page];
    if (page === "saved") this.loadReadings();
    if (changed) window.scrollTo(0, 0);
  }

  /* ====================================================== saved readings */
  async loadReadings() {
    try {
      const list = await api.listReadings();
      if (list) this.readings = list;
    } catch { /* the page still works without the list */ }
  }

  /** The number people see: 1 for the oldest saved reading, N for the newest,
      so deleting readings closes the gap. The internal id never changes (it
      names the image file); ids only grow, so ordering by id is saving order. */
  numberOf(id: number): number {
    return this.readings.filter(r => r.id < id).length + 1;
  }

  setSort(key: SortKey, dir: "asc" | "desc") {
    this.sort = { key, dir };
    try { localStorage.setItem(SORT_STORE, JSON.stringify(this.sort)); } catch { /* not remembered */ }
  }

  clickHeader(key: SortKey) {
    const s = this.sort;
    this.setSort(key, s.key === key ? (s.dir === "asc" ? "desc" : "asc") : firstDir(key));
  }

  async deleteReading(id: number) {        // no confirm, by design
    this.readingsMsg = "";
    const err = await api.deleteReading(id);
    if (err) this.readingsMsg = err;
    this.loadReadings();
  }

  async clearReadings() {
    const n = this.readings.length;
    if (!n || !confirm(`Delete all ${n} saved reading${n === 1 ? "" : "s"} and their images? This cannot be undone.`)) return;
    this.readingsMsg = "";
    const err = await api.clearReadings();
    if (err) this.readingsMsg = err;
    this.loadReadings();
  }
}

/* The slash is deliberate: "#measure" would make the browser scroll to an element with that id. */
const hashPage = () => location.hash.replace(/^#\/?/, "");

export const app = new App();
export { GOOD_AGREEMENT };
