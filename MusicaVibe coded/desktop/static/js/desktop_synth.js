/**
 * MUSICA 2.0 Desktop - Offline Web Audio Synthesizer & Metronome
 * Supports Acoustic Piano, Electric Keys, Warm Pad presets and built-in Metronome click.
 */

class MusicaSynth {
  constructor() {
    this.ctx = null;
    this.masterGain = null;
    this.volume = 0.8;
    this.isMuted = false;
    this.preset = 'acoustic_piano'; // acoustic_piano | electric_keys | warm_pad
    this.activeVoices = new Set();
  }

  init() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      this.ctx = new AC();
      this.masterGain = this.ctx.createGain();
      this.masterGain.gain.setValueAtTime(this.isMuted ? 0 : this.volume, this.ctx.currentTime);
      this.masterGain.connect(this.ctx.destination);
    }
    if (this.ctx.state === 'suspended') {
      this.ctx.resume();
    }
  }

  setPreset(preset) {
    this.preset = preset || 'acoustic_piano';
  }

  setVolume(val) {
    this.volume = Math.max(0, Math.min(1, parseFloat(val) || 0));
    if (this.masterGain && this.ctx && !this.isMuted) {
      this.masterGain.gain.setTargetAtTime(this.volume, this.ctx.currentTime, 0.04);
    }
  }

  toggleMute() {
    this.isMuted = !this.isMuted;
    if (this.masterGain && this.ctx) {
      this.masterGain.gain.setTargetAtTime(this.isMuted ? 0 : this.volume, this.ctx.currentTime, 0.04);
    }
    return this.isMuted;
  }

  midiToFreq(pitch) {
    if (typeof pitch !== 'number' || !Number.isFinite(pitch)) return 440.0;
    const p = Math.max(0, Math.min(127, pitch));
    return 440.0 * Math.pow(2.0, (p - 69) / 12.0);
  }

  playMetronomeClick(accent = false) {
    this.init();
    if (!this.ctx) return;
    const now = this.ctx.currentTime;
    const osc = this.ctx.createOscillator();
    const g = this.ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(accent ? 1250 : 880, now);
    g.gain.setValueAtTime(accent ? 0.35 : 0.22, now);
    g.gain.exponentialRampToValueAtTime(0.0001, now + 0.055);
    osc.connect(g);
    g.connect(this.masterGain);
    osc.start(now);
    osc.stop(now + 0.06);
  }

  playNote(pitch, velocity = 0.8, duration = 0.5) {
    if (typeof pitch !== 'number' || !Number.isFinite(pitch)) return;
    this.init();
    if (!this.ctx) return;

    const now = this.ctx.currentTime;
    const freq = this.midiToFreq(pitch);
    const vel = Math.max(0.1, Math.min(1.0, Number(velocity) || 0.8));
    const dur = Math.max(0.12, Math.min(8.0, Number(duration) || 0.5));

    const filter = this.ctx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.setValueAtTime(Math.min(9000, freq * 7), now);
    filter.connect(this.masterGain);

    let harmonics;
    let oscType = 'sine';
    let attack = 0.006;

    if (this.preset === 'electric_keys') {
      oscType = 'triangle';
      harmonics = [
        { mult: 1.0, gain: 0.9, decay: 1.0 },
        { mult: 2.0, gain: 0.35, decay: 1.4 },
        { mult: 3.0, gain: 0.14, decay: 2.0 },
      ];
      attack = 0.008;
    } else if (this.preset === 'warm_pad') {
      oscType = 'sawtooth';
      filter.frequency.setValueAtTime(Math.min(2600, freq * 3.5), now);
      harmonics = [
        { mult: 1.0, gain: 0.45, decay: 0.8 },
        { mult: 1.005, gain: 0.35, decay: 0.8 },
        { mult: 2.0, gain: 0.20, decay: 1.0 },
      ];
      attack = 0.04;
    } else {
      // acoustic_piano
      oscType = 'sine';
      harmonics = [
        { mult: 1.0, gain: 0.85, decay: 1.0 },
        { mult: 2.0, gain: 0.40, decay: 1.25 },
        { mult: 3.0, gain: 0.20, decay: 1.6 },
        { mult: 4.0, gain: 0.10, decay: 2.0 },
      ];
    }

    harmonics.forEach((h) => {
      const osc = this.ctx.createOscillator();
      const g = this.ctx.createGain();
      osc.type = oscType;
      osc.frequency.setValueAtTime(freq * h.mult, now);
      const decayTime = Math.max(0.22, dur * 1.4) / h.decay;

      g.gain.setValueAtTime(0.0001, now);
      g.gain.linearRampToValueAtTime(h.gain * vel * 0.35, now + attack);
      g.gain.exponentialRampToValueAtTime(0.0001, now + attack + decayTime);

      osc.connect(g);
      g.connect(filter);
      osc.start(now);
      osc.stop(now + attack + decayTime + 0.05);
    });
  }

  stopAll() {
    if (this.masterGain && this.ctx) {
      const now = this.ctx.currentTime;
      this.masterGain.gain.cancelScheduledValues(now);
      this.masterGain.gain.setTargetAtTime(0.0, now, 0.02);
      setTimeout(() => {
        if (this.masterGain && this.ctx && !this.isMuted) {
          this.masterGain.gain.setTargetAtTime(this.volume, this.ctx.currentTime, 0.04);
        }
      }, 60);
    }
  }
}

window.musicaSynth = new MusicaSynth();
