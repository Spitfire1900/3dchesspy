"""Generate the 'shrine' (Bajoran Shrine) ambience pack: assets/music/shrine/ambience.wav.

One 300 s mono 22050 Hz 16-bit loop of music + environment, synthesised from scratch with numpy
(additive/FM oscillators, formant 'choir', Karplus-Strong plucks, filtered noise, FFT reverb).
Deterministic (fixed seeds). Needs numpy (tooling only, not a runtime dependency).

The whole mix is built on a *circular* timeline: every event that runs past the end wraps into the
head, drones use frequencies with a whole number of cycles per loop, noise beds and the reverb are
filtered with circular FFTs, and every layer's level curve has the same value at both ends. So the
loop seam is mathematically continuous (verified numerically at the end of the run).

    poetry run python tools/gen_ambience_shrine.py
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 22050
DUR = 300
N = DUR * SR
ROOT = 293.66  # D4
MODE = (0, 2, 3, 7, 8)  # same temple mode as the bajoran SFX pack
ROOT_DIR = Path(__file__).resolve().parent.parent
OUT = ROOT_DIR / 'assets' / 'music' / 'shrine' / 'ambience.wav'
PREVIEW = ROOT_DIR / 'docs' / 'ambience_preview_shrine.wav'

T = np.arange(N) / SR
RNG = np.random.default_rng(20261205)


def hz(semi: float) -> float:
    """Frequency of a note `semi` semitones above D4."""
    return ROOT * 2 ** (semi / 12)


def step(i: int) -> float:
    """Semitones above D4 of mode step i (any octave)."""
    octave, idx = divmod(i, len(MODE))
    return MODE[idx] + 12 * octave


def loopf(f: float) -> float:
    """Snap a frequency to a whole number of cycles per loop (exactly periodic)."""
    return round(f * DUR) / DUR


# ---------------------------------------------------------------- helpers
def add(bus: np.ndarray, start: float, sig: np.ndarray, gain: float = 1.0) -> None:
    """Circularly add `sig` into `bus` at `start` seconds (wraps past the end into the head)."""
    s = int(start * SR) % N
    n = len(sig)
    while n > 0:
        k = min(n, N - s)
        bus[s : s + k] += gain * sig[len(sig) - n : len(sig) - n + k]
        n -= k
        s = 0


def curve(points, smooth: float = 5.0) -> np.ndarray:
    """Periodic level curve from (time, value) points (value at 0 and DUR must match)."""
    xs, ys = zip(*points, strict=True)
    assert abs(ys[0] - ys[-1]) < 1e-9, 'curve must close on itself'
    c = np.interp(T, xs, ys)
    f = np.fft.rfftfreq(N, 1 / SR)
    return np.fft.irfft(np.fft.rfft(c) * np.exp(-2 * (np.pi * smooth * f) ** 2), N)


def at(c: np.ndarray, t: float) -> float:
    return float(c[int(t * SR) % N])


def times(rate: np.ndarray, rng, t0=0.0, t1=DUR, min_gap=0.0) -> list[float]:
    """Poisson event times (events/s given by the rate curve) by thinning."""
    out, t = [], t0
    rmax = float(rate.max()) + 1e-9
    while True:
        t += rng.exponential(1 / rmax)
        if t >= t1:
            return out
        if rng.random() < at(rate, t) / rmax and (not out or t - out[-1] >= min_gap):
            out.append(t)


def tt(dur: float) -> np.ndarray:
    return np.arange(int(dur * SR)) / SR


def env(dur: float, att: float, rel: float) -> np.ndarray:
    """Raised-cosine attack, hold, raised-cosine release (all within `dur`)."""
    n = int(dur * SR)
    e = np.ones(n)
    a, r = min(int(att * SR), n // 2), min(int(rel * SR), n // 2)
    if a:
        e[:a] = 0.5 - 0.5 * np.cos(np.pi * np.arange(a) / a)
    if r:
        e[n - r :] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(r) / r)
    return e


def fft_filter(x: np.ndarray, lo: float | None, hi: float | None, slope: float = 60.0):
    """Zero-phase band filter (soft edges, `slope` Hz wide) done in the frequency domain."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    g = np.ones_like(f)
    if lo:
        g *= 1 / (1 + np.exp(-(f - lo) / (slope * lo / 300 + 1)))
    if hi:
        g *= 1 / (1 + np.exp(np.clip((f - hi) / (slope * hi / 1500 + 1), -50, 50)))
    return np.fft.irfft(np.fft.rfft(x) * g, len(x))


