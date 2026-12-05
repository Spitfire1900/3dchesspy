"""Synthesize the 'ferengi' sound pack (Quark's bar / Promenade bazaar) from scratch.

Run from the project root:  python tools/gen_sounds_ferengi.py  (needs numpy; tooling only).
Writes assets/sounds/ferengi/<event>.wav: 16-bit PCM mono 44.1 kHz, deterministic.
Everything is additive/FM synthesis and filtered noise; no sampled audio.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path(__file__).resolve().parents[1] / 'assets' / 'sounds' / 'ferengi'
PEAK = 10 ** (-3 / 20)  # -3 dBFS

# Inharmonic partial ratios: coin / glass / bell
COIN = [(1.0, 1.0), (2.76, 0.6), (5.40, 0.35), (8.93, 0.18)]
GLASS = [(1.0, 1.0), (2.32, 0.5), (4.25, 0.28), (6.63, 0.12)]
BELL = [(1.0, 1.0), (2.0, 0.5), (2.4, 0.4), (3.0, 0.3), (4.1, 0.2), (5.95, 0.12)]


def rng(seed: int) -> np.random.Generator:
    return np.random.default_rng(seed)


def tvec(dur: float) -> np.ndarray:
    return np.arange(int(dur * SR)) / SR


def place(buf: np.ndarray, sig: np.ndarray, at: float, gain: float = 1.0) -> None:
    i = int(at * SR)
    if i >= len(buf):
        return
    n = min(len(sig), len(buf) - i)
    buf[i : i + n] += sig[:n] * gain


def partials(f0, parts, dur, decay, phase_seed=0, detune=0.0):
    """Sum of decaying sines; higher partials decay faster."""
    t = tvec(dur)
    r = rng(1000 + phase_seed)
    sig = np.zeros_like(t)
    for k, (ratio, amp) in enumerate(parts):
        ph = r.uniform(0, 2 * np.pi)
        f = f0 * ratio * (1 + detune * r.uniform(-1, 1))
        sig += amp * np.sin(2 * np.pi * f * t + ph) * np.exp(-t * decay * (1 + 0.45 * k))
    # 0.6 ms attack to avoid clicks
    a = int(0.0006 * SR)
    sig[:a] *= np.linspace(0, 1, a)
    return sig


def lowpass(x, fc):
    """One-pole-ish smoothing via FFT brickwall with soft knee."""
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(spec / (1 + (f / fc) ** 4), len(x))


def highpass(x, fc):
    return x - lowpass(x, fc)


def noise_burst(dur, decay, seed, lp=None, hp=None):
    n = rng(seed).standard_normal(int(dur * SR))
    if lp:
        n = lowpass(n, lp)
    if hp:
        n = highpass(n, hp)
    t = tvec(dur)
    env = np.exp(-t * decay)
    a = int(0.0005 * SR)
    env[:a] *= np.linspace(0, 1, a)
    return n / (np.max(np.abs(n)) + 1e-9) * env


def thump(f0, dur, decay, drop=0.5):
    t = tvec(dur)
    f = f0 * (1 - drop * (1 - np.exp(-t * 40)))
    ph = 2 * np.pi * np.cumsum(f) / SR
    return np.sin(ph) * np.exp(-t * decay)


def coin(f0=2300, dur=0.3, decay=22, seed=0, detune=0.01):
    return partials(f0, COIN, dur, decay, seed, detune)


def glass(f0=2800, dur=0.4, decay=14, seed=0):
    return partials(f0, GLASS, dur, decay, seed, 0.004)


def bell(f0=1760, dur=1.0, decay=4.0, seed=0):
    """Warm FM-ish bell: inharmonic partials plus a touch of FM shimmer."""
    t = tvec(dur)
    mod = np.sin(2 * np.pi * f0 * 3.5 * t) * 1.2 * np.exp(-t * 9)
    fm = np.sin(2 * np.pi * f0 * t + mod) * np.exp(-t * decay)
    return 0.6 * fm + 0.5 * partials(f0, BELL, dur, decay, seed, 0.002)


def felt_tap(dur=0.16, seed=0, pitch=170):
    """Coin set down on felt: soft low thud + dull noise + faint metallic tick."""
    sig = thump(pitch, dur, 38, 0.35) * 0.9
    sig += 0.5 * noise_burst(dur, 60, seed, lp=1800)
    sig += 0.12 * coin(3100, dur, 70, seed)
    return sig


def echo(x, taps, tail=0.3):
    out = np.concatenate([x, np.zeros(int(tail * SR))])
    for delay, gain in taps:
        place(out, lowpass(x, 6000), delay, gain)
    return out


def reverb(x, wet=0.25, tail=0.45, seed=7):
    """Cheap room: decaying filtered noise impulse response convolved via FFT."""
    n = int(tail * SR)
    t = np.arange(n) / SR
    ir = rng(seed).standard_normal(n) * np.exp(-t * 7)
    ir = lowpass(ir, 5000)
    ir[0] = 0
    size = len(x) + n
    y = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)
    y *= np.max(np.abs(x)) / (np.max(np.abs(y)) + 1e-9) * wet
    out = np.concatenate([x, np.zeros(n)])
    out += y[: len(out)]
    return out


def brass_note(freq, dur, seed=0, vib=0.0):
    """Muted brass: harmonic stack with a swelling lowpass, short attack."""
    t = tvec(dur)
    f = freq * (1 + vib * np.sin(2 * np.pi * 5.5 * t) * np.minimum(t * 4, 1))
    ph = 2 * np.pi * np.cumsum(f) / SR
    sig = sum(np.sin(h * ph) / h**1.1 for h in range(1, 12))
    bright = np.minimum(t / 0.05, 1)
    sig = sig * (0.45 + 0.55 * bright) + 0.25 * lowpass(sig, 1200)
    env = np.minimum(t / 0.012, 1) * np.exp(-t * 3.0) * np.minimum((dur - t) / 0.04, 1)
    return sig * env


def till(seed=0):
    """Mechanical till: lever clunk, ratchet ticks, drawer slam, then a bright ring."""
    out = np.zeros(int(1.0 * SR))
    place(out, thump(110, 0.1, 30) * 0.9 + noise_burst(0.1, 45, seed, lp=2500) * 0.6, 0.0)
    for i in range(5):  # ratchet
        place(out, noise_burst(0.02, 220, seed + i, hp=2500) * 0.3, 0.07 + i * 0.022)
    place(out, thump(85, 0.18, 22) * 0.9 + noise_burst(0.18, 30, seed + 9, lp=1500) * 0.5, 0.2)
    place(out, bell(2093, 0.8, 5.5, seed) * 0.7, 0.22)
    place(out, glass(3136, 0.5, 9, seed) * 0.35, 0.22)
    return out


def coin_stack(n, start, step, f_lo, f_hi, seed, gain=0.6):
    """n coins clinking in sequence, glissing from f_lo to f_hi."""
    dur = start + n * step + 0.35
    out = np.zeros(int(dur * SR))
    r = rng(seed)
    for i in range(n):
        f = f_lo * (f_hi / f_lo) ** (i / max(n - 1, 1)) * r.uniform(0.97, 1.03)
        place(
            out,
            coin(f, 0.28, 24, seed + i),
            start + i * step + r.uniform(0, step * 0.15),
            gain * r.uniform(0.7, 1.0),
        )
    return out


def fit(sig, dur=None):
    if dur is not None:
        n = int(dur * SR)
        sig = np.concatenate([sig, np.zeros(max(0, n - len(sig)))])[:n]
    return sig


# --- events -------------------------------------------------------------------------


def ev_select():
    s = coin(3300, 0.14, 40, 1) * 0.6 + felt_tap(0.14, 1, 210) * 0.5
    return fit(s, 0.14)


def ev_deselect():
    s = coin(2300, 0.12, 45, 2) * 0.5 + felt_tap(0.12, 2, 150) * 0.5
    return fit(s, 0.12)


def ev_move():
    s = felt_tap(0.24, 3, 160) + 0.5 * coin(2600, 0.24, 30, 3)
    return fit(reverb(s, 0.12, 0.1), 0.3)


def ev_move_cross():
    s = felt_tap(0.3, 4, 190) + 0.5 * coin(2900, 0.3, 26, 4)
    s += 0.4 * glass(3900, 0.3, 24, 4)
    out = np.zeros(int(0.5 * SR))
    place(out, s, 0.0)
    place(out, 0.35 * coin(4200, 0.2, 38, 5), 0.07)
    return fit(reverb(out, 0.15, 0.2), 0.55)


def ev_capture():
    out = np.zeros(int(0.8 * SR))
    place(out, noise_burst(0.3, 12, 11, lp=7000, hp=1500) * 0.5, 0.0)  # scoop
    r = rng(12)
    for i in range(9):  # clatter
        place(out, coin(r.uniform(1800, 4200), 0.25, 28, 20 + i), i * 0.028, r.uniform(0.35, 0.8))
    place(out, thump(120, 0.15, 28) * 0.7, 0.0)
    place(out, bell(2637, 0.5, 8, 3) * 0.55, 0.3)  # tiny ka-ching
    place(out, glass(3520, 0.3, 14, 3) * 0.25, 0.3)
    return fit(reverb(out, 0.18, 0.3), 0.95)


def ev_castle():
    out = np.zeros(int(0.5 * SR))
    place(out, felt_tap(0.25, 6, 175) + 0.8 * coin(2400, 0.25, 26, 6), 0.0)
    place(out, felt_tap(0.25, 7, 200) + 0.8 * coin(3000, 0.25, 26, 7), 0.14)
    place(out, noise_burst(0.12, 30, 8, lp=5000, hp=1500) * 0.2, 0.07)  # slide between
    return fit(reverb(out, 0.15, 0.2), 0.7)


def ev_promote():
    out = coin_stack(7, 0.0, 0.065, 1700, 4800, 30, 0.55)
    place(out, glass(3520, 0.6, 7, 9) * 0.5, 0.42)
    place(out, bell(4186, 0.7, 5, 9) * 0.35, 0.44)
    shimmer = highpass(rng(31).standard_normal(len(out)), 5000)
    env = np.exp(-(((tvec(len(out) / SR) - 0.5) / 0.22) ** 2))
    out += 0.05 * shimmer * env
    return fit(reverb(out, 0.22, 0.4), 1.2)


def ev_check():
    out = np.zeros(int(0.9 * SR))
    for k, at in enumerate((0.0, 0.17)):  # double warning dabo-bell ping
        place(out, glass(2960, 0.6, 7, 40 + k) * 0.9, at)
        place(out, bell(2960, 0.7, 6, 40 + k) * 0.6, at)
    place(out, noise_burst(0.02, 200, 41, hp=3000) * 0.3, 0.0)
    return fit(reverb(out, 0.15, 0.3), 1.0)


def ev_win():
    dur = 2.9
    out = np.zeros(int(dur * SR))
    place(out, coin_stack(18, 0.0, 0.045, 1600, 4400, 50, 0.5), 0.0)
    place(out, till(55), 0.8, 0.9)
    notes = [(392.0, 0.0, 0.16), (523.25, 0.16, 0.16), (659.25, 0.32, 0.16), (784.0, 0.48, 0.55)]
    for f, at, d in notes:
        place(out, brass_note(f, d + 0.1, 56, 0.004), 1.15 + at, 0.45)
        if at == 0.48:
            place(out, brass_note(f * 1.2599, d + 0.1, 57, 0.004), 1.15 + at, 0.3)
            place(out, brass_note(f * 1.5, d + 0.1, 58, 0.004), 1.15 + at, 0.3)
    place(out, bell(3136, 1.3, 3.2, 8) * 0.4, 1.7)
    place(out, coin_stack(8, 0.0, 0.07, 2500, 4000, 59, 0.35), 1.75)
    return fit(reverb(out, 0.25, 0.7), dur)


def ev_draw():
    dur = 2.0
    out = np.zeros(int(dur * SR))
    r = rng(60)
    at = 0.0
    for i in range(7):  # coins settling: slowing, quieter
        place(out, coin(r.uniform(1900, 3200), 0.28, 26, 60 + i), at, 0.6 * 0.82**i)
        at += 0.05 + 0.035 * i
    place(out, felt_tap(0.2, 61, 140) * 0.6, at)
    place(out, bell(784, 1.4, 2.8, 62) * 0.55, 0.45)  # muted low bell
    place(out, lowpass(bell(1175, 1.2, 3.5, 63), 2500) * 0.25, 0.6)
    return fit(reverb(out, 0.22, 0.6), dur)


def ev_undo():
    out = np.zeros(int(0.5 * SR))
    place(out, coin(3400, 0.2, 30, 70) * 0.55, 0.0)  # descending pair, "take it back"
    place(out, coin(2300, 0.22, 28, 71) * 0.65, 0.09)
    place(out, noise_burst(0.1, 40, 72, lp=3500, hp=1200) * 0.18, 0.02)
    place(out, felt_tap(0.15, 73, 150) * 0.5, 0.09)
    return fit(reverb(out, 0.12, 0.15), 0.55)


def ev_new_game():
    dur = 1.8
    out = np.zeros(int(dur * SR))
    # dabo-wheel spin: ticks that slow down
    t_at, gap = 0.0, 0.02
    r = rng(80)
    while t_at < 1.0:
        place(out, noise_burst(0.015, 260, int(t_at * 1000), hp=2000, lp=9000) * 0.35, t_at)
        place(out, glass(r.uniform(3200, 3600), 0.08, 70, int(t_at * 100)) * 0.25, t_at)
        t_at += gap
        gap *= 1.10
    place(out, coin_stack(5, 0.0, 0.05, 2000, 3600, 81, 0.45), 1.0)
    place(out, bell(2349, 0.8, 4.5, 82) * 0.6, 1.2)
    place(out, glass(3520, 0.5, 8, 83) * 0.3, 1.2)
    return fit(reverb(out, 0.22, 0.5), dur)


def ev_ui_click():
    out = np.zeros(int(0.09 * SR))
    place(out, glass(3600, 0.08, 70, 90), 0.0, 0.7)
    place(out, noise_burst(0.02, 250, 91, hp=3000), 0.0, 0.2)
    return out


def ev_invalid():
    out = np.zeros(int(0.4 * SR))
    place(out, thump(140, 0.15, 22, 0.4) * 0.8, 0.0)  # dull bounced coin
    place(out, lowpass(coin(1500, 0.2, 40, 95, 0.03), 2500) * 0.5, 0.0)
    place(out, thump(110, 0.1, 35, 0.3) * 0.6, 0.11)
    place(out, lowpass(coin(1200, 0.12, 60, 96, 0.03), 2200) * 0.35, 0.11)
    t = tvec(0.25)  # rejected-slot buzz
    sq = np.sign(np.sin(2 * np.pi * 95 * t)) * 0.5 + np.sin(2 * np.pi * 190 * t) * 0.3
    place(out, lowpass(sq, 900) * np.exp(-t * 14) * 0.6, 0.02)
    return fit(out, 0.4)


EVENTS = {
    'select': (ev_select, -6.0),
    'deselect': (ev_deselect, -7.0),
    'move': (ev_move, -5.0),
    'move_cross': (ev_move_cross, -4.0),
    'capture': (ev_capture, -3.0),
    'castle': (ev_castle, -4.0),
    'promote': (ev_promote, -3.0),
    'check': (ev_check, -3.0),
    'win': (ev_win, -3.0),
    'draw': (ev_draw, -3.0),
    'undo': (ev_undo, -5.0),
    'new_game': (ev_new_game, -3.0),
    'ui_click': (ev_ui_click, -7.0),
    'invalid': (ev_invalid, -4.0),
}


def finish(sig: np.ndarray, peak_db: float) -> np.ndarray:
    sig = sig - np.mean(sig)  # no DC
    fi, fo = int(0.002 * SR), int(0.012 * SR)
    sig[:fi] *= np.linspace(0, 1, fi)
    sig[-fo:] *= np.linspace(1, 0, fo)
    return sig / np.max(np.abs(sig)) * 10 ** (peak_db / 20)


def write_wav(path: Path, sig: np.ndarray) -> None:
    pcm = np.round(np.clip(sig, -1, 1) * 32767).astype('<i2')
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, (fn, peak_db) in EVENTS.items():
        sig = finish(fn().astype(np.float64), peak_db)
        write_wav(OUT / f'{name}.wav', sig)
        print(f'{name:11s} {len(sig) / SR:5.2f}s peak {20 * np.log10(np.max(np.abs(sig))):.1f} dB')


if __name__ == '__main__':
    main()
