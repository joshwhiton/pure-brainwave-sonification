"""EEG inputs. Each has .fs, .names, start(), stop(), and .q of (arrival_time, samples uV); None means ended."""
import json, queue, subprocess, threading, time
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
COUNTS_TO_UV = 4.5 / 24 / (2**23 - 1) * 1e6  # OpenBCI Cyton (ADS1299) at gain 24


def load_packets(path):
    """Cyton packet logs, JSON [[id, [8 counts]], ...] -> (n, 8) microvolts."""
    return np.array([p[1] for p in json.loads(Path(path).read_text())], dtype=np.float64) * COUNTS_TO_UV


class Playback:
    def __init__(self, path=None, start_s=30.0, loop=False):  # no path: a 2019 recording, not in the public version
        self.loop = loop
        if str(path).endswith(".npz"):  # raw EEG saved by one of these programs
            d = np.load(path)
            x, self.fs, self.names = d["eeg_uv"].astype(float), int(d["fs"]), [str(n) for n in d["names"]]
        else:  # .txt packet log
            if path is None:
                from recordings import RECORDING as path
            x, self.fs, self.names = load_packets(path), 250, [f"ch{i}" for i in range(8)]
        self.x, self.q, self.ev, self.gaps = x[int(start_s * self.fs):], queue.Queue(), threading.Event(), 0

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        t0, i = time.perf_counter(), 0
        while not self.ev.is_set() and i < len(self.x):
            due = int((time.perf_counter() - t0) * self.fs)
            if due > i:
                self.q.put((time.perf_counter(), self.x[i:due])); i = due
            if self.loop and i >= len(self.x):
                self.q.put("reset"); t0, i = time.perf_counter(), 0
            time.sleep(0.004)
        self.q.put(None)

    def stop(self):
        self.ev.set()


class Simulated:
    """Made-up EEG for trying things without a headset: noise that falls off with frequency, and 10 Hz alpha that comes and goes."""
    fs, names, gaps = 256, ["AF7", "AF8"], 0

    def __init__(self):
        n, rng = 120 * self.fs, np.random.default_rng(1)  # two minutes that join up end to start
        f, t = np.fft.rfftfreq(n, 1 / self.fs), np.arange(n) / self.fs
        shape = np.where(f >= .5, 1 / np.maximum(f, .5), 0)[:, None]
        x = np.fft.irfft(shape * (rng.normal(size=(len(f), 2)) + 1j * rng.normal(size=(len(f), 2))), n, axis=0)
        alpha = np.sin(2 * np.pi * 10 * t) * np.clip(np.sin(2 * np.pi * t / 20), 0, 1)  # about 10 s on, 10 s off
        self.x, self.q, self.ev = x / x.std(0) * 10 + 12 * alpha[:, None], queue.Queue(), threading.Event()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        t0, i = time.perf_counter(), 0
        while not self.ev.wait(0.004):
            due = int((time.perf_counter() - t0) * self.fs)
            if due > i:
                self.q.put((time.perf_counter(), self.x[np.arange(i, due) % len(self.x)])); i = due
        self.q.put(None)

    def stop(self):
        self.ev.set()


PRESETS = ("p20", "p21", "p1034", "p1035", "p1041", "p1042", "p1045")  # p20, p21: headset lights off


class BrainFlow:
    """BrainFlow in a separate, sandboxed process (see reader/sandbox.sb). Reconnects if the headset goes away."""

    def __init__(self, board, preset=None):
        self.preset = preset
        self.board, self.q, self.gaps, self.last_ts = board, queue.Queue(), 0, None
        self.ev, self.p = threading.Event(), None
        self.deadline = time.time() + 45
        threading.Thread(target=self._watch, daemon=True).start()
        try:
            hello = self._open()
        except RuntimeError as e:
            self.stop()
            raise SystemExit(f"headset: {e}\nIs it on, nearby, and does your terminal have Bluetooth permission?")
        self.fs, self.names = hello["fs"], hello["names"]

    def _open(self):
        rd = HERE / "reader"
        py = rd / ".venv/bin/python"
        self.deadline = time.time() + 45
        self.p = subprocess.Popen(
            ["/usr/bin/sandbox-exec", "-D", f"READER={rd}", "-D", f"PYROOT={py.resolve().parent.parent}",
             "-f", str(rd / "sandbox.sb"), str(py), "-I", "-B", str(rd / "reader.py"), self.board] + ([self.preset] if self.preset else []),
            stdout=subprocess.PIPE, text=True, cwd=rd, env={"PATH": "/usr/bin:/bin", "HOME": str(rd)})
        line = self.p.stdout.readline()
        hello = json.loads(line) if line else {"error": "the reader stopped before connecting"}
        if "error" in hello:
            raise RuntimeError(hello["error"])
        self.deadline = time.time() + 5
        return hello

    def _watch(self):  # no data for 5 s (45 s while connecting): end this reader
        while not self.ev.wait(0.5):
            if time.time() > self.deadline and self.p and self.p.poll() is None:
                self.p.kill()

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self.ev.is_set():
            try:
                for line in self.p.stdout:
                    m = json.loads(line)
                    if "error" in m:
                        print("headset:", m["error"], flush=True); break
                    self.deadline = time.time() + 5
                    for t in m["ts"]:  # timestamp jumps over 0.1 s count as gaps
                        if self.last_ts is not None and t - self.last_ts > 0.1:
                            self.gaps += 1
                        self.last_ts = t
                    self.q.put((time.perf_counter(), np.array(m["x"], float)))
            except ValueError:
                pass  # line cut short when the reader ended
            if self.ev.is_set():
                break
            print("headset lost; looking for it again...", flush=True)
            self._end()
            self.q.put("reset")
            while not self.ev.wait(3):
                try:
                    self._open(); self.last_ts = None
                    print("headset back", flush=True); break
                except (RuntimeError, ValueError):
                    self._end()
        self.q.put(None)

    def set_preset(self, preset):
        """Restart the reader with another headset setting; the reconnect loop brings it back."""
        self.preset = preset
        self.p.terminate()

    def _end(self):
        if self.p and self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                self.p.kill()

    def stop(self):
        self.ev.set()
        self._end()
