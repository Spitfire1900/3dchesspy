"""Synthesize the ``nightcycle`` ambience pack: STATION NIGHT CYCLE.

Writes ``assets/music/nightcycle/ambience.wav`` (16-bit mono 22050 Hz, 300 s) and a
60 s listening excerpt ``docs/ambience_preview_nightcycle.wav``.

Everything is generated from scratch with numpy (oscillators, FM, filtered noise,
convolution reverb, echoes); no samples are used. The render is deterministic.

Seamless loop: the whole mix is built on a *circular* timeline of exactly LOOP seconds.
Every event that runs past the end wraps into the start (the tail is overlap-added into
the head), stationary tones use whole numbers of cycles per loop, every layer-gain curve
has equal values at 0 s and 300 s, and the reverb is a circular convolution, so the end
flows into the start with no click, level jump or musical seam.

Tooling only: numpy is NOT a runtime dependency of the game.

Run: ``poetry run python tools/gen_ambience_nightcycle.py``
"""

import wave
from pathlib import Path

import numpy as np

SR = 22050
LOOP = 300.0
L = int(SR * LOOP)
SEED = 20260314
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'assets' / 'music' / 'nightcycle' / 'ambience.wav'
PREVIEW = ROOT / 'docs' / 'ambience_preview_nightcycle.wav'

TARGET_RMS_DB = -24.0
PEAK_LIMIT_DB = -6.0

rng = np.random.default_rng(SEED)


# ---------------------------------------------------------------- helpers
def hz(midi):
    return 440.0 * 2.0 ** ((np.asarray(midi, dtype=float) - 69.0) / 12.0)


def db(x):
    return 20.0 * np.log10(max(float(x), 1e-12))


def smoothstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def tt(dur):
    return np.arange(int(dur * SR)) / SR


def add(buf, start_s, sig):
    """Overlap-add ``sig`` into the circular ``buf`` (wraps past the end)."""
    n = min(len(sig), len(buf))
    i0 = int(round(start_s * SR)) % len(buf)
    first = min(n, len(buf) - i0)
    buf[i0 : i0 + first] += sig[:first]
    if first < n:
        buf[: n - first] += sig[first:n]


def fft_filter(x, gain_fn):
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1.0 / SR)
    return np.fft.irfft(spec * gain_fn(f), len(x))


def bandpass(x, lo, hi):
    def g(f):
        f = np.maximum(f, 1e-3)
        return 1.0 / (1.0 + (lo / f) ** 4) / (1.0 + (f / hi) ** 4)

    return fft_filter(x, g)


def lowpass(x, fc):
    return fft_filter(x, lambda f: 1.0 / (1.0 + (f / fc) ** 4))


def highpass(x, fc):
    return fft_filter(x, lambda f: 1.0 / (1.0 + (fc / np.maximum(f, 1e-3)) ** 4))


def rms(x):
    return float(np.sqrt(np.mean(np.square(x))))


def moving_rms(x, win_s, circular=True):
    w = max(1, int(win_s * SR))
    sq = np.square(x)
    if circular:
        sq = np.concatenate([sq[-w:], sq])
    cs = np.cumsum(sq)
    out = (cs[w:] - cs[:-w]) / w
    return np.sqrt(out[: len(x)] if circular else out)


def curve(anchors):
    """Periodic smoothstep gain curve over the loop; anchors are (second, gain) pairs."""
    ts = np.array([a[0] for a in anchors], dtype=float)
    gs = np.array([a[1] for a in anchors], dtype=float)
    assert ts[0] == 0.0 and ts[-1] == LOOP and gs[0] == gs[-1]
    t = np.arange(L) / SR
    idx = np.clip(np.searchsorted(ts, t, side='right') - 1, 0, len(ts) - 2)
    frac = (t - ts[idx]) / (ts[idx + 1] - ts[idx])
    return gs[idx] + (gs[idx + 1] - gs[idx]) * smoothstep(frac)


def circ_conv(x, ir):
    n = len(x)
    return np.fft.irfft(np.fft.rfft(x) * np.fft.rfft(ir, n), n)


