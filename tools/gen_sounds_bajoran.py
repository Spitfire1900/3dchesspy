"""Generate the 'bajoran' (Bajoran Temple) sound pack into assets/sounds/bajoran/.

Pure synthesis with numpy (inharmonic bell partials, FM, filtered noise, synthetic reverb);
deterministic (fixed seeds). Needs numpy (tooling only, not a runtime dependency).

    poetry run python tools/gen_sounds_bajoran.py
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 44100
PEAK = 10 ** (-3 / 20)  # -3 dBFS
OUT = Path(__file__).resolve().parent.parent / 'assets' / 'sounds' / 'bajoran'
# Hirajoshi-like temple mode (semitones above the root)
MODE = (0, 2, 3, 7, 8)
ROOT = 293.66  # D4


def note(step: int) -> float:
    octave, idx = divmod(step, len(MODE))
    return ROOT * 2 ** ((MODE[idx] + 12 * octave) / 12)


def t_axis(dur: float) -> np.ndarray:
    return np.arange(int(dur * SR)) / SR


def bell(freq, dur, decay=0.25, bright=1.0, glide=None, seed=0):
    """Struck bell: inharmonic partials, higher ones die faster. glide=(ratio) sweeps pitch."""
    t = t_axis(dur)
    rng = np.random.default_rng(seed)
    partials = [
        (1.0, 1.0, 1.0),
        (2.01, 0.55, 1.6),
        (2.76, 0.35, 2.2),
        (4.07, 0.22, 3.0),
        (5.43, 0.12, 4.0),
        (6.9, 0.07, 5.0),
    ]
    f = freq * (1 + (glide - 1) * np.clip(t / (dur * 0.8), 0, 1) ** 2) if glide else freq
    phase = 2 * np.pi * np.cumsum(np.broadcast_to(f, t.shape)) / SR  # f may be a constant
    y = np.zeros_like(t)
    for ratio, amp, dk in partials:
        a = amp if ratio == 1.0 else amp * bright
        ph = rng.uniform(0, 2 * np.pi)
        y += a * np.sin(phase * ratio + ph) * np.exp(-t / (decay / dk))
    # tiny struck transient
    n = rng.standard_normal(len(t))
    y += 0.15 * n * np.exp(-t / 0.004) * bright
    return y


def bowl(freq, dur, rise=0.05, decay=0.8, beat=2.5):
    """Singing bowl: two slightly detuned partials beating, soft attack."""
    t = t_axis(dur)
    y = np.sin(2 * np.pi * freq * t) + 0.9 * np.sin(2 * np.pi * (freq + beat) * t)
    y += 0.3 * np.sin(2 * np.pi * freq * 2.71 * t) * np.exp(-t / (decay * 0.4))
    env = (1 - np.exp(-t / rise)) * np.exp(-t / decay)
    return y * env


def wood(freq, dur, decay=0.05, seed=1, damp=1.0):
    """Wooden / stone tap: damped resonant ping + band-limited click."""
    t = t_axis(dur)
    rng = np.random.default_rng(seed)
    y = np.sin(2 * np.pi * freq * t) * np.exp(-t / decay)
    y += 0.4 * np.sin(2 * np.pi * freq * 2.4 * t) * np.exp(-t / (decay * 0.5))
    y += 0.3 * lowpass(rng.standard_normal(len(t)), 2500 * damp) * np.exp(-t / 0.006)
    return y


def lowpass(x, cutoff):
    a = np.exp(-2 * np.pi * cutoff / SR)
    out = np.empty_like(x)
    s = 0.0
    for i, v in enumerate(x):
        s = a * s + (1 - a) * v
        out[i] = s
    return out


def bandpass_noise(dur, lo, hi, seed):
    """Breathy noise via FFT band mask."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    spec = np.fft.rfft(rng.standard_normal(n))
    fr = np.fft.rfftfreq(n, 1 / SR)
    spec *= ((fr > lo) & (fr < hi)).astype(float)
    return np.fft.irfft(spec, n)


