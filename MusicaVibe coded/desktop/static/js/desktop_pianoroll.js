/**
 * MUSICA 2.0 Desktop - High-Performance Playable Piano Roll
 * Syncs keyboard sidebar vertical scroll with note canvas and optimizes rendering for long tracks.
 */

class DesktopPianoRoll {
  constructor(canvasId, keyboardId, scrollContainerId) {
    this.canvas = document.getElementById(canvasId);
    this.ctx = this.canvas ? this.canvas.getContext('2d') : null;
    this.keyboard = document.getElementById(keyboardId);
    this.scrollContainer = document.getElementById(scrollContainerId);

    this.notes = [];
    this.bpm = 120.0;
    this.duration = 10.0;
    this.currentTime = 0.0;
    this.pixelsPerSecond = 140;
    this.keyHeight = 18;
    this.minPitch = 36;
    this.maxPitch = 84;
    this.pitchRange = [];
    this.onSeekCallback = null;

    this._initEvents();
  }

  setData(data) {
    this.notes = Array.isArray(data.notes) ? data.notes : [];
    this.bpm = Number(data.bpm) || 120.0;
    this.duration = Math.max(2.0, Number(data.duration) || 10.0);
    this.currentTime = 0.0;

    if (this.notes.length > 0) {
      const pitches = this.notes.map((n) => n.pitch).filter((p) => Number.isFinite(p));
      this.minPitch = Math.max(21, Math.min(...pitches) - 2);
      this.maxPitch = Math.min(108, Math.max(...pitches) + 2);
    } else {
      this.minPitch = 48;
      this.maxPitch = 72;
    }

    this.pitchRange = [];
    for (let p = this.maxPitch; p >= this.minPitch; p--) {
      this.pitchRange.push(p);
    }

    this._renderKeyboard();
    this._resizeCanvas();
    this.draw();
  }

  isBlackKey(pitch) {
    return [1, 3, 6, 8, 10].includes(((pitch % 12) + 12) % 12);
  }

  getNoteName(pitch) {
    const names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
    const oct = Math.floor(pitch / 12) - 1;
    return `${names[((pitch % 12) + 12) % 12]}${oct}`;
  }

  _renderKeyboard() {
    if (!this.keyboard) return;
    this.keyboard.innerHTML = '';
    const totalH = this.pitchRange.length * this.keyHeight;
    this.keyboard.style.height = `${totalH}px`;

    this.pitchRange.forEach((pitch, idx) => {
      const isBlack = this.isBlackKey(pitch);
      const el = document.createElement('div');
      el.className = `piano-key ${isBlack ? 'black' : 'white'}`;
      el.dataset.pitch = String(pitch);
      el.style.top = `${idx * this.keyHeight}px`;
      el.style.height = `${this.keyHeight}px`;
      if (!isBlack || pitch % 12 === 0) {
        el.textContent = this.getNoteName(pitch);
      }
      el.addEventListener('mousedown', () => {
        el.classList.add('active');
        if (window.musicaSynth) window.musicaSynth.playNote(pitch, 0.85, 0.5);
      });
      el.addEventListener('mouseup', () => el.classList.remove('active'));
      el.addEventListener('mouseleave', () => el.classList.remove('active'));
      this.keyboard.appendChild(el);
    });
  }

  _resizeCanvas() {
    if (!this.canvas) return;
    const minW = this.scrollContainer ? this.scrollContainer.clientWidth : 900;
    const totalW = Math.max(minW, Math.ceil((this.duration + 2.0) * this.pixelsPerSecond));
    const totalH = this.pitchRange.length * this.keyHeight;
    this.canvas.width = totalW;
    this.canvas.height = totalH;
    this.canvas.style.width = `${totalW}px`;
    this.canvas.style.height = `${totalH}px`;
  }

  setZoom(pps) {
    this.pixelsPerSecond = Math.max(50, Math.min(360, Number(pps) || 140));
    this._resizeCanvas();
    this.draw();
  }

  _initEvents() {
    if (!this.canvas) return;
    let dragging = false;

    const scrub = (e) => {
      const rect = this.canvas.getBoundingClientRect();
      const x = e.clientX - rect.left;
      const t = Math.max(0, Math.min(this.duration, x / this.pixelsPerSecond));
      this.seek(t);
      if (this.onSeekCallback) this.onSeekCallback(t);
    };

    this.canvas.addEventListener('mousedown', (e) => {
      dragging = true;
      scrub(e);
    });
    window.addEventListener('mousemove', (e) => {
      if (dragging) scrub(e);
    });
    window.addEventListener('mouseup', () => {
      dragging = false;
    });

    if (this.scrollContainer && this.keyboard) {
      this.scrollContainer.addEventListener('scroll', () => {
        this.keyboard.style.transform = `translateY(${-this.scrollContainer.scrollTop}px)`;
      }, { passive: true });
    }
  }