def make_ir(rt60, predelay, lp_hz, seed):
    r = np.random.default_rng(seed)
    n = int(SR * (rt60 * 1.1 + predelay))
    t = np.arange(n) / SR
    ir = r.standard_normal(n) * np.exp(-6.9 * np.maximum(t - predelay, 0) / rt60)
    ir[: int(predelay * SR)] = 0.0
    ir = lowpass(ir, lp_hz)
    # a touch of early-reflection sparkle
    for d, a in ((0.031, 0.5), (0.057, 0.35), (0.089, 0.3)):
        ir[int(d * SR)] += a * 6
    return ir / np.sqrt(np.sum(ir * ir))


def echo(sig, taps):
    out = sig.copy()
    for delay, amp, lp in taps:
        d = int(delay * SR)
        part = np.concatenate([np.zeros(d), lowpass(sig, lp) * amp])
        out = np.concatenate([out, np.zeros(max(0, len(part) - len(out)))])
        out[: len(part)] += part
    return out


def fnorm(x, level=1.0):
    """Scale an event so its loudest 50 ms RMS equals ``level``."""
    pk = float(np.max(moving_rms(x, 0.05, circular=False))) if len(x) > 1100 else rms(x)
    return x * (level / max(pk, 1e-12))


# ---------------------------------------------------------------- music voices
def pad_note(midi, dur, att=6.0, rel=7.0):
    f0 = float(hz(midi))
    t = tt(dur)
    env = smoothstep(t / att) * smoothstep((dur - t) / rel)
    sig = np.zeros(len(t))
    lfo_ph = rng.uniform(0, 2 * np.pi, 3)
    vib = 1.0 + 0.0012 * np.sin(2 * np.pi * 0.23 * t + lfo_ph[0])
    bright = 0.55 + 0.45 * np.sin(2 * np.pi * rng.uniform(0.025, 0.05) * t + lfo_ph[1])
    for cents in (-6.0, 6.0):
        f = f0 * 2.0 ** (cents / 1200.0) * vib
        ph = 2 * np.pi * np.cumsum(f) / SR + rng.uniform(0, 2 * np.pi)
        sig += np.sin(ph) + 0.30 * bright * np.sin(2 * ph) + 0.14 * bright * np.sin(3 * ph)
        sig += 0.06 * bright * np.sin(4 * ph + 0.7)
    return sig * env * 0.5


def pluck(midi, amp=1.0):
    f = float(hz(midi))
    t = tt(2.8)
    env = np.minimum(t / 0.006, 1.0) * np.exp(-t / 0.95)
    ph = 2 * np.pi * f * t
    sig = (
        np.sin(ph)
        + 0.28 * np.sin(2 * ph) * np.exp(-t / 0.4)
        + 0.12 * np.sin(3 * ph) * np.exp(-t / 0.25)
    )
    tri = (2 / np.pi) * np.arcsin(np.sin(ph * 0.5 * 2 + 0.3)) * 0.2 * np.exp(-t / 0.5)
    return (sig + tri) * env * amp


def heartbeat(root_midi, amp=1.0):
    f = float(hz(root_midi))
    out = np.zeros(int(0.9 * SR))
    for off, a, dur in ((0.0, 1.0, 0.42), (0.34, 0.65, 0.34)):
        t = tt(dur)
        fr = f * (1.0 + 0.35 * np.exp(-t / 0.05))
        ph = 2 * np.pi * np.cumsum(fr) / SR
        env = smoothstep(t / 0.025) * np.exp(-t / (dur * 0.33))
        s = np.sin(ph) * env * a
        i = int(off * SR)
        out[i : i + len(s)] += s[: len(out) - i]
    return out * amp


def brass(midi, dur, amp=1.0):
    f0 = float(hz(midi))
    rel = 1.6
    n = dur + rel
    t = tt(n)
    env = smoothstep(t / 1.0) * smoothstep((n - t) / rel)
    vib = 1.0 + 0.004 * smoothstep((t - 1.2) / 1.5) * np.sin(2 * np.pi * 4.6 * t)
    ph = 2 * np.pi * np.cumsum(f0 * vib) / SR
    bright = env**1.6
    sig = np.zeros(len(t))
    for h in range(1, 9):
        sig += (
            (1.0 / h) * (bright ** (0.8 * (h - 1))) * np.exp(-0.18 * h) * np.sin(h * ph + 0.3 * h)
        )
    return lowpass(sig, 2400.0) * env * amp * 0.55


