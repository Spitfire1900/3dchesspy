// HTML-audio side of the sound system.  The decisions (which event, volume,
// shuffled playlist, crossfade timing) are made by Python's SoundBank and
// Ambience; they drive these small handles through chess3d.web.JsClip.

class Handle {
  constructor(url, { preload = 'auto', fallbackLength = 0 } = {}) {
    this.el = new Audio();
    this.el.preload = preload;
    this.el.src = url;
    this.fallback = fallbackLength;
    this.ok = true;
    this.el.addEventListener('error', () => { this.ok = false; });
  }
  get length() {
    return Number.isFinite(this.el.duration) && this.el.duration > 0 ? this.el.duration : this.fallback;
  }
  get volume() { return this.el.volume; }
  set volume(v) { this.el.volume = Math.min(1, Math.max(0, v)); }
  play(start) {
    if (start != null) { try { this.el.currentTime = start; } catch { /* not seekable yet */ } }
    const p = this.el.play();
    if (p) p.catch(() => {});
  }
  pause() { this.el.pause(); }
  resume() { const p = this.el.play(); if (p) p.catch(() => {}); }
  stop() { this.el.pause(); try { this.el.currentTime = 0; } catch { /* ignore */ } }
}

export class AudioHub {
  /** @param manifest {sounds: string[], music: string[]} files the build shipped */
  constructor(assetUrl, manifest, pack = 'bajoran') {
    this.assetUrl = assetUrl;
    this.manifest = manifest;
    this.pack = pack;
    this.cache = new Map();
    this.unlocked = false;
  }
  sfx(event) {
    if (!this.manifest.sounds.includes(`${this.pack}/${event}.wav`)) return null;
    const key = `sfx:${event}`;
    if (!this.cache.has(key)) {
      this.cache.set(key, new Handle(this.assetUrl(`sounds/${this.pack}/${event}.wav`)));
    }
    return this.cache.get(key);
  }
  ambience(pack) {
    if (!this.manifest.music.includes(pack)) return null;
    const key = `amb:${pack}`;
    if (!this.cache.has(key)) {
      // Tracks are ~5 minutes; only metadata is fetched until one starts.
      this.cache.set(key, new Handle(this.assetUrl(`music/${pack}/ambience.wav`), { preload: 'metadata', fallbackLength: 300 }));
    }
    return this.cache.get(key);
  }
}
