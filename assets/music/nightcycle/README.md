# STATION NIGHT CYCLE (`nightcycle`)

The Promenade after hours: dimmed lights, a few ships docking, the station breathing, a
wormhole-tinged calm. One 300 s mix of ambient score and room environment, meant to sit
quietly under chess for an hour. Select it with `CHESS3D_AMBIENCE_PACK=nightcycle`.

- `ambience.wav`: 16-bit PCM mono 22050 Hz, 5:00.00, about 13.2 MB, peak about -7 dBFS,
  RMS -24 dBFS.
- Everything is synthesized from scratch with numpy by `tools/gen_ambience_nightcycle.py`
  (oscillators, FM, filtered noise, convolution reverb, echoes). No samples, no imitation of
  any existing score or sound effects. Deterministic (seeded).
- Seamless loop: the mix is built on a circular 300 s timeline. Tails wrap into the head
  (overlap-add), stationary tones have whole cycles per loop, layer gain curves match at 0 s
  and 300 s and the reverb is a circular convolution. The last section is the same texture
  as the first, so there is no seam to hear.
- A 60 s excerpt (0:08, 2:20 and 3:48, joined with short crossfades) is in
  `docs/ambience_preview_nightcycle.wav`.
- Key: D (Dorian / natural minor colour), chords Dm9, Cmaj9, Fmaj9, Gadd9 and a Bb major-7
  #11 chord as the wormhole tint.

## Layers

- Pads: detuned sine pads with a few soft harmonics, chords crossfading every 20 to 60 s.
- Arpeggio: slow sine/triangle plucks drifting through the chord tones with soft echoes.
- Heartbeat: sub-bass lub-dub on the chord root every 4 s.
- Leads: lonely brass-like phrases and glassy FM bells.
- Environment (never louder than the bed): bulkhead and vent hum with a slow 12 s "breath",
  docking-clamp thunks, airlock hisses, far comm chirps, ship flybys (noise sweep plus engine
  tone with a doppler glide), muffled deck footsteps, wormhole shimmer swells, sparse
  computer blips.

## Sections

| Time | Section | What happens |
| --- | --- | --- |
| 0:00 - 0:45 | Dim Lights | Low Dm9 pad and vent hum, soft heartbeat, no arpeggio. One glass note near 0:24, footsteps at 0:38. |
| 0:45 - 1:40 | Drifting | Arpeggio fades in (slow, 1.2 s steps), Dm9 to Cmaj9 and back. Distant glass notes at 1:10 and 1:31, a soft far flyby (1:12), shimmer at 1:02, hiss, chirps, a clamp thunk (1:28). |
| 1:40 - 2:35 | A Ship Approaches | Fmaj9, Gadd9, Dm9. Brass phrases at 1:50, 2:13 and 2:33. The main flyby (2:02 to 2:19, doppler glide), then clamp thunks near 2:23 and 2:28, airlock hiss, chirps, footsteps (1:52). |
| 2:35 - 3:25 | Quiet Bridge | Pad thins to a Bb major-7 #11 haze, high sparse arpeggio, glassy lead phrase from 2:56, computer blips, footsteps (2:40), a smaller flyby (3:06). |
| 3:25 - 4:15 | Shimmer Swell | Cmaj9, Fmaj9, Bb, Gadd9. Glass bells at 3:36, brass at 3:56, the wormhole shimmer swell peaking around 3:55 to 4:05, a last flyby (4:03). The only fuller part of the track. |
| 4:15 - 5:00 | Settle | Gadd9 to Dm9, brass descends at 4:29, arpeggio and events fade, low Dm9 pad (which wraps back into the opening) and hum. |

Times are approximate: environment events have a seeded random jitter of up to a few
seconds. Run the generator to regenerate everything.