def shimmer(dur, f0, f1, seed=3):
    """Glassy rising shimmer: a cluster of detuned sines sweeping upward."""
    t = t_axis(dur)
    rng = np.random.default_rng(seed)
    y = np.zeros_like(t)
    for _ in range(7):
        k = rng.uniform(0.9, 1.1)
        f = f0 * k + (f1 - f0) * k * (t / dur) ** 1.5
        y += np.sin(2 * np.pi * np.cumsum(f) / SR + rng.uniform(0, 6.28))
    return y


def reverb(x, tail, wet=0.3, seed=7, bright=0.6):
    """Cheap synthetic reverb: exponentially decaying filtered-noise impulse response."""
    rng = np.random.default_rng(seed)
    n = int(tail * SR)
    t = np.arange(n) / SR
    ir = rng.standard_normal(n) * np.exp(-t / (tail / 5))
    # darken the tail progressively
    ir = ir * bright + 0.0 * ir
    ir = np.convolve(ir, np.ones(4) / 4, mode='same')
    ir[0] = 0
    m = len(x) + n
    size = 1 << (m - 1).bit_length()
    w = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[:m]
    w = w / (np.abs(w).max() + 1e-9) * np.abs(x).max()
    out = np.zeros(m)
    out[: len(x)] += x
    return out + wet * w


def place(parts, total):
    """Mix (start_seconds, signal, gain) parts into one buffer."""
    out = np.zeros(int(total * SR))
    for start, sig, gain in parts:
        i = int(start * SR)
        seg = sig[: max(0, len(out) - i)]
        out[i : i + len(seg)] += gain * seg
    return out


def finish(x, max_dur, fade_in=0.004, fade_out=0.04, drive=2.0):
    x = x[: int(max_dur * SR)].astype(float)
    fi, fo = int(fade_in * SR), int(fade_out * SR)
    x = np.tanh(drive * x / np.abs(x).max())  # gentle soft limit tames the strike transient
    x = x - x.mean()  # remove DC left by the limiter
    x[:fi] *= np.linspace(0, 1, fi)
    x[-fo:] *= np.linspace(1, 0, fo)
    x *= PEAK / np.abs(x).max()
    return x


# ----------------------------------------------------------------------------- events


def ev_select():
    return finish(
        reverb(bell(note(5), 0.3, 0.3, 0.3, seed=1), 0.15, 0.15), 0.3, 0.002, 0.08, drive=6.0
    )


def ev_deselect():
    return finish(reverb(bell(note(2), 0.3, 0.06, 0.4, seed=2), 0.15, 0.12), 0.3, 0.002, 0.08)


def ev_move():
    x = wood(note(3) * 1.0, 0.3, 0.05) + 0.6 * bell(note(3), 0.3, 0.09, 0.4, seed=3)
    return finish(reverb(x, 0.2, 0.2), 0.34, 0.002, 0.09)


def ev_move_cross():
    x = bell(note(5), 0.9, 0.3, 0.8, glide=1.5, seed=4)
    x += 0.35 * shimmer(0.9, 1800, 3600) * np.exp(-t_axis(0.9) / 0.25)
    return finish(reverb(x, 0.6, 0.3), 1.0, 0.003, 0.2)


def ev_capture():
    """Bell shatter: a sharp bell strike cracking into bright glassy shards."""
    rng = np.random.default_rng(42)
    t = t_axis(0.6)
    x = bell(note(7), 0.6, 0.18, 1.6, seed=11)
    for _ in range(14):
        f = rng.uniform(3000, 9000)
        start = rng.uniform(0, 0.08)
        shard = np.sin(2 * np.pi * f * t) * np.exp(-t / rng.uniform(0.03, 0.12))
        x += 0.12 * np.roll(shard, int(start * SR))
    x += 0.3 * bandpass_noise(0.6, 4000, 11000, 3) * np.exp(-t / 0.05)
    return finish(reverb(x, 0.4, 0.25), 0.7, 0.001, 0.15)


def ev_castle():
    a, b = bell(note(2), 0.7, 0.2, 0.6, seed=9), bell(note(7), 0.7, 0.25, 0.6, seed=10)
    return finish(reverb(place([(0, a, 1), (0.14, b, 0.9)], 0.9), 0.5, 0.3), 1.0, 0.002, 0.2)