def glass(midi, dur=5.0, amp=1.0):
    f = float(hz(midi))
    t = tt(dur)
    idx = 2.2 * np.exp(-t / 1.4)
    mod = np.sin(2 * np.pi * f * 3.5 * t)
    env = np.minimum(t / 0.012, 1.0) * np.exp(-t / 1.8) * smoothstep((dur - t) / 0.6)
    sig = np.sin(2 * np.pi * f * t + idx * mod)
    sig += 0.25 * np.sin(2 * np.pi * f * 4.0 * t) * np.exp(-t / 0.7)
    return sig * env * amp


# ---------------------------------------------------------------- score
CH = {
    'Dm9L': [38, 45, 50, 57, 64],
    'Dm9m': [38, 50, 57, 65, 64],
    'Cmaj9': [36, 43, 55, 62, 64, 67],
    'Dm9o': [38, 45, 53, 57, 64, 69],
    'Fmaj9': [41, 48, 53, 57, 60, 67],
    'Gadd9': [43, 50, 55, 62, 69, 71],
    'Bbm7': [46, 53, 57, 62, 64, 69],
    'Dm9f': [38, 50, 53, 57, 64, 69, 69],
}
ROOTS = {
    'Dm9L': 38,
    'Dm9m': 38,
    'Cmaj9': 36,
    'Dm9o': 38,
    'Fmaj9': 41,
    'Gadd9': 43,
    'Bbm7': 46,
    'Dm9f': 38,
}
CHORDS = [
    (280, 'Dm9L'),
    (36, 'Dm9m'),
    (60, 'Cmaj9'),
    (84, 'Dm9m'),
    (104, 'Fmaj9'),
    (128, 'Gadd9'),
    (150, 'Dm9o'),
    (170, 'Bbm7'),
    (192, 'Cmaj9'),
    (212, 'Fmaj9'),
    (232, 'Bbm7'),
    (252, 'Gadd9'),
    (266, 'Dm9f'),
]  # (start s, chord); each runs to the next start; the first wraps through 0 to 36

ARP_STEPS = [(0, 99.0), (45, 1.2), (100, 0.9), (155, 1.5), (205, 0.62), (255, 1.5)]

LEADS = [
    (24, 'glass', [(74, 0)]),
    (70, 'glass', [(81, 0)]),
    (91, 'glass', [(76, 0)]),
    (110, 'brass', [(69, 3.5), (72, 2.5), (69, 5.0)]),
    (133, 'brass', [(71, 3.0), (69, 2.0), (67, 6.0)]),
    (153, 'brass', [(62, 4.0), (65, 3.0), (64, 6.0)]),
    (176, 'glass', [(76, 0), (81, 4.2), (77, 9.0), (74, 14.0)]),
    (216, 'glass', [(84, 0), (81, 3.4), (79, 7.0), (76, 11.0)]),
    (236, 'brass', [(70, 6.0), (74, 6.0)]),
    (254, 'brass', [(71, 5.0), (69, 6.0)]),
    (269, 'brass', [(62, 5.0), (57, 8.0)]),
]

SECTIONS = [
    (0, 45, 'Dim Lights'),
    (45, 100, 'Drifting'),
    (100, 155, 'A Ship Approaches'),
    (155, 205, 'Quiet Bridge'),
    (205, 255, 'Shimmer Swell'),
    (255, 300, 'Settle'),
]


def chord_at(t):
    t %= LOOP
    if t >= 280 or t < 36:
        return 'Dm9L'
    name = 'Dm9m'
    for s, c in CHORDS[1:]:
        if s <= t:
            name = c
    return name


def render_pad():
    buf = np.zeros(L)
    starts = [s for s, _ in CHORDS]
    for i, (s, name) in enumerate(CHORDS):
        nxt = starts[(i + 1) % len(starts)]
        span = (nxt - s) % LOOP
        dur = span + 7.0
        for m in CH[name]:
            g = 0.7 if m < 45 else 1.0
            add(buf, s, pad_note(m, dur) * g)
    return buf


