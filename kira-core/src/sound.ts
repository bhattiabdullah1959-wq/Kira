/**
 * Boot and alert sounds, synthesised with the Web Audio API.
 *
 * There are no audio files to license: every sound is two oscillators and an
 * envelope generated at runtime, so the panel stays offline and the repo stays
 * free of third-party audio assets. Muted by default; the choice is remembered.
 */

const STORAGE_KEY = 'kira.sound';

type Cue = 'boot' | 'wake' | 'alert' | 'ok';

export class SoundKit {
  private ctx: AudioContext | null = null;
  private muted = true;

  constructor() {
    try {
      this.muted = localStorage.getItem(STORAGE_KEY) !== 'on';
    } catch {
      this.muted = true;
    }
  }

  get isMuted(): boolean {
    return this.muted;
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
    try {
      localStorage.setItem(STORAGE_KEY, muted ? 'off' : 'on');
    } catch {
      /* private mode: sound preference just will not persist */
    }
  }

  private ensure(): AudioContext | null {
    if (this.muted) return null;
    if (!this.ctx) {
      const Ctor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!Ctor) return null;
      this.ctx = new Ctor();
    }
    if (this.ctx.state === 'suspended') void this.ctx.resume();
    return this.ctx;
  }

  private tone(freq: number, start: number, duration: number, gain = 0.05, type: OscillatorType = 'sine'): void {
    const ctx = this.ensure();
    if (!ctx) return;
    const osc = ctx.createOscillator();
    const amp = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, ctx.currentTime + start);
    amp.gain.setValueAtTime(0, ctx.currentTime + start);
    amp.gain.linearRampToValueAtTime(gain, ctx.currentTime + start + 0.02);
    amp.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + start + duration);
    osc.connect(amp).connect(ctx.destination);
    osc.start(ctx.currentTime + start);
    osc.stop(ctx.currentTime + start + duration + 0.02);
  }

  play(cue: Cue): void {
    if (this.muted) return;
    switch (cue) {
      case 'boot':
        this.tone(220, 0, 0.5, 0.035, 'triangle');
        this.tone(330, 0.18, 0.5, 0.03, 'triangle');
        this.tone(660, 0.42, 0.7, 0.025, 'sine');
        break;
      case 'wake':
        this.tone(880, 0, 0.12, 0.045, 'sine');
        this.tone(1320, 0.08, 0.16, 0.03, 'sine');
        break;
      case 'ok':
        this.tone(520, 0, 0.1, 0.03, 'sine');
        break;
      case 'alert':
        this.tone(340, 0, 0.3, 0.05, 'square');
        this.tone(260, 0.34, 0.3, 0.05, 'square');
        this.tone(340, 0.68, 0.4, 0.05, 'square');
        break;
    }
  }
}
