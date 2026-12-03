"""MacStageBar Opus promo - original synthesized ambient score + frame-synced UI sound design."""
import math
import wave
import numpy as np

import timeline as TL
from timeline import T, CLICKS, KEYCAPS, HOVERS, DURATION, strip_scale

SR = 48000
N = int(DURATION * SR)
rng = np.random.default_rng(2026)


def midi(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


class Bus:
    def __init__(self):
        self.L = np.zeros(N, np.float64)
        self.R = np.zeros(N, np.float64)

    def add(self, sig, start, pan=0.0, gain=1.0):
        i0 = int(round(start * SR))
        if i0 >= N:
            return
        if i0 < 0:
            sig = sig[-i0:]
            i0 = 0
        n = min(len(sig), N - i0)
        if n <= 0:
            return
        a = (pan + 1) * math.pi / 4
        self.L[i0:i0 + n] += sig[:n] * math.cos(a) * gain
        self.R[i0:i0 + n] += sig[:n] * math.sin(a) * gain

    def add_st(self, l, r, start, gain=1.0):
        i0 = int(round(start * SR))
        n = min(len(l), N - i0)
        self.L[i0:i0 + n] += l[:n] * gain
        self.R[i0:i0 + n] += r[:n] * gain


def tt(dur):
    return np.arange(int(dur * SR)) / SR


def band_noise(n, lo, hi, seed=None):
    r = np.random.default_rng(seed) if seed is not None else rng
    x = r.standard_normal(n)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    shape = np.exp(-0.5 * ((np.log(np.maximum(f, 1)) - np.log(math.sqrt(lo * hi))) / (0.5 * math.log(hi / lo) + 1e-6)) ** 2)
    y = np.fft.irfft(X * shape, n)
    return y / (np.abs(y).max() + 1e-9)


def env_adsr(n, a, d_tau):
    t = np.arange(n) / SR
    e = np.minimum(1, t / max(a, 1e-4)) * np.exp(-np.maximum(0, t - a) / d_tau)
    return e


# ----------------------------------------------------------------------------
# Instruments
# ----------------------------------------------------------------------------

def pad_note(f, dur, seed):
    t = tt(dur)
    r = np.random.default_rng(seed)
    out = np.zeros_like(t)
    for det in (-7, 0, 6):
        ff = f * 2 ** (det / 1200)
        ph = r.uniform(0, 6.28)
        lfo = 1 + 0.002 * np.sin(2 * np.pi * r.uniform(0.1, 0.25) * t + ph)
        for h in range(1, 7):
            out += np.sin(2 * np.pi * ff * h * t * lfo + ph * h) / h ** 1.7
    return out / 9.0


def pluck(f, dur=1.4, bright=1.0):
    t = tt(dur)
    e = env_adsr(len(t), 0.004, 0.32)
    s = np.sin(2 * np.pi * f * t) + 0.35 * bright * np.sin(4 * np.pi * f * t) * np.exp(-t / 0.12) \
        + 0.12 * np.sin(6 * np.pi * f * t) * np.exp(-t / 0.06)
    return s * e


def bell(f, dur=2.6):
    t = tt(dur)
    s = (np.sin(2 * np.pi * f * t) * np.exp(-t / 1.1) + 0.4 * np.sin(2 * np.pi * f * 2.76 * t) * np.exp(-t / 0.35)
         + 0.2 * np.sin(2 * np.pi * f * 5.4 * t) * np.exp(-t / 0.12))
    return s * np.minimum(1, t / 0.003)


def kick(dur=0.5, f0=95, f1=42):
    t = tt(dur)
    f = f1 + (f0 - f1) * np.exp(-t / 0.045)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t / 0.16) * np.minimum(1, t / 0.002)


def boom(dur=2.2):
    t = tt(dur)
    f = 34 + 46 * np.exp(-t / 0.25)
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * np.exp(-t / 0.8) + 0.5 * band_noise(len(t), 60, 400, 5) * np.exp(-t / 0.18)
    return s * np.minimum(1, t / 0.004)


def whoosh(dur, lo0, hi0, lo1, hi1, seed=1):
    n = int(dur * SR)
    t = np.arange(n) / n
    a = band_noise(n, lo0, hi0, seed)
    b = band_noise(n, lo1, hi1, seed + 1)
    w = 0.5 - 0.5 * np.cos(np.pi * t)
    env = np.sin(np.pi * np.clip(t, 0, 1)) ** 1.6
    return (a * (1 - w) + b * w) * env


