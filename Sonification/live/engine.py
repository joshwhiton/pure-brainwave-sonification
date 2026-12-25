"""The sound: every frequency in the EEG, at its own pitch and strength, four octaves up."""
import numpy as np
from scipy import signal

SR = 48000
ROUGH_UV = 150.0  # a swing this big within a second is not brain activity; never measure volume or rest from it, even when it is heard


class Pre:
    """Causal 1-45 Hz bandpass and mains notches."""

    def __init__(self, fs, mains):
        self.sos = [signal.butter(2, [1, 45], "band", fs=fs, output="sos")]
        for m in mains:
            for f in (m, 2 * m):
                if f < fs / 2:
                    self.sos.append(signal.tf2sos(*signal.iirnotch(f, 30, fs)))
        self.zi = None

    def push(self, x):
        if self.zi is None:
            self.zi, x0 = [], x[0]
            for s in self.sos:  # settle every stage on the DC level that reaches it
                self.zi.append(signal.sosfilt_zi(s)[:, :, None] * x0[None, None, :])
                x0 = x0 * np.prod(s[:, :3].sum(1) / s[:, 3:].sum(1))
        for j, s in enumerate(self.sos):
            x, self.zi[j] = signal.sosfilt(s, x, axis=0, zi=self.zi[j])
        return x


class Level:
    """One steady volume for both sides, set from the first clean seconds and then left alone, so louder means stronger."""

    def __init__(self, seconds=10):
        self.seconds, self.t, self.peaks, self.ref = seconds, 0.0, [], None

    def hear(self, peak, dt):
        if self.t < self.seconds:
            self.t += dt
            self.peaks.append(peak)
            self.ref = 3 * float(np.median(self.peaks)) + 1e-9  # typical activity plays at a third of full volume


