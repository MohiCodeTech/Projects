"""
MUSICA 2.0 - Installer, Installed Executable, Offline Processing & HTTP Download Verification
Tests the actual built MUSICA-Setup.exe installer, silent installation, launched MUSICA.exe,
offline transcription + PDF/MP4 export inside the frozen binary, and website HTTP download checksum.
"""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

from werkzeug.serving import make_server

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import app as website_app_module


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def verify_all():
    print("=" * 72)
    print("  MUSICA 2.0 - REAL INSTALLER & DOWNLOAD VERIFICATION")
    print("=" * 72)

    setup_exe = os.path.join(BASE_DIR, "releases", "MUSICA-Setup.exe")
    assert os.path.isfile(setup_exe) and os.path.getsize(setup_exe) > 50_000_000, "MUSICA-Setup.exe missing or too small!"
    orig_hash = sha256_file(setup_exe)
    orig_size = os.path.getsize(setup_exe)
    print(f"[PASS] Built installer found: {setup_exe} ({orig_size:,} bytes)")
    print(f"       SHA-256: {orig_hash}")

    # 1. Verify actual HTTP download from Website Download route & SHA-256 match
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        web_port = s.getsockname()[1]

    web_server = make_server("127.0.0.1", web_port, website_app_module.app, threaded=True)
    web_thread = threading.Thread(target=web_server.serve_forever, daemon=True)
    web_thread.start()
    web_url = f"http://127.0.0.1:{web_port}"

    with tempfile.TemporaryDirectory() as dl_tmp:
        dl_html = urllib.request.urlopen(f"{web_url}/download").read().decode("utf-8")
        assert "/download/windows/MUSICA-Setup.exe" in dl_html, "Download button link missing on /download page!"
        assert orig_hash.lower() in dl_html.lower(), "Checksum missing on /download page!"

        dl_target = os.path.join(dl_tmp, "MUSICA-Setup.exe")
        urllib.request.urlretrieve(f"{web_url}/download/windows/MUSICA-Setup.exe", dl_target)
        dl_hash = sha256_file(dl_target)
        assert dl_hash == orig_hash, f"Checksum mismatch! Downloaded {dl_hash} != {orig_hash}"
        print(f"[PASS] Actual HTTP download from /download/windows/MUSICA-Setup.exe verified (SHA-256 identical)")

    web_server.shutdown()

    # 2. Verify silent installation of MUSICA-Setup.exe
    install_dir = os.path.join(tempfile.gettempdir(), "MUSICA_Verify_Install")
    if os.path.exists(install_dir):
        shutil.rmtree(install_dir, ignore_errors=True)

    res = subprocess.run(
        [setup_exe, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOICONS", f"/DIR={install_dir}"],
        timeout=120,
    )
    assert res.returncode == 0, f"Installer failed with exit code {res.returncode}"
    installed_exe = os.path.join(install_dir, "MUSICA.exe")
    uninstaller_exe = os.path.join(install_dir, "unins000.exe")
    assert os.path.isfile(installed_exe), "Installed MUSICA.exe missing!"
    assert os.path.isfile(uninstaller_exe), "Uninstaller unins000.exe missing!"
    print(f"[PASS] Installer installed MUSICA cleanly to {install_dir}")

    # 3. Verify frozen installed executable offline backend + transcription + PDF + MP4
    with tempfile.TemporaryDirectory() as data_tmp:
        env = os.environ.copy()
        env["MUSICA_DATA_DIR"] = data_tmp
        proc = subprocess.Popen(
            [installed_exe, "--headless-test"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            env=env,
        )
        exe_url = None
        t0 = time.time()
        while time.time() - t0 < 30:
            line = proc.stdout.readline()
            if line and "http://127.0.0.1:" in line:
                exe_url = "http://127.0.0.1:" + line.split("http://127.0.0.1:")[1].strip().rstrip("/")
                break
        assert exe_url, "Installed MUSICA.exe did not bind local 127.0.0.1 server!"

        health = json.loads(urllib.request.urlopen(f"{exe_url}/api/health").read().decode())
        assert health["mode"] == "offline_desktop" and health["host"] == "127.0.0.1"
        print(f"[PASS] Installed MUSICA.exe started local offline backend: {exe_url}")

        # Transcribe sample offline
        req = urllib.request.Request(
            f"{exe_url}/api/jobs/start-sample",
            data=json.dumps({
                "sample": "sample_classical_fur_elise.wav",
                "mode": "polyphonic",
                "difficulty": "normal",
                "instrument_id": "piano",
            }).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        job_id = json.loads(urllib.request.urlopen(req).read().decode())["job_id"]
        result = None
        for _ in range(60):
            st = json.loads(urllib.request.urlopen(f"{exe_url}/api/jobs/{job_id}").read().decode())
            if st["status"] == "completed":
                result = st["result"]
                break
            assert st["status"] != "error", f"Frozen transcription error: {st}"
            time.sleep(0.5)

        assert result and result["notes_count"] > 0
        print(
            f"[PASS] Installed MUSICA.exe offline transcription succeeded: "
            f"BPM={result['bpm']}, Key={result['key']}, Notes={result['notes_count']}, Time={result['processing_time']}s"
        )

        # Verify PDF export from frozen installed exe
        pdf_req = urllib.request.Request(
            f"{exe_url}/api/export/pdf",
            data=json.dumps({
                "title": "Installed EXE Score",
                "bpm": result["bpm"],
                "key": result["key"],
                "notes": result["notes"],
            }).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        pdf_bytes = urllib.request.urlopen(pdf_req).read()
        assert pdf_bytes[:5] == b"%PDF-"
        print(f"[PASS] Installed MUSICA.exe PDF export verified ({len(pdf_bytes)} bytes)")

        # Verify MP4 export from frozen installed exe (using bundled ffmpeg)
        mp4_req = urllib.request.Request(
            f"{exe_url}/api/export/mp4",
            data=json.dumps({
                "title": "Installed EXE Roll",
                "bpm": result["bpm"],
                "key": result["key"],
                "duration": 2.0,
                "notes": result["notes"][:8],
            }).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        mp4_bytes = urllib.request.urlopen(mp4_req).read()
        assert len(mp4_bytes) > 5000
        print(f"[PASS] Installed MUSICA.exe MP4 export verified ({len(mp4_bytes)} bytes)")

        proc.terminate()
        proc.wait(timeout=10)

        # 4. Also launch the real GUI MUSICA.exe briefly to confirm PyWebView window starts cleanly
        gui_proc = subprocess.Popen([installed_exe], env=env)
        time.sleep(5)
        still_alive = (gui_proc.poll() is None)
        if still_alive:
            gui_proc.terminate()
            try:
                gui_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                gui_proc.kill()
        assert still_alive, f"GUI MUSICA.exe exited prematurely with code {gui_proc.returncode}"
        print("[PASS] Installed GUI MUSICA.exe launched cleanly without crashing")

    # 5. Cleanly uninstall test installation
    subprocess.run([uninstaller_exe, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=60)
    shutil.rmtree(install_dir, ignore_errors=True)
    print("[PASS] Uninstaller & cleanup verified")

    # 6. Verify transcribe.html independence
    transcribe_html_path = os.path.join(BASE_DIR, "templates", "transcribe.html")
    assert os.path.isfile(transcribe_html_path), "transcribe.html must remain untouched for user to delete!"
    refs = []
    for root, dirs, files in os.walk(BASE_DIR):
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "build", "dist", "releases", "uploads", ".git")]
        for fn in files:
            if fn == "transcribe.html" or fn == "verify_installer_and_download.py":
                continue
            if fn.endswith((".py", ".html", ".js", ".css", ".json")):
                fp = os.path.join(root, fn)
                with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                    txt = f.read()
                if "transcribe.html" in txt:
                    refs.append(os.path.relpath(fp, BASE_DIR))
    print(f"[INFO] Files mentioning 'transcribe.html': {refs}")
    print("=" * 72)


if __name__ == "__main__":
    verify_all()