def click_snd(f=2100, dur=0.06):
    t = tt(dur)
    s = np.sin(2 * np.pi * f * t) * np.exp(-t / 0.012) * 0.7
    s += band_noise(len(t), 2000, 9000, 9) * np.exp(-t / 0.004) * 0.6
    s += np.sin(2 * np.pi * 380 * t) * np.exp(-t / 0.02) * 0.5
    return s


def tick(f=3200, dur=0.05, tau=0.01):
    t = tt(dur)
    return np.sin(2 * np.pi * f * t) * np.exp(-t / tau) * np.minimum(1, t / 0.0008)


def thud(dur=0.25):
    t = tt(dur)
    f = 70 + 80 * np.exp(-t / 0.03)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t / 0.07)


def glide(f0, f1, dur=0.35):
    t = tt(dur)
    f = f0 * (f1 / f0) ** np.clip(t / (dur * 0.5), 0, 1)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return (np.sin(ph) + 0.25 * np.sin(2 * ph)) * env_adsr(len(t), 0.006, 0.11)


def riser(dur):
    n = int(dur * SR)
    t = np.arange(n) / n
    nz = band_noise(n, 800, 9000, 33) * t ** 2.2
    f = 300 * 2 ** (2.5 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return nz * 0.7 + 0.25 * np.sin(ph) * t ** 3


# ----------------------------------------------------------------------------
# Score
# ----------------------------------------------------------------------------
CHORDS = [  # (start, root midi, pad notes)
    (0.0, 38, [50, 54, 57, 61, 64]),          # Dmaj9
    (4.25, 35, [47, 50, 54, 57, 61]),         # Bm9
    (8.6, 31, [43, 47, 50, 54, 61]),          # Gmaj7#11
    (12.0, 33, [45, 52, 57, 61, 64]),         # Asus2/6
    (15.6, 30, [42, 45, 49, 52, 57]),         # F#m7
    (19.9, 31, [43, 47, 50, 54, 57]),         # Gmaj9
    (22.2, 33, [45, 49, 52, 57, 64]),         # A
    (24.4, 38, [50, 57, 61, 64, 66, 69]),     # Dmaj9 (finale)
]
BEAT = 0.6


def build_music(mus):
    xf = 0.9
    for i, (st, root, notes) in enumerate(CHORDS):
        en = CHORDS[i + 1][0] if i + 1 < len(CHORDS) else DURATION
        s0 = max(0.0, st - xf / 2)
        dur = en - s0 + xf
        n = int(dur * SR)
        t = np.arange(n) / SR
        e = np.minimum(1, t / xf) * np.clip((dur - t) / xf, 0, 1)
        e = 0.5 - 0.5 * np.cos(np.pi * e)
        pad = np.zeros(n)
        for j, m in enumerate(notes):
            pad += pad_note(midi(m), dur, i * 10 + j) * (1.0 if j < 4 else 0.7)
        lvl = 0.085 if st < 4.25 else (0.075 if st < 24.4 else 0.1)
        mus.add(pad * e, s0, pan=-0.25, gain=lvl)
        mus.add(np.roll(pad, 311) * e, s0, pan=0.25, gain=lvl)
        # sub bass
        b = np.sin(2 * np.pi * midi(root + 12) * t) + 0.3 * np.sin(2 * np.pi * midi(root + 24) * t)
        mus.add(b * e, s0, gain=0.07 if st >= 4.0 else 0.04)
    # arpeggio (8ths) during the demo
    pattern = [0, 2, 1, 3, 2, 4, 3, 1]
    k = 0
    t = 4.25
    while t < 24.3:
        ch = [c for c in CHORDS if c[0] <= t + 1e-6][-1]
        notes = ch[2]
        m = notes[pattern[k % 8] % len(notes)] + 12
        g = 0.05 * (1.0 if k % 2 == 0 else 0.7) * min(1, (t - 4.25) / 1.2)
        mus.add(pluck(midi(m)), t, pan=-0.35 if k % 2 == 0 else 0.35, gain=g)
        k += 1
        t += BEAT / 2
    # soft pulse kick & hats
    t = 4.25
    i = 0
    while t < 24.35:
        mus.add(kick(), t, gain=0.16 if i % 4 == 0 else 0.1)
        if t >= 8.6:
            hh = band_noise(int(0.05 * SR), 6000, 14000, 100 + i) * np.exp(-np.arange(int(0.05 * SR)) / SR / 0.012)
            mus.add(hh, t + BEAT / 2, pan=0.2, gain=0.022)
        t += BEAT
        i += 1


def build_sfx(fx):
    # --- hero
    fx.add(riser(0.5), 0.0, gain=0.10)
    fx.add(boom(), T['hero_icon'] + 0.1, gain=0.34)
    for j, m in enumerate([74, 81, 86]):
        fx.add(bell(midi(m)), T['hero_icon'] + 0.1, pan=(-0.4, 0.4, 0)[j], gain=0.05)
    penta = [74, 76, 78, 81, 83, 86, 88, 90, 93, 95, 98]
    for i, m in enumerate(penta):
        fx.add(bell(midi(m), 1.6), T['hero_title'] + i * 0.05 + 0.08, pan=-0.6 + 1.2 * i / 10, gain=0.018)
    fx.add(whoosh(0.8, 300, 1200, 900, 4000, 3), T['hero_sub'] - 0.1, gain=0.05)
    fx.add(glide(660, 990, 0.3), T['hero_chip1'] + 0.05, pan=-0.2, gain=0.06)
    fx.add(glide(740, 1110, 0.3), T['hero_chip2'] + 0.05, pan=0.2, gain=0.06)
    fx.add(whoosh(1.0, 4000, 9000, 8000, 15000, 7), T['hero_shine'], pan=0.0, gain=0.035)
    # transition into desktop
    l = whoosh(1.0, 150, 600, 600, 3000, 11)
    fx.add(l, T['to_desk'] - 0.1, pan=0.0, gain=0.22)
    fx.add(boom(1.6), T['to_desk'] + 0.6, gain=0.18)
    # strip entrance
    for i in range(4):
        fx.add(whoosh(0.35, 1500, 4000, 2500, 7000, 20 + i), T['strip_in'] + i * 0.07, pan=-0.8, gain=0.05)
    # hovers
    for name, wins in HOVERS.items():
        for (t0, t1) in wins:
            fx.add(tick(3400, 0.06, 0.012), t0 + 0.02, pan=-0.7, gain=0.05)
    # clicks
    pans = [-0.75, 0.55, -0.8, -0.7, -0.8]
    for tc, p in zip(CLICKS, pans):
        fx.add(click_snd(), tc, pan=p, gain=0.22)
    # crossing flight (two whooshes crossing in stereo)
    w1 = whoosh(1.1, 300, 1500, 1200, 6000, 41)
    w2 = whoosh(1.1, 1200, 5000, 250, 1000, 42)
    n = len(w1)
    pan_t = np.linspace(0, 1, n)
    for sig, p0, p1, g in ((w1, -0.8, 0.5, 0.2), (w2, 0.5, -0.8, 0.15)):
        a = ((p0 + (p1 - p0) * pan_t) + 1) * math.pi / 4
        fx.add_st(sig * np.cos(a), sig * np.sin(a), T['fly1'], gain=g)
    fx.add(thud(), T['fly1'] + 0.5, pan=0.3, gain=0.18)
    fx.add(tick(1800, 0.08, 0.02), T['fly1'] + 0.5, pan=-0.8, gain=0.05)
    # minimize: descending whoosh to the left + pop
    wm = whoosh(0.85, 1500, 6000, 200, 900, 51)
    a = ((0.5 + (-0.85 - 0.5) * np.linspace(0, 1, len(wm))) + 1) * math.pi / 4
    fx.add_st(wm * np.cos(a), wm * np.sin(a), T['min_start'], gain=0.2)
    fx.add(glide(900, 520, 0.3), T['min_start'] + 0.42, pan=-0.8, gain=0.08)
    for i in range(4):
        fx.add(tick(2600 - i * 200, 0.05, 0.01), T['min_start'] + 0.3 + i * 0.04, pan=-0.8, gain=0.025)
    # restore
    wr = whoosh(0.85, 300, 1200, 1200, 5000, 61)
    a = ((-0.85 + 1.35 * np.linspace(0, 1, len(wr))) + 1) * math.pi / 4
    fx.add_st(wr * np.cos(a), wr * np.sin(a), T['restore'], gain=0.17)
    fx.add(thud(), T['restore'] + 0.45, pan=0.2, gain=0.13)
    # merge
    for t0, _t1, lab in KEYCAPS:
        fx.add(tick(1200, 0.07, 0.015), t0 + 0.02, pan=-0.5, gain=0.07)
    wg = whoosh(0.95, 400, 2000, 900, 4500, 71)
    a = ((-0.8 + 1.5 * np.linspace(0, 1, len(wg))) + 1) * math.pi / 4
    fx.add_st(wg * np.cos(a), wg * np.sin(a), T['merge'], gain=0.17)
    fx.add(glide(587, 880, 0.4), T['merge'] + 0.42, pan=0.4, gain=0.09)
    fx.add(glide(880, 1175, 0.4), T['merge'] + 0.52, pan=0.5, gain=0.06)
    # split: three plucks fanning out
    for i, (m, p) in enumerate(((81, -0.85), (85, -0.75), (88, -0.65))):
        fx.add(pluck(midi(m), 1.0, 1.4), T['split'] + 0.05 + i * 0.08, pan=p, gain=0.08)
    fx.add(whoosh(0.6, 3000, 8000, 5000, 12000, 81), T['split'], pan=-0.7, gain=0.06)
    # resize: handle appears, press, ticks, release
    fx.add(tick(2400, 0.06, 0.015), T['handle_in'] + 0.05, pan=-0.7, gain=0.05)
    fx.add(click_snd(1500), T['drag_start'], pan=-0.7, gain=0.16)
    last = 100
    for i in range(int((T['drag_end'] - T['drag_start']) * 240)):
        t = T['drag_start'] + i / 240
        pct = int(round(strip_scale(t) * 100))
        if abs(pct - last) >= 2:
            last = pct
            fx.add(tick(1800 + (pct - 90) * 30, 0.03, 0.006), t, pan=-0.7, gain=0.05)
    fx.add(click_snd(1300), T['drag_end'], pan=-0.7, gain=0.14)
    # finale
    fx.add(riser(0.7), T['outro'] - 0.2, gain=0.08)
    fx.add(whoosh(1.2, 120, 500, 500, 2500, 91), T['outro'], gain=0.2)
    fx.add(boom(2.6), T['lockup'], gain=0.3)
    for j, m in enumerate([74, 78, 81, 86, 90]):
        fx.add(bell(midi(m), 3.0), T['lockup'] + 0.02 + j * 0.03, pan=-0.5 + 0.25 * j, gain=0.04)
    for i in range(6):
        fx.add(tick(2000 + i * 180, 0.08, 0.02), T['tiles'] + i * 0.08 + 0.05, pan=-0.7 + 0.28 * i, gain=0.04)
    for i in range(3):
        fx.add(glide(700 + i * 120, 1000 + i * 160, 0.3), T['chips'] + i * 0.1 + 0.05, pan=-0.3 + 0.3 * i, gain=0.045)
    fx.add(whoosh(1.1, 4000, 9000, 8000, 15000, 97), T['lock_shine'], gain=0.04)


def reverb(L, R, seconds=2.4, pre=0.018):
    n_ir = int(seconds * SR)
    t = np.arange(n_ir) / SR
    irs = []
    for s in (1, 2):
        x = np.random.default_rng(500 + s).standard_normal(n_ir) * np.exp(-t / 0.55)
        X = np.fft.rfft(x)
        f = np.fft.rfftfreq(n_ir, 1 / SR)
        X *= 1 / (1 + (f / 5500) ** 2)
        x = np.fft.irfft(X, n_ir)
        x[:int(pre * SR)] = 0
        irs.append(x / np.sqrt(np.sum(x ** 2)))
    nfft = 1 << int(math.ceil(math.log2(N + n_ir)))
    out = []
    for sig, ir in ((L, irs[0]), (R, irs[1])):
        y = np.fft.irfft(np.fft.rfft(sig, nfft) * np.fft.rfft(ir, nfft), nfft)[:N]
        out.append(y)
    return out


def build(path):
    mus, fx = Bus(), Bus()
    build_music(mus)
    build_sfx(fx)
    # sidechain-ish ducking of pads under kick pulse
    rl, rr = reverb(mus.L * 0.6 + fx.L * 0.35, mus.R * 0.6 + fx.R * 0.35)
    L = mus.L + fx.L + rl * 0.55
    R = mus.R + fx.R + rr * 0.55
    t = np.arange(N) / SR
    fade = np.clip(t / 0.25, 0, 1) * np.clip((DURATION - t) / 0.9, 0, 1)
    L *= fade
    R *= fade
    peak = max(np.abs(L).max(), np.abs(R).max())
    L, R = L / peak * 1.25, R / peak * 1.25
    L, R = np.tanh(L), np.tanh(R)
    peak = max(np.abs(L).max(), np.abs(R).max())
    g = 10 ** (-1.0 / 20) / peak
    L, R = L * g, R * g
    data = np.empty(2 * N, np.int16)
    data[0::2] = np.clip(L * 32767, -32768, 32767).astype(np.int16)
    data[1::2] = np.clip(R * 32767, -32768, 32767).astype(np.int16)
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data.tobytes())
    return path


if __name__ == '__main__':
    import sys
    build(sys.argv[1] if len(sys.argv) > 1 else 'audio_test.wav')