class Everything:
    """Every step of the analysis gets a sine at its instantaneous frequency (reassignment) and its measured strength.
    Nothing is picked, tracked, smoothed, tilted or added. After the 2019 version programmed by CJ Carr."""

    def __init__(self, a, fs, volume=None, band=None, only=None):
        """volume: a Level shared by both sides. band: (lo, hi) Hz at a fixed volume measured at rest.
        only: (lo, hi) Hz with automatic volume, so a quiet band can be heard."""
        self.a, self.fs, self.volume, self.band, self.only, self.fixed = a, fs, volume, band, only, None
        self.n_fft, self.spf = round(a.window * fs), round(a.hop / fs * SR)
        self.win = signal.windows.hann(self.n_fft, sym=False)
        self.dwin = np.gradient(self.win) * fs
        self.freqs = np.fft.rfftfreq(self.n_fft, 1 / fs)
        lo, hi = band or only or (1, 45)
        self.lo, self.hi = lo, hi
        self.bins = np.flatnonzero((self.freqs >= lo - 1) & (self.freqs <= hi + 1) & (self.freqs > 0))
        self.center = np.exp(1j * np.pi * self.freqs[self.bins] * self.n_fft / fs)  # phase at the middle of the window
        self.scale = round(2 ** a.octaves)
        self.ramp = np.arange(1, self.spf + 1)[:, None] / self.spf
        self.rel = np.exp(-self.spf / (a.agc * SR))
        self.on, self.ranges, self.floor, self.rough = True, None, None, False
        self.clear()

    def clear(self):
        n = len(self.bins)
        self.w = self.w1 = np.ones(n)  # how much of each sine is let through
        self.f, self.f1, self.m, self.m1 = (np.zeros(n) for _ in range(4))
        self.ph, self.ph1, self.gain, self.block_peak, self.rejected, self.fresh = np.zeros(n), np.zeros(n), 0.0, 0.0, False, False

    @property
    def last(self):
        return self.m1

    @last.setter
    def last(self, _):  # set to [] when EEG stops: fade to silence
        self.m1 = np.zeros(len(self.bins))
        self.fresh = False

    def let_through(self, on, ranges, floor):
        """on: False mutes this side. ranges: [(lo, hi)] Hz to hear, or None for all. floor: strength at each step of the FFT
        that has to be exceeded, only the part above it is heard, or None. The volume is set as if nothing were left out."""
        self.on, self.ranges, self.floor = on, ranges, floor

    def _weights(self):
        w = np.full(len(self.bins), float(self.on))
        if self.ranges is not None:
            f = self.f1 / self.scale
            w *= np.any([(f >= lo) & ((f < hi) | (hi >= 45)) for lo, hi in self.ranges] or [np.zeros(len(w), bool)], axis=0)
        if self.floor is not None:
            w *= np.clip(1 - self.floor[self.bins] / np.maximum(self.m1, 1e-12), 0, 1)
        return w

    def analyse(self, seg):
        swing = np.ptp(seg)
        self.rejected = bool(swing >= self.a.artifact_uv)  # may change while running
        self.rough = self.rejected or bool(swing >= ROUGH_UV)
        if self.rejected:
            self.last = []
            return
        X, Xd = np.fft.rfft(seg * self.win)[self.bins], np.fft.rfft(seg * self.dwin)[self.bins]
        m = np.abs(X)
        f = self.freqs[self.bins] - np.imag(Xd * np.conj(X)) / (m ** 2 + 1e-20) / (2 * np.pi)
        inside = (f >= self.lo) & (f <= self.hi)
        self.m1, self.f1 = m * inside, np.where(inside, f, np.clip(f, self.lo, self.hi)) * self.scale
        self.ph1 = self.scale * np.angle(X * self.center)
        self.fresh = True

    def playing(self):
        """(frequency, loudness) of every sine as it sounds now. Loudness 1 is a typical peak of the whole sound."""
        ref = self.volume.ref if self.volume is not None else self.fixed if self.band else 3 * self.gain
        k = 3 / ref if ref else 0.0
        return [(f / self.scale, k * m) for f, m in zip(self.f, self.m * self.w)]

    def render(self):
        """One block, gliding from the last measurement to the newest."""
        n = self.spf
        new = (self.m == 0) & (self.m1 > 0)
        f0 = np.where(new, self.f1, self.f)
        f1 = np.where(self.m1 > 0, self.f1, f0)
        turn = 2 * np.pi * (f0 + (f1 - f0) * self.ramp).cumsum(0) / SR
        if self.fresh:  # keep each sine in step with the EEG itself, so neighbors add up as they do there
            self.ph = np.where(new, self.ph1 - turn[-1], self.ph)
            off = (self.ph1 - self.ph - turn[-1] + np.pi) % (2 * np.pi) - np.pi
            turn = turn + off * self.ramp
        each = np.sin(self.ph + turn) * (self.m + (self.m1 - self.m) * self.ramp)
        full = out = each.sum(1)
        if self.on and self.ranges is None and self.floor is None:
            self.w1 = np.ones(len(self.bins))
        elif self.m1.any():  # while fading to silence, keep the last weights
            self.w1 = self._weights()
        if (self.w < 1).any() or (self.w1 < 1).any():
            out = (each * (self.w + (self.w1 - self.w) * self.ramp)).sum(1)
        self.ph = (self.ph + turn[-1]) % (2 * np.pi)
        self.f, self.m, self.w, self.fresh = f1, self.m1, self.w1, False
        pk = self.block_peak = float(np.abs(full).max())
        if self.volume is not None:
            if pk > 0 and not self.rough:
                self.volume.hear(pk, n / SR)
            g0, self.gain = self.gain, 1 / self.volume.ref if self.volume.ref else 0.0
            return np.tanh(out * (g0 + (self.gain - g0) * self.ramp[:, 0]))
        if self.band:
            return np.tanh(out / self.fixed) if self.fixed else np.zeros(n)
        g0, self.gain = self.gain, max(pk, self.gain * self.rel, 1e-9)
        g0 = g0 or self.gain
        return np.clip(out / (g0 + (self.gain - g0) * self.ramp[:, 0]), -1, 1)
