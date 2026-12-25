"""Brainwave 1.0: hear your own spectrum, live.

    ../../Shared/.venv/bin/python brainwave.py --source muse        # Muse S Athena
    ../../Shared/.venv/bin/python brainwave.py --source sample      # the sample: 2 minutes of real EEG, on repeat
    ../../Shared/.venv/bin/python brainwave.py --file NAME.npz      # another recording
    ../../Shared/.venv/bin/python brainwave.py --source simulated   # made-up EEG
    ../../Shared/.venv/bin/python brainwave.py --source synthetic   # fake signal, tests the sandboxed reader

While it runs: http://127.0.0.1:8765/ has the controls and the picture. ctl.py sends the same commands from a terminal
(mute left, bands alpha theta, baseline), textview.py shows the processed EEG.
"""
import argparse, json, os, queue, signal as os_signal, sys, threading, time
from collections import deque
from pathlib import Path
import numpy as np
from scipy import signal
from scipy.io import wavfile
from engine import ROUGH_UV, SR, Everything, Level, Pre
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Shared"))
from sources import PRESETS, BrainFlow, Playback, Simulated  # noqa: E402
from visualizations.server import VisualServer  # noqa: E402

HERE = Path(__file__).resolve().parent
RUN = HERE / "runtime"
SAMPLE = HERE / "sample-muse.npz"  # real EEG, two forehead sensors
BANDS = {"delta": (1, 4), "theta": (4, 8), "alpha": (8, 13), "beta": (13, 30), "gamma": (30, 45)}
SIDES = ("left", "right")
ARTIFACTS = {"off": float("inf"), "light": 150.0, "strong": 75.0}  # a side goes silent when it swings this many microvolts within a second
BASELINE_S, BASELINE_PCT = 15, 90  # clean seconds of rest; the baseline is what each frequency stays under 90% of that time


def write_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1))
    os.replace(tmp, path)


def demo_audio(a, fs, band, seconds):
    """Made-up EEG limited to one band, sent through the same analysis and sound as live EEG."""
    n = int((seconds + a.window + 1) * fs)
    x = np.random.default_rng().standard_normal(n + 4 * fs)
    x = signal.sosfilt(signal.butter(4, BANDS[band], "band", fs=fs, output="sos"), x)[4 * fs:]
    x *= 10 / x.std()
    s, blocks = Everything(a, fs, only=(1, 45)), []
    for i in range(s.n_fft, n, a.hop):
        s.analyse(x[i - s.n_fft:i])
        blocks.append(s.render())
    y = np.concatenate(blocks)[: int(seconds * SR)] * 0.7
    f = int(0.3 * SR)
    y[:f] *= np.linspace(0, 1, f); y[-f:] *= np.linspace(1, 0, f)
    return np.c_[y, y]