def render_arp():
    buf = np.zeros(L)
    r = np.random.default_rng(SEED + 1)
    idx = 2
    for k, (s0, step) in enumerate(ARP_STEPS):
        s1 = ARP_STEPS[k + 1][0] if k + 1 < len(ARP_STEPS) else LOOP
        if step > 50:
            continue
        t = s0 + 2.0
        while t < s1 - 3.0:
            chord = CH[chord_at(t)]
            pool = sorted([m + o for m in chord[1:] for o in (12, 24)])
            pool = [m for m in pool if 62 <= m <= 91]
            idx = int(np.clip(idx + r.choice([-2, -1, -1, 1, 1, 2]), 0, len(pool) - 1))
            if r.random() < 0.72:
                s = echo(
                    pluck(pool[idx], r.uniform(0.6, 1.0)),
                    [(step * 2, 0.45, 2500.0), (step * 4, 0.22, 1800.0)],
                )
                add(buf, t + r.uniform(-0.03, 0.03), s)
            t += step
    return buf


def render_bass():
    buf = np.zeros(L)
    t = 1.0
    while t < LOOP - 0.5:
        add(buf, t, heartbeat(ROOTS[chord_at(t)]))
        t += 4.0
    return buf


def render_lead():
    buf = np.zeros(L)
    for start, kind, notes in LEADS:
        for i, (m, off) in enumerate(notes):
            if kind == 'brass':
                add(buf, start + sum(d for _, d in notes[:i]), brass(m, off, 1.0))
            else:
                add(
                    buf,
                    start + off,
                    echo(glass(m, 5.0, 0.8), [(0.9, 0.4, 3000.0), (1.8, 0.2, 2000.0)]),
                )
    return buf


# ---------------------------------------------------------------- environment
def render_hum():
    t = np.arange(L) / SR
    n = rng.standard_normal(L)
    vent = fft_filter(
        n,
        lambda f: (
            np.where(f < 25, 0.0, 1.0 / np.sqrt(np.maximum(f, 25) / 25.0))
            / (1.0 + (f / 480.0) ** 4)
        ),
    )
    vent = vent / rms(vent)
    breath = (
        1.0
        + 0.3 * np.sin(2 * np.pi * 25 / LOOP * t + 1.0)
        + 0.15 * np.sin(2 * np.pi * 7 / LOOP * t)
    )
    vent = vent * breath
    rumble = lowpass(rng.standard_normal(L), 110.0)
    rumble = rumble / rms(rumble)
    out = vent * 0.55 + rumble * 0.5
    for f, a, k, ph in (
        (73.42, 1.0, 8, 0.4),
        (146.83, 0.4, 13, 1.7),
        (220.2, 0.15, 21, 2.9),
        (55.0, 0.5, 11, 5.0),
    ):
        fr = round(f * LOOP) / LOOP
        am = 1.0 + 0.4 * np.sin(2 * np.pi * k / LOOP * t + ph)
        out += 0.55 * a * am * np.sin(2 * np.pi * fr * t + ph)
    return out


def ev_thunk():
    t = tt(1.6)
    th = np.sin(2 * np.pi * np.cumsum(62.0 * (1 + 0.6 * np.exp(-t / 0.05))) / SR) * np.exp(
        -t / 0.16
    )
    n = lowpass(rng.standard_normal(len(t)), 900.0) * np.exp(-t / 0.035)
    metal = np.sin(2 * np.pi * 410 * t) * np.exp(-t / 0.09) * 0.12
    metal += np.sin(2 * np.pi * 683 * t) * np.exp(-t / 0.06) * 0.07
    s = th + 0.5 * n + metal
    out = s.copy()
    d = int(0.46 * SR)
    out[d:] += 0.5 * s[: len(s) - d]
    return lowpass(out, 1100.0)


def ev_hiss():
    dur = 2.4
    t = tt(dur)
    n = rng.standard_normal(len(t))
    env = smoothstep(t / 0.05) * np.exp(-t / 0.7)
    chuff = np.exp(-(((t - 0.02) / 0.03) ** 2)) * 0.6
    sweep = bandpass(n, 1500.0, 5200.0) * (env + chuff)
    low = bandpass(n, 300.0, 900.0) * np.exp(-t / 0.35) * 0.4
    return sweep + low