def band_noise(n: int, lo, hi, rng) -> np.ndarray:
    x = fft_filter(rng.standard_normal(n), lo, hi)
    return x / (np.std(x) + 1e-12)


def rms(x) -> float:
    return float(np.sqrt(np.mean(np.square(x))))


# ---------------------------------------------------------------- reverb
def make_ir(seconds: float, tau: float, rng, damp: float = 3500.0) -> np.ndarray:
    n = int(seconds * SR)
    ir = rng.standard_normal(n) * np.exp(-tt(seconds) / tau)
    ir = fft_filter(ir, 120, damp)
    ir[: int(0.025 * SR)] *= np.linspace(0, 1, int(0.025 * SR))  # soft pre-delay onset
    return ir / np.sqrt(np.sum(ir**2))


def reverb(x: np.ndarray, ir: np.ndarray) -> np.ndarray:
    """Circular convolution (keeps the loop seamless)."""
    h = np.zeros(N)
    h[: len(ir)] = ir
    return np.fft.irfft(np.fft.rfft(x) * np.fft.rfft(h), N)


# ---------------------------------------------------------------- voices
def pad_voice(freq: float, dur: float, rng) -> np.ndarray:
    """Warm pad: three detuned voices, soft low-passed harmonic stack, slow swell."""
    t = tt(dur)
    out = np.zeros_like(t)
    for det in (-0.12, 0.0, 0.14):
        f = freq * 2 ** (det * rng.uniform(0.7, 1.3) / 12)
        ph = 2 * np.pi * f * t + rng.uniform(0, 6.28)
        ph = ph + 0.004 * np.sin(2 * np.pi * rng.uniform(0.15, 0.4) * t)
        for h in range(1, 8):
            if f * h < 2600:
                out += np.sin(h * ph) / h**1.5
    return out * env(dur, dur * 0.4, dur * 0.45)


VOWELS = {  # formant centres (Hz), bandwidths, gains
    'a': ((800, 1150, 2900), (110, 130, 200), (1.0, 0.5, 0.25)),
    'o': ((450, 800, 2830), (80, 100, 200), (1.0, 0.35, 0.15)),
    'u': ((325, 700, 2700), (70, 100, 200), (1.0, 0.25, 0.1)),
    'e': ((400, 1600, 2700), (80, 120, 200), (1.0, 0.4, 0.2)),
}


def formant_amps(f0: float, vowel: str, nh: int) -> np.ndarray:
    fs, bws, gs = VOWELS[vowel]
    hf = f0 * np.arange(1, nh + 1)
    a = np.zeros(nh)
    for fc, bw, g in zip(fs, bws, gs, strict=True):
        a += g / (1 + ((hf - fc) / bw) ** 2)
    return a / np.arange(1, nh + 1) ** 0.4


def choir_voice(freq: float, dur: float, v1: str, v2: str, rng) -> np.ndarray:
    """Wordless 'ahh/ooh' voice: harmonic source shaped by formant peaks, vowel glides v1->v2."""
    t = tt(dur)
    out = np.zeros_like(t)
    morph = 0.5 - 0.5 * np.cos(np.pi * np.clip(t / dur, 0, 1))
    for det in (-0.09, 0.08):
        f = freq * 2 ** (det / 12)
        vib = 0.0035 * np.sin(2 * np.pi * rng.uniform(4.6, 5.4) * t) * np.clip(t / 3 - 0.5, 0, 1)
        ph = 2 * np.pi * f * t + rng.uniform(0, 6.28) + vib * 2 * np.pi * f * 0.02 * 50
        nh = int(min(30, 3600 / f))
        a1, a2 = formant_amps(f, v1, nh), formant_amps(f, v2, nh)
        for h in range(1, nh + 1):
            out += np.sin(h * ph) * ((1 - morph) * a1[h - 1] + morph * a2[h - 1])
    out += 0.05 * np.max(np.abs(out)) * band_noise(len(t), 600, 2500, rng)  # a little breath
    return out / (np.max(np.abs(out)) + 1e-9) * env(dur, dur * 0.4, dur * 0.4)