  seek(time) {
    this.currentTime = Math.max(0, Math.min(this.duration, time));
    this.draw();
  }

  updateTime(time) {
    this.currentTime = time;
    this.draw();
    const activePitches = new Set();
    for (let i = 0; i < this.notes.length; i++) {
      const n = this.notes[i];
      if (time >= n.start && time <= n.start + n.duration) {
        activePitches.add(n.pitch);
      }
    }
    this.highlightKeys(activePitches);
  }

  highlightKeys(pitchSet) {
    if (!this.keyboard) return;
    const keys = this.keyboard.querySelectorAll('.piano-key');
    keys.forEach((k) => {
      const p = parseInt(k.dataset.pitch, 10);
      k.classList.toggle('active', pitchSet.has(p));
    });
  }

  _noteColor(pitch) {
    const hues = [260, 280, 310, 335, 350, 15, 35, 55, 140, 175, 195, 220];
    const h = hues[((pitch % 12) + 12) % 12];
    return { fill: `hsla(${h}, 85%, 58%, 0.86)`, border: `hsl(${h}, 95%, 72%)` };
  }

  draw() {
    if (!this.ctx || !this.canvas) return;
    const ctx = this.ctx;
    const width = this.canvas.width;
    const height = this.canvas.height;

    ctx.clearRect(0, 0, width, height);

    // 1. Pitch rows
    for (let i = 0; i < this.pitchRange.length; i++) {
      const p = this.pitchRange[i];
      const y = i * this.keyHeight;
      ctx.fillStyle = this.isBlackKey(p) ? '#0b0f1a' : '#111728';
      ctx.fillRect(0, y, width, this.keyHeight);
      ctx.strokeStyle = 'rgba(255,255,255,0.04)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, y + this.keyHeight);
      ctx.lineTo(width, y + this.keyHeight);
      ctx.stroke();
    }

    // 2. Beat & Measure grid
    const secPerBeat = 60.0 / Math.max(20.0, this.bpm);
    const measureSec = secPerBeat * 4;
    const totalMeasures = Math.ceil(this.duration / measureSec) + 2;

    for (let m = 0; m < totalMeasures; m++) {
      const mx = m * measureSec * this.pixelsPerSecond;
      ctx.strokeStyle = 'rgba(139, 92, 246, 0.35)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.moveTo(mx, 0);
      ctx.lineTo(mx, height);
      ctx.stroke();

      ctx.fillStyle = 'rgba(192, 132, 252, 0.75)';
      ctx.font = '10px Consolas, monospace';
      ctx.fillText(String(m + 1), mx + 4, 12);

      for (let b = 1; b < 4; b++) {
        const bx = (m * measureSec + b * secPerBeat) * this.pixelsPerSecond;
        ctx.strokeStyle = 'rgba(255,255,255,0.08)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(bx, 0);
        ctx.lineTo(bx, height);
        ctx.stroke();
      }
    }

    // 3. Notes
    for (let i = 0; i < this.notes.length; i++) {
      const n = this.notes[i];
      const pIdx = this.pitchRange.indexOf(n.pitch);
      if (pIdx === -1) continue;

      const x = n.start * this.pixelsPerSecond;
      const w = Math.max(6, n.duration * this.pixelsPerSecond);
      const y = pIdx * this.keyHeight + 2;
      const h = this.keyHeight - 4;
      const active = this.currentTime >= n.start && this.currentTime <= n.start + n.duration;
      const col = this._noteColor(n.pitch);

      ctx.fillStyle = active ? '#38bdf8' : col.fill;
      ctx.strokeStyle = active ? '#ffffff' : col.border;
      ctx.lineWidth = active ? 2 : 1;
      ctx.beginPath();
      if (typeof ctx.roundRect === 'function') {
        ctx.roundRect(x, y, w, h, 3);
      } else {
        ctx.rect(x, y, w, h);
      }
      ctx.fill();
      ctx.stroke();

      if (w > 22) {
        ctx.fillStyle = active ? '#000' : '#fff';
        ctx.font = 'bold 9px sans-serif';
        ctx.fillText(n.name || this.getNoteName(n.pitch), x + 4, y + h - 3);
      }
    }

    // 4. Playhead
    const px = this.currentTime * this.pixelsPerSecond;
    ctx.strokeStyle = '#06b6d4';
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(px, 0);
    ctx.lineTo(px, height);
    ctx.stroke();

    ctx.fillStyle = '#06b6d4';
    ctx.beginPath();
    ctx.moveTo(px - 6, 0);
    ctx.lineTo(px + 6, 0);
    ctx.lineTo(px, 10);
    ctx.closePath();
    ctx.fill();
  }
}

window.DesktopPianoRoll = DesktopPianoRoll;