def ev_chirp():
    parts = []
    base = rng.choice([1568.0, 1760.0, 1975.0, 2349.0])
    k = int(rng.integers(2, 5))
    for i in range(k):
        t = tt(0.07)
        f = base * (1.0 + 0.5 * i * rng.choice([-0.12, 0.15]))
        fr = f * (1.0 + 0.3 * t / 0.07)
        s = (
            np.sin(2 * np.pi * np.cumsum(fr) / SR)
            * smoothstep(t / 0.008)
            * smoothstep((0.07 - t) / 0.02)
        )
        parts.append(s)
        parts.append(np.zeros(int(0.045 * SR)))
    sig = np.concatenate(parts)
    sig = lowpass(sig, 2800.0)
    return echo(sig, [(0.22, 0.4, 2200.0), (0.46, 0.2, 1700.0), (0.7, 0.1, 1400.0)])


def ev_blip():
    note = int(rng.choice([74, 76, 79, 81, 86, 88]))
    t = tt(0.06)
    env = smoothstep(t / 0.004) * smoothstep((0.06 - t) / 0.025)
    s = (np.sin(2 * np.pi * hz(note) * t) + 0.15 * np.sin(4 * np.pi * hz(note) * t)) * env
    gap = np.zeros(int(0.09 * SR))
    s2 = np.sin(2 * np.pi * hz(note + int(rng.choice([2, 3, 5]))) * t) * env
    sig = np.concatenate([s, gap, s2]) if rng.random() < 0.6 else s
    return echo(sig, [(0.3, 0.35, 2600.0), (0.6, 0.15, 1800.0)])


def ev_flyby(dur, f0, vc=0.13):
    t = tt(dur)
    u = (t - dur / 2) / (dur / 6)
    dist = 0.25
    r = np.sqrt(u**2 + dist**2)
    gain = 1.0 / r
    gain = gain / gain.max()
    gain = gain**1.3 * smoothstep(t / 2.5) * smoothstep((dur - t) / 3.5)
    dop = 1.0 / (1.0 + vc * (-u / r))  # approaching: >1, receding: <1
    ph = 2 * np.pi * np.cumsum(f0 * dop) / SR
    eng = np.sin(ph) + 0.5 * np.sin(2 * ph + 1.0) + 0.3 * np.sin(3.01 * ph) + 0.18 * np.sin(5 * ph)
    eng *= 1.0 + 0.1 * np.sin(2 * np.pi * 7.3 * t)
    n = rng.standard_normal(len(t))
    centers = 340.0 * dop**2.2
    sweep = np.zeros(len(t))
    bands = 380.0 * 2.0 ** np.arange(-1.5, 3.0, 0.75)
    for fb in bands:
        band = bandpass(n, fb * 0.8, fb * 1.25)
        g = np.exp(-((np.log2(centers * 2.0 / fb)) ** 2) / (2 * 0.8**2))
        sweep += band * g
    sweep = lowpass(sweep, 2200.0)
    sweep /= max(rms(sweep), 1e-9)
    eng /= max(rms(eng), 1e-9)
    return (0.8 * sweep + 0.55 * eng) * gain


def ev_steps(count):
    out = np.zeros(int((count * 0.66 + 1.0) * SR))
    t0 = 0.0
    for i in range(count):
        t = tt(0.3)
        side = 1.0 if i % 2 == 0 else 0.85
        body = np.sin(2 * np.pi * np.cumsum(side * 95.0 * (1 + 0.5 * np.exp(-t / 0.03))) / SR)
        body *= np.exp(-t / 0.05)
        click = lowpass(rng.standard_normal(len(t)), 550.0) * np.exp(-t / 0.018) * 1.4
        s = (body + click) * rng.uniform(0.75, 1.0)
        j = int(t0 * SR)
        out[j : j + len(s)] += s[: len(out) - j]
        t0 += 0.62 + rng.uniform(-0.05, 0.06)
    return lowpass(out, 700.0)


def ev_shimmer(dur, amp=1.0):
    t = tt(dur)
    env = smoothstep(t / (dur * 0.55)) ** 1.5 * smoothstep((dur - t) / (dur * 0.38))
    sig = np.zeros(len(t))
    for m, a in ((74, 1.0), (81, 0.8), (86, 0.6), (88, 0.45), (91, 0.3), (93, 0.2)):
        for det in (-0.9, 0.0, 1.1):
            f = float(hz(m)) + det * rng.uniform(0.6, 1.4)
            trem = 1.0 + 0.5 * np.sin(2 * np.pi * rng.uniform(0.15, 0.45) * t + rng.uniform(0, 6.3))
            sig += a * trem * np.sin(2 * np.pi * f * t + rng.uniform(0, 6.3))
    hiss = bandpass(rng.standard_normal(len(t)), 2500.0, 7000.0)
    hiss *= 0.5 * (1.0 + 0.5 * np.sin(2 * np.pi * 0.31 * t))
    sig = sig / max(rms(sig), 1e-9) + hiss / max(rms(hiss), 1e-9)
    return sig * env * amp