def ev_promote():
    x = place(
        [
            (0, bowl(note(3), 1.2, 0.08, 0.5), 0.8),
            (0.12, bell(note(8), 1.0, 0.4, 0.7, seed=11), 0.8),
            (0.0, shimmer(1.2, 900, 2800) * np.hanning(int(1.2 * SR)), 0.12),
        ],
        1.2,
    )
    return finish(reverb(x, 0.8, 0.35), 1.2, 0.01, 0.25)


def ev_check():
    a = bell(note(5), 0.8, 0.22, 0.9, seed=12)
    b = bell(note(5) * 1.26, 0.8, 0.28, 1.0, seed=14)  # slightly tense rising pair
    x = place([(0, a, 1), (0.2, b, 1)], 1.1)
    return finish(reverb(x, 0.5, 0.25), 1.1, 0.002, 0.2)


def swell(dur, f0, seed):
    t = t_axis(dur)
    env = np.sin(np.pi * np.clip(t / dur, 0, 1)) ** 2
    y = shimmer(dur, f0, f0 * 3, seed) * 0.25
    y += bandpass_noise(dur, 2500, 7000, seed) * 0.5
    return y * env


def ev_win():
    notes = [note(i) for i in (0, 2, 4, 5, 7)]
    parts = [(0.0, swell(2.6, 500, 21), 0.5)]
    for k, f in enumerate(notes):
        parts.append((0.25 + 0.28 * k, bell(f, 1.8, 0.6, 0.7, seed=30 + k), 0.7))
    parts.append((0.2, bowl(note(0) / 2, 2.4, 0.4, 0.9), 0.6))
    return finish(reverb(place(parts, 2.6), 1.2, 0.4), 2.8, 0.01, 0.5)


def ev_draw():
    parts = [
        (0, bowl(note(2), 2.0, 0.06, 0.7), 0.8),
        (0.35, bowl(note(7), 1.8, 0.08, 0.7), 0.6),
        (0, bell(note(2), 1.5, 0.5, 0.4, seed=40), 0.5),
    ]
    return finish(reverb(place(parts, 2.0), 1.0, 0.35), 2.2, 0.01, 0.4)


def ev_undo():
    x = bell(note(5), 0.5, 0.16, 0.6, glide=0.7, seed=15)
    return finish(reverb(x, 0.3, 0.25), 0.6, 0.002, 0.15)


def ev_new_game():
    parts = [
        (0, bowl(note(0), 2.0, 0.1, 0.8), 0.9),
        (0.5, bell(note(4), 1.5, 0.5, 0.6, seed=16), 0.7),
        (0.0, bandpass_noise(1.2, 800, 3000, 17) * np.hanning(int(1.2 * SR)), 0.08),
    ]
    return finish(reverb(place(parts, 2.0), 1.0, 0.4), 2.2, 0.01, 0.4)


def ev_ui_click():
    x = bell(note(10), 0.12, 0.03, 0.5, seed=18)
    return finish(x, 0.15, 0.001, 0.04)


def ev_invalid():
    x = wood(130, 0.25, 0.045, seed=19, damp=0.3)
    return finish(lowpass(x, 900), 0.25, 0.002, 0.07)


EVENTS = {
    'select': ev_select,
    'deselect': ev_deselect,
    'move': ev_move,
    'move_cross': ev_move_cross,
    'capture': ev_capture,
    'castle': ev_castle,
    'promote': ev_promote,
    'check': ev_check,
    'win': ev_win,
    'draw': ev_draw,
    'undo': ev_undo,
    'new_game': ev_new_game,
    'ui_click': ev_ui_click,
    'invalid': ev_invalid,
}


def write_wav(path: Path, x: np.ndarray) -> None:
    pcm = np.round(x * 32767).astype('<i2')
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in EVENTS.items():
        x = fn()
        write_wav(OUT / f'{name}.wav', x)
        print(f'{name:11s} {len(x) / SR:5.2f}s peak {20 * np.log10(np.abs(x).max()):6.2f} dBFS')


if __name__ == '__main__':
    main()