def flute(freq: float, dur: float, breath: float, rng) -> np.ndarray:
    """Breathy flute: near-sine tone, delayed vibrato, band-passed breath noise, soft attack."""
    t = tt(dur)
    vib = 0.006 * np.clip((t - 0.5) / 1.2, 0, 1) * np.sin(2 * np.pi * rng.uniform(4.2, 5.0) * t)
    trem = 1 + 0.06 * np.sin(2 * np.pi * rng.uniform(0.6, 1.1) * t + rng.uniform(0, 6))
    ph = 2 * np.pi * freq * t + 2 * np.pi * freq * np.cumsum(vib) / SR * 5
    tone = np.sin(ph) + 0.28 * np.sin(2 * ph) + 0.09 * np.sin(3 * ph) + 0.03 * np.sin(4 * ph)
    wind = band_noise(len(t), freq * 0.8, freq * 3.0, rng)
    chiff = np.exp(-t / 0.12)  # slight breathy onset
    sig = (tone * trem + breath * wind * (0.6 + 1.4 * chiff)) * env(dur, 0.22, 0.45)
    return sig / 1.4


def pluck(freq: float, dur: float, bright: float, rng) -> np.ndarray:
    """Karplus-Strong string (kora/harp-like), block-vectorised."""
    p = max(2, int(round(SR / freq)))
    n = int(dur * SR)
    y = np.zeros(n + 2 * p)
    burst = fft_filter(rng.standard_normal(p), None, 600 + 4000 * bright)
    y[:p] = burst / (np.max(np.abs(burst)) + 1e-9)
    decay = 0.5 ** (p / (SR * 0.9 * (1.4 - 0.5 * bright)))  # ~ -6 dB per 0.9 s
    for b in range(1, (n // p) + 2):
        prev = y[(b - 1) * p : b * p]
        shifted = np.concatenate(([prev[0]], prev[:-1]))
        y[b * p : (b + 1) * p] = decay * 0.5 * (prev + shifted)
    out = y[:n] * np.concatenate((np.linspace(0, 1, 30), np.ones(n - 30)))
    return out * env(dur, 0.0, 0.6)


def bowl(freq: float, dur: float, rng) -> np.ndarray:
    """Singing bowl: slightly mistuned partial pairs (beating), slow swell then long decay."""
    t = tt(dur)
    out = np.zeros_like(t)
    for ratio, amp, beat in (
        (1.0, 1.0, 0.6),
        (2.71, 0.45, 1.1),
        (4.96, 0.2, 1.7),
        (7.9, 0.07, 2.4),
    ):
        for sgn in (-1, 1):
            f = freq * ratio + sgn * beat / 2
            out += (
                amp
                * np.sin(2 * np.pi * f * t + rng.uniform(0, 6.28))
                * np.exp(-t / (9 / ratio**0.5))
            )
    swell = 1 - np.exp(-t / 1.6)
    return out * swell * env(dur, 0.0, 1.5)


def bell(freq: float, dur: float, rng, muffle: float = 1.0) -> np.ndarray:
    """Temple bell (inharmonic partials); `muffle` < 1 darkens it for 'far-off' bells."""
    t = tt(dur)
    out = np.zeros_like(t)
    for ratio, amp, tau in (
        (1.0, 1.0, 5.0),
        (2.01, 0.5, 3.0),
        (2.76, 0.35, 2.4),
        (4.07, 0.2, 1.4),
        (5.4, 0.12, 0.9),
    ):
        amp = amp * muffle ** (ratio - 1)
        out += amp * np.sin(2 * np.pi * freq * ratio * t + rng.uniform(0, 6.28)) * np.exp(-t / tau)
    attack = 1 - np.exp(-t / (0.02 / muffle))
    return out * attack * env(dur, 0.0, 1.0)


# ---------------------------------------------------------------- layer level curves
# Sections: arrival 0-35, drone bed 35-90, melody emerges 90-150, stillness 150-195,
# swell 195-255, fade-back 255-300 (ends at the same state the track starts in).
SECTIONS = [
    ('Arrival', 0, 35),
    ('Drone bed', 35, 90),
    ('Melody emerges', 90, 150),
    ('Stillness', 150, 195),
    ('Swell', 195, 255),
    ('Fade-back', 255, 300),
]

C_DRONE = curve(
    [
        (0, 0.8),
        (35, 0.9),
        (90, 1),
        (150, 0.95),
        (170, 0.9),
        (195, 0.95),
        (240, 1.05),
        (275, 0.85),
        (300, 0.8),
    ]
)
C_PAD = curve(
    [
        (0, 0.12),
        (30, 0.3),
        (55, 1),
        (110, 1),
        (150, 0.5),
        (172, 0.35),
        (195, 0.7),
        (235, 1.1),
        (265, 0.6),
        (300, 0.12),
    ]
)
C_CHOIR = curve(
    [
        (0, 0),
        (80, 0),
        (100, 0.6),
        (140, 0.7),
        (160, 0.2),
        (195, 0.15),
        (225, 1.0),
        (250, 0.8),
        (275, 0.1),
        (300, 0),
    ]
)
C_FLUTE = curve(
    [
        (0, 0),
        (85, 0),
        (100, 1),
        (148, 1),
        (160, 0.4),
        (190, 0.4),
        (205, 1.1),
        (255, 0.8),
        (280, 0),
        (300, 0),
    ]
)
C_PLUCK = curve(
    [
        (0, 0),
        (40, 0.15),
        (60, 0.5),
        (90, 0.6),
        (115, 1),
        (148, 0.9),
        (165, 0.2),
        (190, 0.2),
        (205, 1),
        (250, 1.1),
        (270, 0.3),
        (285, 0.0),
        (300, 0),
    ]
)
C_BOWL = curve(
    [(0, 0.6), (50, 0.5), (110, 0.3), (160, 0.7), (190, 0.5), (225, 1), (260, 0.6), (300, 0.6)], 3
)
C_WIND = curve(
    [
        (0, 0.8),
        (30, 1),
        (60, 0.6),
        (120, 0.5),
        (165, 0.9),
        (200, 0.6),
        (250, 0.5),
        (275, 0.7),
        (300, 0.8),
    ],
    8,
)
C_DROP = curve(
    [
        (0, 0.3),
        (20, 0.8),
        (60, 0.5),
        (120, 0.3),
        (160, 1.3),
        (195, 0.6),
        (250, 0.15),
        (280, 0.25),
        (300, 0.3),
    ],
    6,
)
C_STEPS = curve([(0, 0.2), (60, 1), (125, 0.2), (175, 1.2), (230, 0.2), (300, 0.2)], 4)
C_FLICK = curve([(0, 0.4), (60, 0.9), (120, 0.8), (165, 1), (200, 0.7), (250, 0.5), (300, 0.4)], 6)
C_FBELL = curve([(0, 0.6), (60, 0.5), (120, 0.25), (200, 0.6), (265, 0.8), (300, 0.6)], 6)

# Gains (relative, tuned by measuring layer RMS; see the report printed at the end)
G = dict(
    drone=0.16,
    hum=0.05,
    pad=0.16,
    choir=0.12,
    flute=0.13,
    wood=0.10,
    pluck=0.085,
    bowl=0.10,
    bell=0.06,
    wind=0.075,
    drop=0.04,
    steps=0.06,
    flick=0.008,
)


# ---------------------------------------------------------------- build
def build():
    layers: dict[str, np.ndarray] = {}
    wet: dict[str, np.ndarray] = {}  # reverb sends

    def bus(name: str) -> np.ndarray:
        layers[name] = np.zeros(N)
        return layers[name]

    # --- drone bed: D2/A2/D3 with beating partners, whole cycles per loop => exactly periodic
    d = bus('drone')
    for f, a in ((hz(-24), 1.0), (hz(-17), 0.55), (hz(-12), 0.5), (hz(-5), 0.18), (hz(0), 0.08)):
        for k, det in enumerate((0, 22, -17)):
            fr = loopf(f) + det / DUR
            lfo = 0.5 + 0.5 * np.sin(2 * np.pi * (3 + 2 * k) / DUR * T + a * 3)
            ph = 2 * np.pi * fr * T
            d += (
                a
                * (0.7 + 0.3 * lfo)
                * (np.sin(ph) + 0.35 * np.sin(2 * ph + 1) + 0.12 * np.sin(3 * ph + 2))
            )
    layers['drone'] = d * C_DRONE

    # --- very faint deep station hum (36.7 Hz-ish + mains-like partials) and a rumble of noise
    h = np.zeros(N)
    for f, a in ((hz(-36), 1.0), (hz(-24), 0.5), (hz(-12) * 1.5, 0.12)):
        h += a * np.sin(2 * np.pi * loopf(f) * T)
    rumble = fft_filter(np.random.default_rng(5).standard_normal(N), 25, 110)
    layers['hum'] = (h + 0.8 * rumble / rumble.std()) * (
        0.8 + 0.2 * np.sin(2 * np.pi * 7 / DUR * T)
    )

    # --- wind through stone: three slowly breathing noise bands
    w = np.zeros(N)
    wr = np.random.default_rng(11)
    for i, (lo, hi) in enumerate(((180, 520), (420, 1100), (900, 2200))):
        n = band_noise(N, lo, hi, wr)
        am = np.zeros(N)
        for _ in range(3):
            am += np.sin(2 * np.pi * wr.integers(3, 14 + 4 * i) / DUR * T + wr.uniform(0, 6.28))
        am = 0.5 + 0.5 * am / 3
        w += n * am**2 * (0.7, 0.45, 0.2)[i]
    layers['wind'] = w * C_WIND

    # --- pads: a new open chord every ~13-20 s, overlapping
    rng = np.random.default_rng(101)
    pad = bus('pad')
    chords = ([0, 7, 15], [-4, 3, 7], [2, 7, 12], [-5, 0, 3], [0, 7, 15], [-4, 3, 10 + 2 - 4])
    t, ci = -8.0, 0
    while t < DUR - 6:
        dur = rng.uniform(16, 24)
        c = at(C_PAD, t + dur / 2)
        for s in chords[ci % len(chords)]:
            add(pad, t, pad_voice(hz(s - 12), dur, rng), 0.5 * c)
        ci += 1
        t += rng.uniform(12, 17)
    # (pad level also follows the curve through the per-chord gain, plus a light global shaping)

    # --- vowel choir: slow chords, 'ah/oo/oh' glides
    rng = np.random.default_rng(202)
    ch = bus('choir')
    seq = ([0, 7, 15], [3, 7, 12], [-4, 3, 7], [2, 7, 12])
    vow = (('o', 'a'), ('u', 'o'), ('a', 'o'), ('o', 'u'), ('e', 'o'))
    t, ci = 82.0, 0
    while t < 278:
        c = at(C_CHOIR, t + 5)
        if c > 0.08:
            dur = rng.uniform(9, 13)
            for j, s in enumerate(seq[ci % len(seq)]):
                v1, v2 = vow[(ci + j) % len(vow)]
                add(ch, t + 0.7 * j, choir_voice(hz(s - 12 + 12 * (j == 2)), dur, v1, v2, rng), c)
            ci += 1
        t += rng.uniform(9, 13)
    wet['choir'] = layers['choir'].copy()

    # --- flute / wooden flute phrases (random walk on the mode, seeded)
    rng = np.random.default_rng(303)
    fl, wd = bus('flute'), bus('wood')
    walk = 6
    phrase_t = 92.0
    while phrase_t < 282:
        c = at(C_FLUTE, phrase_t)
        if c < 0.08:
            phrase_t += 6
            continue
        t, low = phrase_t, phrase_t > 150 and phrase_t < 196
        for _ in range(int(rng.integers(3, 7))):
            walk = int(np.clip(walk + rng.choice((-2, -1, -1, 0, 1, 1, 2)), 3, 12))
            if _ == 0 and rng.random() < 0.3:
                walk = 8
            dur = rng.uniform(1.8, 4.6)
            s = step(walk - (5 if low else 0))
            if low:
                add(wd, t, flute(hz(s), dur, 0.22, rng), c)
            else:
                add(fl, t, flute(hz(s), dur, 0.12 if c < 1 else 0.16, rng), c)
            t += dur * rng.uniform(0.8, 1.05) + rng.uniform(0.2, 1.4)
        walk = 6 + int(rng.integers(-1, 2))  # return towards the middle between phrases
        phrase_t = t + rng.uniform(5, 11)
    wet['flute'] = layers['flute'] + layers['wood']

    # --- harp / kora plucks: sparse single notes and slow arpeggios
    rng = np.random.default_rng(404)
    pl = bus('pluck')
    for t0 in times(C_PLUCK * 0.12, rng, min_gap=2.0):
        c = at(C_PLUCK, t0)
        base = int(rng.integers(0, 8))
        n_notes = int(rng.choice((1, 1, 2, 3, 4), p=[0.3, 0.2, 0.2, 0.2, 0.1]))
        for j in range(n_notes):
            s = step(base + j * int(rng.choice((1, 2))) - (3 if rng.random() < 0.3 else 0))
            add(
                pl,
                t0 + j * rng.uniform(0.35, 0.6),
                pluck(hz(s), 3.5, 0.45, rng),
                c * rng.uniform(0.5, 1),
            )
    wet['pluck'] = layers['pluck'].copy()

    # --- singing bowls and bells: swells at section boundaries + random
    rng = np.random.default_rng(505)
    bw = bus('bowl')
    marks = [4, 38, 92, 155, 197, 214, 233, 258] + [float(x) for x in rng.uniform(40, 280, 5)]
    for t0 in sorted(marks):
        s = int(rng.choice((-12, -5, 0, 7)))
        add(bw, t0, bowl(hz(s + 12), 16, rng), 0.5 + 0.5 * at(C_BOWL, t0))
    wet['bowl'] = layers['bowl'].copy()

    rng = np.random.default_rng(606)
    be = bus('bell')
    for t0 in times(C_FBELL * 0.04, rng, min_gap=14.0):
        s = step(int(rng.integers(0, 6)))
        add(be, t0, bell(hz(s), 9, rng, muffle=0.6), at(C_FBELL, t0) * rng.uniform(0.6, 1))
    wet['bell'] = layers['bell'].copy()

    # --- water droplets (into a bigger room)
    rng = np.random.default_rng(707)
    dr = bus('drop')
    for t0 in times(C_DROP * 0.25, rng, min_gap=0.4):
        f = rng.uniform(900, 2300)
        t = tt(0.25)
        glide = f * (1 + 0.8 * (1 - np.exp(-t / 0.018)))
        sig = np.sin(2 * np.pi * np.cumsum(glide) / SR) * np.exp(-t / 0.045)
        add(dr, t0, sig, at(C_DROP, t0) * rng.uniform(0.3, 1))
    wet['drop'] = layers['drop'].copy()

    # --- far-away footsteps on stone: short groups of dull taps
    rng = np.random.default_rng(808)
    st = bus('steps')
    for t0 in times(C_STEPS * 0.04, rng, min_gap=18.0):
        n_steps = int(rng.integers(3, 8))
        tp = t0
        for _ in range(n_steps):
            t = tt(0.18)
            tap = fft_filter(rng.standard_normal(len(t)), 90, 700) * np.exp(-t / 0.018)
            tap = tap / (tap.std() + 1e-9) * 0.5 + np.sin(2 * np.pi * 95 * t) * np.exp(-t / 0.04)
            add(st, tp, tap, at(C_STEPS, tp) * rng.uniform(0.6, 1))
            tp += rng.normal(0.62, 0.04)
    wet['steps'] = layers['steps'].copy()

    # --- candle / lantern flicker: faint clustered crackles (dry, tiny)
    rng = np.random.default_rng(909)
    fk = bus('flick')
    for t0 in times(C_FLICK * 0.5, rng):
        for _ in range(int(rng.integers(1, 5))):
            t = tt(0.012)
            click = fft_filter(rng.standard_normal(len(t)), 1500, 5000) * np.exp(-t / 0.002)
            add(fk, t0 + rng.uniform(0, 0.2), click, rng.uniform(0.3, 1))

    # --- reverb sends (room: long stone alcove)
    big = make_ir(4.5, 1.5, np.random.default_rng(1))
    far = make_ir(7.0, 2.6, np.random.default_rng(2))
    for name, ir, amt in (
        ('choir', big, 0.9),
        ('flute', big, 1.1),
        ('pluck', big, 0.9),
        ('bowl', far, 0.7),
        ('bell', far, 1.4),
        ('drop', far, 1.6),
        ('steps', far, 1.2),
    ):
        layers['rev_' + name] = reverb(wet[name], ir) * amt
    layers['pad'] = (
        reverb(layers['pad'], make_ir(3.0, 1.0, np.random.default_rng(3))) * 0.5 + layers['pad']
    )

    # --- mix: sustained layers normalised by RMS, sparse layers by their peak level
    sparse = ('flute', 'wood', 'pluck', 'bell', 'bowl', 'drop', 'steps', 'flick', 'choir')
    mix = np.zeros(N)
    for name in list(layers):
        base = name.removeprefix('rev_')
        x = layers[name]
        norm = np.max(np.abs(x)) / 3.5 if base in sparse else rms(x)
        x = x / (norm + 1e-12) * G[base] * (0.6 if name.startswith('rev_') else 1.0)
        mix += x
        layers[name] = x
    return mix, layers


def finish(mix: np.ndarray) -> np.ndarray:
    mix = mix - mix.mean()
    mix = fft_filter(mix, 28, 9500)
    # gentle peak control so single events stay close to the bed (tanh above a knee)
    x = mix / rms(mix) * 10 ** (-24 / 20)
    knee = 10 ** (-9 / 20)
    over = np.abs(x) > knee
    x[over] = np.sign(x[over]) * (
        knee
        + (10 ** (-6 / 20) - knee) * np.tanh((np.abs(x[over]) - knee) / (10 ** (-6 / 20) - knee))
    )
    return x * min(1.0, 1.0) * (10 ** (-6.3 / 20) / np.max(np.abs(x)))


def write_wav(path: Path, x: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.round(np.clip(x, -1, 1) * 32767).astype('<i2')
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def preview(x: np.ndarray) -> np.ndarray:
    """Three ~20.7 s clips (start / middle / late) joined by 1 s equal-power crossfades = 60 s."""
    xf = SR
    clen = int(round((60 * SR + 2 * xf) / 3))
    clips = [x[int(s * SR) : int(s * SR) + clen].copy() for s in (8, 138, 214)]
    out = clips[0]
    up = np.sin(np.linspace(0, np.pi / 2, xf))
    for c in clips[1:]:
        mid = out[-xf:] * up[::-1] + c[:xf] * up
        out = np.concatenate((out[:-xf], mid, c[xf:]))
    fade = int(0.4 * SR)
    out[:fade] *= np.linspace(0, 1, fade)
    out[-fade:] *= np.linspace(1, 0, fade)
    return out[: 60 * SR]


def report(x: np.ndarray, layers) -> None:
    db = lambda v: 20 * np.log10(v + 1e-12)  # noqa: E731
    print('layer RMS (dBFS, in final mix scale before limiter):')
    for k, v in layers.items():
        print(f'  {k:12s} {db(rms(v)):7.1f}')
    pcm = np.round(x * 32767) / 32767
    print(
        f'peak {db(np.max(np.abs(pcm))):.2f} dBFS  rms {db(rms(pcm)):.2f} dBFS  '
        f'dc {np.mean(pcm):.2e}  nan {np.isnan(x).any()}  clip {(np.abs(x) >= 1).sum()}'
    )
    w = SR
    win = np.array([rms(pcm[i : i + w]) for i in range(0, N - w, w // 2)])
    seam = np.concatenate((pcm[-w // 2 :], pcm[: w // 2]))
    print(
        f'1 s RMS: median {db(np.median(win)):.1f} min {db(win.min()):.1f} max {db(win.max()):.1f}'
        f'  | seam window {db(rms(seam)):.1f} dBFS'
    )
    d = np.diff(pcm)
    print(
        f'seam step |x[0]-x[-1]| = {abs(pcm[0] - pcm[-1]) * 32767:.1f} LSB; '
        f'typical |dx| rms {rms(d) * 32767:.1f} LSB, max {np.abs(d).max() * 32767:.1f} LSB; '
        f'seam-adjacent |dx| max {np.abs(np.diff(seam)).max() * 32767:.1f} LSB'
    )
    sh = int(0.05 * SR)
    short = np.array([rms(pcm[i : i + sh]) for i in range(0, N - sh, sh)])
    ctx = np.convolve(np.tile(short, 3), np.ones(200) / 200, mode='same')[
        len(short) : 2 * len(short)
    ]
    print(f'50 ms RMS above its 10 s average: max {db(np.max(short / (ctx + 1e-9))):.1f} dB')


def main() -> None:
    mix, layers = build()
    x = finish(mix)
    write_wav(OUT, x)
    write_wav(PREVIEW, preview(x))
    report(x, layers)
    print(f'wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB) and {PREVIEW}')


if __name__ == '__main__':
    main()