# ---------------------------------------------------------------- mix
def build():
    print('pad...')
    pad = render_pad()
    print('arp / bass / lead...')
    arp = render_arp()
    bass = render_bass()
    lead = render_lead()
    pad *= 0.10 / rms(pad)
    arp *= 0.05 / rms(arp)
    bass *= 0.06 / rms(bass)
    lead *= 0.05 / rms(lead)
    pad *= curve(
        [
            (0, 0.74),
            (30, 0.80),
            (45, 0.80),
            (100, 0.86),
            (155, 0.72),
            (205, 0.90),
            (235, 1.0),
            (255, 0.82),
            (280, 0.74),
            (300, 0.74),
        ]
    )
    arp *= curve(
        [
            (0, 0),
            (40, 0),
            (55, 0.55),
            (100, 0.75),
            (150, 0.65),
            (160, 0.35),
            (200, 0.45),
            (235, 0.85),
            (262, 0.25),
            (285, 0),
            (300, 0),
        ]
    )
    bass *= curve(
        [
            (0, 0.5),
            (40, 0.55),
            (100, 0.62),
            (155, 0.52),
            (205, 0.60),
            (240, 0.66),
            (270, 0.52),
            (300, 0.5),
        ]
    )
    lead *= curve([(0, 0.8), (150, 0.9), (235, 1.0), (300, 0.8)])

    music_dry = pad + arp + lead
    ir = make_ir(5.5, 0.03, 3200.0, SEED + 2)
    music = 0.6 * music_dry + 1.0 * circ_conv(music_dry, ir) * 0.85 + bass

    print('hum...')
    hum = render_hum()
    hum *= (0.22 * rms(music)) / rms(hum)
    hum *= curve([(0, 1.0), (100, 0.9), (200, 1.1), (300, 1.0)])
    bed = music + hum
    bed_rms = moving_rms(bed, 0.5)

    print('events...')
    ev = np.zeros(L)
    er = np.random.default_rng(SEED + 3)

    def place(sig, t, rel_db):
        pk_i = int(np.argmax(moving_rms(sig, 0.05, circular=False))) if len(sig) > 1200 else 0
        pos = (int(t * SR) + pk_i) % L
        pk = float(np.max(moving_rms(sig, 0.05, circular=False))) if len(sig) > 1200 else rms(sig)
        level = bed_rms[pos] * 10 ** (rel_db / 20.0)
        add(ev, t, sig * (level / max(pk, 1e-12)))

    def jit(base, j=3.0):
        return base + float(er.uniform(-j, j))

    flybys = [
        (72, 12.0, 120.0, -7.0),
        (122, 17.0, 95.0, -2.5),
        (186, 13.0, 105.0, -5.0),
        (243, 15.0, 88.0, -4.0),
    ]
    for t0, d, f0, rel in flybys:
        place(ev_flyby(d, f0), t0, rel)
    for t0 in (88, 143, 148, 197, 262):  # docking-clamp thunks after flybys and between
        place(ev_thunk(), jit(t0, 2.0), -4.5)
    for t0 in (30, 57, 97, 131, 166, 182, 221, 258, 283):
        place(ev_hiss(), jit(t0, 3.0), -6.5)
    for t0 in (51, 66, 104, 128, 139, 163, 190, 209, 227, 249, 275):
        place(ev_chirp(), jit(t0, 3.0), -9.0)
    for t0 in (12, 80, 168, 178, 194, 230, 290):
        place(ev_blip(), jit(t0, 4.0), -9.0)
    for t0, n in ((38, 7), (112, 6), (160, 9), (214, 7), (272, 6)):
        place(ev_steps(n), jit(t0, 3.0), -9.0)
    for t0, d, rel in ((150, 14.0, -5.0), (226, 26.0, -3.5), (62, 12.0, -8.0)):
        place(ev_shimmer(d), t0, rel)

    room = make_ir(1.4, 0.01, 4500.0, SEED + 4)
    ev = 0.7 * ev + 0.55 * circ_conv(ev, room)

    mix = bed + ev
    # circular DC / subsonic removal, then level to target
    mix = highpass(mix - mix.mean(), 18.0)
    g = 10 ** (TARGET_RMS_DB / 20.0) / rms(mix)
    mix *= g
    ev *= g
    bed_final = (bed - bed.mean()) * g
    peak = np.max(np.abs(mix))
    lim = 10 ** (PEAK_LIMIT_DB / 20.0)
    if peak > lim:  # gentle, circular-safe soft knee
        knee = lim * 0.7
        a = np.abs(mix)
        over = a > knee
        comp = knee + (lim - knee) * np.tanh((a[over] - knee) / (lim - knee) / 1.5) * 1.0
        mix[over] = np.sign(mix[over]) * comp
        mix *= 10 ** (TARGET_RMS_DB / 20.0) / rms(mix)
    return mix, ev, bed_final


