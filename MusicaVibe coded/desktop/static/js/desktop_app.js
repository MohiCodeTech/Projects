/**
 * MUSICA 2.0 Desktop Application Controller
 * Manages local navigation, settings persistence, transcription jobs/timer/cancel,
 * difficulty & instrument re-adaptation, PDF/MP4/MIDI/MusicXML exports, and projects.
 */

document.addEventListener('DOMContentLoaded', async () => {
  // State
  let appSettings = null;
  let instrumentsCatalog = [];
  let currentProject = null;
  let activeJobId = null;
  let jobPollTimer = null;
  let uiTimerInterval = null;
  let jobStartMs = 0;

  let transcribeMode = 'polyphonic';
  let difficulty = 'normal';
  let instrumentId = 'piano';
  let pitchMode = 'written';
  let includeTab = false;
  let sheetZoom = 1.0;

  // Playback state
  let isPlaying = false;
  let isLooping = false;
  let metronomeOn = false;
  let audioSource = 'synth'; // synth | audio | both
  let detectedBpm = 120.0;
  let playbackBpm = 120.0;
  let currentTime = 0.0;
  let duration = 10.0;
  let animId = null;
  let lastFrameTs = null;
  let lastRollDrawMs = 0;
  let playedNoteSet = new Set();
  let lastBeatIdx = -1;
  const originalAudio = new Audio();
  originalAudio.preload = 'auto';

  const pianoRoll = new DesktopPianoRoll('pianoroll-canvas', 'keyboard-sidebar', 'pianoroll-scroll');
  let osmd = null;

  // Elements
  const navItems = document.querySelectorAll('.nav-item');
  const viewPanels = document.querySelectorAll('.view-panel');
  const topbarTitle = document.getElementById('topbar-title');
  const activeBadge = document.getElementById('active-track-badge');
  const btnSaveProject = document.getElementById('btn-save-project');
  const btnQuickPdf = document.getElementById('btn-quick-pdf');

  const viewTitles = {
    dashboard: 'Home / Dashboard',
    transcribe: 'Transcribe Audio',
    sheets: 'Music Sheets',
    pianoroll: 'Playable Piano Roll',
    projects: 'Saved Projects',
    settings: 'Settings & Personalization',
  };

  function toast(msg, type = 'info') {
    const container = document.getElementById('toast-container');
    if (!container) return;
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = msg;
    container.appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  function switchView(viewId) {
    navItems.forEach((b) => b.classList.toggle('active', b.dataset.view === viewId));
    viewPanels.forEach((p) => p.classList.toggle('active', p.id === `view-${viewId}`));
    if (topbarTitle) topbarTitle.textContent = viewTitles[viewId] || 'MUSICA';

    if (viewId === 'pianoroll' && currentProject) {
      pianoRoll._resizeCanvas();
      pianoRoll.draw();
    }
    if (viewId === 'sheets' && currentProject && osmd) {
      try { osmd.render(); } catch (_) {}
    }
    if (viewId === 'projects' || viewId === 'dashboard') {
      loadProjectsList();
    }
  }

  navItems.forEach((btn) => btn.addEventListener('click', () => switchView(btn.dataset.view)));
  document.getElementById('dash-go-transcribe')?.addEventListener('click', () => switchView('transcribe'));
  document.getElementById('dash-go-projects')?.addEventListener('click', () => switchView('projects'));
  document.getElementById('btn-view-sheet-now')?.addEventListener('click', () => switchView('sheets'));
  document.getElementById('btn-view-roll-now')?.addEventListener('click', () => switchView('pianoroll'));

  function setSegmented(containerId, val) {
    const el = document.getElementById(containerId);
    if (!el) return;
    el.querySelectorAll('.seg-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.val === val);
    });
  }

  function wireSegmented(containerId, cb) {
    const el = document.getElementById(containerId);
    if (!el) return;
    el.querySelectorAll('.seg-btn').forEach((b) => {
      b.addEventListener('click', () => {
        setSegmented(containerId, b.dataset.val);
        cb(b.dataset.val);
      });
    });
  }

  // ----------------------------------------------------
  // Load Instruments & Settings
  // ----------------------------------------------------
  async function initApp() {
    try {
      const [instRes, setRes] = await Promise.all([
        fetch('/api/instruments').then((r) => r.json()),
        fetch('/api/settings').then((r) => r.json()),
      ]);
      instrumentsCatalog = instRes.instruments || [];
      appSettings = setRes;
      populateInstrumentDropdowns();
      applySettingsToUI(appSettings);
      await loadProjectsList();

      const startView = appSettings?.general?.startup_view || 'dashboard';
      switchView(startView);
    } catch (e) {
      toast('Initialization warning: ' + e.message, 'error');
    }
  }

  function populateInstrumentDropdowns() {
    const ids = ['sel-instrument', 'sheet-sel-inst', 'set-def-instrument'];
    ids.forEach((id) => {
      const sel = document.getElementById(id);
      if (!sel) return;
      sel.innerHTML = '';
      instrumentsCatalog.forEach((inst) => {
        const opt = document.createElement('option');
        opt.value = inst.id;
        opt.textContent = `${inst.icon} ${inst.name}`;
        sel.appendChild(opt);
      });
    });
  }

  function applyTheme(theme, accent, scale) {
    let eff = theme || 'dark';
    if (eff === 'system') {
      eff = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
    }
    document.documentElement.setAttribute('data-theme', eff);
    if (accent) document.documentElement.style.setProperty('--accent-primary', accent);
    if (scale) document.documentElement.style.setProperty('--ui-scale', String(scale));
  }

  function applySettingsToUI(cfg) {
    if (!cfg) return;
    const app = cfg.appearance || {};
    const tr = cfg.transcription || {};
    const pb = cfg.playback || {};
    const gen = cfg.general || {};

    applyTheme(app.theme, app.accent_color, app.ui_scale);
    sheetZoom = app.sheet_zoom || 1.0;
    pianoRoll.setZoom(app.pianoroll_zoom || 140);

    // Transcribe defaults
    transcribeMode = tr.default_mode || 'polyphonic';
    difficulty = tr.default_difficulty || 'normal';
    instrumentId = tr.default_instrument || 'piano';
    pitchMode = tr.default_pitch_mode || 'written';
    includeTab = !!tr.default_include_tab;
    setSegmented('seg-mode', transcribeMode);
    setSegmented('seg-difficulty', difficulty);
    setSegmented('seg-pitch-mode', pitchMode);

    const selInst = document.getElementById('sel-instrument');
    if (selInst) selInst.value = instrumentId;
    const rngSens = document.getElementById('rng-sensitivity');
    if (rngSens) {
      rngSens.value = tr.sensitivity ?? 0.55;
      document.getElementById('lbl-sensitivity').textContent = String(rngSens.value);
    }
    updateInstrumentDependentControls();

    // Playback defaults
    if (window.musicaSynth) {
      window.musicaSynth.setPreset(pb.synth_preset || 'acoustic_piano');
      window.musicaSynth.setVolume(pb.volume ?? 0.8);
    }
    originalAudio.volume = pb.volume ?? 0.8;
    document.getElementById('rng-volume').value = pb.volume ?? 0.8;
    document.getElementById('sel-synth-preset').value = pb.synth_preset || 'acoustic_piano';
    metronomeOn = !!pb.metronome_enabled;
    isLooping = !!pb.loop_enabled;
    document.getElementById('btn-metronome')?.classList.toggle('active', metronomeOn);
    document.getElementById('btn-loop')?.classList.toggle('active', isLooping);

    // Settings Form fields
    document.getElementById('set-theme').value = app.theme || 'dark';
    document.getElementById('set-accent').value = app.accent_color || '#8b5cf6';
    document.getElementById('set-scale').value = app.ui_scale || 1.0;
    document.getElementById('lbl-set-scale').textContent = `${Math.round((app.ui_scale || 1.0) * 100)}%`;

    document.getElementById('set-def-difficulty').value = tr.default_difficulty || 'normal';
    document.getElementById('set-def-instrument').value = tr.default_instrument || 'piano';
    document.getElementById('set-def-pitch').value = tr.default_pitch_mode || 'written';
    document.getElementById('set-def-sensitivity').value = tr.sensitivity ?? 0.55;
    document.getElementById('lbl-set-sens').textContent = String(tr.sensitivity ?? 0.55);

    document.getElementById('set-def-synth').value = pb.synth_preset || 'acoustic_piano';
    document.getElementById('set-def-volume').value = pb.volume ?? 0.8;
    document.getElementById('lbl-set-vol').textContent = `${Math.round((pb.volume ?? 0.8) * 100)}%`;
    document.getElementById('set-def-metronome').checked = !!pb.metronome_enabled;
    document.getElementById('set-def-loop').checked = !!pb.loop_enabled;

    document.getElementById('set-save-dir').value = gen.default_save_dir || '';
    document.getElementById('set-startup-view').value = gen.startup_view || 'dashboard';
    document.getElementById('set-auto-save').checked = gen.auto_save_projects !== false;
    document.getElementById('set-notifications').checked = gen.notifications_enabled !== false;
  }

  function getInstMeta(id) {
    return instrumentsCatalog.find((i) => i.id === id) || { supports_transposition_toggle: false, supports_tab: false };
  }

  function updateInstrumentDependentControls() {
    const meta = getInstMeta(instrumentId);
    const pmGroup = document.getElementById('pitch-mode-group');
    const tabOpt = document.getElementById('guitar-tab-option');
    if (pmGroup) pmGroup.style.display = meta.supports_transposition_toggle ? 'flex' : 'none';
    if (tabOpt) tabOpt.style.display = meta.supports_tab ? 'block' : 'none';

    const sheetPitchBtn = document.getElementById('btn-sheet-pitch-toggle');
    const sheetTabLbl = document.getElementById('lbl-sheet-tab');
    if (sheetPitchBtn) {
      sheetPitchBtn.style.display = meta.supports_transposition_toggle ? 'inline-flex' : 'none';
      sheetPitchBtn.textContent = pitchMode === 'written' ? 'Written Pitch' : 'Concert Pitch';
    }
    if (sheetTabLbl) sheetTabLbl.style.display = meta.supports_tab ? 'inline-flex' : 'none';
  }

  wireSegmented('seg-mode', (v) => { transcribeMode = v; });
  wireSegmented('seg-difficulty', (v) => { difficulty = v; });
  wireSegmented('seg-pitch-mode', (v) => { pitchMode = v; });

  document.getElementById('sel-instrument')?.addEventListener('change', (e) => {
    instrumentId = e.target.value;
    updateInstrumentDependentControls();
  });

  document.getElementById('chk-guitar-tab')?.addEventListener('change', (e) => {
    includeTab = e.target.checked;
  });

  document.getElementById('rng-sensitivity')?.addEventListener('input', (e) => {
    document.getElementById('lbl-sensitivity').textContent = e.target.value;
  });
  document.getElementById('rng-density')?.addEventListener('input', (e) => {
    document.getElementById('lbl-density').textContent = e.target.value;
  });
  document.getElementById('rng-simplification')?.addEventListener('input', (e) => {
    document.getElementById('lbl-simplification').textContent = e.target.value;
  });

  // ----------------------------------------------------
  // Transcription Job Execution, Timer & Cancel
  // ----------------------------------------------------
  const dropzone = document.getElementById('dropzone');
  const fileInput = document.getElementById('file-input');

  if (dropzone && fileInput) {
    dropzone.addEventListener('click', () => fileInput.click());
    dropzone.addEventListener('dragover', (e) => { e.preventDefault(); dropzone.classList.add('dragover'); });
    ['dragleave', 'dragend'].forEach((ev) => dropzone.addEventListener(ev, () => dropzone.classList.remove('dragover')));
    dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      dropzone.classList.remove('dragover');
      if (e.dataTransfer.files?.length > 0) startFileUploadJob(e.dataTransfer.files[0]);
    });
    fileInput.addEventListener('change', (e) => {
      if (e.target.files?.length > 0) startFileUploadJob(e.target.files[0]);
      fileInput.value = '';
    });
  }

  document.getElementById('btn-native-pick')?.addEventListener('click', async () => {
    if (window.pywebview?.api?.pick_audio_file) {
      const chosenPath = await window.pywebview.api.pick_audio_file();
      if (chosenPath) startLocalPathJob(chosenPath);
    } else {
      fileInput?.click();
    }
  });

  document.querySelectorAll('.sample-btn').forEach((btn) => {
    btn.addEventListener('click', () => startSampleJob(btn.dataset.sample));
  });

  function gatherTranscriptionParams() {
    const p = {
      mode: transcribeMode,
      difficulty,
      instrument_id: instrumentId,
      pitch_mode: pitchMode,
      include_tab: includeTab,
      sensitivity: parseFloat(document.getElementById('rng-sensitivity')?.value || '0.55'),
    };
    if (document.getElementById('lbl-density')?.textContent !== 'Auto') {
      p.note_density = parseFloat(document.getElementById('rng-density').value);
    }
    if (document.getElementById('lbl-simplification')?.textContent !== 'Auto') {
      p.simplification_strength = parseFloat(document.getElementById('rng-simplification').value);
    }
    const grid = document.getElementById('sel-grid')?.value;
    if (grid) p.rhythmic_grid = grid;
    return p;
  }

  async function startFileUploadJob(file) {
    stopPlayback();
    const p = gatherTranscriptionParams();
    const fd = new FormData();
    fd.append('audio', file);
    Object.entries(p).forEach(([k, v]) => fd.append(k, String(v)));

    beginProgressUI();
    try {
      const res = await fetch('/api/jobs/start', { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to start transcription');
      pollJob(data.job_id);
    } catch (e) {
      endProgressUI();
      toast('Transcription error: ' + e.message, 'error');
    }
  }

  async function startLocalPathJob(filePath) {
    stopPlayback();
    const p = gatherTranscriptionParams();
    p.file_path = filePath;
    beginProgressUI();
    try {
      const res = await fetch('/api/jobs/start-local-path', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(p),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to read local file');
      pollJob(data.job_id);
    } catch (e) {
      endProgressUI();
      toast('Error: ' + e.message, 'error');
    }
  }

  async function startSampleJob(sampleName) {
    stopPlayback();
    const p = gatherTranscriptionParams();
    p.sample = sampleName;
    beginProgressUI();
    try {
      const res = await fetch('/api/jobs/start-sample', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(p),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Failed to load sample');
      pollJob(data.job_id);
    } catch (e) {
      endProgressUI();
      toast('Error: ' + e.message, 'error');
    }
  }

  function formatTimer(sec) {
    const mins = Math.floor(sec / 60);
    const rem = sec % 60;
    return `${String(mins).padStart(2, '0')}:${rem < 10 ? '0' : ''}${rem.toFixed(1)}`;
  }

  function beginProgressUI() {
    document.getElementById('transcribe-summary-card').style.display = 'none';
    const card = document.getElementById('progress-card');
    card.style.display = 'block';
    jobStartMs = performance.now();
    document.getElementById('progress-timer').textContent = '00:00.0';
    document.getElementById('progress-bar-fill').style.width = '5%';

    document.querySelectorAll('#stages-list .stage-chip').forEach((c) => {
      c.classList.remove('active', 'done');
    });

    if (uiTimerInterval) clearInterval(uiTimerInterval);
    uiTimerInterval = setInterval(() => {
      const elSec = (performance.now() - jobStartMs) / 1000.0;
      document.getElementById('progress-timer').textContent = formatTimer(elSec);
    }, 100);
  }

  function endProgressUI() {
    if (jobPollTimer) { clearInterval(jobPollTimer); jobPollTimer = null; }
    if (uiTimerInterval) { clearInterval(uiTimerInterval); uiTimerInterval = null; }
    document.getElementById('progress-card').style.display = 'none';
    activeJobId = null;
  }

  function pollJob(jobId) {
    activeJobId = jobId;
    if (jobPollTimer) clearInterval(jobPollTimer);
    jobPollTimer = setInterval(async () => {
      try {
        const res = await fetch(`/api/jobs/${jobId}`);
        const job = await res.json();
        if (!res.ok) throw new Error(job.error || 'Job error');

        document.getElementById('progress-stage-label').textContent = job.stage_label || 'Processing...';
        document.getElementById('progress-detail').textContent = job.detail || '';
        document.getElementById('progress-bar-fill').style.width = `${Math.round((job.progress || 0.1) * 100)}%`;

        const stageOrder = ['loading', 'analysis', 'bpm', 'notes', 'sheet', 'pianoroll'];
        const curIdx = stageOrder.indexOf(job.stage);
        document.querySelectorAll('#stages-list .stage-chip').forEach((chip) => {
          const idx = stageOrder.indexOf(chip.dataset.stage);
          chip.classList.toggle('done', idx >= 0 && idx < curIdx);
          chip.classList.toggle('active', idx === curIdx);
        });

        if (job.status === 'completed') {
          endProgressUI();
          loadProjectIntoWorkspace(job.result);
          if (appSettings?.general?.notifications_enabled !== false) {
            toast(`Transcription completed in ${job.result.processing_time}s (${job.result.notes_count} notes)`, 'success');
          }
          await loadProjectsList();
        } else if (job.status === 'cancelled') {
          endProgressUI();
          toast('Transcription cancelled safely.', 'info');
        } else if (job.status === 'error') {
          endProgressUI();
          toast('Transcription failed: ' + (job.error || 'Unknown error'), 'error');
        }
      } catch (e) {
        endProgressUI();
        toast('Job polling error: ' + e.message, 'error');
      }
    }, 220);
  }

  document.getElementById('btn-cancel-job')?.addEventListener('click', async () => {
    if (!activeJobId) return;
    await fetch(`/api/jobs/${activeJobId}/cancel`, { method: 'POST' });
    document.getElementById('progress-stage-label').textContent = 'Cancelling...';
  });

  // ----------------------------------------------------
  // Load Active Transcription / Project into Workspace
  // ----------------------------------------------------
  function loadProjectIntoWorkspace(proj) {
    stopPlayback();
    currentProject = proj;
    detectedBpm = Number(proj.bpm) || 120.0;
    playbackBpm = Number(proj.playback_settings?.playback_bpm || detectedBpm);
    duration = Number(proj.duration) || 10.0;
    difficulty = proj.difficulty || 'normal';
    instrumentId = proj.instrument_id || 'piano';
    pitchMode = proj.pitch_mode || 'written';
    includeTab = !!proj.include_tab;

    // Update topbar & dashboard stats
    activeBadge.style.display = 'inline-block';
    activeBadge.textContent = `${proj.title || 'Track'} • ${detectedBpm.toFixed(1)} BPM`;
    btnSaveProject.disabled = false;
    btnQuickPdf.disabled = false;
    document.getElementById('stat-bpm').textContent = `${detectedBpm.toFixed(1)}`;
    document.getElementById('stat-key').textContent = proj.key || 'C Major';

    // Update Transcribe summary card
    document.getElementById('transcribe-summary-card').style.display = 'block';
    document.getElementById('sum-time').textContent = `${Number(proj.processing_time || 0).toFixed(2)}s`;
    document.getElementById('sum-title').textContent = proj.title || 'Track';
    document.getElementById('sum-bpm').textContent = detectedBpm.toFixed(1);
    document.getElementById('sum-key').textContent = proj.key || 'C Major';
    document.getElementById('sum-notes').textContent = String(proj.notes_count ?? (proj.notes || []).length);
    document.getElementById('sum-dur').textContent = `${duration.toFixed(1)}s`;

    // Show Sheet & Roll workspaces
    document.getElementById('sheet-empty-state').style.display = 'none';
    document.getElementById('sheet-workspace').style.display = 'block';
    document.getElementById('roll-empty-state').style.display = 'none';
    document.getElementById('roll-workspace').style.display = 'block';

    setSegmented('sheet-seg-diff', difficulty);
    const sheetSelInst = document.getElementById('sheet-sel-inst');
    if (sheetSelInst) sheetSelInst.value = instrumentId;
    document.getElementById('chk-sheet-tab').checked = includeTab;
    updateInstrumentDependentControls();
    updateSheetInfoLabel();

    // Audio
    if (proj.audio_url) {
      originalAudio.src = proj.audio_url;
      originalAudio.load();
    } else {
      originalAudio.removeAttribute('src');
    }

    // Piano Roll
    document.getElementById('inp-play-bpm').value = String(Math.round(playbackBpm));
    document.getElementById('time-readout').textContent = `${formatTime(0)} / ${formatTime(duration)}`;
    pianoRoll.setData(proj);

    // Music Sheet
    renderSheetMusic(proj.musicxml_content);
  }

  function updateSheetInfoLabel() {
    const meta = getInstMeta(instrumentId);
    const el = document.getElementById('sheet-instrument-note');
    if (!el || !currentProject) return;
    let info = `Instrument: ${meta.name || instrumentId} (${meta.notes_label || ''}) • Key: ${currentProject.notation_key || currentProject.key}`;
    if (currentProject.adapted_out_of_range_count > 0) {
      info += ` • ${currentProject.adapted_out_of_range_count} note(s) octave-folded into playable range`;
    }
    el.textContent = info;
  }

  // Instant re-render when user changes Difficulty / Instrument / Pitch Mode in Sheet view
  async function rerenderScore(overrides = {}) {
    if (!currentProject) return;
    const body = {
      raw_notes: currentProject.raw_notes || currentProject.notes || [],
      bpm: detectedBpm,
      key: currentProject.key || 'C Major',
      duration,
      title: currentProject.title || 'Transcribed Score',
      difficulty: overrides.difficulty || difficulty,
      instrument_id: overrides.instrument_id || instrumentId,
      pitch_mode: overrides.pitch_mode || pitchMode,
      include_tab: overrides.include_tab !== undefined ? overrides.include_tab : includeTab,
      note_density: overrides.note_density,
      rhythmic_grid: overrides.rhythmic_grid,
      simplification_strength: overrides.simplification_strength,
    };

    try {
      const res = await fetch('/api/rerender', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const updated = await res.json();
      if (!res.ok) throw new Error(updated.error || 'Re-render error');

      currentProject.notes = updated.notes;
      currentProject.notes_count = updated.notes_count;
      currentProject.notation_notes = updated.notation_notes;
      currentProject.notation_key = updated.notation_key;
      currentProject.instrument = updated.instrument;
      currentProject.instrument_id = body.instrument_id;
      currentProject.difficulty = body.difficulty;
      currentProject.pitch_mode = updated.pitch_mode;
      currentProject.include_tab = updated.include_tab;
      currentProject.adapted_out_of_range_count = updated.adapted_out_of_range_count;
      currentProject.musicxml_content = updated.musicxml_content;
      currentProject.midi_url = updated.midi_url;
      currentProject.musicxml_url = updated.musicxml_url;

      updateInstrumentDependentControls();
      updateSheetInfoLabel();
      pianoRoll.setData(currentProject);
      renderSheetMusic(currentProject.musicxml_content);
      document.getElementById('sum-notes').textContent = String(currentProject.notes_count);
    } catch (e) {
      toast('Could not update notation: ' + e.message, 'error');
    }
  }

  wireSegmented('sheet-seg-diff', (val) => {
    difficulty = val;
    rerenderScore({ difficulty: val });
  });

  document.getElementById('sheet-sel-inst')?.addEventListener('change', (e) => {
    instrumentId = e.target.value;
    rerenderScore({ instrument_id: instrumentId });
  });

  document.getElementById('btn-sheet-pitch-toggle')?.addEventListener('click', () => {
    pitchMode = pitchMode === 'written' ? 'concert' : 'written';
    rerenderScore({ pitch_mode: pitchMode });
  });

  document.getElementById('chk-sheet-tab')?.addEventListener('change', (e) => {
    includeTab = e.target.checked;
    rerenderScore({ include_tab: includeTab });
  });

  document.getElementById('btn-reset-original')?.addEventListener('click', () => {
    difficulty = 'hard';
    instrumentId = 'piano';
    pitchMode = 'concert';
    includeTab = false;
    setSegmented('sheet-seg-diff', 'hard');
    const sheetSelInst = document.getElementById('sheet-sel-inst');
    if (sheetSelInst) sheetSelInst.value = 'piano';
    rerenderScore({
      difficulty: 'hard',
      instrument_id: 'piano',
      pitch_mode: 'concert',
      include_tab: false,
      note_density: 1.0,
      rhythmic_grid: 'raw',
      simplification_strength: 0.0,
    });
    toast('Restored original unmodified transcription.', 'info');
  });

  // ----------------------------------------------------
  // Offline Sheet Music Renderer (OSMD + Fallback SVG)
  // ----------------------------------------------------
  async function ensureSheetRendererLoaded() {
    if (window.opensheetmusicdisplay?.OpenSheetMusicDisplay) return true;
    return new Promise((resolve) => {
      const script = document.createElement('script');
      script.src = '/static/vendor/opensheetmusicdisplay.min.js';
      script.onload = () => resolve(true);
      script.onerror = () => resolve(false);
      document.head.appendChild(script);
    });
  }

  async function renderSheetMusic(musicxmlContent) {
    const target = document.getElementById('osmd-target');
    if (!target) return;
    target.innerHTML = '';
    target.style.transform = `scale(${sheetZoom})`;
    document.getElementById('lbl-sheet-zoom').textContent = `${Math.round(sheetZoom * 100)}%`;

    await ensureSheetRendererLoaded();
    if (window.opensheetmusicdisplay?.OpenSheetMusicDisplay) {
      try {
        osmd = new opensheetmusicdisplay.OpenSheetMusicDisplay(target, {
          autoResize: true,
          drawTitle: true,
          drawComposer: true,
          drawPartNames: true,
          drawMeasureNumbers: true,
          backend: 'svg',
        });
        osmd.load(musicxmlContent).then(() => osmd.render()).catch(() => renderFallbackSvg());
        return;
      } catch (_) {}
    }
    renderFallbackSvg();
  }

  function renderFallbackSvg() {
    const target = document.getElementById('osmd-target');
    if (!target || !currentProject) return;
    const notes = currentProject.notation_notes || currentProject.notes || [];
    let svg = `<svg viewBox="0 0 960 320" width="100%" xmlns="http://www.w3.org/2000/svg">
      <rect width="960" height="320" fill="#fff"/>
      <text x="480" y="28" text-anchor="middle" font-family="serif" font-size="18" font-weight="bold" fill="#0f172a">${currentProject.title || 'MUSICA Score'}</text>
      <text x="480" y="46" text-anchor="middle" font-family="sans-serif" font-size="11" fill="#475569">BPM: ${detectedBpm.toFixed(1)} | Key: ${currentProject.notation_key || currentProject.key}</text>`;
    for (let i = 0; i < 5; i++) {
      svg += `<line x1="40" y1="${80 + i * 12}" x2="920" y2="${80 + i * 12}" stroke="#334155" stroke-width="1.2"/>`;
      svg += `<line x1="40" y1="${185 + i * 12}" x2="920" y2="${185 + i * 12}" stroke="#334155" stroke-width="1.2"/>`;
    }
    const maxN = Math.min(28, notes.length);
    const stepX = 820 / Math.max(1, maxN);
    for (let i = 0; i < maxN; i++) {
      const n = notes[i];
      const nx = 75 + i * stepX;
      const ny = n.pitch >= 60 ? 138 - (n.pitch - 60) * 3.5 : 220 - (n.pitch - 48) * 3.5;
      svg += `<ellipse cx="${nx}" cy="${ny}" rx="5" ry="3.8" fill="#0f172a" transform="rotate(-18 ${nx} ${ny})"/>`;
      svg += `<line x1="${nx + 4.5}" y1="${ny}" x2="${nx + 4.5}" y2="${ny - 22}" stroke="#0f172a" stroke-width="1.2"/>`;
    }
    svg += `</svg>`;
    target.innerHTML = svg;
  }

  document.getElementById('btn-sheet-zoom-in')?.addEventListener('click', () => {
    sheetZoom = Math.min(1.6, +(sheetZoom + 0.1).toFixed(2));
    document.getElementById('osmd-target').style.transform = `scale(${sheetZoom})`;
    document.getElementById('lbl-sheet-zoom').textContent = `${Math.round(sheetZoom * 100)}%`;
  });
  document.getElementById('btn-sheet-zoom-out')?.addEventListener('click', () => {
    sheetZoom = Math.max(0.6, +(sheetZoom - 0.1).toFixed(2));
    document.getElementById('osmd-target').style.transform = `scale(${sheetZoom})`;
    document.getElementById('lbl-sheet-zoom').textContent = `${Math.round(sheetZoom * 100)}%`;
  });

  // ----------------------------------------------------
  // Local Exports (PDF, MP4, MIDI, MusicXML)
  // ----------------------------------------------------
  async function handleExportPdf() {
    if (!currentProject) return;
    const payload = {
      title: currentProject.title,
      bpm: detectedBpm,
      key: currentProject.key,
      notation_key: currentProject.notation_key || currentProject.key,
      instrument_id: instrumentId,
      difficulty,
      pitch_mode: pitchMode,
      include_tab: includeTab,
      include_metadata: true,
      notes: currentProject.notes,
      notation_notes: currentProject.notation_notes || currentProject.notes,
    };

    if (window.pywebview?.api?.export_pdf_dialog) {
      const res = await window.pywebview.api.export_pdf_dialog(payload);
      if (res && !res.cancelled) toast(`PDF exported to ${res.saved_path}`, 'success');
    } else {
      const res = await fetch('/api/export/pdf', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) return toast('PDF export failed', 'error');
      const blob = await res.blob();
      triggerBlobDownload(blob, `${currentProject.title || 'MUSICA_Score'}.pdf`);
    }
  }

  async function handleExportMp4() {
    if (!currentProject) return;
    toast('Rendering Piano Roll MP4 video locally... Please wait.', 'info');
    const payload = {
      title: currentProject.title,
      bpm: detectedBpm,
      key: currentProject.key,
      duration,
      notes: currentProject.notes,
      audio_file: currentProject.audio_file,
      use_original_audio: audioSource === 'audio',
    };

    try {
      if (window.pywebview?.api?.export_mp4_dialog) {
        const res = await window.pywebview.api.export_mp4_dialog(payload);
        if (res && !res.cancelled) toast(`MP4 video exported to ${res.saved_path}`, 'success');
      } else {
        const res = await fetch('/api/export/mp4', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        if (!res.ok) throw new Error('MP4 export error');
        const blob = await res.blob();
        triggerBlobDownload(blob, `${currentProject.title || 'MUSICA_PianoRoll'}.mp4`);
      }
    } catch (e) {
      toast('MP4 export failed: ' + e.message, 'error');
    }
  }

  async function handleExportMidi() {
    if (!currentProject) return;
    if (window.pywebview?.api?.export_midi_dialog) {
      const res = await window.pywebview.api.export_midi_dialog(currentProject);
      if (res && !res.cancelled) toast(`MIDI saved to ${res.saved_path}`, 'success');
    } else if (currentProject.midi_url) {
      window.location.href = currentProject.midi_url;
    }
  }

  async function handleExportMusicXml() {
    if (!currentProject) return;
    if (window.pywebview?.api?.export_musicxml_dialog) {
      const res = await window.pywebview.api.export_musicxml_dialog(currentProject);
      if (res && !res.cancelled) toast(`MusicXML saved to ${res.saved_path}`, 'success');
    } else if (currentProject.musicxml_url) {
      window.location.href = currentProject.musicxml_url;
    }
  }

  function triggerBlobDownload(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }

  document.getElementById('btn-export-pdf')?.addEventListener('click', handleExportPdf);
  btnQuickPdf?.addEventListener('click', handleExportPdf);
  document.getElementById('btn-export-mp4')?.addEventListener('click', handleExportMp4);
  document.getElementById('btn-export-midi')?.addEventListener('click', handleExportMidi);
  document.getElementById('btn-export-musicxml')?.addEventListener('click', handleExportMusicXml);

  // ----------------------------------------------------
  // Playback, Independent Tempo & Metronome
  // ----------------------------------------------------
  function getSpeedRatio() {
    return Math.max(0.25, Math.min(2.5, playbackBpm / Math.max(20.0, detectedBpm)));
  }

  function startPlayback() {
    if (!currentProject) return;
    window.musicaSynth?.init();
    isPlaying = true;
    document.getElementById('btn-play').textContent = '⏸';
    lastFrameTs = performance.now();

    const rate = getSpeedRatio();
    if ((audioSource === 'audio' || audioSource === 'both') && originalAudio.src) {
      originalAudio.currentTime = currentTime;
      originalAudio.playbackRate = rate;
      originalAudio.play().catch(() => {});
    }
    animId = requestAnimationFrame(playbackTick);
  }

  function pausePlayback() {
    isPlaying = false;
    document.getElementById('btn-play').textContent = '▶';
    originalAudio.pause();
    if (animId) { cancelAnimationFrame(animId); animId = null; }
    window.musicaSynth?.stopAll();
    pianoRoll.highlightKeys(new Set());
  }

  function stopPlayback() {
    pausePlayback();
    currentTime = 0.0;
    playedNoteSet.clear();
    lastBeatIdx = -1;
    if (originalAudio.src) originalAudio.currentTime = 0.0;
    pianoRoll.seek(0.0);
    document.getElementById('time-readout').textContent = `${formatTime(0)} / ${formatTime(duration)}`;
  }

  function playbackTick(ts) {
    if (!isPlaying) return;
    const rate = getSpeedRatio();
    const dt = ((ts - lastFrameTs) / 1000.0) * rate;
    lastFrameTs = ts;

    const prevTime = currentTime;
    currentTime += dt;

    if (currentTime >= duration) {
      if (isLooping) {
        currentTime = 0.0;
        playedNoteSet.clear();
        lastBeatIdx = -1;
        if ((audioSource === 'audio' || audioSource === 'both') && originalAudio.src) {
          originalAudio.currentTime = 0.0;
          originalAudio.play().catch(() => {});
        }
      } else {
        stopPlayback();
        return;
      }
    }

    // Trigger synth notes
    if ((audioSource === 'synth' || audioSource === 'both') && currentProject?.notes) {
      const notes = currentProject.notes;
      for (let i = 0; i < notes.length; i++) {
        if (!playedNoteSet.has(i)) {
          const n = notes[i];
          if (n.start >= prevTime && n.start <= currentTime) {
            playedNoteSet.add(i);
            window.musicaSynth?.playNote(n.pitch, n.velocity || 0.8, (n.duration || 0.4) / rate);
          }
        }
      }
    }

    // Beat LED & Metronome click
    const secPerBeat = 60.0 / Math.max(20.0, detectedBpm);
    const beatIdx = Math.floor(currentTime / secPerBeat);
    if (beatIdx !== lastBeatIdx) {
      lastBeatIdx = beatIdx;
      const led = document.getElementById('beat-led');
      if (led) {
        led.classList.add('pulse');
        setTimeout(() => led.classList.remove('pulse'), 90);
      }
      if (metronomeOn) {
        window.musicaSynth?.playMetronomeClick(beatIdx % 4 === 0);
      }
    }

    const nowMs = ts;
    if (nowMs - lastRollDrawMs >= 33) {
      pianoRoll.updateTime(currentTime);
      lastRollDrawMs = nowMs;
    }
    const scrollBox = document.getElementById('pianoroll-scroll');
    if (scrollBox) {
      const targetX = currentTime * pianoRoll.pixelsPerSecond - scrollBox.clientWidth * 0.45;
      if (Math.abs(scrollBox.scrollLeft - targetX) > 25) {
        scrollBox.scrollLeft = Math.max(0, targetX);
      }
    }

    document.getElementById('time-readout').textContent = `${formatTime(currentTime)} / ${formatTime(duration)}`;
    animId = requestAnimationFrame(playbackTick);
  }

  function formatTime(sec) {
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    const d = Math.floor((sec % 1) * 10);
    return `${m}:${s < 10 ? '0' : ''}${s}.${d}`;
  }

  document.getElementById('btn-play')?.addEventListener('click', () => (isPlaying ? pausePlayback() : startPlayback()));
  document.getElementById('btn-stop')?.addEventListener('click', stopPlayback);
  document.getElementById('btn-loop')?.addEventListener('click', () => {
    isLooping = !isLooping;
    document.getElementById('btn-loop').classList.toggle('active', isLooping);
  });
  document.getElementById('btn-metronome')?.addEventListener('click', () => {
    metronomeOn = !metronomeOn;
    document.getElementById('btn-metronome').classList.toggle('active', metronomeOn);
  });

  wireSegmented('seg-audio-src', (val) => {
    audioSource = val;
    if (isPlaying) {
      if (val === 'synth') originalAudio.pause();
      else if (originalAudio.src) {
        originalAudio.currentTime = currentTime;
        originalAudio.playbackRate = getSpeedRatio();
        originalAudio.play().catch(() => {});
      }
    }
  });

  document.getElementById('sel-synth-preset')?.addEventListener('change', (e) => {
    window.musicaSynth?.setPreset(e.target.value);
  });

  document.getElementById('inp-play-bpm')?.addEventListener('change', (e) => {
    playbackBpm = Math.max(30, Math.min(260, Number(e.target.value) || detectedBpm));
    if (isPlaying && originalAudio.src) originalAudio.playbackRate = getSpeedRatio();
  });

  document.getElementById('btn-reset-bpm')?.addEventListener('click', () => {
    playbackBpm = detectedBpm;
    document.getElementById('inp-play-bpm').value = String(Math.round(detectedBpm));
    if (isPlaying && originalAudio.src) originalAudio.playbackRate = 1.0;
  });

  document.getElementById('btn-roll-zoom-in')?.addEventListener('click', () => pianoRoll.setZoom(pianoRoll.pixelsPerSecond + 30));
  document.getElementById('btn-roll-zoom-out')?.addEventListener('click', () => pianoRoll.setZoom(pianoRoll.pixelsPerSecond - 30));
  document.getElementById('rng-volume')?.addEventListener('input', (e) => {
    const v = parseFloat(e.target.value);
    window.musicaSynth?.setVolume(v);
    originalAudio.volume = v;
  });
  document.getElementById('btn-mute')?.addEventListener('click', () => {
    const muted = window.musicaSynth?.toggleMute();
    originalAudio.muted = !!muted;
    document.getElementById('btn-mute').textContent = muted ? '🔇' : '🔊';
  });

  pianoRoll.onSeekCallback = (t) => {
    currentTime = t;
    if (originalAudio.src) originalAudio.currentTime = t;
    playedNoteSet.clear();
    (currentProject?.notes || []).forEach((n, idx) => {
      if (n.start < t) playedNoteSet.add(idx);
    });
    document.getElementById('time-readout').textContent = `${formatTime(t)} / ${formatTime(duration)}`;
  };

  // Keyboard shortcuts
  window.addEventListener('keydown', (e) => {
    const tag = e.target?.tagName;
    if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
    if (e.code === 'Space' && currentProject) {
      e.preventDefault();
      isPlaying ? pausePlayback() : startPlayback();
    } else if (e.code === 'Escape' && currentProject) {
      stopPlayback();
    } else if (e.ctrlKey && e.key.toLowerCase() === 's' && currentProject) {
      e.preventDefault();
      saveCurrentProject();
    } else if (e.ctrlKey && e.key.toLowerCase() === 'p' && currentProject) {
      e.preventDefault();
      handleExportPdf();
    }
  });

  // ----------------------------------------------------
  // Local Projects CRUD
  // ----------------------------------------------------
  let allProjectsCache = [];
  let projectFilter = 'all';

  async function saveCurrentProject() {
    if (!currentProject) return;
    const payload = {
      ...currentProject,
      id: currentProject.project_id || currentProject.id,
      playback_settings: {
        playback_bpm: playbackBpm,
        volume: parseFloat(document.getElementById('rng-volume')?.value || '0.8'),
        source: audioSource,
        synth_preset: document.getElementById('sel-synth-preset')?.value || 'acoustic_piano',
        metronome: metronomeOn,
      },
    };
    try {
      const res = await fetch('/api/projects/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Save error');
      currentProject.project_id = data.project.id;
      currentProject.id = data.project.id;
      toast(`Project "${data.project.title}" saved locally.`, 'success');
      await loadProjectsList();
    } catch (e) {
      toast('Could not save project: ' + e.message, 'error');
    }
  }

  btnSaveProject?.addEventListener('click', saveCurrentProject);

  async function loadProjectsList() {
    try {
      const res = await fetch('/api/projects');
      const data = await res.json();
      allProjectsCache = data.projects || [];
      renderProjectsViews();
    } catch (_) {}
  }

  function renderProjectsViews() {
    const favs = allProjectsCache.filter((p) => p.favorite);
    document.getElementById('stat-total-projects').textContent = String(allProjectsCache.length);
    document.getElementById('stat-favorites').textContent = String(favs.length);

    // Dashboard Recent & Favorites
    const recentBox = document.getElementById('dash-recent-list');
    if (recentBox) {
      recentBox.innerHTML = allProjectsCache.length === 0
        ? `<p style="color:var(--text-dim); font-size:0.86rem;">No saved projects yet.</p>`
        : allProjectsCache.slice(0, 5).map((p) => `
          <div style="display:flex; justify-content:space-between; align-items:center; padding:0.55rem 0.75rem; background:var(--bg-input); border-radius:8px;">
            <div>
              <div style="font-weight:600; font-size:0.9rem;">${p.title}</div>
              <div style="font-size:0.75rem; color:var(--text-muted); font-family:var(--font-mono);">${p.bpm} BPM • ${p.key} • ${p.notes_count} notes</div>
            </div>
            <button class="btn btn-sm btn-primary" onclick="window.__openProject('${p.id}')">Open</button>
          </div>
        `).join('');
    }

    const favBox = document.getElementById('dash-favorites-list');
    if (favBox) {
      favBox.innerHTML = favs.length === 0
        ? `<p style="color:var(--text-dim); font-size:0.86rem;">Star a project in Saved Projects to pin it here.</p>`
        : favs.slice(0, 5).map((p) => `
          <div style="display:flex; justify-content:space-between; align-items:center; padding:0.55rem 0.75rem; background:var(--bg-input); border-radius:8px;">
            <div>
              <div style="font-weight:600; font-size:0.9rem;">⭐ ${p.title}</div>
              <div style="font-size:0.75rem; color:var(--text-muted); font-family:var(--font-mono);">${p.instrument_id} • ${p.difficulty}</div>
            </div>
            <button class="btn btn-sm btn-cyan" onclick="window.__openProject('${p.id}')">Open</button>
          </div>
        `).join('');
    }

    // Saved Projects Grid
    const q = (document.getElementById('inp-project-search')?.value || '').toLowerCase();
    const filtered = allProjectsCache.filter((p) => {
      if (projectFilter === 'favorites' && !p.favorite) return false;
      if (!q) return true;
      return (p.title || '').toLowerCase().includes(q)
        || (p.key || '').toLowerCase().includes(q)
        || (p.folder_tag || '').toLowerCase().includes(q);
    });

    const grid = document.getElementById('projects-grid');
    if (!grid) return;
    if (filtered.length === 0) {
      grid.innerHTML = `<div class="card"><p style="color:var(--text-muted);">No matching local projects found.</p></div>`;
      return;
    }

    grid.innerHTML = filtered.map((p) => `
      <div class="project-card">
        <div class="project-card-top">
          <div>
            <div class="project-title">${p.title}</div>
            <div class="project-meta">${p.bpm} BPM • ${p.key} • ${p.notes_count} notes</div>
            <div class="project-meta" style="margin-top:0.2rem;">Instrument: ${p.instrument_id} • ${p.difficulty} • Tag: ${p.folder_tag || 'General'}</div>
          </div>
          <button class="btn btn-sm" onclick="window.__toggleFav('${p.id}')" title="Toggle Favorite">${p.favorite ? '⭐' : '☆'}</button>
        </div>
        <div class="project-actions">
          <button class="btn btn-primary btn-sm" onclick="window.__openProject('${p.id}')">Open</button>
          <button class="btn btn-sm" onclick="window.__renameProject('${p.id}', '${(p.title || '').replace(/'/g, "\\'")}')">Rename</button>
          <button class="btn btn-danger btn-sm" onclick="window.__deleteProject('${p.id}')">Delete</button>
        </div>
      </div>
    `).join('');
  }

  window.__openProject = async (id) => {
    try {
      const res = await fetch(`/api/projects/${id}`);
      const proj = await res.json();
      if (!res.ok) throw new Error(proj.error || 'Could not load project');
      proj.project_id = proj.id;
      loadProjectIntoWorkspace(proj);
      switchView('sheets');
      toast(`Opened "${proj.title}"`, 'info');
    } catch (e) {
      toast('Error opening project: ' + e.message, 'error');
    }
  };

  window.__toggleFav = async (id) => {
    await fetch(`/api/projects/${id}/favorite`, { method: 'POST' });
    await loadProjectsList();
  };

  window.__renameProject = async (id, oldTitle) => {
    const newTitle = window.prompt('Enter new project name:', oldTitle);
    if (!newTitle || !newTitle.trim()) return;
    await fetch(`/api/projects/${id}/rename`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: newTitle.trim() }),
    });
    if (currentProject && (currentProject.id === id || currentProject.project_id === id)) {
      currentProject.title = newTitle.trim();
      activeBadge.textContent = `${currentProject.title} • ${detectedBpm.toFixed(1)} BPM`;
    }
    await loadProjectsList();
    toast('Project renamed.', 'success');
  };

  window.__deleteProject = async (id) => {
    if (!window.confirm('Delete this saved local project permanently?')) return;
    await fetch(`/api/projects/${id}`, { method: 'DELETE' });
    await loadProjectsList();
    toast('Project deleted.', 'info');
  };

  wireSegmented('seg-project-filter', (val) => { projectFilter = val; renderProjectsViews(); });
  document.getElementById('inp-project-search')?.addEventListener('input', renderProjectsViews);
  document.getElementById('btn-refresh-projects')?.addEventListener('click', loadProjectsList);

  // ----------------------------------------------------
  // Settings Save / Reset / Browse
  // ----------------------------------------------------
  document.getElementById('set-scale')?.addEventListener('input', (e) => {
    document.getElementById('lbl-set-scale').textContent = `${Math.round(parseFloat(e.target.value) * 100)}%`;
  });
  document.getElementById('set-def-sensitivity')?.addEventListener('input', (e) => {
    document.getElementById('lbl-set-sens').textContent = e.target.value;
  });
  document.getElementById('set-def-volume')?.addEventListener('input', (e) => {
    document.getElementById('lbl-set-vol').textContent = `${Math.round(parseFloat(e.target.value) * 100)}%`;
  });

  document.getElementById('btn-browse-save-dir')?.addEventListener('click', async () => {
    if (window.pywebview?.api?.pick_folder) {
      const folder = await window.pywebview.api.pick_folder();
      if (folder) document.getElementById('set-save-dir').value = folder;
    }
  });

  document.getElementById('btn-save-settings')?.addEventListener('click', async () => {
    const payload = {
      appearance: {
        theme: document.getElementById('set-theme').value,
        accent_color: document.getElementById('set-accent').value,
        ui_scale: parseFloat(document.getElementById('set-scale').value),
        sheet_zoom: sheetZoom,
        pianoroll_zoom: pianoRoll.pixelsPerSecond,
      },
      transcription: {
        default_difficulty: document.getElementById('set-def-difficulty').value,
        default_instrument: document.getElementById('set-def-instrument').value,
        default_pitch_mode: document.getElementById('set-def-pitch').value,
        sensitivity: parseFloat(document.getElementById('set-def-sensitivity').value),
      },
      playback: {
        synth_preset: document.getElementById('set-def-synth').value,
        volume: parseFloat(document.getElementById('set-def-volume').value),
        metronome_enabled: document.getElementById('set-def-metronome').checked,
        loop_enabled: document.getElementById('set-def-loop').checked,
      },
      general: {
        default_save_dir: document.getElementById('set-save-dir').value,
        startup_view: document.getElementById('set-startup-view').value,
        auto_save_projects: document.getElementById('set-auto-save').checked,
        notifications_enabled: document.getElementById('set-notifications').checked,
      },
    };

    const res = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    appSettings = await res.json();
    applySettingsToUI(appSettings);
    toast('Settings saved locally!', 'success');
  });

  document.getElementById('btn-reset-settings')?.addEventListener('click', async () => {
    if (!window.confirm('Reset all settings to defaults?')) return;
    const res = await fetch('/api/settings/reset', { method: 'POST' });
    appSettings = await res.json();
    applySettingsToUI(appSettings);
    toast('Settings reset to defaults.', 'info');
  });

  initApp();
});