class View:
    """Once-a-second summary of the processed EEG."""

    def __init__(self, fs, names):
        self.fs, self.names, self.raw, self.flt = fs, names, deque(maxlen=2 * fs), deque(maxlen=2 * fs)
        self.hist = [deque(maxlen=60) for _ in names]

    def push(self, raw, flt):
        self.raw.extend(raw); self.flt.extend(flt)

    def snapshot(self, limit):
        if len(self.flt) < self.flt.maxlen:
            return None
        x, r = np.array(self.flt), np.array(self.raw)
        f = np.fft.rfftfreq(len(x), 1 / self.fs)
        w = np.hanning(len(x))[:, None]
        P = np.abs(np.fft.rfft(x * w, axis=0)) ** 2
        R = np.abs(np.fft.rfft((r - r.mean(0)) * w, axis=0)) ** 2
        out = {}
        for c, name in enumerate(self.names):
            bp = {b: float(P[(f >= lo) & (f < hi), c].sum()) + 1e-12 for b, (lo, hi) in BANDS.items()}
            db = {b: 10 * np.log10(p) for b, p in bp.items()}
            ptp, total = float(np.ptp(x[:, c])), sum(bp.values())
            line = float(R[((f > 49) & (f < 51)) | ((f > 59) & (f < 61)), c].sum() / (R[f > 1, c].sum() + 1e-12))
            flags = []
            if ptp < 1: flags.append("flat")
            if ptp >= limit: flags.append("blink or movement")
            if bp["gamma"] > bp["alpha"] and bp["gamma"] > bp["theta"]: flags.append("possible muscle")
            if line > 0.5: flags.append("mains hum")
            h = self.hist[c]
            base = {b: float(np.median([d[b] for d in h])) for b in BANDS} if len(h) >= 10 else None
            if not flags:
                h.append(db)
            a = (f >= 1) & (f <= 45)
            pk, _ = signal.find_peaks(P[a, c])
            top = pk[np.argsort(P[a, c][pk])[::-1][:3]]
            out[name] = {"share_pct": {b: round(100 * p / total, 1) for b, p in bp.items()},
                         "db_vs_recent_normal": {b: round(db[b] - base[b], 1) for b in BANDS} if base else None,
                         "top_peaks_hz": [float(v) for v in f[a][top]],
                         "peak_to_peak_uv": round(ptp, 1), "mains_share": round(line, 2), "flags": flags}
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["muse", "sample", "simulated", "synthetic"],
                    help="muse is live; sample is the included recording; simulated is made up in Python; synthetic goes through the headset reader")
    ap.add_argument("--file", help="play back this raw .npz recording (or a .txt Cyton packet log)")
    ap.add_argument("--loop", action="store_true", help="repeat the recording until stopped")
    ap.add_argument("--visual", action=argparse.BooleanOptionalAction, default=True,
                    help="serve the controls and picture at http://127.0.0.1:8765/ (this computer only); on unless --no-visual")
    ap.add_argument("--preset", choices=PRESETS, default="p21",
                    help="Muse setting; p21 turns the lights off, p1041 turns them on")
    ap.add_argument("--channels", nargs="+", help="names; default AF7 AF8 on Muse, first two otherwise")
    ap.add_argument("--window", type=float, default=1.0, help="seconds of EEG per moment of sound; 0.5 is the fast option")
    ap.add_argument("--octaves", type=float, default=4)
    ap.add_argument("--artifact_uv", type=float, default=ARTIFACTS["light"],
                    help="silence a side when it swings this many microvolts within a second; the page can change it while running")
    ap.add_argument("--volume", type=float, default=0.8)
    ap.add_argument("--duration", type=float, default=0)
    ap.add_argument("--no-audio", action="store_true")
    ap.add_argument("--record", help="save the sound as a WAV")
    ap.add_argument("--log", action="store_true", help="save raw EEG and the once-a-second summary under sessions/; without it, nothing is saved")
    a = ap.parse_args()
    a.agc = 10.  # seconds for automatic volume to recover (one band alone)

    if a.file and a.source:
        ap.error("use --file or --source, not both")
    if not a.file and not a.source:  # no default, so nobody takes a recording for their own brain
        ap.error("say what to play: --source muse (live), --source sample (the included recording) or --file NAME.npz")
    if a.source == "sample":
        a.file, a.loop = str(SAMPLE), True
    elif a.file:
        a.source = "playback"
    if a.file:
        src = Playback(a.file, 30 if a.file.endswith(".txt") else 0, a.loop)  # packet logs: skip the headset settling
    else:
        src = Simulated() if a.source == "simulated" else BrainFlow(a.source, a.preset if a.source == "muse" else None)
    fs = src.fs
    a.hop = 4 if fs == 256 else 3  # both give a whole number of audio samples
    if not a.channels:
        a.channels = ["AF7", "AF8"] if {"AF7", "AF8"} <= set(src.names) else src.names[:2]
    missing = [c for c in a.channels if c not in src.names]
    if missing:
        src.stop(); raise SystemExit(f"no channel {missing}; this source has {src.names}")
    idx = [src.names.index(c) for c in a.channels]
    pre = Pre(fs, (50,) if a.file and a.file.endswith(".txt") else (50, 60))
    volume = Level()  # shared, so a stronger side sounds stronger
    sons = [Everything(a, fs, volume) for _ in idx]
    spf = sons[0].spf
    if abs(a.hop / fs * SR - spf) > 1e-6:
        src.stop(); raise SystemExit(f"unsupported sample rate {fs}")
    pan = np.linspace(0, 1, len(idx)) if len(idx) > 1 else [0.5]
    lr = np.array([[np.cos(p * np.pi / 2), np.sin(p * np.pi / 2)] for p in pan]) / np.sqrt(len(idx))
    full_sons = sons
    view, view_lock = View(fs, src.names), threading.Lock()
    audio, stop = queue.Queue(maxsize=3), threading.Event()
    st = dict(underruns=0, holds=0, skips=0, rejected=0, frames=0, samples=0, mode="live", peak_backlog=0)
    S = dict(target=1.0, demo=None, pos=0, vol=a.volume, band=None, want=None, cal={}, calbuf=None, lag=0,
             mix=set(BANDS), sides=set(SIDES), base=None, base_on=False, basebuf=None, base_n=0)
    recent = deque(maxlen=30 * fs)  # last 30 s of raw EEG, saved only by "capture"
    rates, last_eeg = deque(maxlen=11), [time.time()]
    lat, rec = deque(maxlen=1000), []
    RUN.mkdir(exist_ok=True)
    cmd = RUN / "cmd.json"
    cmd.unlink(missing_ok=True)
    started, stamp = time.time(), time.strftime("%Y%m%d-%H%M%S")
    if a.log:
        (HERE / "sessions").mkdir(exist_ok=True)
    numbers = open(HERE / "sessions" / f"{stamp}-{a.source}.jsonl", "w") if a.log else None
    # raw EEG goes to disk as it arrives, so a crash can't lose the session; tidied into an .npz at the end
    raw_path = HERE / "sessions" / f"{stamp}-{a.source}-raw.f32"
    raw_log = open(raw_path, "wb") if a.log else None
    visual = None
    if a.visual:
        try:
            visual = VisualServer(8765)
        except OSError:
            print("no page: http://127.0.0.1:8765/ is already in use, probably by another Brainwave", flush=True)

    def bands_heard():
        """The bands playing now, or about to."""
        b = S["want"][0] if S["want"] else S["band"]
        return set(BANDS) & {b.removeprefix("solo ")} if b not in (None, "full") else set(S["mix"])

    def artifacts():
        return next((n for n, uv in ARTIFACTS.items() if uv == a.artifact_uv), f"{a.artifact_uv:g} µV")

    def controls():
        """What the page and agents need to show the state of every control."""
        return {"bands": [b for b in BANDS if b in bands_heard()], "sides": [s for s in SIDES if s in S["sides"]],
                "volume": S["vol"], "artifacts": artifacts(), "mode": st["mode"], "quiet": st["mode"] == "quiet",
                "baseline": "measuring" if S["basebuf"] is not None else "none" if S["base"] is None else "on" if S["base_on"] else "off",
                "baseline_s": int(S["base_n"] * spf / SR) if S["basebuf"] is not None else None, "baseline_of": BASELINE_S}

    def synth():
        nonlocal sons
        win = signal.windows.hann(sons[0].n_fft, sym=False)
        vol0 = S["vol"]
        block = 0  # counts blocks of sound, so the picture can keep time
        pending, ring, g, stalled = deque(), deque(maxlen=sons[0].n_fft), 0.0, 0
        primed, t0, arr = False, time.perf_counter(), time.perf_counter()
        target = int(0.06 * fs)  # about 60 ms of cushion for uneven Bluetooth delivery
        while not stop.is_set():
            while True:
                try:
                    item = src.q.get_nowait()
                except queue.Empty:
                    break
                if item is None:
                    stop.set(); break
                if isinstance(item, str):  # headset was lost: start clean when it returns
                    pre.zi = None; pending.clear(); ring.clear(); primed = False
                    with view_lock:
                        view.raw.clear(); view.flt.clear(); recent.clear()
                    continue
                last_eeg[0] = time.time()
                arr, x = item
                y = pre.push(x)
                with view_lock:
                    view.push(x, y); recent.extend(x)
                if a.log:
                    np.asarray(x, np.float32).tofile(raw_log); raw_log.flush()
                st["samples"] += len(x)
                pending.extend(y[:, idx])
            st["peak_backlog"] = max(st["peak_backlog"], len(pending))
            if not primed and len(pending) >= target:
                primed = True
            fresh = primed and len(pending) >= a.hop
            if fresh:
                stalled = 0
                # audio and EEG clocks differ; skip ahead one hop when the cushion grows
                k = a.hop
                if len(pending) > 2 * target + 2 * a.hop:
                    k = min(len(pending) - target, len(pending)); st["skips"] += 1
                for _ in range(k):
                    ring.append(pending.popleft())
            elif primed:
                st["holds"] += 1
                stalled += 1
            full = len(ring) == ring.maxlen
            if fresh and full:
                seg = np.asarray(ring)
                for c, s in enumerate(sons):
                    s.analyse(seg[:, c])
                st["rejected"] += any(s.rejected for s in sons)
                buf = S["basebuf"]
                if buf is not None and g <= 1e-6 and not any(s.rough for s in sons):  # rest, measured in silence
                    S["base_n"] += 1
                    if S["base_n"] % 8 == 0:
                        buf.append(np.abs(np.fft.rfft(seg * win[:, None], axis=0)))
                    if S["base_n"] * spf / SR >= BASELINE_S:
                        S["base"], S["base_on"], S["basebuf"] = np.percentile(buf, BASELINE_PCT, axis=0), True, None
                        S["target"] = S["after"]
                        st["mode"] = "live" if S["after"] else "quiet"
            if time.time() - last_eeg[0] > 0.25 + target / fs:  # EEG stopped: go silent, never keep playing old activity
                for s in sons:
                    s.last = []
            if S["want"] is not None and g <= 1e-6:  # change sound only while silent
                band, recal = S["want"]
                solo = BANDS.get(band[5:]) if band.startswith("solo ") else None
                hz = BANDS.get(band)
                S["want"], S["band"] = None, band
                if hz:
                    sons = [Everything(a, fs, band=hz) for _ in idx]
                    if band in S["cal"] and not recal:
                        for s, v in zip(sons, S["cal"][band]):
                            s.fixed = v
                        S["calbuf"] = None
                    else:
                        S["calbuf"], st["mode"] = [], f"calibrating {band}"
                else:
                    if solo:
                        sons = [Everything(a, fs, only=solo) for _ in idx]
                    else:
                        sons = full_sons
                        if recal:
                            volume.__init__()
                        for s in sons:
                            s.clear()
                    S["calbuf"] = None
                if S["calbuf"] is None and S["demo"] is None and S.get("after", 1.0):
                    S["target"], st["mode"] = 1.0, "live"
            ranges = None if S["band"] not in (None, "full") or len(S["mix"]) == len(BANDS) else [BANDS[b] for b in S["mix"]]
            for i, s in enumerate(sons):
                hear = "left" in S["sides"] if pan[i] < .5 else "right" in S["sides"] if pan[i] > .5 else True
                s.let_through(hear, ranges, S["base"][:, i] if S["base_on"] else None)
            live = np.zeros((spf, 2))
            for s, w in zip(sons, lr):
                live += s.render()[:, None] * w
            if visual:  # lag: how long this block waits before it leaves the speakers
                visual.publish({"session": started, "lag": S["lag"], "sound": S["band"] or "full", "level": round(float(g), 3),
                                "n": block, "hop": spf / SR, "controls": controls(),
                                "all": [[[round(float(f), 2), round(float(v), 4)] for f, v in s.playing()] for s in sons[:2]]})
                block += 1
            if S["calbuf"] is not None and fresh and full and not any(s.rough for s in sons):
                S["calbuf"].append([s.block_peak for s in sons])
                if len(S["calbuf"]) * spf / SR >= 20:  # clean seconds; resting level = a third of full scale
                    m = np.median(S["calbuf"][int(SR / spf):], axis=0) * 3 + 1e-9
                    for s, v in zip(sons, m):
                        s.fixed = float(v)
                    S["cal"][S["band"]], S["calbuf"] = [float(v) for v in m], None
                    S["target"], st["mode"] = 1.0, "live"
            g1 = g + np.clip(S["target"] - g, -spf / SR / 0.3, spf / SR / 0.3)
            live *= np.linspace(g, g1, spf)[:, None]
            g = g1
            d = S["demo"]
            if d is not None and g <= 1e-6:
                chunk = d[S["pos"]: S["pos"] + spf]
                live[: len(chunk)] += chunk
                S["pos"] += spf
                if S["pos"] >= len(d):
                    S["demo"], S["target"] = None, S.get("after", 1.0)
                    st["mode"] = "live" if S["target"] else "quiet"
            vol1 = S["vol"]
            blk = np.clip(live * np.linspace(vol0, vol1, spf)[:, None], -1, 1).astype(np.float32)
            vol0 = vol1
            while not stop.is_set():
                try:
                    audio.put((arr, len(pending) / fs, blk), timeout=0.2); break
                except queue.Full:
                    pass
            st["frames"] += 1
            if a.record:
                rec.append(blk)
            if a.no_audio:
                while not audio.empty():
                    audio.get()
                time.sleep(max(0, t0 + st["frames"] * spf / SR - time.perf_counter()))
            if a.duration and st["frames"] * spf / SR >= a.duration:
                stop.set()

    def handle(c):
        """Carry out one ctl.py command. Returns what happened; raises ValueError if it can't be done."""
        do = c.get("do")
        if S["basebuf"] is not None and do in ("resume", "band", "solo", "bands", "demo"):
            raise ValueError("measuring the baseline in silence; wait, or stop it with 'baseline off'")
        if do == "bands":
            want = set(BANDS) if c["bands"] == ["all"] else set(c["bands"])
            if not want <= set(BANDS):
                raise ValueError("bands: all " + " ".join(BANDS))
            alone = S["want"][0] if S["want"] else S["band"]
            S["mix"] = want
            if alone not in (None, "full"):  # one band alone has its own volume; go back to the steady one
                S["demo"], S["calbuf"], S["after"] = None, None, float(st["mode"] != "quiet")
                S["want"], S["target"] = ("full", False), 0.0
                st["mode"] = "switching" if S["after"] else "quiet"
            return "hearing " + (", ".join(b for b in BANDS if b in want) or "no bands")
        if do in ("mute", "unmute"):
            what = set(c["what"])
            if not what or not what <= {*BANDS, *SIDES}:
                raise ValueError("mute or unmute: " + " ".join([*BANDS, *SIDES]))
            change = (lambda now, x: now - x) if do == "mute" else (lambda now, x: now | x)
            if what & set(BANDS):
                handle({"do": "bands", "bands": sorted(change(bands_heard(), what & set(BANDS)))})
            S["sides"] = change(S["sides"], what & set(SIDES))
            k = controls()
            return f"hearing {', '.join(k['bands']) or 'no bands'}; {' and '.join(k['sides']) or 'neither side'}"
        if do == "baseline":
            to = c.get("to", "measure")
            if to == "off":
                if S["basebuf"] is not None:
                    S["basebuf"], S["target"] = None, S["after"]
                    st["mode"] = "live" if S["after"] else "quiet"
                    return "stopped measuring"
                S["base_on"] = False
                return "baseline off; hearing everything"
            if to == "on":
                if S["base"] is None:
                    raise ValueError("no baseline yet; measure one first")
                S["base_on"] = True
                return "hearing only what rises above the baseline"
            if to != "measure":
                raise ValueError("baseline: measure, on or off")
            if st["mode"] not in ("live", "quiet"):
                raise ValueError(f"can't measure now ({st['mode']}); try again in a moment")
            S["after"] = float(st["mode"] == "live")
            S["base_n"], S["target"], st["mode"], S["basebuf"] = 0, 0.0, "measuring baseline", []
            return f"measuring {BASELINE_S} clean seconds of baseline in silence; sit still. Then only what rises above it is heard"
        if do == "quiet" and S["basebuf"] is not None:
            S["after"] = 0.0
            return "quiet once the baseline is measured"
        if do == "quiet":
            S["demo"], S["target"], st["mode"] = None, 0.0, "quiet"
            return "quiet"
        if do == "resume":
            if S["calbuf"] is not None:
                raise ValueError("still setting this band's volume; the sound starts by itself when that is done")
            S["demo"], S["target"], st["mode"], S["after"] = None, 1.0, "live", 1.0
            return "live"
        if do == "stop":
            stop.set()
            return "stopping"
        if do == "artifacts":
            if c.get("to") not in ARTIFACTS:
                raise ValueError("artifacts: " + " ".join(ARTIFACTS))
            a.artifact_uv = ARTIFACTS[c["to"]]
            return "non-brain artifact reduction " + (
                "off; blinks, movement and muscle are all heard, and can be loud" if c["to"] == "off" else
                f"{c['to']}; a side goes silent when it swings {a.artifact_uv:g} µV or more")
        if do == "volume":
            S["vol"] = float(np.clip(c["value"], 0, 1))
            return f"volume {S['vol']:g}"
        if do == "preset":
            if a.source != "muse":
                raise ValueError("presets only work with the Muse")
            if c["preset"] not in PRESETS:
                raise ValueError("presets: " + " ".join(PRESETS))
            src.set_preset(c["preset"])
            return f"preset {c['preset']}; the headset reconnects, which takes some seconds"
        if do == "capture":
            path = HERE / "sessions" / f"capture-{c['name']}.npz"
            if path.exists():
                raise ValueError(f"{path.name} already exists; pick another name")
            with view_lock:
                raw = np.array(recent)
            if not len(raw):
                raise ValueError("no EEG to save yet")
            path.parent.mkdir(exist_ok=True)
            np.savez_compressed(path, eeg_uv=raw, fs=fs, names=src.names, preset=getattr(src, "preset", None) or "default")
            return f"saved the last {len(raw) / fs:.0f} s to sessions/{path.name}"
        if do == "band":
            band = c["band"]
            if band not in (*BANDS, "full"):
                raise ValueError("bands: full " + " ".join(BANDS))
            if band == "full":
                S["mix"] = set(BANDS)
            measure = band in BANDS and (c.get("recalibrate") or band not in S["cal"])
            S["demo"], S["target"], S["after"] = None, 0.0, 1.0
            st["mode"] = "switching"
            S["want"] = (band, bool(c.get("recalibrate")))
            return f"switching to {band}" + (
                "; first 20 clean seconds of silence to set its volume" if measure else "")
        if do == "solo":
            if c["band"] not in BANDS:
                raise ValueError("bands: " + " ".join(BANDS))
            S["demo"], S["target"], S["after"] = None, 0.0, 1.0
            st["mode"], S["want"] = "switching", ("solo " + c["band"], False)
            return f"only {c['band']}, automatic volume; 'band full' brings the rest back"
        if do == "demo":
            if c["band"] not in BANDS:
                raise ValueError("bands: " + " ".join(BANDS))
            if S["calbuf"] is not None:
                raise ValueError("still setting this band's volume; try again when the sound starts")
            sec = float(np.clip(c.get("seconds", 6), 1, 30))
            y = demo_audio(a, fs, c["band"], sec)
            if st["mode"] in ("live", "quiet"):
                S["after"] = float(st["mode"] == "live")
            S["pos"], S["demo"], S["target"], st["mode"] = 0, y, 0.0, f"demo {c['band']} (made-up signal)"
            return f"playing {sec:g} s of made-up {c['band']}, then back to {'live' if S['after'] else 'quiet'}"
        raise ValueError(f"unknown command {do}")

    def control():
        last = 0
        while not stop.is_set():
            time.sleep(0.05)
            while visual and not visual.asked.empty():
                c, answer = visual.asked.get()
                try:
                    answer.put((True, handle(c)))
                except Exception as e:
                    answer.put((False, str(e)))
            if cmd.exists():
                c = {}
                try:
                    c = json.loads(cmd.read_text()); cmd.unlink()
                    reply = {"ok": True, "message": handle(c)}
                except Exception as e:  # keep the session running
                    cmd.unlink(missing_ok=True)
                    reply = {"ok": False, "message": f"{type(e).__name__}: {e}"}
                    print("bad command:", reply["message"], flush=True)
                write_json(RUN / "reply.json", {"id": c.get("id") if isinstance(c, dict) else None, **reply})
            if time.time() - last >= 1:
                last = time.time()
                with view_lock:
                    v = view.snapshot(min(a.artifact_uv, ROUGH_UV))
                quiet_s = last - last_eeg[0]
                if quiet_s > 2:
                    v = None
                rates.append((last, st["samples"]))
                n = max(1, st["frames"])
                status = {
                    "time": last, "source": a.source, "fs": fs, "hearing": a.channels, "mode": "no signal from headset" if quiet_s > 2 else st["mode"],
                    "sound": S["band"] or "full", "controls": controls(),
                    "calibrated_s": round(len(S["calbuf"]) * spf / SR) if S["calbuf"] is not None else None,
                    "running_s": round(last - started, 1), "measured_fs": round((st["samples"] - rates[0][1]) / max(last - rates[0][0], 1e-9), 1),
                    "audio_delay_ms": round(1000 * float(np.median(lat))) if lat else None,
                    "underruns": st["underruns"], "holds": st["holds"], "skips": st["skips"], "eeg_gaps": src.gaps,
                    "rejected_pct": round(100 * st["rejected"] / n, 1), "channels": v}
                write_json(RUN / "status.json", status)
                if numbers:
                    numbers.write(json.dumps(status) + "\n"); numbers.flush()

    def hang_up(*_):  # closing the Terminal window ends the session properly
        raise KeyboardInterrupt
    os_signal.signal(os_signal.SIGHUP, hang_up); os_signal.signal(os_signal.SIGTERM, hang_up)
    src.start()
    if visual:
        print("controls and picture:", visual.url, flush=True)
    print(f"Brainwave 1.0: {a.source}, {fs} Hz, hearing {a.channels}{'' if a.source == 'muse' else '. NOT LIVE'}. Ctrl-C stops.", flush=True)
    th = threading.Thread(target=synth, daemon=True); th.start()
    threading.Thread(target=control, daemon=True).start()
    try:
        if a.no_audio:
            th.join()
        else:
            import sounddevice as sd

            def cb(out, frames, t, status):
                if status.output_underflow:
                    st["underruns"] += 1
                try:
                    arr, back, y = audio.get_nowait()
                    out[:] = y
                    lat.append(time.perf_counter() - arr + back + t.outputBufferDacTime - t.currentTime)
                except queue.Empty:
                    out.fill(0); st["underruns"] += 1
            while audio.qsize() < 3 and th.is_alive():
                time.sleep(0.005)
            with sd.OutputStream(samplerate=SR, channels=2, blocksize=spf, dtype="float32", latency="low", callback=cb) as o:
                S["lag"] = round(1000 * (3 * spf / SR + o.latency))
                print("output:", sd.query_devices(o.device)["name"], f"device latency {1000 * o.latency:.0f} ms", flush=True)
                while th.is_alive():
                    th.join(0.2)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set(); src.stop(); th.join(2)
        if a.record and rec:
            wavfile.write(a.record, SR, np.concatenate(rec))
        if raw_log:
            raw_log.close()
            raw = np.fromfile(raw_path, np.float32).reshape(-1, len(src.names))
            if len(raw):
                np.savez_compressed(raw_path.with_name(f"{stamp}-{a.source}.npz"), eeg_uv=raw, fs=fs, names=src.names,
                                    started=started, preset=getattr(src, "preset", None) or "default")
            raw_path.unlink()
        if visual:
            visual.close()
        print({**st, "eeg_gaps": src.gaps, "delay_ms": round(1000 * float(np.median(lat))) if lat else None})


if __name__ == "__main__":
    main()
