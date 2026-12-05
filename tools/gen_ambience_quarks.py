"""Generate the 'quarks' ambience pack (Quark's Play Space) into assets/music/quarks/.

One ~300 s mono 22050 Hz 16-bit loop: slow alien lounge music (84 BPM, A dorian-ish) mixed
with a gaming-floor environment (soft room air, a very light distant murmur, rare laughter,
glass and latinum clinks, dabo wheel ticks, a distant till, table taps, chip stacks, ship hum).
Everything is synthesised from scratch
with numpy (FM, additive, Karplus-Strong, filtered noise, delay, convolution reverb) and is
deterministic (fixed seeds). Needs numpy (tooling only, not a runtime dependency).

Seamless loop: the piece is exactly 105 bars (300.000 s). Note events are rendered into a
buffer with a 10 s tail and the tail is overlap-added into the head; noise layers, delays and
the reverb are circular (FFT based), so the end flows into the start by construction.

    poetry run python tools/gen_ambience_quarks.py
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 22050
BPM = 84
BEAT = SR * 60 // BPM  # 15750 samples
BAR = 4 * BEAT  # 63000 samples = 2.857 s
NBARS = 105
N = NBARS * BAR  # 6_615_000 samples = 300.000 s
TAIL = 10 * SR
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'assets' / 'music' / 'quarks' / 'ambience.wav'
PREVIEW = ROOT / 'docs' / 'ambience_preview_quarks.wav'
PEAK_DB = -6.0
TARGET_RMS_DB = -24.0
LAUGH_COUNT = 4  # was 12
MURMUR_GAIN = 0.12  # was 0.42 (about -11 dB)
LAUGH_GAIN = 0.2
SWING = 0.07  # beats the off-eighths are delayed by

# (start bar, name) -- arrangement
SECTIONS = [
    (0, 'intro'),
    (12, 'groove'),
    (32, 'breakdown'),
    (44, 'lead'),
    (68, 'drift'),
    (84, 'lead2'),
    (98, 'return'),
]


def section_of(bar: int) -> str:
    name = SECTIONS[0][1]
    for start, nm in SECTIONS:
        if bar >= start:
            name = nm
    return name


def mtof(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def tt(n: int) -> np.ndarray:
    return np.arange(n) / SR


def put(buf: np.ndarray, start: float, sig: np.ndarray, gain: float = 1.0) -> None:
    i = int(round(start))
    if i < 0 or i >= len(buf):
        return
    end = min(i + len(sig), len(buf))
    buf[i:end] += gain * sig[: end - i]


def fold(buf: np.ndarray) -> np.ndarray:
    """Overlap-add the rendered tail into the head (circular wrap)."""
    out = buf[:N].copy()
    tail = buf[N:]
    out[: len(tail)] += tail
    return out


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x * x)))


def db(x: float) -> float:
    return 20 * np.log10(max(x, 1e-12))


# ---------------------------------------------------------------- circular FFT tools
def fft_mask(x: np.ndarray, mask_fn) -> np.ndarray:
    n = len(x)
    f = np.fft.rfftfreq(n, 1 / SR)
    return np.fft.irfft(np.fft.rfft(x) * mask_fn(f), n)


def lowpass(x: np.ndarray, fc: float, order: float = 2.0) -> np.ndarray:
    return fft_mask(x, lambda f: 1 / np.sqrt(1 + (f / fc) ** (2 * order)))


def highpass(x: np.ndarray, fc: float, order: float = 2.0) -> np.ndarray:
    return fft_mask(x, lambda f: 1 / np.sqrt(1 + (fc / np.maximum(f, 1e-3)) ** (2 * order)))


def bandpass(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    return highpass(lowpass(x, hi), lo)


def formant_mask(f: np.ndarray, formants, bw_rel: float = 0.12) -> np.ndarray:
    m = np.zeros_like(f)
    for k, fc in enumerate(formants):
        m += (1.0 / (1 + k * 0.8)) * np.exp(-0.5 * ((f - fc) / (fc * bw_rel)) ** 2)
    return m + 0.02


def smooth_noise(rng, n: int, fc: float) -> np.ndarray:
    """Unit-variance circular noise lowpassed at fc Hz."""
    z = lowpass(rng.standard_normal(n), fc, 3.0)
    return z / z.std()


def reverb_ir(seconds: float, seed: int, bright: float = 4500.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = tt(n)
    ir = rng.standard_normal(n) * np.exp(-t * (6.9 / seconds))
    ir *= np.minimum(t / 0.012, 1.0)
    ir = lowpass(ir, bright, 1.5)
    for d, g in ((0.011, 0.5), (0.023, 0.4), (0.037, 0.3), (0.051, 0.25)):
        ir[int(d * SR)] += g * 3 * ir.std()
    return ir / np.sqrt(np.sum(ir * ir))


def circ_reverb(x: np.ndarray, ir: np.ndarray) -> np.ndarray:
    return np.fft.irfft(np.fft.rfft(x) * np.fft.rfft(ir, len(x)), len(x))


def circ_delay(
    x: np.ndarray, delay: int, fb: float, taps: int = 6, damp: float = 2500
) -> np.ndarray:
    out = np.zeros_like(x)
    tap = x
    for _ in range(taps):
        tap = lowpass(np.roll(tap, delay), damp, 1.0) * fb
        out += tap
    return out


# ---------------------------------------------------------------- voices
def ep_note(f: float, dur: float, vel: float) -> np.ndarray:
    t = tt(int((dur + 0.9) * SR))
    idx = (0.7 + 1.5 * vel) * np.exp(-t * 5.0)
    y = np.sin(2 * np.pi * f * t + idx * np.sin(2 * np.pi * f * t))
    if f * 7 < 9000:
        y += 0.12 * vel * np.sin(2 * np.pi * f * 7 * t + 0.6) * np.exp(-t * 20)
    env = (1 - np.exp(-t / 0.004)) * np.exp(-t * 1.9)
    env *= np.where(t > dur, np.exp(-(t - dur) * 7), 1.0)
    env *= 1 + 0.07 * np.sin(2 * np.pi * 4.3 * t)
    return y * env * vel


def vibes_note(f: float, vel: float, rng) -> np.ndarray:
    t = tt(int(3.2 * SR))
    y = np.zeros_like(t)
    for ratio, amp, dec in ((1.0, 1.0, 1.3), (3.97, 0.28, 4.0), (9.2, 0.06, 9.0)):
        if f * ratio < 9500:
            y += amp * np.sin(2 * np.pi * f * ratio * t) * np.exp(-t * dec)
    y *= 1 + 0.28 * np.sin(2 * np.pi * 4.8 * t + rng.uniform(0, 6))
    y *= 1 - np.exp(-t / 0.003)
    return y * vel


def bass_note(f: float, dur: float, vel: float) -> np.ndarray:
    t = tt(int((dur + 0.3) * SR))
    ph = 2 * np.pi * f * t
    y = np.sin(ph) + 0.35 * np.sin(2 * ph) * np.exp(-t * 3) + 0.12 * np.sin(3 * ph) * np.exp(-t * 6)
    env = (1 - np.exp(-t / 0.009)) * np.exp(-t * 1.1)
    env *= np.where(t > dur, np.exp(-(t - dur) * 14), 1.0)
    return y * env * vel


def ks_note(f: float, dur: float, vel: float, rng, decay: float = 0.9965) -> np.ndarray:
    n = int(dur * SR)
    d = SR / f - 0.5
    li = int(d)
    fr = d - li
    y = np.zeros(n + li + 4)
    init = rng.uniform(-1, 1, li + 3)
    init = np.convolve(init, [0.25, 0.5, 0.25], 'same')  # soft pluck
    off = 3
    y[off : off + li + 3] = init
    k = off + li + 3
    while k < len(y):
        end = min(k + li, len(y))
        m = end - k
        a = y[k - li : k - li + m]
        b = y[k - li - 1 : k - li - 1 + m]
        c = y[k - li - 2 : k - li - 2 + m]
        y[k:end] = decay * 0.5 * ((1 - fr) * (a + b) + fr * (b + c))
        k = end
    y = y[off + li + 3 : off + li + 3 + n]
    y = y - np.mean(y)
    y *= np.minimum(np.arange(len(y)) / (0.004 * SR), 1.0)
    y *= np.minimum((len(y) - np.arange(len(y))) / (0.15 * SR), 1.0)
    return y * vel


def pad_chord(notes, dur: float, vel: float) -> np.ndarray:
    n = int((dur + 3.5) * SR)
    t = tt(n)
    y = np.zeros(n)
    for k, m in enumerate(notes):
        f = mtof(m)
        for det in (-0.0018, 0.0018):
            for h in (1, 2, 3, 4):
                if f * h < 5000:
                    ph = 0.7 * k + 2.1 * h + (det > 0)
                    y += np.sin(2 * np.pi * f * (1 + det) * h * t + ph) / (h * h)
    att = np.sin(np.minimum(t / 1.6, 1.0) * np.pi / 2) ** 2
    rel = np.sin(np.clip((dur + 3.0 - t) / 3.0, 0, 1) * np.pi / 2) ** 2
    lfo = 1 + 0.12 * np.sin(2 * np.pi * 0.13 * t + notes[0])
    return y * att * rel * lfo * vel / len(notes)


def brush(rng, dur: float, vel: float, attack: float = 0.04, decay: float = 0.13) -> np.ndarray:
    n = int(dur * SR)
    t = tt(n)
    z = np.diff(rng.standard_normal(n + 1))  # highpassed
    z = np.convolve(z, [0.5, 0.5], 'same')
    env = np.minimum(t / attack, 1.0) * np.exp(-t / decay)
    return z * env * vel


def tick(rng, vel: float) -> np.ndarray:
    n = int(0.03 * SR)
    t = tt(n)
    z = np.diff(rng.standard_normal(n + 1))
    return z * np.exp(-t / 0.006) * vel


def kick(vel: float) -> np.ndarray:
    t = tt(int(0.32 * SR))
    f = 44 + 55 * np.exp(-t * 20)
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * 11) * (1 - np.exp(-t / 0.002)) * vel


# ---------------------------------------------------------------- harmony
# (bass midi, comping voicing, pad voicing, melody pitch classes)
CHORDS = {
    'Am9': (45, [60, 64, 67, 71], [48, 55, 59, 64], {9, 11, 0, 2, 4, 7}),
    'Fmaj7': (41, [57, 60, 64, 67], [48, 53, 57, 60], {9, 11, 0, 2, 4, 7, 5}),
    'Dm9': (38, [60, 64, 65, 69], [50, 53, 57, 60], {9, 11, 0, 2, 4, 7, 5}),
    'E7sus4': (40, [62, 64, 69, 71], [47, 52, 57, 62], {9, 11, 0, 2, 4, 7}),
    'G6': (43, [62, 67, 69, 71], [43, 50, 55, 59], {9, 11, 0, 2, 4, 7}),
}
PROG_A = ['Am9', 'Fmaj7', 'Dm9', 'E7sus4']
PROG_B = ['Dm9', 'Am9', 'Fmaj7', 'G6']


def chord_at(bar: int) -> str:
    u = bar // 2
    prog = PROG_B if 68 <= u * 2 < 98 else PROG_A
    return prog[u % 4]


def eighth_time(bar: int, beat: float) -> float:
    """Start sample of a beat position inside a bar with swing on the off-eighths."""
    off = SWING if abs((beat * 2) % 2 - 1) < 1e-6 else 0.0
    return bar * BAR + (beat + off) * BEAT


def melody(rng, bars: range, lo: int, hi: int, density: float):
    """Yield (bar, beat, midi, dur_beats) for a simple chord-aware evolving phrase."""
    templates = [
        [(0, 1.5), (1.5, 0.5), (2, 1.0), (3, 1.0)],
        [(0.5, 1.0), (1.5, 1.0), (3, 1.0)],
        [(0, 1.0), (1, 1.0), (2.5, 1.5)],
        [(1, 2.0), (3, 0.5), (3.5, 0.5)],
        [(0, 3.0)],
    ]
    cur = None
    phrase_cache: dict[int, list] = {}
    bars = list(bars)
    for i, bar in enumerate(bars):
        pos = i % 8
        if pos in phrase_cache:  # phrase repeat (A A') with small variation
            pass
        ch = CHORDS[chord_at(bar)]
        pool = [m for m in range(lo, hi + 1) if m % 12 in ch[3]]
        chord_tones = [
            m
            for m in pool
            if m % 12
            in {
                (ch[0]) % 12,
                (ch[0] + 3) % 12,
                (ch[0] + 7) % 12,
                (ch[0] + 4) % 12,
                (ch[0] + 10) % 12,
                (ch[0] + 11) % 12,
            }
        ]
        if cur is None:
            cur = pool[len(pool) // 2]
        if i % 8 >= 4 and (i - 4) in phrase_cache:
            tmpl = phrase_cache[i - 4]
        else:
            tmpl = templates[int(rng.integers(len(templates)))]
        phrase_cache[i] = tmpl
        if rng.random() > density and pos not in (0, 4):
            continue
        for k, (b, d) in enumerate(tmpl):
            idx = min(range(len(pool)), key=lambda j: abs(pool[j] - cur))
            step = int(rng.choice([-2, -1, -1, 0, 1, 1, 2]))
            idx = int(np.clip(idx + step, 0, len(pool) - 1))
            cur = pool[idx]
            if k == len(tmpl) - 1 and chord_tones:
                cur = min(chord_tones, key=lambda m: abs(m - cur))
            yield bar, b, cur, d


# ---------------------------------------------------------------- music
def render_music() -> dict[str, np.ndarray]:
    rng = np.random.default_rng(84)
    bufs = {k: np.zeros(N + TAIL) for k in ('bass', 'ep', 'vib', 'ks', 'pad', 'drum')}
    L = lambda: None  # noqa: E731  (placeholder to keep section tables compact)
    del L

    # pads: one per 2-bar chord unit
    for u in range(0, NBARS // 2 + 1):
        bar = u * 2
        sec = section_of(bar)
        lvl = {
            'intro': 0.55,
            'groove': 0.35,
            'breakdown': 0.7,
            'lead': 0.35,
            'drift': 0.8,
            'lead2': 0.4,
            'return': 0.6,
        }[sec]
        if bar >= NBARS:
            continue
        ch = CHORDS[chord_at(bar)]
        put(bufs['pad'], bar * BAR, pad_chord(ch[2], 2 * BAR / SR, lvl))

    # bass
    for bar in range(NBARS):
        sec = section_of(bar)
        ch = CHORDS[chord_at(bar)]
        root = ch[0]
        f = mtof(root)
        fifth = mtof(root + 7)
        octv = mtof(root + 12)
        pat = int(rng.integers(3))
        if sec == 'intro':
            if bar >= 8 and bar % 2 == 0:
                put(bufs['bass'], bar * BAR, bass_note(f, 7.0 * BEAT / SR, 0.45))
        elif sec in ('groove', 'lead', 'lead2'):
            v = 0.8
            put(bufs['bass'], eighth_time(bar, 0), bass_note(f, 1.4 * BEAT / SR, v))
            if pat == 0:
                put(bufs['bass'], eighth_time(bar, 2.5), bass_note(fifth, 0.9 * BEAT / SR, v * 0.7))
                put(bufs['bass'], eighth_time(bar, 3.5), bass_note(octv, 0.4 * BEAT / SR, v * 0.5))
            elif pat == 1:
                put(bufs['bass'], eighth_time(bar, 1.5), bass_note(f, 0.5 * BEAT / SR, v * 0.6))
                put(bufs['bass'], eighth_time(bar, 3), bass_note(fifth, 0.9 * BEAT / SR, v * 0.7))
            else:
                put(bufs['bass'], eighth_time(bar, 2), bass_note(octv, 0.9 * BEAT / SR, v * 0.6))
                put(bufs['bass'], eighth_time(bar, 3.5), bass_note(fifth, 0.4 * BEAT / SR, v * 0.5))
        elif sec == 'breakdown':
            if bar % 2 == 0:
                put(bufs['bass'], bar * BAR, bass_note(f, 7.0 * BEAT / SR, 0.5))
        elif sec == 'drift':
            put(bufs['bass'], bar * BAR, bass_note(f, 3.6 * BEAT / SR, 0.6))
            if bar % 2 == 1:
                put(bufs['bass'], eighth_time(bar, 2), bass_note(fifth, 1.5 * BEAT / SR, 0.45))
        else:  # return
            if bar < 101 and bar % 2 == 0:
                put(bufs['bass'], bar * BAR, bass_note(f, 7.0 * BEAT / SR, 0.5))

    # electric piano comping
    comp_pats = [[0, 1.5], [0.5, 2.5, 3.5], [1.5, 3.0], [0, 2.5]]
    for bar in range(NBARS):
        sec = section_of(bar)
        if sec not in ('groove', 'lead', 'lead2', 'drift'):
            continue
        ch = CHORDS[chord_at(bar)]
        if sec == 'drift':  # slow rolled arpeggios
            for k, m in enumerate(ch[1] + [ch[1][1] + 12]):
                if (bar + k) % 3 == 2:
                    continue
                put(
                    bufs['ep'],
                    eighth_time(bar, k * 0.75 + 0.25 * (k % 2)),
                    ep_note(mtof(m), 0.9, 0.34 + 0.05 * rng.random()),
                )
            continue
        gain = {'groove': 0.55, 'lead': 0.4, 'lead2': 0.32}[sec]
        pat = comp_pats[int(rng.integers(len(comp_pats)))]
        for b in pat:
            for k, m in enumerate(ch[1]):
                t0 = eighth_time(bar, b) + k * 0.007 * SR
                put(bufs['ep'], t0, ep_note(mtof(m), 0.55, gain * (0.85 + 0.3 * rng.random())))

    # vibraphone: bells in intro/groove/return, leads in 'lead'
    for bar in range(NBARS):
        sec = section_of(bar)
        ch = CHORDS[chord_at(bar)]
        if sec in ('intro', 'return') and bar % 2 == 1:
            for k in range(int(rng.integers(1, 4))):
                m = int(rng.choice([m for m in range(72, 90) if m % 12 in ch[3]]))
                put(
                    bufs['vib'],
                    bar * BAR + (k * 1.5 + rng.uniform(0, 1.2)) * BEAT,
                    vibes_note(mtof(m), 0.38, rng),
                )
        elif sec == 'groove' and bar % 4 == 3:
            m = int(rng.choice([m for m in range(72, 86) if m % 12 in ch[3]]))
            put(bufs['vib'], eighth_time(bar, 1.5), vibes_note(mtof(m), 0.4, rng))
        elif sec == 'breakdown' and bar >= 40:
            m = int(rng.choice([m for m in range(72, 88) if m % 12 in ch[3]]))
            put(bufs['vib'], eighth_time(bar, 2.5), vibes_note(mtof(m), 0.4, rng))
        elif sec == 'lead2' and bar % 4 == 1:
            m = int(rng.choice([m for m in range(79, 93) if m % 12 in ch[3]]))
            put(bufs['vib'], eighth_time(bar, 3), vibes_note(mtof(m), 0.3, rng))
    mrng = np.random.default_rng(1984)
    for bar, b, m, _d in melody(mrng, range(44, 68), 72, 88, 0.85):
        put(bufs['vib'], eighth_time(bar, b), vibes_note(mtof(m), 0.55, mrng))
    for bar, b, m, d in melody(mrng, range(84, 98), 67, 81, 0.8):
        put(bufs['ep'], eighth_time(bar, b), ep_note(mtof(m), d * BEAT / SR * 0.9, 0.5))

    # Karplus-Strong plucks: arpeggio in breakdown, melody in drift
    for bar in range(32, 44):
        ch = CHORDS[chord_at(bar)]
        notes = [
            ch[1][0] - 12,
            ch[1][1] - 12,
            ch[1][2] - 12,
            ch[1][3] - 12,
            ch[1][2] - 12,
            ch[1][1] - 12,
        ]
        for k in range(8):
            if rng.random() < 0.15:
                continue
            m = notes[k % len(notes)] + (12 if k % 4 == 3 else 0)
            put(bufs['ks'], eighth_time(bar, k * 0.5), ks_note(mtof(m), 1.4, 0.5, rng))
    drng = np.random.default_rng(2084)
    for bar, b, m, _d in melody(drng, range(68, 84), 62, 79, 0.75):
        put(bufs['ks'], eighth_time(bar, b), ks_note(mtof(m), 2.2, 0.55, drng, 0.9972))

    # brushed percussion
    for bar in range(NBARS):
        sec = section_of(bar)
        lvl = {'groove': 0.8, 'lead': 1.0, 'lead2': 0.9, 'drift': 0.35}.get(sec, 0.0)
        if sec == 'return':
            lvl = max(0.0, 0.7 * (101 - bar) / 3) if bar <= 101 else 0.0
        if sec == 'groove' and bar < 16:
            lvl *= 0.6 + 0.4 * (bar - 12) / 4
        hats = {'breakdown': 0.5}.get(sec, 0.0)
        if lvl > 0:
            for b in range(4):
                acc = 1.0 if b in (1, 3) else 0.55
                put(
                    bufs['drum'], eighth_time(bar, b), brush(rng, 0.4, 0.05 * lvl * acc, 0.05, 0.14)
                )
                put(
                    bufs['drum'],
                    eighth_time(bar, b + 0.5),
                    tick(rng, 0.028 * lvl * (0.7 + 0.5 * rng.random())),
                )
            if sec != 'drift':
                put(bufs['drum'], eighth_time(bar, 0), kick(0.4 * lvl))
                if bar % 2 == 1:
                    put(bufs['drum'], eighth_time(bar, 2.5), kick(0.25 * lvl))
        if hats:
            for b in range(4):
                put(bufs['drum'], eighth_time(bar, b + 0.5), tick(rng, 0.026 * hats))

    stems = {k: fold(v) for k, v in bufs.items()}
    ir = reverb_ir(1.9, 11)
    beat = BEAT
    vib = stems['vib']
    vib = vib + circ_delay(vib, int(beat * 0.75), 0.4)
    ep = stems['ep']
    ep = ep + circ_delay(ep, int(beat * 0.75), 0.25)
    ks = stems['ks']
    ks = ks + circ_delay(ks, int(beat * 1.5), 0.3)
    wet_in = 0.7 * vib + 0.8 * ep + 0.9 * ks + 0.5 * stems['pad'] + 0.5 * stems['drum']
    wet = circ_reverb(wet_in, ir)
    dry = (
        0.8 * vib
        + 0.9 * ep
        + 0.9 * ks
        + 0.8 * stems['pad']
        + 1.0 * stems['bass']
        + 0.9 * stems['drum']
    )
    music = dry + 0.55 * wet
    music = highpass(music, 35.0, 2.0)
    return {'music': music}


# ---------------------------------------------------------------- environment
def render_env(music_rms: float) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(3000)
    t = tt(N)

    # ship / ventilation hum (all frequencies are whole cycles over the loop)
    def whole(f: float) -> float:
        return round(f * N / SR) * SR / N

    hum = np.zeros(N)
    for f, a, p in ((55, 1.0, 0.3), (110, 0.55, 1.1), (165, 0.25, 2.0), (82.5, 0.3, 0.4)):
        hum += a * np.sin(2 * np.pi * whole(f) * t + p)
        hum += 0.5 * a * np.sin(2 * np.pi * (whole(f) + 3 / 300) * t + p * 2)  # slow beating
    air = bandpass(rng.standard_normal(N), 180, 900)
    air = air / air.std() * (1 + 0.25 * smooth_noise(rng, N, 0.07))
    hum = hum / rms(hum) * 0.06 + air * 0.05 / rms(air)
    hum *= 1 + 0.1 * smooth_noise(rng, N, 0.05)

    # non-vocal room bed: soft pink-ish air, slowly breathing (steady noise, no voice-like
    # modulation), plus a darker low-mid wash for the bar-room body
    n0 = rng.standard_normal(N)
    bed = lowpass(highpass(n0, 200, 2.0), 2400, 2.0)
    fr = np.fft.rfftfreq(N, 1 / SR)
    pink = np.fft.irfft(np.fft.rfft(bed) / np.sqrt(np.maximum(fr, 200.0) / 200.0), N)
    pink = pink / rms(pink)
    wash = lowpass(highpass(rng.standard_normal(N), 90), 420, 2.0)
    wash = wash / rms(wash)
    room_air = (pink + 0.5 * wash) * (1 + 0.12 * smooth_noise(rng, N, 0.04))
    room_air = room_air / rms(room_air)

    # distant crowd murmur: six diffuse babbling 'voices', no words, very quiet
    vowels = [
        (730, 1090, 2440),
        (270, 2290, 3010),
        (570, 840, 2410),
        (440, 1020, 2240),
        (300, 870, 2240),
        (660, 1720, 2410),
    ]
    murmur = np.zeros(N)
    for _ in range(6):
        f0 = rng.uniform(95, 235)
        vib = 1 + 0.06 * smooth_noise(rng, N, 0.6) * 0.5 + 0.02 * smooth_noise(rng, N, 5)
        ph = np.cumsum(f0 * vib) / SR
        ph *= round(ph[-1]) / ph[-1]  # whole cycles -> seamless
        buzz = (ph % 1.0) - 0.5
        buzz += 0.25 * rng.standard_normal(N)
        spec = np.fft.rfft(buzz)
        fr = np.fft.rfftfreq(N, 1 / SR)
        va, vb = rng.choice(len(vowels), 2, replace=False)
        ya = np.fft.irfft(spec * formant_mask(fr, vowels[va]), N)
        yb = np.fft.irfft(spec * formant_mask(fr, vowels[vb]), N)
        mix = 0.5 + 0.5 * np.tanh(1.5 * smooth_noise(rng, N, 2.5))
        voice = ya * (1 - mix) + yb * mix
        z = smooth_noise(rng, N, rng.uniform(0.7, 1.4))
        env = np.exp(0.5 * z)
        env *= 1 + 0.0
        voice = voice / rms(voice) * env / np.sqrt(np.mean(env * env))
        murmur += voice * np.exp(0.5 * smooth_noise(rng, N, 0.05))  # slow comings and goings
    murmur = lowpass(murmur, 1800, 3.0)
    murmur = highpass(murmur, 120)
    murmur *= 1 + 0.2 * smooth_noise(rng, N, 0.04)
    murmur = murmur / rms(murmur)

    ev = np.zeros(N + TAIL)
    laugh = np.zeros(N + TAIL)
    room = np.zeros(N + TAIL)  # events that get extra reverb (distant)
    r = np.random.default_rng(4000)

    # glass / bottle clinks
    def clink(freq: float, vel: float) -> np.ndarray:
        n = int(0.9 * SR)
        tm = tt(n)
        y = np.zeros(n)
        for ratio, a, dec in ((1.0, 1.0, 12), (2.32, 0.55, 18), (3.87, 0.3, 25), (5.4, 0.12, 30)):
            if freq * ratio < 9800:
                y += a * np.sin(2 * np.pi * freq * ratio * tm + r.uniform(0, 6)) * np.exp(-tm * dec)
        y *= 1 - np.exp(-tm / 0.0006)
        return y * vel

    def clunk(vel: float) -> np.ndarray:
        tm = tt(int(0.35 * SR))
        f = r.uniform(520, 800)
        return (
            np.sin(2 * np.pi * f * tm) * np.exp(-tm * 30)
            + 0.4 * np.sin(2 * np.pi * f * 2.7 * tm) * np.exp(-tm * 45)
        ) * vel

    for _ in range(46):
        t0 = r.uniform(0, N)
        f = r.uniform(2300, 4400)
        put(ev, t0, clink(f, r.uniform(0.35, 0.8)))
        if r.random() < 0.4:
            put(ev, t0 + r.uniform(0.06, 0.14) * SR, clink(f * r.uniform(1.1, 1.3), 0.4))
        if r.random() < 0.3:
            put(ev, t0 + r.uniform(0.2, 0.6) * SR, clunk(r.uniform(0.25, 0.5)))

    # latinum coin clicks and drops
    def coin(vel: float) -> np.ndarray:
        n = int(0.25 * SR)
        tm = tt(n)
        f = r.uniform(2800, 4200)
        y = np.sin(2 * np.pi * f * tm) * np.exp(-tm * 55)
        y += 0.5 * np.sin(2 * np.pi * f * 2.76 * tm) * np.exp(-tm * 80) if f * 2.76 < 9800 else 0
        y += 0.5 * np.diff(r.standard_normal(n + 1)) * np.exp(-tm * 400)
        return y * vel

    for _ in range(70):  # single clicks, sometimes in little stacks
        t0 = r.uniform(0, N)
        for k in range(int(r.integers(1, 4))):
            put(ev, t0 + k * r.uniform(0.07, 0.16) * SR, coin(r.uniform(0.2, 0.55)))
    for _ in range(26):  # drops: bouncing, speeding up
        t0 = r.uniform(0, N)
        gap, amp, tc = r.uniform(0.11, 0.16), r.uniform(0.5, 0.8), 0.0
        for _ in range(int(r.integers(4, 8))):
            put(ev, t0 + tc * SR, coin(amp))
            tc += gap
            gap *= 0.66
            amp *= 0.72

    # dabo wheel: ticks that slow down, a final lazy tick or two
    def tick_sound(vel: float, fr: float) -> np.ndarray:
        n = int(0.06 * SR)
        tm = tt(n)
        y = np.sin(2 * np.pi * fr * tm) * np.exp(-tm * 230)
        y += 0.7 * np.sin(2 * np.pi * 330 * tm) * np.exp(-tm * 120)
        y += 0.3 * np.diff(r.standard_normal(n + 1)) * np.exp(-tm * 500)
        return y * vel

    for s in range(9):
        t0 = (s + r.uniform(0.15, 0.85)) * N / 9
        gap, tc = 0.045, 0.0
        base = r.uniform(1500, 2200)
        while gap < 1.25:
            vel = (0.18 + 0.4 * min(1.0, gap / 0.35)) * r.uniform(0.85, 1.1)
            put(ev, t0 + tc * SR, tick_sound(vel, base * (1 + 0.04 * (int(tc * 50) % 2))))
            tc += gap * r.uniform(0.96, 1.04)
            gap *= 1.085
        wh = bandpass(r.standard_normal(int(tc * SR)), 600, 2500)
        wenv = np.sin(np.linspace(0, np.pi, len(wh))) ** 2 * np.exp(-np.linspace(0, 3, len(wh)))
        put(ev, t0, wh * wenv * 0.05 / wh.std())

    # distant till ring
    def till(vel: float) -> np.ndarray:
        tm = tt(int(2.2 * SR))
        f = r.uniform(1900, 2300)
        y = np.zeros_like(tm)
        for ratio, a, dec in ((1.0, 1.0, 4), (2.41, 0.6, 7), (3.1, 0.35, 9)):
            y += a * np.sin(2 * np.pi * f * ratio * tm) * np.exp(-tm * dec)
        y *= 1 - np.exp(-tm / 0.001)
        return lowpass(y, 5000, 1) * vel

    for _ in range(7):
        t0 = r.uniform(0, N)
        put(room, t0, till(0.5))
        if r.random() < 0.5:
            put(room, t0 + 0.28 * SR, till(0.3))

    # extra bar-room life: table taps and clay chip stacks
    def tap(vel: float) -> np.ndarray:
        n = int(0.12 * SR)
        tm = tt(n)
        f = r.uniform(180, 340)
        y = np.sin(2 * np.pi * f * tm) * np.exp(-tm * 55)
        y += 0.25 * np.diff(r.standard_normal(n + 1)) * np.exp(-tm * 300)
        return y * vel

    def chip(vel: float) -> np.ndarray:
        n = int(0.1 * SR)
        tm = tt(n)
        f = r.uniform(1100, 1800)
        y = np.sin(2 * np.pi * f * tm) * np.exp(-tm * 90)
        y += 0.5 * np.sin(2 * np.pi * f * 1.9 * tm) * np.exp(-tm * 130)
        y += 0.3 * np.diff(r.standard_normal(n + 1)) * np.exp(-tm * 350)
        return y * vel

    for _ in range(34):
        t0 = r.uniform(0, N)
        for k in range(int(r.integers(1, 4))):
            put(ev, t0 + k * r.uniform(0.15, 0.35) * SR, tap(r.uniform(0.2, 0.45)))
    for _ in range(22):
        t0 = r.uniform(0, N)
        for k in range(int(r.integers(3, 7))):
            put(ev, t0 + k * r.uniform(0.05, 0.1) * SR, chip(r.uniform(0.25, 0.5) * (1 + 0.1 * k)))
    for _ in range(30):  # a few extra glass clinks
        put(ev, r.uniform(0, N), clink(r.uniform(2300, 4400), r.uniform(0.3, 0.6)))

    # rare, soft, distant laughter-like swells (formant 'a' with syllabic bursts, no words)
    for _ in range(LAUGH_COUNT):
        dur = r.uniform(1.0, 2.2)
        n = int(dur * SR)
        tm = tt(n)
        f0 = r.uniform(130, 260) * (1 + r.uniform(-0.1, 0.0) * tm / dur)
        ph = np.cumsum(f0) / SR * 2 * np.pi
        src = (np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.3 * np.sin(3 * ph)) + 0.2 * r.standard_normal(
            n
        )
        fr = np.fft.rfftfreq(n, 1 / SR)
        src = np.fft.irfft(np.fft.rfft(src) * formant_mask(fr, (730, 1090, 2440), 0.15), n)
        rate = r.uniform(4.5, 6.5)
        syl = np.abs(np.sin(np.pi * rate * tm)) ** 1.5
        swell = np.sin(np.pi * tm / dur) ** 2 * np.exp(-tm / (dur * 0.8))
        y = lowpass(src * syl * swell, 1400, 3)
        put(laugh, r.uniform(0, N), y / np.abs(y).max() * r.uniform(0.8, 1.0))

    ev = fold(ev)
    room = fold(room)
    room_wet = circ_reverb(room, reverb_ir(1.4, 21)) * 0.8 + 0.5 * room
    ev_rev = circ_reverb(ev, reverb_ir(0.8, 31, 3500))
    events = ev * 0.8 + 0.35 * ev_rev + room_wet
    events = highpass(events, 150)
    laugh = fold(laugh)
    laugh = circ_reverb(laugh, reverb_ir(1.6, 41)) * 0.8 + 0.4 * laugh
    return {'hum': hum, 'room_bed': room_air, 'murmur': murmur, 'laugh': laugh, 'events': events}


# ---------------------------------------------------------------- output
def metrics(x: np.ndarray) -> dict:
    n = len(x)
    seam = np.concatenate([x[-SR // 2 :], x[: SR // 2]])
    win = SR
    starts = np.arange(0, n - win, win // 2)
    wr = np.array([rms(x[s : s + win]) for s in starts])
    d = np.abs(np.diff(x))
    return {
        'peak_db': db(np.abs(x).max()),
        'rms_db': db(rms(x)),
        'dc': float(x.mean()),
        'nan': bool(np.isnan(x).any()),
        'seam_jump': float(abs(x[0] - x[-1])),
        'diff_p999': float(np.quantile(d, 0.999)),
        'diff_max': float(d.max()),
        'seam_rms_db': db(rms(seam)),
        'rms1s_mean_db': db(wr.mean()),
        'rms1s_min_db': db(wr.min()),
        'rms1s_max_db': db(wr.max()),
        'rms1s_std_db': float(np.std(20 * np.log10(wr + 1e-9))),
    }


def write_wav(path: Path, x: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.round(np.clip(x, -1, 1) * 32767).astype('<i2')
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def make_preview(x: np.ndarray) -> np.ndarray:
    xf = SR
    clip = (60 * SR + 2 * xf) // 3
    starts = [6 * SR, 140 * SR, 255 * SR]
    out = x[starts[0] : starts[0] + clip].copy()
    ramp = np.linspace(0, 1, xf)
    for s in starts[1:]:
        seg = x[s : s + clip]
        a, b = np.cos(ramp * np.pi / 2), np.sin(ramp * np.pi / 2)
        out[-xf:] = out[-xf:] * a + seg[:xf] * b
        out = np.concatenate([out, seg[xf:]])
    f = int(0.05 * SR)
    out[:f] *= np.linspace(0, 1, f)
    out[-f:] *= np.linspace(1, 0, f)
    return out


def main() -> None:
    print('music...')
    music = render_music()['music']
    m_rms = rms(music)
    music /= m_rms  # bed RMS = 1.0
    print('environment...')
    env = render_env(1.0)
    room_bed = env['room_bed'] * 0.3
    hum = env['hum'] / rms(env['hum']) * 0.16
    events = env['events']
    events = events / np.abs(events).max() * 1.35  # loudest event ~ +2.6 dB over bed RMS
    murmur = env['murmur'] * MURMUR_GAIN
    laugh = env['laugh'] / np.abs(env['laugh']).max() * LAUGH_GAIN
    mix = music + room_bed + hum + events + murmur + laugh
    mix -= mix.mean()
    mix = highpass(mix, 30.0, 2.0)
    g = 10 ** (TARGET_RMS_DB / 20) / rms(mix)
    y = mix * g
    peak = 10 ** (PEAK_DB / 20)
    if np.abs(y).max() > peak:  # gentle tanh peak control, then land the peak on -6 dBFS
        thr = peak * 0.9
        y = thr * np.tanh(y / thr)
    y = y * (peak / np.abs(y).max())
    y -= y.mean()
    y = np.clip(y, -peak * 1.001, peak * 1.001)
    print(f'  murmur RMS vs bed RMS: {db(rms(murmur)):+.1f} dB (was {db(0.42):+.1f})')
    print(f'  laughter peak vs bed RMS: {db(LAUGH_GAIN):+.1f} dB, {LAUGH_COUNT} swells (was 12)')
    ev_peak_rel = db(np.abs(events * g).max() / (rms(music) * g))
    write_wav(OUT, y)
    pv = make_preview(y)
    write_wav(PREVIEW, pv)
    m = metrics(np.round(y * 32767) / 32767)
    print(f'{OUT}: {OUT.stat().st_size / 1e6:.2f} MB, {len(y) / SR:.3f} s')
    print(f'{PREVIEW}: {PREVIEW.stat().st_size / 1e6:.2f} MB, {len(pv) / SR:.3f} s')
    for k, v in m.items():
        print(f'  {k}: {v:.5f}' if isinstance(v, float) else f'  {k}: {v}')
    print(f'  loudest event peak vs music bed RMS: {ev_peak_rel:+.1f} dB')
    print(f'  loop seam |x[0]-x[-1]| / p99.9 sample step: {m["seam_jump"] / m["diff_p999"]:.2f}')


if __name__ == '__main__':
    main()
