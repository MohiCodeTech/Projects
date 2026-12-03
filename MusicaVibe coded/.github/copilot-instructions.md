# MUSICA repository guidance

## Project layout and runtime modes

- `app.py` is the public marketing/download Flask site. It serves the Jinja templates under `templates/` and static assets under `static/`. Transcription routes are intentionally removed; `/transcribe` redirects to `/download`.
- `desktop/app_desktop.py` is the standalone application entry point. It creates a local-only Flask server on `127.0.0.1`, serves `desktop/templates/desktop.html`, and opens that server in PyWebView.
- `desktop/engine/` contains the offline transcription and export pipeline: audio analysis, note utilities, difficulty adaptation, instrument adaptation, MIDI/MusicXML/PDF/MP4 writers, project persistence, and settings persistence.
- `desktop/static/` and `desktop/templates/` belong to the desktop shell, while root `static/` and `templates/` belong to the public website. Do not copy changes between them without checking whether the desktop and website intentionally share behavior.
- `desktop/build/musica.spec`, `desktop/build/installer.iss`, and `desktop/build/build_windows.ps1` define the Windows bundle and installer.
- `release_config.json` controls website release/download metadata. Installer and portable-download behavior is derived from this file plus the files under `releases/`.

## Build and run commands

Use Windows PowerShell and Python 3.13. Install desktop dependencies with:

```powershell
python -m pip install --upgrade pip
pip install -r desktop/requirements-desktop.txt
```

Run the public website:

```powershell
python app.py
```

Run the desktop application in development:

```powershell
python desktop/app_desktop.py
```

The desktop entry point finds a free local port and binds its Flask server to loopback only. Set `MUSICA_DATA_DIR` to redirect settings and project storage for isolated test runs.

Build the Windows executable, portable ZIP, and Inno Setup installer:

```powershell
./desktop/build/build_windows.ps1
```

That script requires Inno Setup 6 and produces:

- `dist/MUSICA/MUSICA.exe`
- `releases/MUSICA-Portable-Win64.zip`
- `releases/MUSICA-Setup.exe`

The GitHub Actions workflow in `.github/workflows/build-windows.yml` runs the same build on Windows for tags matching `v*` and for manual dispatch.

## Tests

There is no pytest configuration or lint configuration in the repository. The test suites are executable Python scripts.

Run the end-to-end desktop and website verification:

```powershell
python desktop/tests/test_integration.py
```

Run one accuracy or reliability benchmark script:

```powershell
python desktop/tests/test_accuracy.py
```

Run the synthetic transcription pipeline:

```powershell
python test_pipeline.py
```

Tests generate temporary files and use checked-in WAV samples. Accuracy tests are benchmark scripts with printed pass/fail metrics rather than a pytest suite.

## Architecture conventions

- Desktop persistence uses local JSON stores. `SettingsStore` merges persisted values over `DEFAULT_SETTINGS`; `ProjectStore` writes `project.json` atomically and copies source audio into each project folder.
- Desktop state is split between:
  - `%LOCALAPPDATA%/MUSICA/settings.json`
  - `%LOCALAPPDATA%/MUSICA/projects/<project-id>/project.json`
  - a local workspace cache for generated MIDI, MusicXML, and temporary audio files
- Transcriptions run in background worker threads. The backend tracks jobs in `JOBS`, exposes status/cancellation routes, and reports stage, progress, elapsed time, result, or error through polling.
- Keep cancellation propagation on the transcription path. `transcribe_audio()` accepts a `cancel_event` and progress callback and can raise `TranscriptionCancelledError`.
- Preserve the distinction between `raw_notes` and rendered/adjusted `notes`:
  - `raw_notes` is the detection baseline.
  - Difficulty is applied by removing or simplifying notes, never fabricating them.
  - Instrument adaptation produces written notation pitches and optional guitar TAB positions for a separate result.
- Audio loading has format-dependent behavior: WAV, FLAC, OGG, AIFF use `soundfile` where possible; MP3/M4A/AAC fall back to `librosa.load`.
- The PyInstaller spec must explicitly collect desktop templates, static assets, assets, WebView, soundfile, imageio-ffmpeg, and librosa. Frozen builds use `sys._MEIPASS` and the desktop package directory, rather than assuming source-tree paths.
- Generated build artifacts (`build/`, `dist/`, `releases/`, `__pycache__/`) and uploaded media are operational outputs; change source files under `app.py`, `desktop/`, `templates/`, or `static/` instead of treating packaged copies under `dist/` or `build/` as source.