def write_wav(path, x):
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.round(x * 32767.0), -32768, 32767).astype('<i2')
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def read_wav(path):
    with wave.open(str(path), 'rb') as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype='<i2').astype(float) / 32768.0


def make_preview(x, clips=((8.0, 20.5), (140.0, 20.5), (228.0, 20.5)), xf=0.75):
    n_xf = int(xf * SR)
    fade = np.sin(np.linspace(0, np.pi / 2, n_xf))
    out = None
    for start, dur in clips:
        seg = x[int(start * SR) : int((start + dur) * SR)].copy()
        if out is None:
            out = seg
        else:
            out[-n_xf:] = out[-n_xf:] * fade[::-1] + seg[:n_xf] * fade
            out = np.concatenate([out, seg[n_xf:]])
    out = out[: 60 * SR]
    return out


def report(x, ev, bed):
    print('--- measurements ---')
    print(f'samples {len(x)}  duration {len(x) / SR:.2f}s  nan {np.isnan(x).any()}')
    print(f'peak {db(np.max(np.abs(x))):.2f} dBFS  rms {db(rms(x)):.2f} dBFS  dc {x.mean():.2e}')
    d = np.diff(x)
    seam = x[0] - x[-1]
    print(
        f'seam step |x[0]-x[-1]| = {abs(seam):.2e}; typical |dx| rms {rms(d):.2e}, '
        f'p99.9 {np.percentile(np.abs(d), 99.9):.2e}, max {np.max(np.abs(d)):.2e}'
    )
    w = SR
    around = np.concatenate([x[-w:], x[:w]])
    wins = [rms(x[i : i + 2 * w]) for i in range(0, len(x) - 2 * w, w // 2)]
    print(
        f'RMS 1 s each side of seam {db(rms(around)):.2f} dBFS; other 2 s windows: '
        f'min {db(min(wins)):.2f} median {db(np.median(wins)):.2f} max {db(max(wins)):.2f}'
    )
    sm = moving_rms(np.roll(x, SR * 5), 0.25)[SR * 5 - SR // 2 : SR * 5 + SR // 2]
    print(f'0.25 s RMS across seam: min {db(sm.min()):.2f} max {db(sm.max()):.2f} dBFS')
    for a, b, name in SECTIONS:
        print(f'  {a:3d}-{b:3d}s {name:18s} rms {db(rms(x[a * SR : b * SR])):.2f} dBFS')
    e50 = moving_rms(ev, 0.05)
    b500 = moving_rms(bed, 0.5)
    rel = 20 * np.log10(np.maximum(e50, 1e-9) / np.maximum(b500, 1e-9))
    print(f'event stem 50 ms RMS vs bed 0.5 s RMS: max {rel.max():.2f} dB')
    return


def main():
    mix, ev, bed = build()
    write_wav(OUT, mix)
    x = read_wav(OUT)
    print(f'wrote {OUT} ({OUT.stat().st_size / 1e6:.2f} MB)')
    report(x, ev, bed)
    write_wav(PREVIEW, make_preview(x))
    print(f'wrote {PREVIEW} ({PREVIEW.stat().st_size / 1e6:.2f} MB)')


if __name__ == '__main__':
    main()
